# -*- coding: utf-8 -*-
"""KeySteam 验证码助手 —— 极简 Windows GUI 入口。

界面只有两个控件：一个「获取验证码」按钮、一个居中的验证码标签。
点击按钮后由后台线程调用原命令行核心入口 ``src.main.run(args)``，
完整复用定位/启动 KeySteam、读二维码、解析跳板页、登录并取 cookie、
夸克取码、自动填码和自动提交的全部逻辑；本模块不复制任何核心步骤。

结果获取方式：
    * 只临时包装 ``src.main.log``（仍会调用原函数），从原流程自己打印的
      ``[提取] 验证码 = <6 位数字>`` 日志中识别验证码；
    * 提取成功 → 居中显示验证码，并覆盖写入 exe 同目录的 codes.log，
      只保留最近一次 ``YYYY-MM-DD HH:MM:SS <验证码>``；
    * 提取失败 → 显示「未获取到」，完整调试日志追加到 gui_debug.log。

原核心业务逻辑不改；原有模块仅将显式子进程启动统一改走 ``winproc``，
避免 ``--windowed`` 成品在运行中因内部命令闪出控制台窗口。
"""
from __future__ import annotations

import argparse
import os
import queue
import re
import sys
import threading
import time
import tkinter as tk
import traceback
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    from src import main as core
else:
    from . import main as core


BUTTON_TEXT = "获取验证码"
RUNNING_TEXT = "获取中…"
NO_CODE_TEXT = "未获取到"
POLL_MS = 80
ICON_FILE_NAME = "KeySteamAutoVerify.ico"
# 显式任务栏身份：让 Windows 用本程序的内嵌图标分组，而不是默认的 Python/Tk 图标。
APP_USER_MODEL_ID = "Downpouryu.KeySteamAutoVerify"

# 原流程 main.py 在取码成功后固定打印：[提取] 验证码 = 123456
_EXTRACT_LINE = re.compile(r"\[提取\]\s*验证码\s*[=:：＝]\s*(\d{6})(?!\d)")
# 兼容同类常见写法：验证码：123456 / 提取码=123456（不裸扫任意 6 位数字，避免误判）
_COMMON_LINE = re.compile(r"(?:验证码|提取码)\s*[=:：＝]\s*(\d{6})(?!\d)")


def app_dir() -> Path:
    """程序所在目录：打包后是 exe 同目录，源码运行时时项目根目录。"""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


def resource_path(*parts: str) -> Path:
    """只读资源的路径：打包后取 _MEIPASS，源码运行取项目根目录。"""
    if getattr(sys, "frozen", False):
        base = Path(getattr(sys, "_MEIPASS", Path(sys.executable).resolve().parent))
    else:
        base = Path(__file__).resolve().parent.parent
    return base.joinpath(*parts)


def window_icon_path() -> Path:
    return resource_path("assets", ICON_FILE_NAME)


def configure_windows_app_id(app_id: str = APP_USER_MODEL_ID) -> bool:
    """在创建任何窗口前设置 AppUserModelID；失败不影响启动。"""
    if sys.platform != "win32":
        return False
    try:
        import ctypes
        func = ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID
        func.argtypes = [ctypes.c_wchar_p]
        func.restype = ctypes.c_long
        return func(app_id) == 0
    except Exception:
        return False


def apply_window_icon(root: tk.Misc, debug=None) -> bool:
    """把多尺寸 ICO 应用到标题栏与任务栏；资源缺失/失败时保持可运行。"""
    message = debug if callable(debug) else None
    if sys.platform != "win32":
        return False
    path = window_icon_path()
    if not path.is_file():
        if message:
            message(f"窗口图标缺失：{path}（界面继续启动）")
        return False
    try:
        root.iconbitmap(default=str(path))
        return True
    except Exception as exc:
        if message:
            message(f"设置窗口图标失败：{type(exc).__name__}: {exc}（界面继续启动）")
        return False


def extract_code_from_log(line: str) -> str | None:
    """从核心流程日志行中取本次验证码；不是取码结果行则返回 None。

    原有 code_extract.pick_code() 只会给出 6 位数字：优先取独立的 6 位数字，
    否则取完整码正中间的 6 位（且必须全为数字）。这里只认显式结果行。
    """
    text = str(line)
    for pattern in (_EXTRACT_LINE, _COMMON_LINE):
        match = pattern.search(text)
        if match:
            return match.group(1)
    return None


def write_latest_code_record(path: Path, code: str, when: float | None = None) -> str:
    """覆盖写入 codes.log，只保留最近一次：本地时间 + 空格 + 验证码。返回写入的文本。"""
    stamp = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(when))
    record = f"{stamp} {code}"
    with open(path, "w", encoding="utf-8", newline="\n") as fp:
        fp.write(record + "\n")
    return record


def build_core_args() -> argparse.Namespace:
    """与原 CLI 默认参数一致：自动启动、自动取码、自动提交；不做特殊模式。"""
    return argparse.Namespace(
        qr_only=False,
        resolve_only=False,
        dry_run=False,
        manual=False,
        code="",
        probe=False,
        restart=False,
        no_launch=False,
        selftest=False,
        log="",
        no_auto_cookie=False,
        keep_browser=False,
        login=False,
        keep_code=False,
        clean_drive=False,
    )


