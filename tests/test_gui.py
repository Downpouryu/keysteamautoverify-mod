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
            assert app.button["text"] == gui.BUTTON_TEXT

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
