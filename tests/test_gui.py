# -*- coding: utf-8 -*-
"""GUI 入口的离线测试：日志识别、codes.log 格式、核心入口、线程与失败显示。

不启动真实 KeySteam、不联网、不读真实 cookies；用假的 core.run 验证界面调度。
"""
from __future__ import annotations

import os
import re
import sys
import tempfile
import threading
import time
import tkinter as tk
from pathlib import Path
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from src import gui  # noqa: E402
from src import main as core  # noqa: E402


def _make_root() -> tk.Tk | None:
    try:
        root = tk.Tk()
    except tk.TclError as exc:
        print(f"  (跳过真实 Tk 窗口测试：{exc})")
        return None
    root.withdraw()
    return root


def _pump_until_done(root: tk.Tk, app: gui.VerifyApp, timeout: float = 5.0) -> bool:
    deadline = time.time() + timeout
    while app._running and time.time() < deadline:
        root.update()
        time.sleep(0.01)
    for _ in range(10):
        root.update()
        time.sleep(0.01)
    return not app._running


def test_extract_code_from_log_patterns():
    assert gui.extract_code_from_log("[12:00:00] [提取] 验证码 = 123456") == "123456"
    assert gui.extract_code_from_log("[提取] 验证码：654321") == "654321"
    assert gui.extract_code_from_log("验证码: 012345") == "012345"
    assert gui.extract_code_from_log("提取码＝111222") == "111222"
    # 非结果行、位数不对、过长数字串都不能误判
    assert gui.extract_code_from_log("[提取] 6位=['123456'] 完整=[]") is None
    assert gui.extract_code_from_log("[提取] 验证码 = 12345") is None
    assert gui.extract_code_from_log("[提取] 验证码 = 1234567") is None
    assert gui.extract_code_from_log("[失败] 包里没找到验证码") is None


def test_write_latest_code_record_keeps_only_latest():
    with tempfile.TemporaryDirectory(prefix="ksav_gui_") as d:
        path = Path(d) / "codes.log"
        when = time.mktime((2026, 12, 11, 9, 8, 7, 0, 0, -1))
        first = gui.write_latest_code_record(path, "123456", when)
        second = gui.write_latest_code_record(path, "654321", when)
        assert first.startswith("2026-12-11 09:08:07 "), first
        assert first.endswith(" 123456") and second.endswith(" 654321")
        lines = path.read_text(encoding="utf-8").splitlines()
        assert len(lines) == 1, lines
        assert re.fullmatch(r"\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2} 654321", lines[0]), lines


def test_core_entry_is_original_main_run_with_auto_submit_defaults():
    assert gui.core is core
    args = vars(gui.build_core_args())
    # 默认即完整自动流程：不是 dry-run、不是只取码、不是只登录/清理
    assert args["dry_run"] is False and args["code"] == ""
    assert args["qr_only"] is False and args["resolve_only"] is False
    assert args["login"] is False and args["clean_drive"] is False
    assert args["no_launch"] is False and args["manual"] is False
    assert args["probe"] is False and args["restart"] is False


def test_click_runs_core_in_worker_shows_and_logs_code():
    root = _make_root()
    if root is None:
        return
    with tempfile.TemporaryDirectory(prefix="ksav_gui_") as d:
        calls = {}
        orig_run, orig_log = gui.core.run, gui.core.log

        def fake_run(args):
            calls["thread"] = threading.get_ident()
            calls["args"] = args
            gui.core.log("[提取] 验证码 = 456789")
            gui.core.log("[填码] 已写入 456789")
            gui.core.log("[成功] 验证通过，弹窗已消失")
            return 0

        try:
            gui.core.run = fake_run
            app = gui.VerifyApp(root, base_dir=Path(d))
            main_thread = threading.get_ident()
            app.button.invoke()
            assert app._running is True
            assert str(app.button["state"]) == "disabled"
            assert app.button["text"] == gui.RUNNING_TEXT
            assert _pump_until_done(root, app), "后台流程结束后界面没有恢复"

            assert calls.get("thread") and calls["thread"] != main_thread, "核心流程不在后台线程"
            assert calls["args"].dry_run is False
            assert app.code_var.get() == "456789"
            assert str(app.button["state"]) == "normal"
            assert app.button["text"] == gui.RETRY_TEXT

            codes = (Path(d) / "codes.log").read_text(encoding="utf-8").splitlines()
            assert len(codes) == 1 and codes[0].endswith(" 456789"), codes
            debug = (Path(d) / "gui_debug.log").read_text(encoding="utf-8")
            assert "[提取] 验证码 = 456789" in debug
            assert "returncode=0" in debug
            assert "已写入 codes.log（仅保留最近一次）" in debug
        finally:
            gui.core.run, gui.core.log = orig_run, orig_log
            try:
                root.destroy()
            except tk.TclError:
                pass


