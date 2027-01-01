# 极简 GUI 与单文件 exe

> 面向使用者的交付说明：把原命令行工具增加一个只有两个控件的 Windows GUI 入口，并打包成单文件 exe。
> 初版没有改原有 `src/`；2027-01-01 起为更换图标、隐藏内部子进程控制台，统一调整了子进程调用入口（见第 8 节）。
> **原 CLI 的参数/行为与 `build.bat` 保持不变。**

## 1. 文件与改动范围

| 文件 | 类型 | 用途 |
|---|---|---|
| `src/gui.py` | 新增（初版）/ 后续更新 | tkinter GUI 入口、后台线程调度、`codes.log` / `gui_debug.log`；加载图标、设置 AppUserModelID |
| `assets/KeySteamAutoVerify.ico`、`.png` | 新增 | 9 档多尺寸应用图标与 256px RGBA 预览 |
| `tools/make_icon.py` | 新增 | 图标确定性生成/校验脚本（仅构建机用 Pillow） |
| `src/winproc.py` | 新增 | `run_no_window()` / `popen_no_window()`：给 Windows 子进程合并 `CREATE_NO_WINDOW` |
| `build_gui.bat` | 新增（初版）/ 后续更新 | PyInstaller `--onefile --windowed`；写入图标资源、随包携带窗口图标、选择可用解释器 |
| `tests/test_gui.py` | 新增（初版）/ 后续扩展 | GUI 的离线自动化测试，含图标失败非致命与 AppID 设置顺序 |
| `tests/test_packaging.py`、`tests/test_winproc.py` | 新增 | 图标/构建资产与隐藏子进程回归（纯标准库，不碰真实 KeySteam、不联网） |
| `src/app.py` `locate.py` `uia_ps.py` `code_extract.py` `browser_login*.py` `browser_cookie.py` | 后续更新 | 只把显式 `subprocess.run/Popen` 改用 `winproc`；业务参数、超时、重试/回退保持不变 |
| `GUI.md` 及项目记忆文档 | 更新 | 记录构建、验收、ADR-015 与实测结果 |

初版交付时原有 `src/`、`build.bat` 均未改；当前版本上述改动仅服务于图标和静默子进程，旧 `build.bat` 仍保持原样。

## 2. 实现方式（为什么不算重写）

- 原命令行有参数时实际执行的核心入口是 `src.main.run(args)`（`src/main.py` 第 115 行）。
  它串起：定位/启动或接管 KeySteam → 读二维码 → 解析跳板页 → 检查/导出/登录夸克 cookie
  → 转存下载并取码 → 自动填码 → 自动提交。
- GUI 后台线程**只调用** `src.main.run(args)`，参数取原 CLI 默认值：`dry_run=False`、`manual=False`、`login=False`、`clean_drive=False`、`code=""` 等，
  因此仍然是完整的「取码 + 自动输入 + 自动提交」流程，不是只取码的演示。
- 不调用 `wizard.run_wizard()`：它是面向控制台的无参数交互向导，内部有 `input()` 等回车和打印横幅，在 `--windowed` 下没有控制台会阻塞。
- 没有复制任何二维码识别、PoW、cookie、网盘、解包、填表或提交代码。
- 验证码结果来自原流程自己的日志：`main.run()` 在成功调用 `code_extract.pick_code()` 后固定打印
  `[提取] 验证码 = <code>`。GUI 仅在运行时临时包装 `src.main.log`（先记录再调用原函数，结束后恢复），不修改 `main.py`。
- 点击按钮后启动一个 `daemon` 工作线程；Tk 控件只由主线程更新，后台线程通过 `queue.Queue` 投递结果，主线程每 80 ms 轮询。
  运行期间按钮禁用并显示「获取中…」，结束后恢复为「获取验证码」。
- 界面只有两个可见控件：`tk.Button`（获取验证码）和居中的 `tk.Label`（本次验证码）。没有菜单、设置、日志面板或状态栏。
  仅使用 Python 标准库 `tkinter`，没有新增第三方 GUI 依赖。

## 3. 验证码规则与日志

### 3.1 原项目的取码规则（未改动）

`src/code_extract.py`：

- 6 位独立数字：`_SIX = re.compile(r"(?<!\d)(\d{6})(?!\d)")`，前后不能再有数字；
- 完整验证码：12~64 位字母数字混合（排除 10/13 位纯时间戳数字串）；
- `pick_code()`：优先取第一个独立 6 位数字；否则取完整验证码**正中间**的 6 位，且这 6 位必须全是数字。
- 因此 `main.run()` 最终打印的验证码是明确的 **6 位数字**。

### 3.2 GUI 的识别规则

