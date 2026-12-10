"""Stand-in for the Timeweb Cloud, VDSina and inferno.name APIs the roles call.

Serves only the endpoints and response fields the roles read. State lives in memory:
POST /_fake/seed replaces it, GET /_fake/state returns it with the request log.
"""

import copy
import json
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import parse_qs, urlsplit

PORT = 8080
STATE = {}
LOG = []


class ApiError(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status
        self.message = message


def next_id(provider):
    STATE[provider]["last_id"] += 1
    return STATE[provider]["last_id"]


def next_ip(provider):
    ips = STATE[provider]["next_ips"]
    if not ips:
        raise ApiError(409, f"{provider}: seed has no next_ips left")
    return ips.pop(0)


def find(items, key, value):
    for item in items:
        if str(item[key]) == str(value):
            return item
    raise ApiError(404, f"{key} {value} not found")


def require(body, *keys):
    if not isinstance(body, dict):
        raise ApiError(400, "JSON object body required")
    missing = [k for k in keys if k not in body]
    if missing:
        raise ApiError(400, f"missing fields: {', '.join(missing)}")


def timeweb_server(server):
    return {
        "id": server["id"],
        "name": server["name"],
        "status": "on",
        "networks": [
            {"type": "public", "ips": [{"type": "ipv4", "ip": server["ip"], "is_main": True}]},
        ],
    }


def timeweb(method, parts, query, body, headers):
    tw = STATE["timeweb"]
    if headers.get("authorization") != f"Bearer {tw['token']}":
        raise ApiError(401, "invalid token")
    route = (method, *parts)
    if route == ("GET", "presets", "servers"):
        return 200, {"server_presets": tw["presets"]}
    if route == ("GET", "os", "servers"):
        return 200, {"servers_os": tw["os"]}
    if route == ("GET", "ssh-keys"):
        return 200, {"ssh_keys": tw["ssh_keys"]}
    if route == ("POST", "ssh-keys"):
        require(body, "body", "is_default", "name")
        key = {"id": next_id("timeweb"), "name": body["name"], "body": body["body"]}
        tw["ssh_keys"].append(key)
        return 201, {"ssh_key": key}
    if route == ("GET", "servers"):
        return 200, {"servers": [timeweb_server(s) for s in tw["servers"]]}
    if route == ("POST", "servers"):
        require(body, "name", "os_id", "preset_id", "ssh_keys_ids")
        server = {
            "id": next_id("timeweb"),
            "ip": next_ip("timeweb"),
            "name": body["name"],
            "os_id": body["os_id"],
            "preset_id": body["preset_id"],
            "ssh_keys_ids": body["ssh_keys_ids"],
        }
        tw["servers"].append(server)
        return 201, {"server": timeweb_server(server)}
    if len(parts) == 2 and parts[0] == "servers":
        server = find(tw["servers"], "id", parts[1])
        if method == "GET":
            return 200, {"server": timeweb_server(server)}
        if method == "DELETE":
            tw["servers"].remove(server)
            tw["deleted"].append(server["id"])
            return 204, None
    raise ApiError(404, "no such endpoint")


def vdsina_server(server):
    return {"id": server["id"], "name": server["name"], "status": "active", "ip": {"ip": server["ip"]}}


def ok(data):
    return {"status": "ok", "data": data}


def vdsina(method, parts, query, body, headers):
    vd = STATE["vdsina"]
    if headers.get("authorization") != vd["token"]:
        raise ApiError(401, "invalid token")
    route = (method, *parts)
    if route == ("GET", "datacenter"):
        return 200, ok(vd["datacenters"])
    if route == ("GET", "server-group"):
        return 200, ok(vd["groups"])
    if method == "GET" and len(parts) == 2 and parts[0] == "server-plan":
        return 200, ok(vd["plans"].get(parts[1], []))
    if route == ("GET", "template"):
        return 200, ok(vd["templates"])
    if route == ("GET", "ssh-key"):
        return 200, ok(vd["ssh_keys"])
    if route == ("POST", "ssh-key"):
        require(body, "data", "name")
        key = {"id": next_id("vdsina"), "name": body["name"], "data": body["data"]}
        vd["ssh_keys"].append(key)
        return 201, ok({"id": key["id"]})
    if route == ("GET", "server"):
        return 200, ok([vdsina_server(s) for s in vd["servers"]])
    if route == ("POST", "server"):
        require(body, "datacenter", "name", "server-plan", "ssh-key", "template")
        server = {
            "id": next_id("vdsina"),
            "ip": next_ip("vdsina"),
            "name": body["name"],
            "datacenter": body["datacenter"],
            "server-plan": body["server-plan"],
            "ssh-key": body["ssh-key"],
            "template": body["template"],
            "backup_schedule": True,
        }
        vd["servers"].append(server)
        return 202, ok({"id": server["id"]})
    if len(parts) == 2 and parts[0] == "server":
        server = find(vd["servers"], "id", parts[1])
        if method == "GET":
            return 200, ok(vdsina_server(server))
        if method == "DELETE":
            vd["servers"].remove(server)
            vd["deleted"].append(server["id"])
            return 200, ok({})
    if route[:2] == ("DELETE", "backup.schedule") and len(parts) == 2:
        server = find(vd["servers"], "id", parts[1])
        server["backup_schedule"] = False
        return 200, ok({})
    raise ApiError(404, "no such endpoint")


def inferno(method, parts, query, body, headers):
    inf = STATE["inferno"]
    if parts != ["api_client.php"]:
        raise ApiError(404, "no such endpoint")
    action = query.get("action")
    if action == "list":
        return 200, {"ostpls": inf["templates"]}
    if action == "sshkey.add":
        require(body, "cid", "name", "sshkey")
        if headers.get("x-key") != inf["key"] or body["cid"] != inf["cid"]:
            raise ApiError(401, "invalid cid or key")
        key = {"id": str(next_id("inferno")), "name": body["name"], "sshkey": body["sshkey"]}
        inf["ssh_keys"].append(key)
        return 200, {"result": "success", "message": "SSH key added"}
    if query.get("cid") != inf["cid"] or query.get("key") != inf["key"]:
        raise ApiError(401, "invalid cid or key")
    if action == "orders":
        return 200, {"orders": {oid: {"status": "Active"} for oid in inf["orders"]}}
    if action == "getinfo":
        oid = query.get("orderid", "")
        if oid not in inf["orders"]:
            raise ApiError(404, f"order {oid} not found")
        order = inf["orders"][oid]
        online = order["offline_polls"] == 0
        order["offline_polls"] = max(order["offline_polls"] - 1, 0)
        return 200, {"orderid": oid, "vps_info": {"ip": order["ip"], "online": online}}
    if action == "sshkey.list":
        return 200, {"list": [{"id": k["id"], "name": k["name"]} for k in inf["ssh_keys"]]}
    if action == "reinstall":
        oid = query.get("orderid", "")
        if oid not in inf["orders"]:
            raise ApiError(404, f"order {oid} not found")
        call = {k: query.get(k) for k in ("orderid", "ostlp", "sshkey_ids", "run")}
        inf["reinstalls"].append(call)
        # Offline for the next poll, so the role's handler has to wait for it.
        inf["orders"][oid]["offline_polls"] = 1
        return 200, {"result": "success"}
    raise ApiError(404, f"unknown action {action}")


def seed(body):
    if not isinstance(body, dict):
        raise ApiError(400, "JSON object body required")
    new = copy.deepcopy(body)
    for provider in ("timeweb", "vdsina", "inferno"):
        p = new.setdefault(provider, {})
        p.setdefault("last_id", 1000)
        p.setdefault("ssh_keys", [])
        p.setdefault("next_ips", [])
    for provider in ("timeweb", "vdsina"):
        new[provider].setdefault("servers", [])
        new[provider].setdefault("deleted", [])
    new["inferno"].setdefault("orders", {})
    new["inferno"].setdefault("reinstalls", [])
    for order in new["inferno"]["orders"].values():
        order.setdefault("offline_polls", 0)
    STATE.clear()
    STATE.update(new)
    LOG.clear()


PROVIDERS = {"timeweb": timeweb, "vdsina": vdsina, "inferno": inferno}
PREFIXES = {"timeweb": ["api", "v1"], "vdsina": ["v1"], "inferno": []}


class Handler(BaseHTTPRequestHandler):
    def handle_any(self, method):
        url = urlsplit(self.path)
        parts = [p for p in url.path.split("/") if p]
        query = {k: v[-1] for k, v in parse_qs(url.query, keep_blank_values=True).items()}
        length = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(length) if length else b""
        headers = {k.lower(): v for k, v in self.headers.items()}
        try:
            body = json.loads(raw) if raw else None
        except json.JSONDecodeError:
            return self.reply(400, {"error": "invalid JSON body"})
        try:
            status, payload = self.route(method, parts, query, body, headers)
        except ApiError as e:
            status, payload = e.status, {"error": e.message}
        except Exception as e:  # noqa: BLE001
            status, payload = 500, {"error": repr(e)}
        if parts[:1] != ["_fake"]:
            LOG.append({
                "method": method,
                "provider": parts[0] if parts else "",
                "path": url.path,
                "query": query,
                "body": body,
                "authorization": headers.get("authorization"),
                "x_key": headers.get("x-key"),
                "status": status,
            })
        self.reply(status, payload)

    def route(self, method, parts, query, body, headers):
        if parts == ["_fake", "seed"] and method == "POST":
            seed(body)
            return 200, {"seeded": True}
        if parts == ["_fake", "state"] and method == "GET":
            return 200, {"state": STATE, "log": LOG}
        if parts == ["_fake", "health"] and method == "GET":
            return 200, {"ok": True}
        if not parts or parts[0] not in PROVIDERS:
            raise ApiError(404, "unknown provider")
        if not STATE:
            raise ApiError(503, "not seeded")
        provider = parts[0]
        prefix = PREFIXES[provider]
        if parts[1:1 + len(prefix)] != prefix:
            raise ApiError(404, "no such endpoint")
        handler = PROVIDERS[provider]
        return handler(method, parts[1 + len(prefix):], query, body, headers)

    def reply(self, status, payload):
        data = b"" if payload is None else json.dumps(payload).encode()
        self.send_response(status)
        if data:
            self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        self.handle_any("GET")

    def do_POST(self):
        self.handle_any("POST")

    def do_DELETE(self):
        self.handle_any("DELETE")

    def log_message(self, fmt, *args):
        print(f"{self.command} {self.path} -> {args[1] if len(args) > 1 else ''}", flush=True)


if __name__ == "__main__":
    HTTPServer(("0.0.0.0", PORT), Handler).serve_forever()
