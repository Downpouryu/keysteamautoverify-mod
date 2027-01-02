# -*- coding: utf-8 -*-
"""夸克网盘（Quark Cloud Drive）客户端。

下载策略：用分享文件凭证向 file/download 换取直链。游客请求与账号请求隔离，
游客下载使用本次取链响应下发的 __pugs。服务端要求登录时由调用方提供登录态。
如需先转存，只写入本次创建的临时目录。

KeySteam 的分享结构（实测）：
    /s/xxxx
      └── 2026-11-27-0950/            <- 以日期时间命名的目录
            ├── 你们的支持是四季坚持下来的最大动力！...
            ├── KeySteam永久免费，如果是付费获得的本软件...
            ├── KeySteam_3.3.2_x64-setup.exe
            └── 2026-11-27 验证码.zip   <- 要的就是这个（约 759 B）

关于"每次都要拿到新文件"（重要）：
    验证码压缩包大约 **20 分钟** 就换一次内容，但**文件名不变**。
    老的实现是每次把压缩包转存到自己网盘根目录 —— 第二次转存时，
    根目录已经躺着上一次那份同名旧文件（旧码），转存任务于是命中
    "同名文件"，随后下载到的还是旧包 → 提交后提示"验证码失效"。

    直接下载无需写网盘。转存路径每次创建独立 run-* 子目录并在 finally 清理，
    历史残留只在显式执行 --clean-drive 时处理。
"""
from __future__ import annotations

import json
import re
import secrets
import time
from typing import Any, Optional
from urllib.parse import urljoin, urlsplit

import requests

BASE = "https://drive-pc.quark.cn/1/clouddrive"
COMMON = {"pr": "ucpro", "fr": "pc"}

DOWNLOAD_PARAMS = {"sys": "win32", "ve": "3.23.2"}
MAX_ARCHIVE_BYTES = 8 * 1024 * 1024  # 只处理小型验证码包
DEFAULT_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) quark-cloud-drive/2.5.20 Chrome/100.0.4896.160 "
    "Electron/18.3.5.12-a038f7b798 Safari/537.36 Channel/pckk_other_ch"
)


class QuarkError(RuntimeError):
    pass


class QuarkLoginRequired(QuarkError):
    """服务器要求登录或登录已失效。"""


class DirectUnavailable(QuarkError):
    """分享不支持直接下载，可在已登录的情况下改用转存。"""


class QuarkChallenge(QuarkError):
    """夸克风控（挑战页 / 需要人机验证）。

    单独成类，好在调用方区分处理：挑战类错误应当"刷新浏览器登录态后重试一次"，
    而不是直接判定 cookies 失效。
    """


# 挑战页特征：命中任意一个就当作风控
CHALLENGE_MARKERS = (
    "acw_sc__v2", "__jsl_clearance", "__jsl_",
    "captcha", "verify-container", "安全验证", "人机验证",
)


def _brief(data: Any, limit: int = 180) -> str:
    """把可能巨大的 JSON 压成一句人话 —— 只留 code / message。

    风控或接口异常时，服务端常回一整块 JSON（几十 KB），
    直接 str(data) 打给用户既没用也刷屏（这就是"返回一大串 json"的来源）。
    """
    if not isinstance(data, dict):
        return str(data)[:limit]
    parts = []
    for k in ("code", "errno", "status", "message", "msg", "error"):
        v = data.get(k)
        if isinstance(v, (str, int, float)) and str(v):
            parts.append(f"{k}={str(v)[:limit // 2]}")
    if not parts:
        parts.append(f"keys={list(data.keys())[:8]}")
    return " ".join(parts)[:limit]


# ----------------------------------------------------------------- 链接解析
def parse_share_url(url: str) -> tuple[str, str]:
    m = re.search(r"/(?:s|web/share)/([A-Za-z0-9]+)", url)
    if not m:
        raise QuarkError("分享链接格式不正确，请刷新二维码")
    pwd_id = m.group(1)
    m2 = re.search(r"[?&]pwd=([A-Za-z0-9]{1,8})", url)
    return pwd_id, (m2.group(1) if m2 else "")


