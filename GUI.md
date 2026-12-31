# 极简 GUI 与单文件 exe

> 面向使用者的交付说明：把原命令行工具增加一个只有两个控件的 Windows GUI 入口，并打包成单文件 exe。
> **原有 `src/` 文件零修改，原 CLI / `build.bat` 均保持不变。**

## 1. 新增文件与改动范围

| 文件 | 类型 | 用途 |
|---|---|---|
| `src/gui.py` | 新增 | tkinter GUI 入口、后台线程调度、`codes.log` / `gui_debug.log` 写入 |
| `build_gui.bat` | 新增 | Windows 下 PyInstaller `--onefile --windowed` 打包脚本 |
| `tests/test_gui.py` | 新增 | GUI 的离线自动化测试（不碰真实 KeySteam、不联网、不读真实 cookie） |
| `GUI.md` | 新增 | 本说明 |

**修改的已有文件：0 个。** `src/` 下原有功能代码、`build.bat`、`README.md` 等均未改动。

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

### 4.3 方式 B：直接在 PowerShell 执行 PyInstaller

```powershell
cd KeySteamAutoVerify
python -m PyInstaller --noconfirm --clean --onefile --windowed `
  --name KeySteamAutoVerify `
  --collect-all uiautomation --collect-all comtypes `
  --hidden-import websocket --hidden-import cryptography `
  --distpath dist --workpath build\gui --specpath build\gui `
  src\gui.py
```

要点：`--onefile` 单文件；`--windowed` 不弹控制台黑框；`--collect-all uiautomation --collect-all comtypes` 收集 UIA / comtypes 子模块与数据；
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
python -m compileall -q src tests
python tests/run_all.py gui       # 只跑 GUI 离线测试
python tests/run_all.py           # 全部离线回归
```

### 5.2 成品验收（在未安装 Python 的 Windows x64 机器上）

1. 只复制 `dist\KeySteamAutoVerify.exe` 到一个可写目录（例如桌面新建文件夹），双击运行；不应出现黑色控制台窗口。
2. 窗口标题为「KeySteam 验证码助手」，界面里只看到一个「获取验证码」按钮与下方居中的验证码标签，没有菜单/设置/日志面板。
3. 点击「获取验证码」：按钮立即禁用并变成「获取中…」，窗口仍可拖动、最小化，不出现「未响应」。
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


## 7. 本次构建实测记录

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
