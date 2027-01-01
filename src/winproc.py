# -*- coding: utf-8 -*-
"""Windows 子进程启动封装：GUI 运行时不给内部命令弹控制台窗口。

PyInstaller 的 ``--windowed`` 只保证主程序自身没有控制台；tasklist、taskkill、
PowerShell、7-Zip 等控制台子进程若用普通 ``subprocess.run/Popen`` 启动，
仍可能各自创建黑色窗口。本模块统一给显式子进程附加 ``CREATE_NO_WINDOW``。

约束：
    * 只合并 creationflags，其余参数、返回对象、异常与原有逻辑完全一致；
    * ``CREATE_NO_WINDOW`` 只对控制台子系统生效，浏览器/explorer/KeySteam 等
      GUI 窗口仍照常显示；
    * 非 Windows 无操作，便于原项目的跨平台单元测试与导入；
    * src 下所有显式子进程启动必须经过这里，避免以后新增调用又闪黑框。
"""
from __future__ import annotations

import os
import subprocess
from typing import Any

# 常量在 Windows 的 subprocess 上存在；这里保留字面值以便静态导入与测试。
CREATE_NO_WINDOW = getattr(subprocess, 'CREATE_NO_WINDOW', 0x08000000)


def _is_windows() -> bool:
    return os.name == 'nt'


def hidden_creationflags(flags: int = 0) -> int:
    """把调用方已有创建标志与 CREATE_NO_WINDOW 合并；非 Windows 原样返回。"""
    value = int(flags or 0)
    if _is_windows():
        return value | int(CREATE_NO_WINDOW)
    return value


def run_no_window(args: Any, **kwargs: Any) -> Any:
    """等价于 subprocess.run，但在 Windows 上隐藏子进程控制台窗口。"""
    kw = dict(kwargs)
    kw['creationflags'] = hidden_creationflags(kw.get('creationflags', 0))
    return subprocess.run(args, **kw)


def popen_no_window(args: Any, **kwargs: Any) -> Any:
    """等价于 subprocess.Popen，但在 Windows 上隐藏子进程控制台窗口。"""
    kw = dict(kwargs)
    kw['creationflags'] = hidden_creationflags(kw.get('creationflags', 0))
    return subprocess.Popen(args, **kw)
