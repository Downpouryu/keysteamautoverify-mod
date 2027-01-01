# -*- coding: utf-8 -*-
"""隐藏子进程窗口的离线测试：封装注入、标志合并、PowerShell 后备及静态守卫。"""
from __future__ import annotations

import ast
import os
import sys
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src import uia_ps, winproc  # noqa: E402

CREATE_NO_WINDOW = winproc.CREATE_NO_WINDOW
CREATE_BREAKAWAY_FROM_JOB = 0x01000000


def _capture_process_calls(which: str):
    """临时替换底层 subprocess 函数，记录它实际收到的参数。"""
    calls = []
    original = getattr(winproc.subprocess, which)

    def fake(args, **kwargs):
        calls.append((list(args), dict(kwargs)))
        return SimpleNamespace(stdout=b'{"ok": true}\n', stderr=b'', returncode=0, pid=4321)

    setattr(winproc.subprocess, which, fake)
    return calls, lambda: setattr(winproc.subprocess, which, original)


def test_hidden_creationflags_merges_and_respects_platform():
    orig = winproc._is_windows
    try:
        winproc._is_windows = lambda: True
        assert winproc.hidden_creationflags(0) == CREATE_NO_WINDOW
        assert winproc.hidden_creationflags(CREATE_BREAKAWAY_FROM_JOB) == (CREATE_NO_WINDOW | CREATE_BREAKAWAY_FROM_JOB)
        winproc._is_windows = lambda: False
        assert winproc.hidden_creationflags(0) == 0
        assert winproc.hidden_creationflags(CREATE_BREAKAWAY_FROM_JOB) == CREATE_BREAKAWAY_FROM_JOB
    finally:
        winproc._is_windows = orig
    assert CREATE_NO_WINDOW == 0x08000000


def test_run_no_window_forwards_all_arguments_and_flags():
    calls, restore = _capture_process_calls('run')
    try:
        result = winproc.run_no_window(['tasklist', '/FO', 'CSV'], capture_output=True, text=True,
                                       timeout=15, encoding='utf-8', errors='ignore', check=False,
                                       creationflags=CREATE_BREAKAWAY_FROM_JOB)
        assert result.returncode == 0
        args, kw = calls[0]
        assert args == ['tasklist', '/FO', 'CSV']
        assert kw['capture_output'] is True and kw['text'] is True and kw['encoding'] == 'utf-8'
        assert kw['errors'] == 'ignore' and kw['timeout'] == 15 and kw['check'] is False
        expected = (CREATE_NO_WINDOW | CREATE_BREAKAWAY_FROM_JOB) if os.name == 'nt' else CREATE_BREAKAWAY_FROM_JOB
        assert kw['creationflags'] == expected, kw
    finally:
        restore()


def test_popen_no_window_forwards_environment_and_streams():
    calls, restore = _capture_process_calls('Popen')
    try:
        env = {'PATH': 'C:\\Windows\\System32'}
        sentinel = winproc.popen_no_window(['msedge.exe', '--remote-debugging-port=1234'],
                                           stdout=winproc.subprocess.DEVNULL, stderr=winproc.subprocess.DEVNULL,
                                           close_fds=True, env=env)
        assert sentinel.pid == 4321
        args, kw = calls[0]
        assert args[0] == 'msedge.exe' and kw['env'] == env and kw['close_fds'] is True
        assert kw['stdout'] is winproc.subprocess.DEVNULL and kw['stderr'] is winproc.subprocess.DEVNULL
        assert kw['creationflags'] == (CREATE_NO_WINDOW if os.name == 'nt' else 0)
    finally:
        restore()


def test_uia_powershell_keeps_breakaway_first_and_hidden_fallback():
    calls, restore = _capture_process_calls('run')
    orig_script, orig_env, orig_win = uia_ps._script_path, uia_ps._clean_env, winproc._is_windows
    real_fake = winproc.subprocess.run
    attempts = []
    def fake(args, **kwargs):
        attempts.append(kwargs.get('creationflags', 0))
        if len(attempts) == 1:
            raise OSError('job object denied breakaway')
        return real_fake(args, **kwargs)
    try:
        winproc._is_windows = lambda: True
        winproc.subprocess.run = fake
        uia_ps._script_path = lambda: str(ROOT / 'build' / 'unused-uiascript.ps1')
        uia_ps._clean_env = lambda: {}
        result = uia_ps.run('find', {'hwnd': 1}, timeout=5)
        assert result.get('ok') is True, result
        assert attempts == [CREATE_NO_WINDOW | CREATE_BREAKAWAY_FROM_JOB, CREATE_NO_WINDOW], attempts
        assert len(calls) == 1 and calls[0][1]['timeout'] == 5
    finally:
        restore()
        uia_ps._script_path, uia_ps._clean_env, winproc._is_windows = orig_script, orig_env, orig_win


def test_no_direct_process_launch_outside_winproc():
    banned = {'run', 'Popen', 'call', 'check_call', 'check_output', 'getoutput', 'getstatusoutput'}
    offenders = []
    for path in sorted((ROOT / 'src').glob('*.py')):
        if path.name == 'winproc.py':
            continue
        tree = ast.parse(path.read_text(encoding='utf-8'), filename=str(path))
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom) and node.module == 'subprocess':
                if any(alias.name in banned for alias in node.names):
                    offenders.append(f'{path.name}:{node.lineno}: from subprocess import ...')
            elif isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
                if node.func.attr in banned and isinstance(node.func.value, ast.Name) and node.func.value.id == 'subprocess':
                    offenders.append(f'{path.name}:{node.lineno}: subprocess.{node.func.attr}')
    assert not offenders, '绕过 winproc 的子进程调用: ' + '; '.join(offenders)
