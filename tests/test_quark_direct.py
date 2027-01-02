"""用真实 requests 会话和离线 HTTP 响应检查内置直下与凭证隔离。"""
from __future__ import annotations

import io
import json
import tempfile
import zipfile
from pathlib import Path
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

import requests

from src import code_extract, download, quark

SHARE = "https://pan.quark.cn/s/share1?pwd=test"
LINK = "https://dl-guest-1.quark.cn/file.zip?signature=private"
NAME = "验证码.zip"


def _archive():
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as archive:
        archive.writestr("code.txt", "验证 012345".encode())
    return buf.getvalue()


def _response(content, status=200):
    r = requests.Response()
    r.status_code = status
    if isinstance(content, dict):
        content = json.dumps(content).encode()
    r.raw = io.BytesIO(content)
    return r


def _quiet(*args):
    pass


def _serve(request, **_):
    url = urlsplit(request.url)
    if url.path.endswith("/share/sharepage/token"):
        assert json.loads(request.body) == {"pwd_id": "share1", "passcode": "test"}
        return _response({"data": {"stoken": "session"}})
    if url.path.endswith("/share/sharepage/detail"):
        return _response({"data": {"list": [
            {"file_name": "setup.exe", "fid": "other"},
            {"file_name": NAME, "fid": "zip", "share_fid_token": "filepass"},
        ]}})
    if url.path.endswith("/file/download"):
        assert request.method == "POST"
        params = parse_qs(url.query)
        assert params["sys"] == ["win32"] and params["ve"] == ["3.23.2"]
        assert json.loads(request.body) == {
            "pwd_id": "share1", "stoken": "session", "fids": ["zip"],
            "fids_token": ["filepass"], "token": "", "speedup_session": "",
        }
        result = _response({"code": 0, "status": 200, "data": [{"download_url": LINK}]})
        result.cookies.set("__pugs", "guest", domain="drive-pc.quark.cn")
        return result
    assert request.url == LINK and request.method == "GET", url.path
    assert request.headers["Referer"] == "https://pan.quark.cn/"
    assert "quark-cloud-drive" in request.headers["User-Agent"]
    return _response(_archive())


def test_guest_uses_bound_cookie_without_browser_or_saved_login():
    paths = []
    logs = []

    def send(request, **kwargs):
        paths.append(urlsplit(request.url).path)
        if request.url == LINK:
            assert request.headers.get("Cookie") == "__pugs=guest"
        else:
            assert not request.headers.get("Cookie")
        return _serve(request, **kwargs)

    with patch.object(requests.adapters.HTTPAdapter, "send", side_effect=send), \
            patch.object(download, "login", side_effect=AssertionError), \
            patch.object(quark, "load_cookies", side_effect=AssertionError):
        name, blob = download.fetch_archive(SHARE, __file__, {"open_browser_on_fail": True}, logs.append)
    assert len(paths) == 4
    assert name == NAME
    assert code_extract.pick_code(code_extract.extract_codes(name, blob, _quiet)) == "012345"
    assert not any("private" in line or "test" in line or "filepass" in line for line in logs)


def test_guest_limit_uses_saved_login_without_transfer():
    calls = []

    def send(request, **kwargs):
        cookies = request.headers.get("Cookie", "")
        if urlsplit(request.url).path.endswith("/file/download"):
            calls.append(cookies)
            if not cookies:
                return _response({"code": 23018})
        if request.url == LINK:
            assert "__puus=local" in cookies and "__pugs" not in cookies
        return _serve(request, **kwargs)

    with tempfile.TemporaryDirectory() as d, \
            patch.object(requests.adapters.HTTPAdapter, "send", side_effect=send), \
            patch.object(download, "login", side_effect=AssertionError):
        path = Path(d) / "cookies.json"
        path.write_text(json.dumps({"__puus": "local"}))
        name, _ = download.fetch_archive(SHARE, str(path), {}, _quiet)
    assert name == NAME and calls == ["", "__puus=local"]


def test_guest_refusal_does_not_open_a_browser():
    def send(request, **kwargs):
        if "/file/download?" in request.url:
            return _response({"code": 31001}, 401)
        return _serve(request, **kwargs)

    with patch.object(requests.adapters.HTTPAdapter, "send", side_effect=send), \
            patch.object(download, "login", side_effect=AssertionError):
        for confirm in (None, lambda _: False):
            try:
                download.fetch_archive(SHARE, "", {}, _quiet, confirm_login=confirm)
            except quark.QuarkLoginRequired:
                continue
            raise AssertionError("游客请求被拒应明确提示登录")


def test_interactive_login_uses_homepage_then_retries_once():
    def send(request, **kwargs):
        if not request.headers.get("Cookie"):
            return _response({"code": 31001})
        return _serve(request, **kwargs)

    with patch.object(requests.adapters.HTTPAdapter, "send", side_effect=send), \
            patch.object(download.browser_login_cdp, "login_and_capture",
                         return_value={"__puus": "local"}) as login:
        name, _ = download.fetch_archive(SHARE, "", {}, _quiet, confirm_login=lambda _: True)
    assert name == NAME
    login.assert_called_once()
    assert SHARE not in str(login.call_args)


