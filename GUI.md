# 极简 GUI 与单文件 exe

首页保留一个操作。下图是 125% 缩放下的待机、下载、成功和重试界面，使用离线模拟数据。

![取码助手窗口预览](assets/gui-preview.png)

## 1. 文件与改动范围

| 文件 | 类型 | 用途 |
|---|---|---|
| `src/gui_view.py` | 新增 | Tk 画布、ttk 按钮、DPI 缩放及动画 |
| `assets/shields.png` | 新增 | `tools/make_shields.py` 生成的三幅双倍分辨率插图 |
| `src/gui.py` | 新增（初版）/ 后续更新 | tkinter GUI 入口、后台线程调度、`codes.log` / `gui_debug.log`；加载图标、设置 AppUserModelID |
| `assets/KeySteamAutoVerify.ico`、`.png` | 新增 | 9 档多尺寸应用图标与 256px RGBA 预览 |
| `tools/make_icon.py` | 新增 | 图标确定性生成/校验脚本（仅构建机用 Pillow） |
| `src/winproc.py` | 新增 | `run_no_window()` / `popen_no_window()`：给 Windows 子进程合并 `CREATE_NO_WINDOW` |
| `build_gui.bat` | 新增（初版）/ 后续更新 | PyInstaller `--onefile --windowed`；写入图标资源、随包携带窗口图标、选择可用解释器 |
| `tests/test_gui.py` | 新增（初版）/ 后续扩展 | GUI 的离线自动化测试，含图标失败非致命与 AppID 设置顺序 |
| `tests/test_packaging.py`、`tests/test_winproc.py` | 新增 | 图标/构建资产与隐藏子进程回归（纯标准库，不碰真实 KeySteam、不联网） |
| `src/app.py` `locate.py` `uia_ps.py` `code_extract.py` `browser_login*.py` `browser_cookie.py` | 后续更新 | 只把显式 `subprocess.run/Popen` 改用 `winproc`；业务参数、超时、重试/回退保持不变 |
| `GUI.md` 及项目记忆文档 | 更新 | 记录构建、验收、ADR-015 与实测结果 |

当前版本通过 `src/download.py` 管理游客直下、按需登录与转存兜底。

## 2. 窗口与后台任务

- 原命令行有参数时实际执行的核心入口是 `src.main.run(args)`。
  它串起：定位/启动或接管 KeySteam → 读二维码 → 解析跳板页 → 内置夸克下载
  → 内存读取 ZIP → 自动填码 → 自动提交。
- GUI 后台线程**只调用** `src.main.run(args)`，参数取原 CLI 默认值：`dry_run=False`、`manual=False`、`login=False`、`clean_drive=False`、`code=""` 等，
  因此仍然是完整的「取码 + 自动输入 + 自动提交」流程，不是只取码的演示。
- 不调用 `wizard.run_wizard()`：它是面向控制台的无参数交互向导，内部有 `input()` 等回车和打印横幅，在 `--windowed` 下没有控制台会阻塞。
- 没有复制任何二维码识别、PoW、cookie、网盘、解包、填表或提交代码。
- 验证码结果来自原流程自己的日志：`main.run()` 在成功调用 `code_extract.pick_code()` 后固定打印
  `[提取] 验证码 = <code>`。GUI 仅在运行时临时包装 `src.main.log`（先记录再调用原函数，结束后恢复）。
- 后台线程将状态发往队列。主线程在任务期间每 40 ms 处理一次队列，结束后停止轮询。等待时六个短横线依次起伏，取码后数字依次显现。
- 获取到验证码后，点击数字或「复制验证码」、按 Ctrl+C 均可复制。重试会清空本次显示。只有用户主动复制时才会写入剪贴板。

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

