"""账号体系：离线登录、authlib 外置登录、微软正版登录（设备码流程）。"""
from __future__ import annotations

import hashlib
import json
import random
import string
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid

USER_AGENT = "MCLauncher/1.0 (Tk)"
DEFAULT_MS_CLIENT_ID = "00000000402b5328"


class AuthError(Exception):
    pass


# ---------------------------------------------------------------- HTTP

def _request(url: str, data=None, headers: dict | None = None, method: str | None = None,
             timeout: int = 25, form: bool = False) -> dict:
    body = None
    hdrs = {"User-Agent": USER_AGENT, "Accept": "application/json"}
    if headers:
        hdrs.update(headers)
    if data is not None:
        if form:
            body = urllib.parse.urlencode(data).encode()
            hdrs["Content-Type"] = "application/x-www-form-urlencoded"
        else:
            body = json.dumps(data).encode()
            hdrs["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=body, headers=hdrs, method=method or ("POST" if body else "GET"))
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8", "replace")
            return json.loads(raw) if raw.strip() else {}
    except urllib.error.HTTPError as e:
        raw = ""
        try:
            raw = e.read().decode("utf-8", "replace")
        except Exception:
            pass
        raise AuthError(f"HTTP {e.code}：{_short(raw) or e.reason}") from None
    except urllib.error.URLError as e:
        raise AuthError(f"网络不可达（{e.reason}），请检查网络或代理设置") from None
    except (ValueError, TimeoutError, OSError) as e:
        raise AuthError(f"请求失败：{e}") from None


def _short(text: str, limit: int = 160) -> str:
    try:
        obj = json.loads(text)
        for key in ("errorMessage", "message", "error_description", "error"):
            if isinstance(obj, dict) and obj.get(key):
                return str(obj[key])[:limit]
    except ValueError:
        pass
    return text.strip()[:limit]


# ---------------------------------------------------------------- 离线

def offline_uuid(name: str) -> str:
    """与 Java 端 UUID.nameUUIDFromBytes("OfflinePlayer:"+name) 一致。"""
    digest = hashlib.md5(("OfflinePlayer:" + name).encode("utf-8")).digest()
    b = bytearray(digest)
    b[6] = (b[6] & 0x0F) | 0x30
    b[8] = (b[8] & 0x3F) | 0x80
    return str(uuid.UUID(bytes=bytes(b)))


def make_offline(name: str) -> dict:
    name = (name or "").strip()
    if not name:
        raise AuthError("用户名不能为空")
    if len(name) > 16:
        raise AuthError("用户名最长 16 个字符")
    return {
        "type": "offline",
        "name": name,
        "uuid": offline_uuid(name),
        "access_token": "0",
    }


# ---------------------------------------------------------------- authlib 外置登录

def _api_base(api: str) -> str:
    api = (api or "").strip().rstrip("/")
    if not api:
        raise AuthError("请填写验证服务器地址，例如 https://example.com/api/yggdrasil")
    if not api.startswith(("http://", "https://")):
        api = "https://" + api
    return api


def _new_client_token() -> str:
    return "".join(random.choice(string.ascii_letters + string.digits) for _ in range(32))


def authlib_login(api: str, username: str, password: str) -> dict:
    api = _api_base(api)
    client_token = _new_client_token()
    payload = {
        "username": username,
        "password": password,
        "clientToken": client_token,
        "agent": {"name": "Minecraft", "version": 1},
        "requestUser": False,
    }
    data = _request(api + "/authserver/authenticate", payload, timeout=20)
    token = data.get("accessToken")
    profile = data.get("selectedProfile") or {}
    if not token:
        raise AuthError("服务器未返回 accessToken，请确认地址是 authlib 兼容的验证服务器")
    return {
        "type": "authlib",
        "name": profile.get("name") or username,
        "uuid": profile.get("id") or "",
        "access_token": token,
        "client_token": client_token,
        "api": api,
        "user_id": str(data.get("user") or ""),
        "server_name": "",
    }


def authlib_refresh(account: dict) -> dict:
    api = _api_base(account.get("api", ""))
    payload = {
        "accessToken": account.get("access_token", ""),
        "clientToken": account.get("client_token", ""),
    }
    data = _request(api + "/authserver/refresh", payload, timeout=20)
    token = data.get("accessToken")
    if not token:
        raise AuthError("refreshToken 失败，请重新登录外置账号")
    profile = data.get("selectedProfile") or {}
    account = dict(account)
    account["access_token"] = token
    if profile.get("name"):
        account["name"] = profile["name"]
    if profile.get("id"):
        account["uuid"] = profile["id"]
    return account


def authlib_check(account: dict) -> bool:
    """校验 token 是否仍然有效：authlib 的 validate 成功返回 204 空响应。"""
    try:
        api = _api_base(account.get("api", ""))
    except AuthError:
        return False
    payload = json.dumps({
        "accessToken": account.get("access_token", ""),
        "clientToken": account.get("client_token", ""),
    }).encode()
    req = urllib.request.Request(
        api + "/authserver/validate", data=payload, method="POST",
        headers={"Content-Type": "application/json", "User-Agent": USER_AGENT},
    )
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            return 200 <= getattr(resp, "status", 200) < 300
    except (urllib.error.HTTPError, urllib.error.URLError, OSError):
        return False


# ---------------------------------------------------------------- 微软正版

# 微软 2026 年下线了老的 00000000402b5328（Minecraft Launcher 的 Live 应用），
# 直接拿它申请设备码会得到 AADSTS700016。这里退而用几个公开的、个人账户可用的
# 客户端 ID，逐个试，谁能发出设备码就用谁；用户在设置里填了自己的 ID 会优先用。
FALLBACK_MS_CLIENT_IDS = (
    "d3590ed6-52b3-4102-aeff-aad2292ab01c",   # Office 公共客户端
    "14d82eec-204b-4c2f-b7e8-296a70dab67e",   # Microsoft Graph CLI
)


def msa_device_code(client_id: str = DEFAULT_MS_CLIENT_ID) -> dict:
    return _request(
        "https://login.microsoftonline.com/consumers/oauth2/v2.0/devicecode",
        {"client_id": client_id, "scope": "XboxLive.signin offline_access"},
        timeout=20, form=True,
    )


def msa_device_code_any(client_id: str = "") -> tuple[str, dict]:
    """申请设备码；内置 ID 被微软拒了就自动换下一个，返回 (实际用的 id, 设备码信息)。"""
    order = [client_id] if client_id else []
    for cid in (DEFAULT_MS_CLIENT_ID,) + FALLBACK_MS_CLIENT_IDS:
        if cid and cid not in order:
            order.append(cid)
    errors = []
    for cid in order:
        try:
            return cid, msa_device_code(cid)
        except AuthError as exc:
            msg = str(exc)
            if "700016" in msg or "not found in the directory" in msg:
                errors.append(f"{cid[:18]}… 已被微软停用")
            else:
                errors.append(f"{cid[:18]}… {msg[:50]}")
    raise AuthError("微软拒绝了所有内置应用 ID（可到「设置 → 其他 → 微软登录 client_id」"
                    "填自己的 Azure 应用 ID）：" + "；".join(errors[:2]))


def msa_poll(client_id: str, device_code: str, interval: int = 5, expires_in: int = 900,
             cancel_check=None, log=None) -> dict:
    deadline = time.time() + min(expires_in, 1200)
    wait = max(2, int(interval))
    while time.time() < deadline:
        if cancel_check and cancel_check():
            raise AuthError("已取消登录")
        time.sleep(wait)
        try:
            data = _request(
                "https://login.microsoftonline.com/consumers/oauth2/v2.0/token",
                {
                    "grant_type": "urn:ietf:params:oauth:grant-type:device_code",
                    "client_id": client_id,
                    "device_code": device_code,
                },
                timeout=20, form=True,
            )
            if data.get("access_token"):
                return data
            raise AuthError("授权未完成")
        except AuthError as e:
            msg = str(e)
            if "authorization_pending" in msg or "slow_down" in msg or "未完成" in msg:
                if "slow_down" in msg:
                    wait += 5
                continue
            if "authorization_declined" in msg:
                raise AuthError("你在浏览器里拒绝了授权") from None
            if "expired_token" in msg or "code_expired" in msg:
                raise AuthError("设备码已过期，请重新登录") from None
            if log:
                log(f"等待授权…（{msg}）")
            time.sleep(2)
            continue
    raise AuthError("等待授权超时，请重新登录")


def msa_authenticate_xbox(ms_access_token: str) -> tuple[str, str]:
    """微软 token -> Xbox Live -> XSTS，返回 (xsts_token, userhash)。"""
    xbl = _request(
        "https://user.auth.xboxlive.com/user/authenticate",
        {
            "Properties": {
                "AuthMethod": "RPS",
                "SiteName": "user.auth.xboxlive.com",
                "RpsTicket": "d=" + ms_access_token,
            },
            "RelyingParty": "http://auth.xboxlive.com",
            "TokenType": "JWT",
        },
        timeout=25,
    )
    xbl_token = (xbl or {}).get("Token")
    if not xbl_token:
        raise AuthError("Xbox Live 验证失败，请确认账号已开通 Xbox 档案")
    try:
        xsts = _request(
            "https://xsts.auth.xboxlive.com/xsts/authorize",
            {
                "Properties": {"SandboxId": "RETAIL", "UserTokens": [xbl_token]},
                "RelyingParty": "rp://api.minecraftservices.com/",
                "TokenType": "JWT",
            },
            timeout=25,
        )
    except AuthError as e:
        msg = str(e)
        if "2148916233" in msg:
            raise AuthError("该微软账号没有 Xbox 档案，请先在 xbox.com 创建档案") from None
        if "2148916235" in msg:
            raise AuthError("该账号所在地区不支持 Xbox Live") from None
        if "2148916236" in msg or "2148916237" in msg:
            raise AuthError("该账号需要完成成人验证（韩国地区）") from None
        if "2148916238" in msg:
            raise AuthError("未成年账号需要先加入家庭组") from None
        raise
    token = (xsts or {}).get("Token")
    uhs = ""
    claims = ((xsts or {}).get("DisplayClaims") or {}).get("xui") or [{}]
    if claims and isinstance(claims[0], dict):
        uhs = claims[0].get("uhs", "")
    if not token:
        raise AuthError("XSTS 验证失败")
    return token, uhs


def xbox_profile(xsts_token: str, uhs: str) -> dict:
    """用 XSTS 令牌读 Xbox 档案（Gamertag / Xuid），基岩版登录用。"""
    data = _request(
        "https://profile.xboxlive.com/users/me/profile/settings"
        "?settings=Gamertag,Xuid,ModernGamertag",
        headers={
            "Authorization": f"XBL3.0 x={uhs};{xsts_token}",
            "x-xbl-contract-version": "2",
            "Accept": "application/json",
        },
        timeout=20,
    )
    users = (data or {}).get("profileUsers") or []
    out = {"gamertag": "", "xuid": "", "modern": ""}
    if users and isinstance(users[0], dict):
        for item in users[0].get("settings") or []:
            sid = str(item.get("id") or "").lower()
            val = str(item.get("value") or "")
            if sid == "gamertag":
                out["gamertag"] = val
            elif sid == "xuid":
                out["xuid"] = val
            elif sid == "moderngamertag":
                out["modern"] = val
    if not out["gamertag"]:
        raise AuthError("读取 Xbox 档案失败")
    return out


def msa_login_minecraft(xsts_token: str, uhs: str) -> dict:
    data = _request(
        "https://api.minecraftservices.com/authentication/login_with_xbox",
        {"identityToken": f"XBL3.0 x={uhs};{xsts_token}"},
        timeout=25,
    )
    token = data.get("access_token")
    if not token:
        raise AuthError("获取 Minecraft 访问令牌失败")
    return data


def msa_profile(mc_access_token: str) -> dict:
    try:
        data = _request(
            "https://api.minecraftservices.com/minecraft/profile",
            headers={"Authorization": "Bearer " + mc_access_token},
            timeout=20,
        )
    except AuthError as e:
        if "404" in str(e):
            raise AuthError("该账号未拥有 Minecraft Java 版（未购买或未迁移）") from None
        raise
    if not data.get("id"):
        raise AuthError("获取正版档案失败，请稍后重试")
    return data


def msa_full_login(ms_token_resp: dict, client_id: str, log=None) -> dict:
    """从 token 响应一路走到正版档案，返回账号记录。"""
    if log:
        log("正在验证 Xbox Live…")
    xsts_token, uhs = msa_authenticate_xbox(ms_token_resp["access_token"])
    if log:
        log("正在获取 Minecraft 令牌…")
    mc = msa_login_minecraft(xsts_token, uhs)
    if log:
        log("正在读取正版档案…")
    profile = msa_profile(mc["access_token"])
    return {
        "type": "msa",
        "name": profile.get("name", "Player"),
        "uuid": profile.get("id", ""),
        "access_token": mc["access_token"],
        "ms_refresh_token": ms_token_resp.get("refresh_token", ""),
        "expires_at": int(time.time()) + int(mc.get("expires_in", 86400)) - 60,
        "client_id": client_id,
        "skins": profile.get("skins", []),
    }


def msa_refresh_account(account: dict, log=None) -> dict:
    client_id = account.get("client_id") or DEFAULT_MS_CLIENT_ID
    rt = account.get("ms_refresh_token")
    if not rt:
        raise AuthError("缺少微软刷新令牌，请重新登录正版账号")
    if log:
        log("微软令牌已过期，正在刷新…")
    resp = _request(
        "https://login.microsoftonline.com/consumers/oauth2/v2.0/token",
        {
            "grant_type": "refresh_token",
            "client_id": client_id,
            "refresh_token": rt,
            "scope": "XboxLive.signin offline_access",
        },
        timeout=25, form=True,
    )
    new = msa_full_login(resp, client_id, log)
    new["ms_refresh_token"] = resp.get("refresh_token") or rt
    return new


def resolve_account(account: dict, log=None) -> dict:
    """启动前把账号记录解析成可用的运行时身份。"""
    kind = account.get("type", "offline")
    if kind == "offline":
        return {
            "name": account.get("name") or "Player",
            "uuid": account.get("uuid") or offline_uuid(account.get("name") or "Player"),
            "access_token": "0",
            "user_type": "legacy",
        }
    if kind == "authlib":
        token = account.get("access_token")
        if not token:
            raise AuthError("外置账号缺少令牌，请重新登录")
        if not authlib_check(account):
            if log:
                log("外置登录令牌失效，正在刷新…")
            account = authlib_refresh(account)
        return {
            "name": account.get("name", "Player"),
            "uuid": account.get("uuid", ""),
            "access_token": account.get("access_token", ""),
            "user_type": "mojang",
        }
    if kind == "msa":
        if not account.get("access_token") or int(account.get("expires_at", 0)) <= time.time():
            account = msa_refresh_account(account, log)
        return {
            "name": account.get("name", "Player"),
            "uuid": account.get("uuid", ""),
            "access_token": account.get("access_token", ""),
            "user_type": "msa",
        }
    raise AuthError(f"未知账号类型：{kind}")
