"""Switch the NENEXU residential override through the local Mihomo controller."""

import contextlib
import ctypes
from ctypes import wintypes
import http.client
import json
import os
from pathlib import Path
import re
import sys
import time
from urllib.parse import quote


MODE = "NENEXU-Quota-Mode"
OVERRIDE = "NENEXU-Residential-Mode"
ROUTE = "NENEXU-Quota-Residential"
REMATCH = "nenexu-quota"
PASS = "PASS"
RESIDENTIAL_GROUPS = {"ATT-Residential", "🇺🇸 AI 纯净住宅 (200G专供)"}
MAX_CONNECTIONS_TO_CLOSE = 256
MAX_CONTROLLER_RESPONSE = 8 * 1024 * 1024


def read_setting(path, key):
    match = re.search(rf"^{re.escape(key)}:[ \t]*(.*)$", path.read_text(encoding="utf-8-sig"), re.M)
    return match.group(1).strip().strip("'\"") if match else ""


def local_controller():
    appdata = Path(os.environ["APPDATA"])
    verge = appdata / "io.github.clash-verge-rev.clash-verge-rev"
    paths = (verge / "clash-verge.yaml", verge / "config.yaml",
             appdata / "mihomo-party" / "work" / "config.yaml")
    for path in paths:
        if not path.is_file():
            continue
        pipe = read_setting(path, "external-controller-pipe")
        secret = read_setting(path, "secret")
        if pipe.startswith("\\\\.\\pipe\\"):
            active_pipes = set(os.listdir("//./pipe"))
            pipe_name = pipe.split("\\")[-1]
            production = pipe_name.replace("verge-mihomo-sidecar-release-", "verge-mihomo-production-", 1)
            for name in (pipe_name, production):
                if name in active_pipes:
                    selected = "\\\\.\\pipe\\" + name
                    return lambda method, endpoint, body=None: pipe_request(selected, secret, method, endpoint, body)
            raise OSError("Configured Mihomo pipe is offline")
        address = read_setting(path, "external-controller")
        match = re.fullmatch(r"(?:127\.0\.0\.1|localhost|0\.0\.0\.0)?:([0-9]{1,5})", address)
        if match:
            port = int(match[1])
            if 1 <= port <= 65535:
                return lambda method, endpoint, body=None: http_request(port, secret, method, endpoint, body)
    raise OSError("Local Mihomo controller configuration not found")


def request_parts(secret, body):
    headers = {"Host": "localhost", "Connection": "close"}
    if secret:
        if "\r" in secret or "\n" in secret:
            raise ValueError("Invalid controller secret")
        headers["Authorization"] = "Bearer " + secret
    payload = json.dumps(body).encode("utf-8") if body is not None else None
    if payload is not None:
        headers["Content-Type"] = "application/json"
        headers["Content-Length"] = str(len(payload))
    return headers, payload


def decode_response(response):
    raw = response.read(MAX_CONTROLLER_RESPONSE + 1)
    if len(raw) > MAX_CONTROLLER_RESPONSE:
        raise ValueError("Mihomo response exceeded limit")
    return (json.loads(raw) if raw else {}), response.status


def http_request(port, secret, method, path, body):
    headers, payload = request_parts(secret, body)
    with contextlib.closing(http.client.HTTPConnection("127.0.0.1", port, timeout=2)) as conn:
        conn.request(method, path, payload, headers)
        with conn.getresponse() as response:
            return decode_response(response)


def pipe_request(pipe, secret, method, path, body):
    headers, payload = request_parts(secret, body)
    request = "\r\n".join([f"{method} {path} HTTP/1.1", *[f"{k}: {v}" for k, v in headers.items()], "", ""])
    with open(pipe, "r+b", buffering=0) as stream:
        stream.write(request.encode("ascii") + (payload or b""))
        # HTTPResponse handles content-length and chunked bodies on the same pipe.
        class PipeSocket:
            def makefile(self, mode):
                return stream

        with http.client.HTTPResponse(PipeSocket(), method=method) as response:
            response.begin()
            return decode_response(response)