- 提交被拒或超时时保留本次数字，并提示重新获取或确认提交结果。
- 未能获取时按失败阶段显示操作建议，不改写已有 `codes.log`。
- 验证仍有效时显示「无需验证」，隐藏空码格，可点击「重新检查」。
- 写 `codes.log` 失败（例如 exe 放在只读目录）不会让界面卡死，验证码仍显示，错误记入 `gui_debug.log`；建议把 exe 放在有写权限的目录。

## 4. 构建环境与打包命令

### 4.1 构建机准备（只有制作 exe 的人需要）

- Windows x64，Python 3.12 x64（项目约定；3.13 x64 实测也可打包运行），可用的 pip；
- 在项目根目录创建虚拟环境并构建。

```powershell
py -3.13 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\build_gui.bat
```

### 4.2 解释器

优先使用 `KSAV_PYTHON`，否则依次查找项目虚拟环境、默认 Python 和 `py -3.13`。

### 4.3 打包设置

以 `build_gui.bat` 为准。GUI 使用 `--onefile --windowed`，保留 ICO、shields.png 和 Tcl/Tk，随包携带 ZXing-C++ 许可。
发行包使用 PowerShell UIA，排除 OpenCV、NumPy、原生 COM 和旧登录库。

### 4.4 产物位置

```text
KeySteamAutoVerify\dist\KeySteamAutoVerify.exe
```

- `dist` 下只有这一个 exe 需要分发；`build\gui` 是中间目录，不必发给用户。
- 使用者电脑**不需要安装 Python、pip、PyInstaller 或任何依赖包**。
- CLI 可单独执行 `build.bat` 构建，文件名为 `KeySteamAutoVerify-cli.exe`。
  单文件每次启动会先解压到 `%TEMP%\_MEI...`，冷启动多等几秒属正常；原代码的 PowerShell UIA 后端仍然生效。

## 5. 验收步骤

### 5.1 构建机自动检查

```powershell
.\.venv\Scripts\python.exe tools/make_icon.py --check       # 校验 ICO/PNG 与生成器输出一致
.\.venv\Scripts\python.exe -m compileall -q src tests tools
.\.venv\Scripts\python.exe tests/run_all.py gui              # 只跑 GUI 离线测试
.\.venv\Scripts\python.exe tests/run_all.py                  # 全部离线回归
```

### 5.2 成品验收（在未安装 Python 的 Windows x64 机器上）

1. 只复制 `dist\KeySteamAutoVerify.exe` 到一个可写目录（新目录/新文件名可避免资源管理器缓存旧图标），双击运行；不应出现黑色控制台窗口。exe 文件、标题栏和任务栏应显示「蓝底白钥匙 + 青绿色对勾」图标。
2. 首页显示蓝色盾牌、准备就绪、六个空位和「获取验证码」。
3. 点击「获取验证码」：按钮立即禁用并变成「获取中…」，窗口仍可拖动、最小化，不出现「未响应」；整个过程中不应有任何命令行黑框闪现（查进程的 `tasklist`、UIA 的 PowerShell、清理的 `taskkill` 等均已隐藏）。
4. 游客可下载时不打开浏览器。夸克要求登录且本地凭据不可用时，应先询问，再打开独立登录窗口。取消后程序应结束本次操作。
5. 等流程结束：成功取到码时标签居中显示 6 位验证码；原流程自动把它填入 KeySteam 并点击「验证」。
6. 检查 exe 同目录生成 `codes.log`，内容是一行 `年-月-日 时:分:秒 六位验证码`；再次成功取码后仍只有一行，内容更新为最近一次的验证码。
7. 检查 exe 同目录 `gui_debug.log`，应包含本次完整过程日志（`[提取] 验证码 = ...`、`returncode=...`）。
8. 失败后显示对应原因，可点击「重新获取」。没有新码时应保留上一次的日志。
9. 首次运行后 exe 同目录可能生成 `config.json`、`cookies.json`（含登录凭据，不要分享）；移动 exe 时这四个文件可按需一起带走。

### 5.3 使用者运行条件

