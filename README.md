# KeySteam 验证码助手 · KeySteam Auto Verify

> **来源声明：** 本项目基于 Linuxoid-cn/KeySteamAutoVerify（MIT）二次开发，原版权归原作者所有。

> 一个帮 KeySteam 自动完成开屏验证码流程的小工具。
> 读二维码 → 解跳板页工作量证明 → 进夸克网盘取码 → 自动填表提交。
>
> A small helper that automates the KeySteam startup verification flow:
> read the QR code → solve the landing-page proof-of-work → fetch the code from
> Quark Drive → fill the form and submit.

<p align="center">
  <b>作者 / Author</b>：
  <a href="https://github.com/Linuxoid-cn">Kernix</a>
  · <a href="https://github.com/Linuxoid-cn">github.com/Linuxoid-cn</a>
</p>

<p align="center">
  <a href="https://github.com/Downpouryu/keysteamautoverify-mod/releases/latest">
    <img src="https://img.shields.io/github/v/release/Downpouryu/keysteamautoverify-mod?label=release&color=2ea043" alt="latest release">
  </a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-blue" alt="license"></a>
  <img src="https://img.shields.io/badge/platform-Windows%20x64-0078d4" alt="platform">
</p>

## 下载 / Download

**[下载 Windows x64 图形版 · 17.81 MiB](https://github.com/Downpouryu/keysteamautoverify-mod/releases/latest/download/KeySteamAutoVerify.exe)**

[v1.0.5 发布说明](https://github.com/Downpouryu/keysteamautoverify-mod/releases/tag/v1.0.5) · [命令行版](https://github.com/Downpouryu/keysteamautoverify-mod/releases/latest/download/KeySteamAutoVerify-cli.exe) · [源码包](https://github.com/Downpouryu/keysteamautoverify-mod/releases/latest/download/KeySteamAutoVerify-source.zip) · [SHA-256 校验值](https://github.com/Downpouryu/keysteamautoverify-mod/releases/latest/download/SHA256SUMS.txt)

v1.0.5 采用新界面和内置夸克下载。使用 Python 3.13 x64 与 PyInstaller 6.22.3 同机重建，图形版从 83.38 MiB 降到 17.81 MiB。

- 不想用打包版：见下文「从源码运行」
- 每个版本的改动：见 [CHANGELOG.md](CHANGELOG.md) 与 [Releases](https://github.com/Downpouryu/keysteamautoverify-mod/releases)

---

## 中文文档

### 这是什么

KeySteam 每次打开会弹一个「KeySteam 验证」窗口，要求你：

1. 用微信或夸克扫二维码
2. 打开夸克网盘、把压缩包保存到自己网盘
3. 下载、解压、读出里面的 6 位验证码
4. 填进输入框、点「验证」

这个过程每天都要重复。本项目把它全自动化，点击「获取验证码」即可。

### 工作原理

| 环节 | 技术手段 | 说明 |
|---|---|---|
| 定位安装位置 | **注册表 / 运行中进程 / 常见目录** | 依次查 `config.json` → 正在运行的 `keysteam.exe` 镜像路径 → 注册表卸载项的 `DisplayIcon`/`InstallLocation`（`HKCU`、`HKLM`、`WOW6432Node` 都扫）→ `App Paths` → `%LOCALAPPDATA%\KeySteam` 等常见目录 → `PATH`。**换台机器、换安装盘都不用改配置**，找到后自动写回 `config.json` |
| 启动软件 | **开着就接管，没开就自动拉起** | 已运行时直接连上现有窗口（不重启、不动你的状态）；没运行时用上面定位到的 exe 自动启动，等控件树就绪后再继续扫二维码 |
| 定位界面元素 | **Windows UI Automation** | 按语义找控件（`KeySteam 验证` 窗口 / `验证码分享链接二维码` 图片 / `输入中间 6 位数字` 输入框 / `验证` 按钮），**不依赖坐标或版本号**，程序小改也能命中 |
| 截取二维码 | **PrintWindow** | 直接让窗口自己渲染位图，被遮挡、失焦都能抓到 |
| 识别二维码 | Pillow + ZXing-C++ | 复用窗口截图，支持多种二值化、反色、旋转和小图放大 |
| 解析跳板页 | 复刻页面 JS 的 **BigInt-LCG 工作量证明** | `key.steamofl.com/q/<id>` 对桌面 UA 返回 403，需手机 UA；页面内 `x=(x*a+c)%m` 迭代 n 次，答案 POST 回去才吐真实网盘地址 |
| 内置下载 | 夸克分享接口 | 优先游客直下，受限时使用本地登录信息尝试账号直下 |
| 转存兜底 | 独立临时目录 | 仅在直下受限或要求保留副本时转存，默认只清理本次目录 |
| 登录 | 独立浏览器窗口 | 只在确认登录或运行 `--login` 后打开夸克首页 |
| 提取验证码 | zipfile / 7-Zip + 正则 | ZIP 在内存中读取。RAR 和 7z 需要本机安装 7-Zip |
| 提交 | ValuePattern + InvokePattern | 走和人工一致的路径 |

### 快速开始

![待机、下载、验证成功与重试窗口，使用模拟数据](assets/gui-preview.png)

1. 将 `KeySteamAutoVerify.exe` 放到可写目录，双击后点「获取验证码」。
2. 助手接管或启动 KeySteam，读取验证二维码，直接从夸克下载最新的小压缩包。
3. 允许游客下载时，无需登录，也不会读本地登录文件。取得验证码后助手会显示并自动提交。
4. 若分享要求登录，助手先尝试已有的 `cookies.json`。需要首次登录、重新登录或人机验证时，确认后才会打开独立浏览器窗口。完成操作后仍由助手下载。取消即可停止。

取码时，界面依次显示连接、识别、下载和提交进度。成功后点数字、点「复制验证码」或按 Ctrl+C 即可复制。验证仍有效时会显示「无需验证」。按回车可触发当前操作。

`browser_preference` 可设为 `auto`、`chrome`、`edge` 或指定浏览器路径。登录信息默认保存在程序同目录的 `cookies.json` 和独立浏览器配置目录。请勿分享该文件、`codes.log` 或 `gui_debug.log`。

### 内置下载与转存

参考 [YunX-Desktop 的夸克下载流程](https://github.com/tidain/YunX-Desktop/tree/04bdd5c92fe15a8203612c978e8855e0ac02074e)，在现有 Python 客户端中独立实现分享直下。无需安装 YunX、Java 或浏览器扩展。

- 直下使用本次分享的文件凭证，无需在个人网盘创建目录。下载失败时不会打开分享页或扫描系统下载目录。旧的 `open_browser_on_fail` 和 `download_watch_seconds` 设置已停用。
- 分享要求先保存时，登录后转存至 `KeySteam验证码/run-<时间>-<随机>/`，避免同名旧包。只清理本次目录。设置 `quark_cleanup=false` 或传 `--keep-code` 可强制转存并保留副本。
- 本工具只下载验证码包，压缩包上限 8 MiB。ZIP 最多 256 项，解压后总计不超过 16 MiB。图片 OCR 是源码运行时的可选功能，便携版未打包 OCR 引擎。
- 游客权限和直链由夸克决定。新流程目前通过离线模拟测试，真实分享仍需联调。

### 命令行参数（可选）

| 参数 | 作用 |
|---|---|
| 无参数 | 命令行版 `KeySteamAutoVerify-cli.exe` 进入交互向导 |
| `--probe` | 只看界面结构，排错用 |
| `--restart` | 先关掉再重新启动 KeySteam |
| `--no-launch` | 没开也不要自动启动，只接管已运行的实例 |
| `--qr-only` | 只读二维码 |
| `--resolve-only` | 只解析到网盘链接 |
| `--dry-run` | 拿到验证码但不提交 |
| `--direct-only` / `--manual` | 仅内置直下，禁止转存。与 `--keep-code` 互斥 |
| `--code 123456` | 直接提交指定验证码 |
| `--login` | 只做浏览器登录并导出 cookies |
| `--clean-drive` | 删除根目录匹配的旧验证码包及临时目录，请确认无需要保留的文件后再用 |
| `--keep-code` | 取完码保留网盘临时目录（调试用） |
| `--keep-browser` | 登录窗口不自动关闭 |
| `--no-auto-cookie` | 兼容参数。带参数运行默认无需交互，要求登录时先单独执行 `--login` |
| `--log 文件` | 日志同时写文件 |
| `--selftest` | 环境自检 |

### 从源码运行

```powershell
py -3.13 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m src.gui
.\.venv\Scripts\python.exe -m src.main --dry-run --direct-only
.\build_gui.bat
.\build.bat
```

两个脚本分别生成 `dist\KeySteamAutoVerify.exe` 和 `dist\KeySteamAutoVerify-cli.exe`，可独立使用。

### 已知限制

- **只支持 Windows**（依赖 UIA、PrintWindow 和注册表）。
- 必须在**正常桌面会话**里运行。受限沙箱（作业对象）中，子进程可能拿不到完整 UIA 控件树。
- 自动启动依赖能找到 `keysteam.exe`：注册表里没记录的绿色版/便携版请手动在
  `config.json` 里把 `keysteam_exe` 写成完整路径；不想自动启动就设 `auto_launch: false` 或用 `--no-launch`。
- 二维码短链有效期约 **20 分钟**，过期返回 HTTP 410；程序会自动点「重新加载二维码」重试。
- 验证码包约 20 分钟更新一次，失效后请重新获取。
- 票据有效期是**一天**（KeySteam 官方在验证码文件里说明：二维码有效期 20 分钟，激活后验证有效期一天）。
- 登录信息失效后按提示重新登录。

### 免责声明

本项目仅用于**自动化重复的图形界面操作**，不修改 KeySteam 本体、不绕过任何服务端校验、
不破解加密票据。验证码仍需通过官方渠道合法获取。

使用者应自行遵守所在地区法律法规及 KeySteam 的使用条款。

---

## English Documentation

### What it is

Every time you open KeySteam, a verification window appears:

1. Scan a QR code with WeChat or Quark
2. Open Quark Drive and save the shared archive to your own drive
3. Download, extract, and read the 6-digit code
4. Paste it into the input box and click "验证" (Verify)

The GUI automates these steps when you click **获取验证码**.

### How it works

| Stage | Technique | Notes |
|---|---|---|
| Locate the install path | **Registry / running process / common dirs** | `config.json` → image path of a running `keysteam.exe` → registry uninstall entries (`DisplayIcon` / `InstallLocation`, scanning `HKCU`, `HKLM` and `WOW6432Node`) → `App Paths` → `%LOCALAPPDATA%\KeySteam` and friends → `PATH`. **Works on any machine without editing config**; the hit is written back to `config.json` |
| Launch the app | **Attach if running, launch if not** | Already running → connect to the existing window (no restart, no state change); not running → start the located exe, wait for the control tree, then continue with the QR |
| Locate UI elements | **Windows UI Automation** | Semantic lookup (window `KeySteam 验证`, image `验证码分享链接二维码`, edit `输入中间 6 位数字`, button `验证`). **No coordinates, no version strings** — survives minor UI changes |
| Capture the QR | **PrintWindow** | The window renders itself into a bitmap; works even when occluded or unfocused |
| Decode the QR | Pillow + ZXing-C++ | Rotation, inversion and multiple thresholding methods |
| Resolve landing page | Reimplemented **BigInt-LCG proof-of-work** | `key.steamofl.com/q/<id>` returns 403 for desktop UAs; the page runs `x=(x*a+c)%m` n times and expects the hex answer posted back before revealing the real drive URL |
| Download | Quark share API | Guest first, then saved login and a per-run transfer folder if needed |
| Extract and submit | In-memory ZIP reading and Windows UI Automation | RAR and 7z require 7-Zip |

### Quick start

Open `KeySteamAutoVerify.exe` and click **获取验证码**. The app downloads the archive directly.
Guest downloads leave your drive untouched. If Quark asks for authentication, the app can reuse
a local session or ask before opening an isolated browser for login. Keep cookies and logs private.

### CLI options and building

Install `requirements.txt` in a Python 3.13 virtual environment named `.venv`.
Run `build_gui.bat` for the GUI and `build.bat` for the CLI.
Use `KeySteamAutoVerify-cli.exe --help` for flags. The legacy `--manual` option is an alias for
`--direct-only`, which disables transfers. No download folder is monitored.

### Limitations

- **Windows only.**
- Requires an interactive desktop session (restricted job objects may break UIA).
- The QR short link expires in ~20 minutes (HTTP 410); the tool refreshes it automatically.
- The app accepts verification archives up to 8 MiB. Guest access depends on Quark.
- The resulting ticket is valid for **one day**.
- Quark sessions expire eventually — re-run the wizard to refresh.
- Auto-launch needs to find `keysteam.exe`; portable/green builds missing from the
  registry should be pinned via `keysteam_exe` in `config.json`. Set
  `auto_launch: false` or pass `--no-launch` to disable launching.

### Disclaimer

This tool only automates **repetitive GUI interactions**. It does not patch
KeySteam, bypass server-side validation, or crack encrypted tickets. The
verification code must still be obtained legitimately through the official
channel.

Users are responsible for complying with local laws and KeySteam's terms of use.

---

## 项目文档 / Project docs

这个仓库把「项目记忆」也存进版本库，方便开新会话（人或 AI）时不必重新讲一遍背景：

| 文件 | 内容 |
|---|---|
| [AGENTS.md](AGENTS.md) | AI 开发规范：上下文读取顺序、编码规范、验证清单、提交规范、记忆维护规则 |
| [PROJECT.md](PROJECT.md) | 项目定位、能力清单、外部约束、当前进度快照 |
| [ARCHITECTURE.md](ARCHITECTURE.md) | 技术架构：分层、数据流、超时与降级、打包布局 |
| [TODO.md](TODO.md) | 任务清单：优先级、已知问题、已完成归档 |
| [DECISIONS.md](DECISIONS.md) | ADR：每个「非显然」的技术选择及其代价（为什么每次新建临时目录、为什么用 explorer 启动……） |
| [CHANGELOG.md](CHANGELOG.md) | 逐版本变更记录 |

### 开发者命令

```bash
.\.venv\Scripts\python.exe tests/run_all.py               # 离线回归（不联网）
.\.venv\Scripts\python.exe -m src.main --probe            # 只看界面结构
powershell -File tools/check-clean.ps1                     # 提交前扫描凭据泄漏
powershell -File tools/check-clean.ps1 -IncludeHistory     # 连历史提交一起扫
```

改代码前请先读 [AGENTS.md](AGENTS.md) 第 1 节的上下文读取顺序；
改动收尾时按第 8 节更新对应的记忆文件（漏更新视为未完成）。


## 更新日志 / Changelog

见 [CHANGELOG.md](CHANGELOG.md)。

## 许可证 / License

[MIT License](LICENSE) © 2026 [Kernix](https://github.com/Linuxoid-cn)