def test_direct_only_rejects_transfer_and_external_redirects():
    def send(request, **kwargs):
        if request.url == LINK:
            return _response(b"", 412)
        return _serve(request, **kwargs)

    client = quark.Quark({"__puus": "local"})
    with patch.object(requests.adapters.HTTPAdapter, "send", side_effect=send), \
            patch.object(client, "mkdir", side_effect=AssertionError):
        try:
            client.fetch_code_zip(SHARE, _quiet, direct_only=True)
        except quark.DirectUnavailable:
            pass
        else:
            raise AssertionError("仅直下模式不应转存")

    redirect = _response(b"", 302)
    redirect.headers["Location"] = "https://quark.cn.example.org/other?private"
    with patch.object(client.s, "get", return_value=redirect) as get:
        try:
            client._read_link([{"download_url": LINK}], _quiet)
        except quark.QuarkError as exc:
            assert "private" not in str(exc)
        else:
            raise AssertionError("不应访问第三方域名")
        get.assert_called_once()


def test_invalid_or_oversized_download_never_reaches_extractor():
    client = quark.Quark()
    for content in (b"", b"not an archive", b"<html>verify</html>", b"PK\x03\x04" * 50):
        with patch.object(client.s, "get", return_value=_response(content)), \
                patch.object(quark, "MAX_ARCHIVE_BYTES", 128):
            try:
                client._read_link([{"download_url": LINK}], _quiet)
            except quark.QuarkError as exc:
                assert "private" not in str(exc)
                if content.startswith(b"<"):
                    assert isinstance(exc, quark.QuarkChallenge)
            else:
                raise AssertionError("异常响应应在解包前被拒绝")


def test_download_timeout_does_not_log_signed_url_or_trigger_login():
    def send(request, **kwargs):
        if request.url == LINK:
            raise requests.Timeout(LINK)
        return _serve(request, **kwargs)

    with patch.object(requests.adapters.HTTPAdapter, "send", side_effect=send), \
            patch.object(download, "login", side_effect=AssertionError):
        try:
            download.fetch_archive(SHARE, "", {}, _quiet, confirm_login=lambda _: True)
        except quark.QuarkError as exc:
            assert "private" not in str(exc) and "Timeout" in str(exc)
        else:
            raise AssertionError("超时应中止")


def test_zip_filename_and_no_code_without_writing_temp_files():
    with patch.object(tempfile, "TemporaryDirectory", side_effect=AssertionError):
        for name, expected in (("../测试-001122.txt", "001122"), ("empty.txt", None)):
            buf = io.BytesIO()
            with zipfile.ZipFile(buf, "w") as archive:
                archive.writestr(name, b"example")
            info = code_extract.extract_codes(NAME, buf.getvalue(), _quiet)
            assert code_extract.pick_code(info) == expected
        bad = code_extract.extract_codes(NAME, b"PKbroken", _quiet)
        assert not code_extract.pick_code(bad)


def test_truncated_archive_is_rejected():
    client = quark.Quark()
    with patch.object(client.s, "get", return_value=_response(_archive())):
        try:
            client._read_link([{"download_url": LINK}], _quiet, 1)
        except quark.QuarkError as exc:
            assert "不一致" in str(exc)
        else:
            raise AssertionError("大小与分享不符时不应接受")


def test_main_dry_run_uses_internal_download_and_skips_submission():
    from src import gui, main

    args = gui.build_core_args()
    args.dry_run = True
    logs = []
    snap = {"gate_visible": True, "qr": {"w": 100, "h": 100}}
    with tempfile.TemporaryDirectory() as base, \
            patch.object(main, "_base_dir", return_value=base), \
            patch.object(main, "log", side_effect=logs.append), \
            patch.object(main.locate, "find", return_value=("keysteam.exe", "config")), \
            patch.object(main.app, "ensure_window", return_value=1), \
            patch.object(main.app, "bring_to_front"), \
            patch.object(main.app, "wait_for_gate", return_value=snap), \
            patch.object(main.ui, "snapshot", return_value=snap), \
            patch.object(main.ui, "reload_qr", return_value=False), \
            patch.object(main.qr, "grab_qr_from_element", return_value=(SHARE, {})), \
            patch.object(main.resolver, "resolve", return_value=SHARE), \
            patch.object(main.app, "fill_and_submit", side_effect=AssertionError), \
            patch.object(download, "login", side_effect=AssertionError), \
            patch.object(requests.adapters.HTTPAdapter, "send", side_effect=_serve):
        assert main.run(args) == 0
        assert not (Path(base) / "cookies.json").exists()
    assert "[提取] 验证码 = 012345" in logs
    assert all("private" not in line and SHARE not in line for line in logs)