def test_failed_extraction_shows_not_found_and_writes_debug_log():
    root = _make_root()
    if root is None:
        return
    with tempfile.TemporaryDirectory(prefix="ksav_gui_") as d:
        orig_run, orig_log = gui.core.run, gui.core.log

        def fake_failed_run(args):
            gui.core.log("[失败] 二维码解不出：diagnostic-detail")
            return 3

        try:
            gui.core.run = fake_failed_run
            app = gui.VerifyApp(root, base_dir=Path(d))
            previous = "2026-12-11 09:08:07 123456\n"
            (Path(d) / "codes.log").write_text(previous, encoding="utf-8")
            app.button.invoke()
            assert _pump_until_done(root, app), "失败后界面没有恢复"
            assert app.code_var.get() == gui.NO_CODE_TEXT == "未获取到"
            assert str(app.button["state"]) == "normal"
            assert (Path(d) / "codes.log").read_text(encoding="utf-8") == previous, \
                "失败不应改写上一次的 codes.log"
            debug = (Path(d) / "gui_debug.log").read_text(encoding="utf-8")
            assert "diagnostic-detail" in debug
            assert "returncode=3" in debug
        finally:
            gui.core.run, gui.core.log = orig_run, orig_log
            try:
                root.destroy()
            except tk.TclError:
                pass


def test_core_exception_shows_not_found_and_debug_traceback():
    root = _make_root()
    if root is None:
        return
    with tempfile.TemporaryDirectory(prefix="ksav_gui_") as d:
        orig_run, orig_log = gui.core.run, gui.core.log

        def fake_crash(args):
            raise RuntimeError("boom-for-test")

        try:
            gui.core.run = fake_crash
            app = gui.VerifyApp(root, base_dir=Path(d))
            app.button.invoke()
            assert _pump_until_done(root, app), "异常后界面没有恢复"
            assert app.code_var.get() == gui.NO_CODE_TEXT
            debug = (Path(d) / "gui_debug.log").read_text(encoding="utf-8")
            assert "RuntimeError: boom-for-test" in debug
            assert "Traceback" in debug
            assert gui.core.log is orig_log, "临时日志包装没有恢复"
        finally:
            gui.core.run, gui.core.log = orig_run, orig_log
            try:
                root.destroy()
            except tk.TclError:
                pass
# ---------------------------------------------------------------- 图标与启动
def test_apply_window_icon_to_real_hidden_root():
    root = _make_root()
    if root is None:
        return
    try:
        notes = []
        assert gui.apply_window_icon(root, notes.append) is True
        assert not notes, notes
        assert gui.window_icon_path().is_file()
    finally:
        root.destroy()


def test_window_icon_failure_or_missing_asset_is_nonfatal():
    notes = []
    class BrokenRoot:
        def iconbitmap(self, **_kwargs):
            raise tk.TclError("icon rejected-for-test")
    assert gui.apply_window_icon(BrokenRoot(), notes.append) is False
    assert any("设置窗口图标失败" in n and "icon rejected-for-test" in n for n in notes), notes

    with tempfile.TemporaryDirectory(prefix="ksav_gui_") as d:
        missing = Path(d) / "missing.ico"
        with mock.patch.object(gui, "window_icon_path", return_value=missing):
            notes.clear()
            assert gui.apply_window_icon(BrokenRoot(), notes.append) is False
            assert any("窗口图标缺失" in n for n in notes), notes
            root = _make_root()
            if root is None:
                return
            try:
                gui.VerifyApp(root, base_dir=Path(d))
                debug = (Path(d) / "gui_debug.log").read_text(encoding="utf-8")
                assert "窗口图标缺失" in debug and "界面继续启动" in debug, debug
            finally:
                root.destroy()


def test_window_icon_setting_error_does_not_block_verify_app():
    root = _make_root()
    if root is None:
        return
    with tempfile.TemporaryDirectory(prefix="ksav_gui_") as d:
        try:
            with mock.patch.object(root, "iconbitmap", side_effect=tk.TclError("bad-icon-for-test")):
                app = gui.VerifyApp(root, base_dir=Path(d))
            assert app.code_var.get() == ""
            debug = (Path(d) / "gui_debug.log").read_text(encoding="utf-8")
            assert "设置窗口图标失败" in debug and "未应用自定义窗口图标" in debug, debug
        finally:
            try:
                root.destroy()
            except tk.TclError:
                pass


def test_main_sets_windows_app_id_before_creating_tk():
    events = []
    class FakeRoot:
        def mainloop(self):
            events.append(("mainloop",))
    fake_root = FakeRoot()
    def fake_tk():
        events.append(("tk",))
        return fake_root
    def fake_app_id(app_id):
        events.append(("appid", app_id))
        return True
    def fake_app(root):
        events.append(("window", root))
    with mock.patch.object(gui, "configure_windows_app_id", side_effect=fake_app_id), \
         mock.patch.object(gui.tk, "Tk", side_effect=fake_tk), \
         mock.patch.object(gui, "VerifyApp", side_effect=fake_app):
        assert gui.main() == 0
    assert events == [("appid", gui.APP_USER_MODEL_ID), ("tk",), ("window", fake_root), ("mainloop",)], events