def get(controller, path):
    payload, status = controller("GET", path)
    if status != 200 or not isinstance(payload, dict):
        raise OSError("Mihomo readback failed")
    return payload


def state(controller):
    proxies = get(controller, "/proxies").get("proxies", {})
    selector = proxies.get(MODE, {})
    route = proxies.get(ROUTE, {})
    targets = route.get("all", [])
    if (selector.get("type") != "Selector" or selector.get("all") != [PASS, OVERRIDE]
            or proxies.get(OVERRIDE, {}).get("type") != "Rematch" or route.get("type") != "Selector"
            or len(targets) != 1 or targets[0] not in RESIDENTIAL_GROUPS):
        raise ValueError("Residential override missing")
    target = targets[0]
    paid = proxies.get(target, {})
    members = paid.get("all", [])
    if (route.get("now") != target or paid.get("type") != "Fallback" or not members
            or any(proxies.get(member, {}).get("type", "") in
                   {"", "Direct", "Compatible", "Pass", "Reject", "Selector", "Fallback", "URLTest", "LoadBalance", "Rematch"}
                   for member in members)):
        raise ValueError("Residential override targets invalid")
    choice = selector.get("now")
    if choice not in {PASS, OVERRIDE}:
        raise ValueError("Residential override state unknown")
    rules = get(controller, "/rules").get("rules", [])
    matches = [index for index, rule in enumerate(rules)
               if rule.get("proxy") == MODE and rule.get("type") == "Match"
               and not (rule.get("extra") or {}).get("disabled")]
    if len(matches) != 1:
        raise ValueError("Residential override rule order invalid")
    configs = get(controller, "/configs")
    tun = configs.get("tun") or {}
    ready = configs.get("mode") == "rule" and tun.get("enable") and tun.get("auto-route")
    return choice, target, ready, rules[:matches[0]], configs.get("mixed-port")


def describe(choice, ready):
    if choice == PASS:
        message = "日常分流已启用" if ready else "200G 已退出，Clash 分流或 TUN 未开启"
        return {"ok": True, "mode": "daily", "can_enable": ready, "message": message}
    if choice == OVERRIDE and ready:
        return {"ok": True, "mode": "quota", "can_enable": False, "message": "200G 已接管公网 TCP，直到恢复日常分流"}
    return {"ok": False, "mode": "mixed", "can_enable": False, "message": "分流状态不一致，请点恢复日常分流"}


@contextlib.contextmanager
def switch_lock():
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.CreateMutexW.argtypes = (ctypes.c_void_p, wintypes.BOOL, wintypes.LPCWSTR)
    kernel.CreateMutexW.restype = wintypes.HANDLE
    kernel.CloseHandle.argtypes = (wintypes.HANDLE,)
    kernel.ReleaseMutex.argtypes = (wintypes.HANDLE,)
    handle = kernel.CreateMutexW(None, True, "Local\\NENEXU_QuotaRoute_Switch")
    if not handle:
        raise OSError("Could not open route switch lock")
    try:
        if ctypes.get_last_error() == 183:
            raise OSError("Another route switch already running")
        try:
            yield
        finally:
            kernel.ReleaseMutex(handle)
    finally:
        kernel.CloseHandle(handle)


def select(controller, choice):
    _, code = controller("PUT", "/proxies/" + MODE, {"name": choice})
    if code != 204:
        raise OSError("Mihomo rejected selector update")