1. 首选精确匹配原日志：`[提取] 验证码 = 123456`（兼容 `:`、`：`、`＝`）；
2. 兼容常见写法：`验证码：123456`、`验证码: 123456`、`提取码=123456`；
3. `[提取] 6位=['...'] 完整=[...]` 这类中间诊断行、位数不是 6 位、7 位以上长数字串都不会被当成结果，避免误判。

每次运行只记录第一次成功提取的结果。

### 3.3 输出文件（都在 exe 同目录；源码运行则在项目根目录）

| 文件 | 写入时机 | 格式 / 内容 |
|---|---|---|
| `codes.log` | 每次成功提取验证码后**覆盖写入，仅保留最近一次** | 文件始终只有一行：`YYYY-MM-DD HH:MM:SS 123456`（本地时间 + 空格 + 验证码） |
| `gui_debug.log` | 每次点击后追加运行头、原核心流程日志、结束码；提取失败或异常时同样完整记录 | 每行带本地时间；包含原始失败原因、returncode，异常时包含完整 traceback |

- 取码成功但后续提交被拒/超时（返回码非 0）时，验证码**仍会显示并写入 `codes.log`**；失败阶段只体现在 `gui_debug.log`。
- 没有提取到验证码（未找到 KeySteam、二维码失败、cookie/网盘失败、解包里没有 6 位码、异常等）时，标签显示 **「未获取到」**，不改写 `codes.log`（之前最近一次的记录保留），原因写入 `gui_debug.log`。
- 若 KeySteam 票据仍有效、没有验证弹窗，属于「本次没有提取动作」，同样显示「未获取到」。
- 写 `codes.log` 失败（例如 exe 放在只读目录）不会让界面卡死，验证码仍显示，错误记入 `gui_debug.log`；建议把 exe 放在有写权限的目录。

## 4. 构建环境与打包命令

### 4.1 构建机准备（只有制作 exe 的人需要）

- Windows x64，Python 3.12 x64（项目约定；3.13 x64 实测也可打包运行），可用的 pip；
- 安装项目原有依赖与 PyInstaller：

```powershell
python -m pip install opencv-python-headless numpy requests websocket-client pillow `
    uiautomation comtypes cryptography pyinstaller
```

### 4.2 方式 A：一键脚本

```powershell
cd KeySteamAutoVerify
.\build_gui.bat
```

脚本先尝试默认 `python` 能否 `import PyInstaller`，不能则回退到 `py -3.13`；也可用环境变量 `KSAV_PYTHON` 指定解释器。
当前构建机的默认 `python` 是 3.15 且未装 PyInstaller，实际用的是 `py -3.13`（PyInstaller 6.22.3）。

### 4.3 方式 B：直接在 PowerShell 执行 PyInstaller

```powershell
cd KeySteamAutoVerify
$icon = (Resolve-Path .\assets\KeySteamAutoVerify.ico).Path
py -3.13 -m PyInstaller --noconfirm --clean --onefile --windowed `
  --name KeySteamAutoVerify `
  --icon "$icon" --add-data "$icon;assets" `
  --collect-all uiautomation --collect-all comtypes `
  --hidden-import websocket --hidden-import cryptography `
  --distpath dist --workpath build\gui --specpath build\gui `
  src\gui.py