def test_windows_app_id_skips_non_windows():
    with mock.patch.object(gui.sys, "platform", "linux"):
        assert gui.configure_windows_app_id() is False


def test_login_prompt_stays_on_tk_thread_and_cancel_does_not_retry():
    root = _make_root()
    if root is None:
        return
    calls = []

    def ask(*args, **kwargs):
        calls.append((threading.get_ident(), kwargs["default"]))
        return False

    def run(args):
        assert not args.confirm_login("需要登录")
        return 4

    try:
        with tempfile.TemporaryDirectory() as d, mock.patch.object(gui.core, "run", run), \
                mock.patch.object(gui.messagebox, "askyesno", ask):
            app = gui.VerifyApp(root, base_dir=Path(d))
            app.button.invoke()
            assert _pump_until_done(root, app)
            assert calls == [(threading.get_ident(), gui.messagebox.NO)]
            assert app.code_var.get() == gui.NO_CODE_TEXT
            assert not app.codes_path.exists()
    finally:
        root.destroy()


def test_progress_and_prevent_duplicate_requests():
    root = _make_root()
    if root is None:
        return
    release = threading.Event()

    def run(args):
        gui.core.log("[夸克] 开始内置下载…")
        release.wait(4)
        return 4

    try:
        with tempfile.TemporaryDirectory() as d, mock.patch.object(gui.core, "run", side_effect=run) as task:
            app = gui.VerifyApp(root, Path(d))
            view = app.view
            assert view.canvas.itemcget(view.title, "text") == "准备就绪"
            app.button.invoke()
            app.button.invoke()
            deadline = time.monotonic() + 2
            while view.canvas.itemcget(view.title, "text") != "正在下载验证码":
                assert time.monotonic() < deadline
                root.update()
                time.sleep(.01)
            assert view._frame_id and task.call_count == 1
            release.set()
            assert _pump_until_done(root, app)
            assert view._frame_id is None and app.button["text"] == gui.RETRY_TEXT
    finally:
        release.set()
        root.destroy()


def test_copy_preserves_leading_zero_and_retry_clears_previous_code():
    root = _make_root()
    if root is None:
        return

    def run(args):
        gui.core.log("[提取] 验证码 = 012345")
        gui.core.log("[提取] 验证码 = 999999")
        return 0

    try:
        with tempfile.TemporaryDirectory() as d, mock.patch.object(root, "clipboard_clear"), \
                mock.patch.object(root, "clipboard_append") as append:
            app = gui.VerifyApp(root, Path(d))
            with mock.patch.object(gui.core, "run", run):
                app.button.invoke()
                assert _pump_until_done(root, app)
            view = app.view
            assert view.canvas.itemcget(view.title, "text") == "验证成功"
            assert "".join(view.canvas.itemcget(i, "text") for i in view.digits) == "012345"
            view.copy_button.invoke()
            assert view.copy_button["text"] == "已复制"
            with mock.patch.object(gui.core, "run", return_value=4):
                app.button.invoke()
                assert not view._copy_id
                assert _pump_until_done(root, app)
            assert not view.copy_button.winfo_manager()
            app._copy()
            append.assert_called_once_with("012345")
            assert all(not view.canvas.itemcget(i, "text") for i in view.digits)
    finally:
        root.destroy()


def test_already_verified_and_recheck():
    root = _make_root()
    if root is None:
        return
    try:
        with tempfile.TemporaryDirectory() as d, mock.patch.object(gui.core, "run", side_effect=[0, 2]):
            app = gui.VerifyApp(root, Path(d))
            view = app.view
            pos = view.canvas.coords(view.title)
            app.button.invoke()
            assert _pump_until_done(root, app)
            assert view.canvas.itemcget(view.title, "text") == "无需验证"
            assert view.canvas.itemcget(view.dashes[0], "state") == "hidden"
            assert not app.codes_path.exists() and app.code_var.get() == ""
            app.button.invoke()
            assert _pump_until_done(root, app)
            assert view.canvas.coords(view.title) == pos
            assert view.canvas.itemcget(view.dashes[0], "state") == "normal"
            assert view.canvas.itemcget(view.title, "text") == "未找到 KeySteam"
    finally:
        root.destroy()


def test_submit_rejected_keeps_code_but_never_reports_success():
    root = _make_root()
    if root is None:
        return

    def run(args):
        gui.core.log("[提取] 验证码 = 345678")
        gui.core.log("[失败] stage=rejected detail=服务端信息")
        return 6

    try:
        with tempfile.TemporaryDirectory() as d, mock.patch.object(gui.core, "run", run):
            app = gui.VerifyApp(root, Path(d))
            app.button.invoke()
            assert _pump_until_done(root, app)
            assert app.code_var.get() == "345678"
            assert app.view.canvas.itemcget(app.view.title, "text") == "验证码未通过"
    finally:
        root.destroy()