def verify_paid_route(controller, port):
    if not isinstance(port, int) or not 1 <= port <= 65535:
        raise OSError("Clash proxy port unavailable")
    hostname = "www.cloudflare.com"
    with contextlib.closing(http.client.HTTPSConnection("127.0.0.1", port, timeout=6)) as connection:
        connection.set_tunnel(hostname, port=443)
        connection.connect()
        source_port = str(connection.sock.getsockname()[1])
        connections = get(controller, "/connections").get("connections") or []
        for flow in connections:
            meta = flow.get("metadata") or {}
            if (str(meta.get("sourcePort")) == source_port and meta.get("host") == hostname
                    and meta.get("rematchName") == REMATCH and ROUTE in (flow.get("chains") or [])):
                break
        else:
            raise OSError("Real connection did not take the residential override")
        connection.request("GET", "/cdn-cgi/trace", headers={"Host": hostname, "User-Agent": "Mozilla/5.0"})
        with connection.getresponse() as response:
            if response.status != 200 or b"\nip=" not in response.read(2048):
                raise OSError("Residential HTTPS probe failed")


def reconnect_affected(controller, protected, target, enabling):
    protected_keys = {(r["type"], r.get("payload", "")) for r in protected}
    connections = get(controller, "/connections").get("connections") or []
    affected = []
    for connection in connections:
        chains = connection.get("chains") or []
        meta = connection.get("metadata") or {}
        if meta.get("type") == "Inner" or meta.get("specialProxy"):
            continue
        if enabling:
            if ((connection.get("rule"), connection.get("rulePayload", "")) in protected_keys
                    or target in chains or ROUTE in chains):
                continue
        elif ROUTE not in chains:
            continue
        conn_id = connection.get("id", "")
        if re.fullmatch(r"[0-9a-fA-F-]{36}", conn_id):
            affected.append(conn_id)
    remaining = len(affected)
    deadline = time.monotonic() + 3
    for conn_id in affected[:MAX_CONNECTIONS_TO_CLOSE]:
        if time.monotonic() >= deadline:
            break
        _, code = controller("DELETE", "/connections/" + quote(conn_id, safe=""))
        if code in {204, 404}:
            remaining -= 1
    return remaining


def run(action, controller):
    if action == "status":
        choice, _, ready, _, _ = state(controller)
        return describe(choice, ready)
    with switch_lock():
        before, target, ready, protected, port = state(controller)
        enabling = action == "enable"
        if enabling and not ready:
            result = describe(before, ready)
            result.update(ok=False, message="请先开启 Clash 的规则分流和 TUN")
            return result
        after = OVERRIDE if enabling else PASS
        try:
            if before != after:
                select(controller, after)
            actual, target, ready, _, port = state(controller)
            if actual != after or (enabling and not ready):
                raise OSError("Selector verification failed")
            if enabling:
                verify_paid_route(controller, port)
        except (OSError, ValueError, http.client.HTTPException):
            try:
                select(controller, PASS)
                actual, _, ready, _, _ = state(controller)
                result = describe(actual, ready)
                message = ("200G 出口未获验证，已恢复日常分流" if enabling else "已恢复日常分流")
                if actual != PASS:
                    message = "切换未获确认，请点恢复日常分流"
                result.update(ok=False, message=message)
                return result
            except (OSError, ValueError, http.client.HTTPException):
                return {"ok": False, "mode": "mixed", "can_enable": False,
                        "message": "切换未获确认，请点恢复日常分流"}
        result = describe(actual, ready)
        try:
            remaining = reconnect_affected(controller, protected, target, enabling)
        except (OSError, ValueError, http.client.HTTPException):
            remaining = 1
        if remaining:
            result["message"] += "。部分旧连接需要重新连接"
        return result


def main():
    try:
        action = sys.argv[1]
        if action not in {"status", "enable", "disable"}:
            raise ValueError("Unknown action")
        result = run(action, local_controller())
    except (OSError, ValueError, KeyError, IndexError, http.client.HTTPException):
        result = {"ok": False, "mode": "unavailable", "can_enable": False,
                  "message": "暂时无法读取 200G 切换状态，请检查 Clash Verge 是否在线"}
    print(json.dumps(result, ensure_ascii=True))


if __name__ == "__main__":
    main()