```

要点：`--onefile` 单文件；`--windowed` 让主程序自身不创建控制台黑框，内部控制台子进程由 `src/winproc.py` 的 `CREATE_NO_WINDOW` 隐藏；`--icon` 写入文件图标，`--add-data` 让运行中的窗口也能读到 ICO。因为 `--specpath build\gui`，图标源路径必须用绝对路径（脚本用 `%~dp0assets\...`），否则 PyInstaller 会到 `build\gui\assets` 找；`--collect-all uiautomation --collect-all comtypes` 收集 UIA / comtypes 子模块与数据；
`websocket`、`cryptography`、`cv2`、`numpy`、`PIL`、`requests` 由静态导入与 PyInstaller 钩子打入同一个 exe。Tcl/Tk 随 tkinter 自动打包。

### 4.4 产物位置

```text
KeySteamAutoVerify\dist\KeySteamAutoVerify.exe
```

- `dist` 下只有这一个 exe 需要分发；`build\gui` 是中间目录，不必发给用户。
- 使用者电脑**不需要安装 Python、pip、PyInstaller 或任何依赖包**。
- 这是按本次要求特意使用 `--onefile --windowed`（项目原有 ADR-009 曾为旧 CLI 选择 onedir）；旧 `build.bat` 未改，依然可用。
  单文件每次启动会先解压到 `%TEMP%\_MEI...`，冷启动多等几秒属正常；原代码的 PowerShell UIA 后端仍然生效。

## 5. 验收步骤

### 5.1 构建机自动检查

```powershell
py -3.13 tools/make_icon.py --check       # 校验 ICO/PNG 与生成器输出一致
py -3.13 -m compileall -q src tests tools
py -3.13 tests/run_all.py gui              # 只跑 GUI 离线测试
py -3.13 tests/run_all.py                  # 全部离线回归（当前 38 项）
```

### 5.2 成品验收（在未安装 Python 的 Windows x64 机器上）

1. 只复制 `dist\KeySteamAutoVerify.exe` 到一个可写目录（新目录/新文件名可避免资源管理器缓存旧图标），双击运行；不应出现黑色控制台窗口。exe 文件、标题栏和任务栏应显示「蓝底白钥匙 + 青绿色对勾」图标。
2. 窗口标题为「KeySteam 验证码助手」，界面里只看到一个「获取验证码」按钮与下方居中的验证码标签，没有菜单/设置/日志面板。
3. 点击「获取验证码」：按钮立即禁用并变成「获取中…」，窗口仍可拖动、最小化，不出现「未响应」；整个过程中不应有任何命令行黑框闪现（查进程的 `tasklist`、UIA 的 PowerShell、清理的 `taskkill` 等均已隐藏）。
4. 首次使用且没有 `cookies.json` 时，按原流程弹出独立浏览器窗口要求登录夸克；登录完成后窗口自动关闭并继续。
5. 等流程结束：成功取到码时标签居中显示 6 位验证码；原流程自动把它填入 KeySteam 并点击「验证」。
6. 检查 exe 同目录生成 `codes.log`，内容是一行 `年-月-日 时:分:秒 六位验证码`；再次成功取码后仍只有一行，内容更新为最近一次的验证码。
7. 检查 exe 同目录 `gui_debug.log`，应包含本次完整过程日志（`[提取] 验证码 = ...`、`returncode=...`）。
8. 失败路径：关闭/不安装 KeySteam，或断网，再点一次按钮；结束后按钮恢复可点，标签显示「未获取到」，`codes.log` 不被改写（之前最近一次的记录保留），`gui_debug.log` 记录具体失败原因。
9. 首次运行后 exe 同目录可能生成 `config.json`、`cookies.json`（含登录凭据，不要分享）；移动 exe 时这四个文件可按需一起带走。

### 5.3 使用者运行条件

- Windows 10/11 x64、正常桌面会话（不能是服务/受限无桌面环境）；系统自带 Windows PowerShell 5.1 与 .NET UIAutomation；
- 能联网，已安装 KeySteam（原项目会自动定位/启动；绿色版可在同目录 `config.json` 里写 `keysteam_exe`）；
- 首次登录夸克需要系统里有 Chromium 系浏览器（Edge/Chrome 等，原项目逻辑）；
- exe 未做代码签名，首次双击可能遇到 SmartScreen「更多信息 → 仍要运行」；这是未签名程序的正常提示。

## 6. 关键代码位置

| 内容 | 位置 |
|---|---|
| 核心入口调用 | `src/gui.py` → `VerifyApp._worker()` → `core.run(build_core_args())` |
| 日志识别 | `src/gui.py` → `_EXTRACT_LINE` / `_COMMON_LINE` / `extract_code_from_log()` |
| 覆盖写入 codes.log（仅保留最近一次） | `src/gui.py` → `write_latest_code_record()` / `_show_code()` |
| 后台线程与 UI 队列 | `src/gui.py` → `_on_button()` / `_worker()` / `_drain_events()` |
| 打包参数 | `build_gui.bat` 或本文 4.3 |
| 离线测试 | `tests/test_gui.py`（6 项：日志识别、只保留最近一次的日志格式、入口参数、成功线程显示、失败显示、异常恢复） |
| 图标生成/预览 | `tools/make_icon.py` → `assets/KeySteamAutoVerify.ico`、`.png` |
| 文件图标与窗口图标 | `build_gui.bat` 的 `--icon` / `--add-data` → `gui.apply_window_icon()` / `configure_windows_app_id()` |
| 隐藏子进程 | `src/winproc.py` → 所有显式 `run_no_window()` / `popen_no_window()` 调用点 |
| 图标/静默回归 | `tests/test_packaging.py`（4 项）、`tests/test_winproc.py`（5 项）、`tests/test_gui.py` 新增 5 项 |


## 7. 初版构建实测记录（历史）

- 构建环境：Windows x64、Python 3.13.14、PyInstaller 6.22.3（项目约定为 Python 3.12；3.13 实测可构建运行）。
- `python -m compileall -q src tests`：通过（0 错误）。
- `python tests/run_all.py gui`：GUI 离线测试 **6/6 通过**。
- `python tests/run_all.py`：全部离线回归 **24/24 通过**（原 18 项 + GUI 6 项，原功能无回归）。
- `build_gui.bat`：返回码 0，产出单文件 `dist\KeySteamAutoVerify.exe`，大小 **87,386,309 字节（约 84 MB）**。
  SHA-256：`ed79911c0e2854ea05c6570f604d08a2b77f8d40f289069b12730ac5464887ba`。
- 包内容抽查：已打入 `_tkinter.pyd`、`tcl86t.dll`、`tk86t.dll`、`uiautomation\bin\UIAutomationClient_VC140_X64.dll`、`uiautomation\bin\UIAutomationClient_VC140_X86.dll` 以及 175 个 comtypes 相关条目。
  构建日志里 PyInstaller 对上述两个 DLL 的「required via ctypes not found」是静态扫描提示；`--collect-all uiautomation` 已把它们作为数据文件打入（归档列表可见），冻结版仍走 `uia_ps` PowerShell 后端。
- 成品冒烟测试（当前构建机没有安装 KeySteam）：
  - 双击 exe 后约几秒内出现窗口，标题「KeySteam 验证码助手」，客户区 360×180；界面只绘出一个按钮和空白标签，无控制台窗口；
  - 实际点击按钮后立即进入后台核心流程，约 0.5 秒后界面恢复，标签居中显示「未获取到」，按钮恢复为「获取验证码」；
  - exe 同目录生成 `gui_debug.log`，含 `[错误] 没找到 KeySteam 的安装位置`、`returncode=2` 和「未成功提取验证码，界面显示『未获取到』」；
  - 该失败场景下 `codes.log` 未生成（没有成功取码，不应记录）。
- **未在本机实测的部分**：本机未安装 KeySteam，也没有可用夸克登录态，因此没有对打包后的 exe 做真实二维码 → 网盘取码 → 自动提交的端到端联调；
  GUI 的成功路径（后台线程调用、验证码显示、`codes.log` 仅保留最近一次的格式、按钮恢复）由 `tests/test_gui.py` 用模拟核心入口验证通过。实际交付前请在装有 KeySteam 的 Windows 机器上按 5.2 再走一遍成功路径。

## 8. v1.0.4 图标与静默子进程更新实测（2027-01-01）

- **构建环境**：Windows x64、`py -3.13`（Python 3.13.14、PyInstaller 6.22.3、Pillow 13.0.0）。默认 `python` 为 3.15 且没有 PyInstaller，脚本按设计回退到 `py -3.13` 并成功返回 0。
- **图标**：`py -3.13 tools/make_icon.py --check` 通过。ICO 为 51,353 字节，含 16/20/24/32/40/48/64/128/256 共 9 档 32 位帧；PNG 预览为 256×256 RGBA、23,434 字节，圆角外透明。
- **离线测试**：`py -3.13 -m compileall -q src tests tools` 通过；`py -3.13 tests/run_all.py` **38/38 通过**（原 24 + 新 14）。
- **新版成品**：`dist\KeySteamAutoVerify.exe` 为 **87,432,766 字节**，SHA-256 `10c342451a2432cd458777612edc0abf143e9c874856a4285b40c12d2583b1f6`（旧版为 87,386,309 字节，勿混用旧哈希）。
- **PE / 归档**：`pefile` 读到子系统 `IMAGE_SUBSYSTEM_WINDOWS_GUI`（值 2）；资源目录有 9 个 `RT_ICON`、1 个 `RT_GROUP_ICON`；PyInstaller 归档的 `assets\KeySteamAutoVerify.ico` 与仓库资产字节一致，`src.winproc` 在打包 PYZ 中。
- **成品冒烟**：把新 exe 单独复制到全新目录运行；窗口标题为「KeySteam 验证码助手」，客户区 360×180。程序化读取运行窗口的类图标并渲染，结果与新版蓝底白钥匙/绿色对勾一致（同时提取的 exe 大图标也是新版）；启动到关闭期间未出现新的可见控制台窗口。
- **真实隐藏子进程验证**：在 `pythonw` 无控制台宿主中调用项目真实的 `winproc.run_no_window()`，依次运行 `powershell.exe`（约 0.9 秒）与 `tasklist`；两者返回码均为 0、输出正常，期间新出现的可见控制台窗口数为 **0**。
- **验证边界**：本次系统桌面授权请求超时，未能通过桌面自动化对重新打包的 exe 做真实按钮点击/截屏；该按钮路径由离线 Tk 测试（后台线程、状态恢复、日志）覆盖，成品窗口成功加载新 GUI 的图标证明冻结构建已更新。真实 KeySteam/夸克账号的端到端成功链路仍未在本机重测。
- **发布结果**：源码已推送至 `Downpouryu/keysteamautoverify-mod`，并以附件 `KeySteamAutoVerify.exe` 发布 [GitHub Release v1.0.4](https://github.com/Downpouryu/keysteamautoverify-mod/releases/tag/v1.0.4)；旧 v1.0.0 及其附件保留为历史版本。
