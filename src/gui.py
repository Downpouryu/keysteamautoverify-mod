# -*- coding: utf-8 -*-
"""KeySteam 验证码助手 —— 极简 Windows GUI 入口。

VerifyView 绘制和更新界面。VerifyApp 在后台运行原流程，通过队列向主线程报告
进度和结果。只有本次明确提取的六位数字可用于显示、复制和写入 codes.log。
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
from tkinter import messagebox

if __package__ in (None, ""):
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    from src import main as core
    from src.gui_view import VerifyView
else:
    from . import main as core
    from .gui_view import VerifyView


BUTTON_TEXT = "获取验证码"
RETRY_TEXT = "重新获取"
RUNNING_TEXT = "获取中…"
NO_CODE_TEXT = "未获取到"
POLL_MS = 40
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
        # 在创建 Tk 窗口前请求系统 DPI，避免冻结版依赖位图拉伸。
        ctypes.windll.user32.SetProcessDPIAware()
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


# 只将固定提示发给界面，日志中的链接、路径和接口响应均不显示。
STAGES = (
    (("[进程]", "[启动]"), 0, "正在连接 KeySteam"),
    ("[界面]", 0, "正在检查验证窗口"),
    (("[二维码]", "[解析]"), 1, "正在识别二维码"),
    ("[夸克] 正在读取", 2, "正在读取夸克分享"),
    ("[夸克]", 2, "正在下载验证码"),
    ("[解包]", 2, "正在提取验证码"),
)
FAILURE = {
    2: ("未找到 KeySteam", "请先安装或打开 KeySteam，再重试"),
    3: ("二维码识别失败", "请在 KeySteam 刷新二维码后重试"),
    4: ("取码失败", "请检查网络和夸克登录状态后重试"),
    8: ("连接超时", "请打开 KeySteam 验证窗口后重试"),
}


class VerifyApp:
    """单后台工作线程，Tk 控件只在主线程读写。"""

    def __init__(self, root: tk.Tk, base_dir: Path | None = None) -> None:
        self.root = root
        self.base_dir = Path(base_dir) if base_dir is not None else app_dir()
        self.codes_path = self.base_dir / "codes.log"
        self.debug_path = self.base_dir / "gui_debug.log"

        self._events: queue.Queue[tuple[str, object]] = queue.Queue()
        self._running = False
        self._code_seen = False
        self._submit_stage = ""
        self._debug_lock = threading.Lock()

        if not apply_window_icon(root, self._debug):
            self._debug("未应用自定义窗口图标，界面继续启动")

        self.code_var = tk.StringVar(master=root, value="")
        self.view = VerifyView(root, resource_path("assets", "shields.png"),
                               self._on_button, self._copy)
        self.button = self.view.button
        self.view.status("准备就绪", "验证码将自动填入 KeySteam 并提交")
        self.view.actions(BUTTON_TEXT)
        self._cancelled = False

    def _copy(self) -> None:
        code = self.code_var.get()
        if self._running or not re.fullmatch(r"[0-9]{6}", code):
            return
        try:
            self.root.clipboard_clear()
            self.root.clipboard_append(code)
        except tk.TclError:
            self.view.copy_feedback("复制失败", "retry")
        else:
            self.view.copy_feedback("已复制", "check")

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
        self._submit_stage = ""
        self.code_var.set("")
        self._cancelled = False
        self.view.set_digits(loading=True)
        self.view.progress(0, "正在连接 KeySteam")
        self.view.actions(RUNNING_TEXT, busy=True)
        self.root.after(POLL_MS, self._drain_events)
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
            args = build_core_args()
            args.confirm_login = self._confirm_login
            returncode = core.run(args)
        except BaseException:
            error = traceback.format_exc()
        finally:
            core.log = base_log

        if error is not None:
            self._debug("核心流程抛出异常：\n" + error)
        else:
            self._debug(f"核心流程结束：returncode={returncode}")
        self._events.put(("done", {"returncode": returncode, "error": error}))

    def _confirm_login(self, reason: str) -> bool:
        # 后台线程等待用户选择。只有主线程能调用 Tk。
        reply = queue.Queue(maxsize=1)
        self._events.put(("login", (reason, reply)))
        return reply.get()

    def _on_core_log(self, message: object) -> None:
        self._debug(message)
        # 分享文件名等外部内容也可能包含“验证码=123456”，只接收核心的结果行。
        if match := re.match(r"\[失败\] stage=(rejected|timeout)\b", str(message)):
            self._events.put(("submit_stage", match.group(1)))
            return
        if not str(message).startswith("[提取] 验证码 = "):
            for prefix, stage, title in STAGES:
                if str(message).startswith(prefix):
                    self._events.put(("stage", (stage, title)))
                    break
            return
        code = extract_code_from_log(str(message))
        if code:
            self._events.put(("code", code))

    # ------------------------------------------------- 主线程：消费结果事件
    def _drain_events(self) -> None:
        try:
            while True:
                kind, payload = self._events.get_nowait()
                if kind == "stage" and not self._code_seen:
                    self.view.progress(*payload)
                elif kind == "submit_stage":
                    self._submit_stage = str(payload)
                elif kind == "code" and not self._code_seen:
                    self._show_code(str(payload))
                elif kind == "login":
                    reason, reply = payload
                    self.view.status("需要登录夸克", "请确认是否打开登录窗口")
                    accepted = False
                    try:
                        accepted = messagebox.askyesno(
                            "登录夸克网盘",
                            f"{reason}\n\n是否打开独立浏览器窗口登录？\n"
                            "登录信息将保存在本机。文件仍由助手直接下载。",
                            parent=self.root, default=messagebox.NO)
                    finally:
                        self._cancelled = not accepted
                        if accepted:
                            self.view.status("等待登录", "请在浏览器窗口完成夸克登录")
                        reply.put(accepted)
                elif kind == "done":
                    self._finish(payload if isinstance(payload, dict) else {})
        except queue.Empty:
            pass
        if self._running:
            self.root.after(POLL_MS, self._drain_events)

    def _show_code(self, code: str) -> None:
        self._code_seen = True
        self.code_var.set(code)
        self.view.progress(3, "正在提交验证码")
        self.view.actions("提交中…", busy=True)
        self.view.set_digits(code)
        try:
            record = write_latest_code_record(self.codes_path, code)
            self._debug(f"已写入 codes.log（仅保留最近一次）：{record}")
        except Exception as exc:
            self._debug(f"写入 codes.log 失败：{type(exc).__name__}: {exc}")

    def _finish(self, result: dict) -> None:
        self._running = False
        rc = result.get("returncode")
        if self._code_seen:
            if rc == 0:
                self.view.status("验证成功", "已自动提交，可以使用 KeySteam 了", 1)
            elif self._submit_stage == "rejected":
                self.view.status("验证码未通过", "请重新获取验证码后再试", 2)
            elif self._submit_stage == "timeout":
                self.view.status("等待验证超时", "请在 KeySteam 中确认验证结果", 2)
            else:
                self.view.status("未能自动验证", "请手动填写下方验证码，或重新获取", 2)
            self.view.actions(RETRY_TEXT)
            self.view.copy_feedback()
            self._debug(f"结果：已提取验证码，提交返回值 {rc}")
            return

        self.view.set_digits()
        if rc == 0:
            self.view.status("无需验证", "KeySteam 已处于可用状态", 1)
            self.view.actions("重新检查", complete=True, retry=True)
        else:
            self.code_var.set(NO_CODE_TEXT)
            title, hint = FAILURE.get(rc, ("获取失败", "请重试，或查看 gui_debug.log 了解详情"))
            if self._cancelled:
                title, hint = "已取消登录", "再次获取时可以重新登录夸克"
            self.view.status(title, hint, 2)
            self.view.actions(RETRY_TEXT, retry=True)
            self._debug(f"结果：{title}")


def main() -> int:
    configure_windows_app_id(APP_USER_MODEL_ID)
    root = tk.Tk()
    VerifyApp(root)
    root.mainloop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