# ------------------------------------------------------------------- cookies
def _normalize_cookies(raw: Any) -> dict:
    if isinstance(raw, str):
        out = {}
        for part in raw.split(";"):
            part = part.strip()
            if "=" in part:
                k, v = part.split("=", 1)
                out[k.strip()] = v.strip()
        return out

    if isinstance(raw, dict):
        if isinstance(raw.get("cookies"), (list, dict)):
            return _normalize_cookies(raw["cookies"])
        out = {}
        for k, v in raw.items():
            if isinstance(v, (str, int, float)):
                out[str(k)] = str(v)
            elif isinstance(v, dict) and "value" in v:
                out[str(k)] = str(v["value"])
        return out

    if isinstance(raw, list):
        out = {}
        for item in raw:
            if not isinstance(item, dict):
                continue
            name = item.get("name") or item.get("Name")
            value = item.get("value") or item.get("Value")
            if name is None:
                continue
            dom = str(item.get("domain") or item.get("Domain") or "")
            if dom and not any(x in dom for x in ("quark", "uc.cn", "ucweb")):
                continue
            out[str(name)] = str(value if value is not None else "")
        return out

    raise QuarkError(f"无法识别的 cookies 格式: {type(raw)}")


def load_cookies(path: str) -> dict:
    with open(path, "r", encoding="utf-8-sig") as f:
        raw = json.load(f)
    c = _normalize_cookies(raw)
    if not c:
        raise QuarkError(f"{path} 里没读到任何 cookie")
    # 夸克的登录态实际是双下划线命名（__kps / __puus / __uid）
    has_core = any(c.get(k) for k in ("__kps", "__puus", "__uid", "kps", "puus"))
    if not has_core:
        raise QuarkError(
            "cookies.json 里没有夸克登录凭据（需要 __kps / __puus 这类）。"
            "请使用 --login 重新登录夸克。")
    return c


