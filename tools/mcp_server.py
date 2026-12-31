"""MCP server (stdio) with one read-only tool that shows the dashboard inside a chat that supports MCP Apps, as T3 Code does.

CLI: python mcp_server.py   (started by the MCP client, not by hand; speaks newline-delimited JSON-RPC)
"""
import contextlib
import json
import subprocess
import sys
import threading
from pathlib import Path

import dashboard

URI = "ui://devloop/dashboard"
MIME = "text/html;profile=mcp-app"
TOOL = {"name": "devloop_dashboard", "title": "agentroof dashboard",
        "description": "Show the user the agentroof dashboard: what needs them, what is running, and every project's tasks. "
                       "Read-only. Call it when they ask to see the dashboard or the state of their projects.",
        "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False},
        "annotations": {"readOnlyHint": True, "openWorldHint": False},
        "_meta": {"ui": {"resourceUri": URI}}}
RESOURCE = {"uri": URI, "name": "agentroof dashboard", "mimeType": MIME}


def summary(snapshot):
    """The few lines the model reads; the page carries the rest."""
    lines = []
    for p in snapshot["projects"]:
        parts = []
        for state, label in (("you", "needs the user"), ("running", "running"), ("ready", "ready")):
            ids = [tid for tid, t in p["tasks"].items() if t["state"] == state]
            if ids:
                parts.append(f"{label}: {', '.join(ids[:5])}" + (f" and {len(ids) - 5} more" if len(ids) > 5 else ""))
        if "error" in p:
            parts.append("tasks.json could not be read")
        if parts:
            lines.append(f"{p['name']}: {'; '.join(parts)}")
    return "The dashboard is shown to the user.\n" + ("\n".join(lines) or "No open tasks.")


def handle(state, method, params):
    """The result for one request; KeyError for a method, tool or resource this server does not have."""
    if method == "initialize":
        return {"protocolVersion": params.get("protocolVersion", "2025-06-18"),
                "capabilities": {"tools": {}, "resources": {}}, "serverInfo": {"name": "devloop", "version": "1"}}
    if method == "ping":
        return {}
    if method == "tools/list":
        return {"tools": [TOOL]}
    if method == "tools/call" and params.get("name") == TOOL["name"]:
        return {"content": [{"type": "text", "text": summary(state.snapshot())}]}
    if method == "resources/list":
        return {"resources": [RESOURCE]}
    if method == "resources/read" and params.get("uri") == URI:
        return {"contents": [{"uri": URI, "mimeType": MIME, "text": dashboard.page(state.snapshot())}]}
    raise KeyError(method)


def serve(state, lines, write):
    for line in lines:
        if not line.strip():
            continue
        try:
            msg = json.loads(line)
        except ValueError:
            write({"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "not JSON"}})
            continue
        if "id" not in msg or "method" not in msg:
            continue
        reply = {"jsonrpc": "2.0", "id": msg["id"]}
        try:
            reply["result"] = handle(state, msg["method"], msg.get("params") or {})
        except KeyError as exc:
            reply["error"] = {"code": -32601, "message": f"not available: {exc.args[0]}"}
        except Exception as exc:  # noqa: BLE001
            reply["error"] = {"code": -32603, "message": f"{type(exc).__name__}: {exc}"}
        write(reply)


def newest():
    """When the tools last changed: a server that started before that still runs the old code, for as long as the chat lives."""
    return max(f.stat().st_mtime for f in Path(__file__).resolve().parent.glob("*.py"))


def fresh(lines, write, since):
    """The lines to answer here; after an update each one is answered by a new process instead, which has the new code."""
    for line in lines:
        if newest() <= since:
            yield line
        elif line.strip():
            r = subprocess.run([sys.executable, __file__], input=line, stdout=subprocess.PIPE, check=False)
            for reply in r.stdout.splitlines():
                write(json.loads(reply))


def main(argv=None):
    if argv:
        raise SystemExit(__doc__)
    out, since = sys.stdout.buffer, newest()

    def write(msg):
        out.write(json.dumps(msg, default=str).encode("utf-8") + b"\n")
        out.flush()
    dashboard.proc.no_popups()
    state = dashboard.State()
    threading.Thread(target=state.slow, daemon=True).start()
    with contextlib.redirect_stdout(sys.stderr):
        serve(state, fresh(sys.stdin.buffer, write, since), write)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
