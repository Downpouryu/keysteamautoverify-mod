"""GUI、命令行和向导共用的夸克下载流程。浏览器仅用于用户确认的登录。"""
from __future__ import annotations

import os
from collections.abc import Callable

from . import browser_login_cdp, quark


def login(cookies_path: str, cfg: dict, log, *, keep_open: bool = False,
          challenge: bool = False) -> dict:
    """独立登录窗口始终打开夸克首页，不传分享地址。"""
    options = dict(timeout=float(cfg.get("login_wait_seconds", 180)),
                   preferred=cfg.get("browser_preference", "auto"), log=log)
    try:
        if challenge:
            cookies = browser_login_cdp.refresh_session(cookies_path, **options)
        else:
            cookies = browser_login_cdp.login_and_capture(
                cookies_path, keep_open=keep_open, **options)
    except (browser_login_cdp.CookieError, OSError) as exc:
        raise quark.QuarkError("夸克登录失败，请检查浏览器和配置目录权限") from exc
    if not cookies:
        raise quark.QuarkLoginRequired("未完成夸克登录，请重试")
    return cookies


def fetch_archive(share_url: str, cookies_path: str, cfg: dict, log, *,
                  keep_copy: bool = False, direct_only: bool = False,
                  confirm_login: Callable[[str], bool] | None = None) -> tuple[str, bytes]:
    """游客成功时不读取本地登录信息。账号仅在服务器要求或用户要求转存时使用。"""
    cleanup = bool(cfg.get("quark_cleanup", True))
    options = dict(base_folder=cfg.get("quark_save_dir") or "KeySteam验证码",
                   cleanup=cleanup, keep_copy=keep_copy, direct_only=direct_only)
    prompted = False

    def authorize(reason: str, challenge: bool = False) -> dict | None:
        nonlocal prompted
        if prompted or confirm_login is None or not confirm_login(reason):
            return None
        prompted = True
        return login(cookies_path, cfg, log, challenge=challenge)

    def refresh() -> dict | None:
        return authorize("夸克要求完成人机验证。", challenge=True)

    def fetch(cookies: dict | None = None) -> tuple[str, bytes]:
        client = quark.Quark(cookies)
        try:
            return client.fetch_code_zip(share_url, log, on_challenge=refresh, **options)
        finally:
            client.s.close()

    if direct_only or (cleanup and not keep_copy):
        try:
            return fetch()
        except quark.QuarkLoginRequired as exc:
            if prompted:
                raise
            log(f"[夸克] {exc}")

    if os.path.isfile(cookies_path):
        try:
            cookies = quark.load_cookies(cookies_path)
        except (quark.QuarkError, ValueError, OSError):
            log("[夸克] 本地登录信息不可用")
        else:
            try:
                return fetch(cookies)
            except quark.QuarkLoginRequired:
                log("[夸克] 已保存的登录信息已过期")

    cookies = authorize("本次下载需要登录夸克网盘。")
    if not cookies:
        raise quark.QuarkLoginRequired("需要夸克登录，请先使用 --login 或在界面中确认登录")
    return fetch(cookies)
