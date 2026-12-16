import json
import os
import sys
import urllib.error
import urllib.request
from pathlib import Path

VERSION = "1.0.0"
REMOTE = os.getenv("DENCHIKP_CDN_URL", "https://cdnapi.denchikp.com/mcp").rstrip("/")
TOKEN = os.getenv("DENCHIKP_CDN_TOKEN", "").strip()
PROTOCOLS = ["2025-11-25", "2025-06-18", "2025-03-26", "2024-11-05"]
TOOLS = json.loads((Path(__file__).resolve().parent / "tools.json").read_text(encoding="utf-8"))["tools"]
NAMES = {t["name"] for t in TOOLS}
NO_TOKEN = ("DENCHIKP_CDN_TOKEN is not set. Create a token in your DenchikP CDN account "
            "(https://cdn.denchikp.com/account/, section Tokens) with the read scope, plus upload and share "
            "if you need them, and pass it to this server as the DENCHIKP_CDN_TOKEN environment variable.")


def send(msg):
    sys.stdout.write(json.dumps(msg, ensure_ascii=False, separators=(",", ":")) + "\n")
    sys.stdout.flush()


def error(mid, code, text):
    return {"jsonrpc": "2.0", "id": mid, "error": {"code": code, "message": text}}


def tool_error(text):
    return {"content": [{"type": "text", "text": text}], "isError": True}


def remote_call(name, arguments):
    if not TOKEN:
        return tool_error(NO_TOKEN)
    body = json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                       "params": {"name": name, "arguments": arguments}}).encode("utf-8")
    req = urllib.request.Request(REMOTE, data=body, method="POST", headers={
        "Authorization": "Bearer " + TOKEN, "Content-Type": "application/json",
        "Accept": "application/json, text/event-stream", "User-Agent": "denchikp-cdn-stdio/" + VERSION})
    try:
        with urllib.request.urlopen(req, timeout=180) as r:
            data = json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        if e.code == 401:
            return tool_error("The token was rejected: it is invalid, expired or revoked. Create a new token in your DenchikP CDN account.")
        return tool_error(f"DenchikP CDN returned HTTP {e.code}. Try again later.")
    except (urllib.error.URLError, TimeoutError, ValueError) as e:
        return tool_error(f"Could not reach DenchikP CDN: {e}")
    if "error" in data:
        return tool_error(str(data["error"].get("message") or "Remote error"))
    return data.get("result") or tool_error("Empty response from DenchikP CDN")


def handle(msg):
    if not isinstance(msg, dict):
        return error(None, -32600, "Invalid Request")
    method, mid, params = msg.get("method"), msg.get("id"), msg.get("params") or {}
    notify = "id" not in msg
    if not isinstance(method, str):
        return None
    if method == "initialize":
        want = params.get("protocolVersion")
        result = {"protocolVersion": want if want in PROTOCOLS else PROTOCOLS[0],
                  "capabilities": {"tools": {"listChanged": False}},
                  "serverInfo": {"name": "denchikp-cdn", "title": "DenchikP CDN", "version": VERSION,
                                 "websiteUrl": "https://cdn.denchikp.com"},
                  "instructions": "Tools for DenchikP CDN file storage. Calls are forwarded to " + REMOTE +
                                  " with the token from DENCHIKP_CDN_TOKEN."}
    elif method == "ping":
        result = {}
    elif method == "tools/list":
        result = {"tools": TOOLS}
    elif method == "tools/call":
        name = params.get("name")
        if name not in NAMES:
            return error(mid, -32602, f"Unknown tool: {name}")
        args = params.get("arguments") or {}
        if not isinstance(args, dict):
            return error(mid, -32602, "arguments must be an object")
        result = remote_call(name, args)
    elif method == "resources/list":
        result = {"resources": []}
    elif method == "resources/templates/list":
        result = {"resourceTemplates": []}
    elif method == "prompts/list":
        result = {"prompts": []}
    elif method.startswith("notifications/"):
        return None
    else:
        return None if notify else error(mid, -32601, f"Method not supported: {method}")
    return None if notify else {"jsonrpc": "2.0", "id": mid, "result": result}


def main():
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except ValueError:
            send(error(None, -32700, "Parse error"))
            continue
        if isinstance(msg, list):
            out = [r for r in (handle(m) for m in msg) if r is not None]
            if out:
                send(out)
            continue
        out = handle(msg)
        if out is not None:
            send(out)


if __name__ == "__main__":
    main()