# --------------------------------------------------------------------- 客户端
class Quark:
    def __init__(self, cookies: Optional[dict] = None, timeout: float = 30.0):
        self.s = requests.Session()
        self.s.headers.update({
            "User-Agent": DEFAULT_UA,
            "Referer": "https://pan.quark.cn/",
            "Origin": "https://pan.quark.cn",
            "Accept": "application/json, text/plain, */*",
        })
        self.reset_cookies(cookies)
        self.timeout = timeout

    # ---------- 底层 ----------
    def _req(self, method: str, path: str, *, params: Optional[dict] = None,
             body: Optional[dict] = None) -> dict:
        url = f"{BASE}{path}"
        q = dict(COMMON)
        if params:
            q.update(params)
        try:
            if method.upper() == "GET":
                r = self.s.get(url, params=q, timeout=self.timeout, allow_redirects=False)
            else:
                r = self.s.post(url, params=q, json=body or {},
                                timeout=self.timeout, allow_redirects=False)
        except requests.RequestException as e:
            raise QuarkError(f"夸克网络请求失败（{type(e).__name__}），请检查网络") from None

        if 300 <= r.status_code < 400:
            raise QuarkError("夸克接口发生重定向，请检查网络")
        txt = r.text or ""
        stripped = txt.lstrip()

        # 1) 风控 / 挑战页：可能是一整页 HTML，也可能只是带挑战标记的片段
        if stripped.startswith("<") or any(m in txt for m in CHALLENGE_MARKERS):
            raise QuarkChallenge(
                f"夸克触发风控（HTTP {r.status_code}，返回挑战页 / 人机验证）。"
                "需要先刷新浏览器里的登录态，再重试。")

        # 2) 不是 JSON（例如被网关换成纯文本）
        try:
            data = r.json()
        except Exception:
            raise QuarkError(
                f"响应不是 JSON（HTTP {r.status_code}），请稍后重试")

        # 3) 业务错误 —— 只报 code/message，绝不整块 JSON 打屏
        if not isinstance(data, dict):
            raise QuarkError("夸克接口响应格式异常")
        code = str(data.get("code") or 0)
        if r.status_code == 401 or code in {"31001", "401"}:
            raise QuarkLoginRequired("夸克要求登录或登录已过期，请登录后重试")
        if path == "/file/download" and body and "pwd_id" in body:
            if code == "23018" and not self.logged_in:
                raise QuarkLoginRequired("该文件超过夸克游客下载限制，需要登录")
            if code in {"23018", "21001", "14001", "403"} or r.status_code == 403:
                raise DirectUnavailable(f"分享无法直下（{_brief(data)}）")
        if (code not in {"0", "200"} or r.status_code >= 400
                or str(data.get("status", 200)) not in {"0", "200"}):
            raise QuarkError(f"夸克接口错误（HTTP {r.status_code}）：{_brief(data)}")

        if path == "/file/download":
            # 取链和下载可能分属不同主机。优先使用签发本次直链时更新的会话值。
            names = {"__puus", "__pus"} if self.logged_in else {"__pugs"}
            for cookie in r.cookies:
                if cookie.name in names and cookie.value:
                    self.s.cookies.set(cookie.name, cookie.value, domain=".quark.cn", secure=True)
        return data

    # ---------- 分享（匿名可用）----------
    def share_token(self, pwd_id: str, passcode: str = "") -> str:
        d = self._req("POST", "/share/sharepage/token",
                      body={"pwd_id": pwd_id, "passcode": passcode})
        st = (d.get("data") or {}).get("stoken")
        if not st:
            raise QuarkError(f"取 stoken 失败: {_brief(d)}")
        return st

    def share_detail(self, pwd_id: str, stoken: str,
                     pdir_fid: str = "0") -> list[dict]:
        d = self._req("GET", "/share/sharepage/detail", params={
            "pwd_id": pwd_id, "stoken": stoken, "pdir_fid": pdir_fid,
            "force": 0, "_page": 1, "_size": 100,
            "_fetch_banner": 0, "_fetch_share": 1, "_fetch_total": 1,
            "_sort": "file_type:asc,updated_at:desc",
        })
        return ((d.get("data") or {}).get("list")) or []

    # ---------- 转存（需登录）----------
    def save_share(self, pwd_id: str, stoken: str, fid: str, fid_token: str,
                   to_pdir_fid: str = "0") -> str:
        d = self._req("POST", "/share/sharepage/save",
                      params={"stoken": stoken},
                      body={
                          "fid_list": [fid],
                          "fid_token_list": [fid_token],
                          "to_pdir_fid": to_pdir_fid,
                          "pwd_id": pwd_id,
                          "stoken": stoken,
                          "pdir_fid": "0",
                          "scene": "link",
                      })
        tid = (d.get("data") or {}).get("task_id")
        if not tid:
            raise QuarkError(f"转存失败: {_brief(d)}")
        return tid

    def wait_task(self, task_id: str, timeout: float = 120.0,
                  interval: float = 1.2) -> dict:
        deadline = time.time() + timeout
        last = {}
        while time.time() < deadline:
            d = self._req("GET", "/task", params={"task_id": task_id,
                                                  "retry_index": 0})
            last = d.get("data") or {}
            st = last.get("status")
            if st == 2:
                return last
            if st == 3:
                raise QuarkError(f"任务失败: {_brief(last)}")
            time.sleep(interval)
        raise QuarkError(f"任务超时 {timeout}s: {_brief(last)}")

    # ---------- 自己的文件（需登录）----------
    def list_dir(self, pdir_fid: str = "0") -> list[dict]:
        d = self._req("GET", "/file/sort", params={
            "pdir_fid": pdir_fid, "_page": 1, "_size": 200,
            "_fetch_total": 1, "_sort": "file_type:asc,updated_at:desc",
        })
        return ((d.get("data") or {}).get("list")) or []

    def download_urls(self, fids: list[str]) -> list[dict]:
        d = self._req("POST", "/file/download", params=DOWNLOAD_PARAMS, body={"fids": fids})
        return d.get("data") or []

    # ---------- 目录 / 删除（需登录）----------
    def mkdir(self, name: str, pdir_fid: str = "0") -> str:
        """在自己网盘里建一个目录，返回它的 fid。"""
        d = self._req("POST", "/file", body={
            "pdir_fid": pdir_fid,
            "file_name": name,
            "dir_path": "",
            "dir_init_lock": False,
        })
        fid = (d.get("data") or {}).get("fid")
        if not fid:
            raise QuarkError(f"建目录失败: {_brief(d)}")
        return fid

    def ensure_folder(self, name: str, pdir_fid: str = "0") -> str:
        """目录存在就复用，不存在就建。"""
        for it in self.list_dir(pdir_fid):
            if it.get("dir") and it.get("file_name") == name:
                return it["fid"]
        return self.mkdir(name, pdir_fid)

    def delete_items(self, fids: list[str], log=print) -> bool:
        """删到回收站。目录会连同里面的文件一起删。

        真实接口的约束（实测两次踩坑）：
          * 字段名是 ``filelist``（不是 ``file_list``）
          * ``filelist`` 与 ``current_dir_fid`` **不能同时给**，
            只传 filelist 即可按 fid 删除。

        删除失败不让整个流程崩 —— 下一次运行会用新的随机目录名，
        旧残留不会再被撞到。
        """
        fids = [f for f in fids if f]
        if not fids:
            return True
        try:
            d = self._req("POST", "/file/delete", body={
                "action_type": 2,              # 2 = 删除
                "filelist": fids,
                "exclude_fids": [],
            })
        except QuarkError as e:
            log(f"[夸克] 清理失败（不影响本次取码）: {e}")
            return False
        tid = (d.get("data") or {}).get("task_id")
        if tid:
            try:
                self.wait_task(tid, timeout=60.0)
            except QuarkError as e:
                log(f"[夸克] 清理任务异常（不影响本次取码）: {e}")
                return False
        return True

    def _delete_tree(self, fid: str, log=print) -> bool:
        """删目录；直接删目录失败就先把里面的东西删掉再删目录。"""
        if self.delete_items([fid], log):
            return True
        try:
            kids = [it["fid"] for it in self.list_dir(fid)]
        except QuarkError:
            kids = []
        if kids and self.delete_items(kids, log):
            return self.delete_items([fid], log)
        return False

    def clear_legacy_code_files(self, log=print) -> int:
        """清掉旧版本留在根目录的验证码压缩包（同名撞车就是它造成的）。"""
        doomed: list[str] = []
        try:
            items = self.list_dir("0")
        except QuarkError as e:
            log(f"[夸克] 跳过旧文件清理: {e}")
            return 0
        for it in items:
            if it.get("dir"):
                continue
            name = it.get("file_name", "")
            low = name.lower()
            if not low.endswith((".zip", ".rar", ".7z")):
                continue
            if "验证码" in name or re.search(r"\bcode\b", low):
                doomed.append(it["fid"])
                log(f"[夸克] 清理旧验证码包: {name}")
        if not doomed:
            return 0
        if self.delete_items(doomed, log):
            log(f"[夸克] 已删除 {len(doomed)} 个旧验证码包")
            return len(doomed)
        return 0

    # ---------- 高层：找到验证码 zip ----------
    @staticmethod
    def _pick_code_zip(items: list[dict]) -> Optional[dict]:
        zips = [it for it in items
                if not it.get("dir")
                and it.get("file_name", "").lower().endswith((".zip", ".rar", ".7z"))]
        if not zips:
            return None
        # 优先文件名里带"验证码"的
        for z in zips:
            if "验证码" in z.get("file_name", ""):
                return z
        return zips[0]

    def find_code_zip(self, share_url: str, log=print) -> dict:
        """在分享里定位到验证码压缩包，返回 {fid, token, name, pwd_id, stoken}。"""
        pwd_id, passcode = parse_share_url(share_url)
        log("[夸克] 正在读取分享目录…")
        stoken = self.share_token(pwd_id, passcode)
        log("[夸克] stoken 已获取（此步无需登录）")

        root = self.share_detail(pwd_id, stoken, "0")
        log(f"[夸克] 根目录 {len(root)} 项")

        # 直接命中
        hit = self._pick_code_zip(root)
        if hit:
            return self._pack(hit, pwd_id, stoken)

        # 进子目录找（通常是日期目录）
        for it in root:
            if not it.get("dir"):
                continue
            sub = self.share_detail(pwd_id, stoken, it["fid"])
            log(f"[夸克] 进入目录 {it.get('file_name')}：{len(sub)} 项")
            hit = self._pick_code_zip(sub)
            if hit:
                return self._pack(hit, pwd_id, stoken)

        raise QuarkError("分享里找不到验证码压缩包（.zip/.rar/.7z）")

    @staticmethod
    def _pack(item: dict, pwd_id: str, stoken: str) -> dict:
        return {
            "fid": item["fid"],
            "token": item.get("share_fid_token") or item.get("fid_token", ""),
            "name": item.get("file_name", ""),
            "size": item.get("size", 0),
            "pwd_id": pwd_id,
            "stoken": stoken,
        }

    # ---------- cookie 热替换 ----------
    def reset_cookies(self, cookies: dict | None) -> None:
        """换成新的登录态（风控恢复后重试用）。"""
        self.s.cookies.clear()
        for k, v in (cookies or {}).items():
            self.s.cookies.set(k, v, domain=".quark.cn", secure=True)
            self.s.cookies.set(k, v, domain=".uc.cn", secure=True)
        self.logged_in = bool(cookies)

    def fetch_code_zip(self, share_url: str, log=print, *,
                       base_folder: str = "KeySteam验证码",
                       cleanup: bool = True,
                       keep_copy: bool = False,
                       direct_only: bool = False,
                       on_challenge=None) -> tuple[str, bytes]:
        """下载分享包，风控交由调用方确认后最多刷新一次。"""
        try:
            return self._fetch_code_zip_once(
                share_url, log, base_folder=base_folder,
                cleanup=cleanup, keep_copy=keep_copy, direct_only=direct_only)
        except QuarkChallenge as e:
            if on_challenge is None:
                raise
            log(f"[夸克] 触发风控：{e}")
            fresh = on_challenge()
            if not fresh:
                raise
            self.reset_cookies(fresh)
            log(f"[夸克] 已换用新登录态（{len(fresh)} 个 cookie），重试")
            return self._fetch_code_zip_once(
                share_url, log, base_folder=base_folder,
                cleanup=cleanup, keep_copy=keep_copy, direct_only=direct_only)

    def _fetch_code_zip_once(self, share_url: str, log=print, *,
                             base_folder: str = "KeySteam验证码",
                             cleanup: bool = True,
                             keep_copy: bool = False,
                             direct_only: bool = False) -> tuple[str, bytes]:
        info = self.find_code_zip(share_url, log)
        log(f"[夸克] 目标: {info['name']} ({info['size']} B)")
        try:
            size = int(info["size"] or 0)
        except (TypeError, ValueError):
            raise QuarkError("分享文件大小无效，请刷新后重试") from None
        if size > MAX_ARCHIVE_BYTES:
            raise QuarkError("验证码包超过 8 MiB，请检查分享内容")

        if direct_only or (cleanup and not keep_copy):
            try:
                return self._direct_download(info, log)
            except DirectUnavailable as exc:
                if not self.logged_in:
                    raise QuarkLoginRequired("该分享不支持游客直下，请登录夸克") from exc
                if direct_only:
                    raise
                log("[夸克] 分享无法直下，改用临时目录转存")

        if not self.logged_in:
            raise QuarkLoginRequired("转存需要登录夸克")
        base_folder = base_folder or "KeySteam验证码"
        parent = self.ensure_folder(base_folder)
        run_name = time.strftime("run-%Y%m%d-%H%M%S-") + secrets.token_hex(3)
        run_dir = self.mkdir(run_name, parent)
        try:
            log(f"[夸克] 本次转存目录: {base_folder}/{run_name}")
            tid = self.save_share(info["pwd_id"], info["stoken"],
                                  info["fid"], info["token"], to_pdir_fid=run_dir)
            self.wait_task(tid)
            target = self._locate_saved(info, run_dir, log)
            return self._download(target, log)
        finally:
            if cleanup and not keep_copy and self._delete_tree(run_dir, log):
                log("[夸克] 本次临时目录已删除")

    def _direct_download(self, info: dict, log) -> tuple[str, bytes]:
        if not info["token"]:
            raise DirectUnavailable("分享文件缺少下载凭证")
        mode = "账号" if self.logged_in else "游客"
        log(f"[夸克] 正在{mode}直下，无需转存…")
        result = self._req("POST", "/file/download", params=DOWNLOAD_PARAMS, body={
            "pwd_id": info["pwd_id"], "stoken": info["stoken"],
            "fids": [info["fid"]], "fids_token": [info["token"]],
            "speedup_session": "", "token": "",
        })
        links = result.get("data")
        if not links:
            raise DirectUnavailable("分享没有返回直链")
        return info["name"], self._read_link(links, log, info["size"])

    # ---------- 内部小工具 ----------
    def _locate_saved(self, info: dict, pdir_fid: str, log=print) -> dict:
        """在转存目标目录里找到刚存进去的那个包。"""
        name = info.get("name")
        fallback: list[dict] = []
        for _ in range(12):
            try:
                items = [f for f in self.list_dir(pdir_fid) if not f.get("dir")]
            except (QuarkLoginRequired, QuarkChallenge):
                raise
            except QuarkError:
                items = []
            for f in items:
                if name and f.get("file_name") == name:
                    return f
            if items:
                fallback = items
            time.sleep(1.0)

        zips = [f for f in fallback
                if f.get("file_name", "").lower().endswith((".zip", ".rar", ".7z"))]
        if zips:
            zips.sort(key=lambda x: int(x.get("updated_at") or x.get("ctime") or 0),
                      reverse=True)
            log(f"[夸克] 文件名没对上，改用目录里最新的包: {zips[0].get('file_name')}")
            return zips[0]
        raise QuarkError("转存后在自己的网盘里找不到该文件")

    def _download(self, target: dict, log=print) -> tuple[str, bytes]:
        urls = self.download_urls([target["fid"]])
        return target.get("file_name") or "code.zip", self._read_link(urls, log, target.get("size"))

    def _read_link(self, links: list[dict], log, expected_size=None) -> bytes:
        """保持签发的 URL 不变，限制跳转域名和流式读取大小。"""
        if not isinstance(links, list) or not links or not isinstance(links[0], dict):
            raise QuarkError("夸克未返回有效下载地址")
        url = links[0].get("download_url")
        if not isinstance(url, str) or not url:
            raise DirectUnavailable("下载地址为空")
        log("[夸克] 开始内置下载…")
        try:
            for _ in range(4):
                parsed = urlsplit(url)
                if (parsed.scheme != "https" or parsed.username is not None
                        or not (parsed.hostname or "").endswith((".quark.cn", ".uc.cn"))):
                    raise QuarkError("下载地址不属于夸克，请刷新分享后重试")
                with self.s.get(url, timeout=self.timeout, stream=True,
                                allow_redirects=False) as resp:
                    if resp.is_redirect:
                        url = urljoin(url, resp.headers["Location"])
                        continue
                    if resp.status_code in (401, 403, 412):
                        raise DirectUnavailable(f"夸克未授权此直链（HTTP {resp.status_code}）")
                    if resp.status_code != 200:
                        raise QuarkError(f"夸克下载失败（HTTP {resp.status_code}）")
                    data = bytearray()
                    for chunk in resp.iter_content(65536):
                        if len(data) + len(chunk) > MAX_ARCHIVE_BYTES:
                            raise QuarkError("下载内容超过 8 MiB，已停止")
                        data.extend(chunk)
                    break
            else:
                raise QuarkError("下载地址重定向次数过多")
        except (requests.RequestException, ValueError) as exc:
            raise QuarkError(f"下载失败（{type(exc).__name__}），请检查网络后重试") from None

        if data[:256].lstrip().startswith(b"<"):
            raise QuarkChallenge("夸克下载返回验证页面，请完成验证后重试")
        if not data.startswith((b"PK\x03\x04", b"Rar!\x1a\x07", b"7z\xbc\xaf\x27\x1c")):
            raise QuarkError("下载内容不是有效的验证码压缩包")
        if str(expected_size).isdigit() and int(expected_size) > 0 and len(data) != int(expected_size):
            raise QuarkError("下载大小与分享文件不一致，请重试")
        log(f"[夸克] 下载完成 {len(data)} B")
        return bytes(data)

    def _sweep_runs(self, base_folder: str, keep_fid: Optional[str],
                    log=print) -> int:
        """清掉上次崩溃/中断留下的 run-* 临时目录。"""
        try:
            parent = self.ensure_folder(base_folder)
            items = self.list_dir(parent)
        except QuarkError:
            return 0
        doomed = [it["fid"] for it in items
                  if it.get("dir")
                  and str(it.get("file_name", "")).startswith("run-")
                  and it.get("fid") != keep_fid]
        if doomed and self.delete_items(doomed, log):
            log(f"[夸克] 清掉 {len(doomed)} 个历史临时目录")
            return len(doomed)
        return 0