- Windows 10/11 x64、正常桌面会话（不能是服务/受限无桌面环境）；系统自带 Windows PowerShell 5.1 与 .NET UIAutomation；
- 能联网，已安装 KeySteam（原项目会自动定位/启动；绿色版可在同目录 `config.json` 里写 `keysteam_exe`）；
- 仅在登录夸克时需要系统里有 Chromium 系浏览器（Edge/Chrome 等，原项目逻辑）；
- exe 未做代码签名，首次双击可能遇到 SmartScreen「更多信息 → 仍要运行」；这是未签名程序的正常提示。

## 6. 关键代码位置

| 内容 | 位置 |
|---|---|
| 核心入口调用 | `src/gui.py` → `VerifyApp._worker()` → `core.run(build_core_args())` |
| 日志识别 | `src/gui.py` → `_EXTRACT_LINE` / `_COMMON_LINE` / `extract_code_from_log()` |
| 覆盖写入 codes.log（仅保留最近一次） | `src/gui.py` → `write_latest_code_record()` / `_show_code()` |
| 后台线程与 UI 队列 | `src/gui.py` → `_on_button()` / `_worker()` / `_drain_events()` |
| 打包参数 | `build_gui.bat` 或本文 4.3 |
| 离线测试 | `tests/test_gui.py` 覆盖主线程更新、复制、重试、无需验证和提交失败 |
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
- **图标**：`.\.venv\Scripts\python.exe tools/make_icon.py --check` 通过。ICO 为 51,353 字节，含 16/20/24/32/40/48/64/128/256 共 9 档 32 位帧；PNG 预览为 256×256 RGBA、23,434 字节，圆角外透明。
- **离线测试**：`.\.venv\Scripts\python.exe -m compileall -q src tests tools` 通过；`.\.venv\Scripts\python.exe tests/run_all.py` **38/38 通过**（原 24 + 新 14）。
- **新版成品**：`dist\KeySteamAutoVerify.exe` 为 **87,432,766 字节**，SHA-256 `10c342451a2432cd458777612edc0abf143e9c874856a4285b40c12d2583b1f6`（旧版为 87,386,309 字节，勿混用旧哈希）。
- **PE / 归档**：`pefile` 读到子系统 `IMAGE_SUBSYSTEM_WINDOWS_GUI`（值 2）；资源目录有 9 个 `RT_ICON`、1 个 `RT_GROUP_ICON`；PyInstaller 归档的 `assets\KeySteamAutoVerify.ico` 与仓库资产字节一致，`src.winproc` 在打包 PYZ 中。
- **成品冒烟**：把新 exe 单独复制到全新目录运行；窗口标题为「KeySteam 验证码助手」，客户区 360×180。程序化读取运行窗口的类图标并渲染，结果与新版蓝底白钥匙/绿色对勾一致（同时提取的 exe 大图标也是新版）；启动到关闭期间未出现新的可见控制台窗口。
- **真实隐藏子进程验证**：在 `pythonw` 无控制台宿主中调用项目真实的 `winproc.run_no_window()`，依次运行 `powershell.exe`（约 0.9 秒）与 `tasklist`；两者返回码均为 0、输出正常，期间新出现的可见控制台窗口数为 **0**。
- **验证边界**：本次系统桌面授权请求超时，未能通过桌面自动化对重新打包的 exe 做真实按钮点击/截屏；该按钮路径由离线 Tk 测试（后台线程、状态恢复、日志）覆盖，成品窗口成功加载新 GUI 的图标证明冻结构建已更新。真实 KeySteam/夸克账号的端到端成功链路仍未在本机重测。
- **发布结果**：源码已推送至 `Downpouryu/keysteamautoverify-mod`，并以附件 `KeySteamAutoVerify.exe` 发布 [GitHub Release v1.0.4](https://github.com/Downpouryu/keysteamautoverify-mod/releases/tag/v1.0.4)；旧 v1.0.0 及其附件保留为历史版本。