class VerifyApp:
    """两控件窗口 + 单后台工作线程；后台线程绝不直接碰 tkinter 控件。"""

    def __init__(self, root: tk.Tk, base_dir: Path | None = None) -> None:
        self.root = root
        self.base_dir = Path(base_dir) if base_dir is not None else app_dir()
        self.codes_path = self.base_dir / "codes.log"
        self.debug_path = self.base_dir / "gui_debug.log"

        self._events: queue.Queue[tuple[str, object]] = queue.Queue()
        self._running = False
        self._code_seen = False
        self._current_code = ""
        self._debug_lock = threading.Lock()

        if not apply_window_icon(root, self._debug):
            self._debug("未应用自定义窗口图标，界面继续启动")

        root.title("KeySteam 验证码助手")
        root.geometry("360x180")
        root.minsize(320, 160)
        root.configure(bg="#f4f6f8")
        root.columnconfigure(0, weight=1)
        root.rowconfigure(0, weight=0)
        root.rowconfigure(1, weight=1)

        self.code_var = tk.StringVar(master=root, value="")
        self.button = tk.Button(
            root,
            text=BUTTON_TEXT,
            command=self._on_button,
            font=("Microsoft YaHei UI", 11),
            width=16,
            height=2,
            relief=tk.FLAT,
            borderwidth=0,
            bg="#1f6feb",
            fg="#ffffff",
            activebackground="#1558b0",
            activeforeground="#ffffff",
            disabledforeground="#dbe6f5",
            cursor="hand2",
        )
        self.button.grid(row=0, column=0, pady=(18, 4), padx=20)

        self.label = tk.Label(
            root,
            textvariable=self.code_var,
            font=("Microsoft YaHei UI", 26, "bold"),
            bg="#f4f6f8",
            fg="#1f2937",
            height=2,
            anchor="center",
        )
        self.label.grid(row=1, column=0, sticky="nsew", padx=16, pady=(0, 14))

        self.root.after(POLL_MS, self._drain_events)

    # ------------------------------------------------------------ 调试日志
    def _debug(self, message: object) -> None:
        """追加写入 gui_debug.log；调试日志失败绝不能影响核心流程。"""
        stamp = time.strftime("%Y-%m-%d %H:%M:%S")
        lines = str(message).splitlines() or [""]
        try:
            with self._debug_lock:
                with open(self.debug_path, "a", encoding="utf-8", newline="\n") as fp:
                    for line in lines:
                        fp.write(f"{stamp} {line}\n")
        except Exception:
            pass

    # ------------------------------------------------------------ 点击事件
    def _on_button(self) -> None:
        if self._running:
            return
        self._running = True
        self._code_seen = False
        self._current_code = ""
        self.code_var.set("")
        self.button.configure(state=tk.DISABLED, text=RUNNING_TEXT)
        self._debug("===== 点击「获取验证码」，后台线程启动 =====")
        threading.Thread(target=self._worker, name="ksav-core", daemon=True).start()

    # ------------------------------------------------------ 后台线程：核心
    def _worker(self) -> None:
        base_log = core.log

        def tee(message: object) -> None:
            # 先旁路记录/识别，再原样交给原日志函数；任何旁路异常都不影响原流程。
            try:
                self._on_core_log(message)
            except Exception:
                pass
            try:
                base_log(message)
            except Exception:
                pass

        returncode: int | None = None
        error: str | None = None
        try:
            core.log = tee
            self._debug("核心流程开始：src.main.run(args)")
            returncode = core.run(build_core_args())
        except BaseException:
            error = traceback.format_exc()
        finally:
            core.log = base_log

        if error is not None:
            self._debug("核心流程抛出异常：\n" + error)
        else:
            self._debug(f"核心流程结束：returncode={returncode}")
        self._events.put(("done", {"returncode": returncode, "error": error}))

    def _on_core_log(self, message: object) -> None:
        self._debug(message)
        code = extract_code_from_log(str(message))
        if code and not self._code_seen:
            self._code_seen = True
            self._current_code = code
            self._debug(f"识别到验证码：{code}")
            self._events.put(("code", code))

    # ------------------------------------------------- 主线程：消费结果事件
    def _drain_events(self) -> None:
        try:
            while True:
                kind, payload = self._events.get_nowait()
                if kind == "code":
                    self._show_code(str(payload))
                elif kind == "done":
                    self._finish(payload if isinstance(payload, dict) else {})
        except queue.Empty:
            pass
        try:
            self.root.after(POLL_MS, self._drain_events)
        except tk.TclError:
            pass

    def _show_code(self, code: str) -> None:
        self.code_var.set(code)
        try:
            record = write_latest_code_record(self.codes_path, code)
            self._debug(f"已写入 codes.log（仅保留最近一次）：{record}")
        except Exception as exc:
            self._debug(f"写入 codes.log 失败：{type(exc).__name__}: {exc}")

    def _finish(self, result: dict) -> None:
        self._running = False
        self.button.configure(state=tk.NORMAL, text=BUTTON_TEXT)
        if not self._code_seen:
            self.code_var.set(NO_CODE_TEXT)
            self._debug("结果：未成功提取验证码，界面显示「未获取到」")
        else:
            self._debug(
                "结果：已提取验证码 %s（returncode=%s%s）"
                % (
                    self._current_code,
                    result.get("returncode"),
                    "，提交阶段未成功" if result.get("returncode") not in (0, None) else "",
                )
            )


def main() -> int:
    configure_windows_app_id(APP_USER_MODEL_ID)
    root = tk.Tk()
    VerifyApp(root)
    root.mainloop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
