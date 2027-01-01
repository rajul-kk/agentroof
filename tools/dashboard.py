"""Local dashboard: what needs the owner, what is running, every project's tasks, plan, notes and the machine.
It changes records only when its own page answers an owner question, turns alerts off or on (the quiet flag) or
applies a change of the owner's loop.

CLI: python dashboard.py [--port 8765] [--tasks <tasks.json>] [--no-open | --app | --once | --shortcut]
     --app opens its own window and stops the server 10 minutes after that window closes;
     --shortcut adds that command to the Windows Start menu.
"""
import argparse
import difflib
import hashlib
import hmac
import json
import os
import secrets
import shutil
import subprocess
import sys
import threading
import time
import urllib.parse
import urllib.request
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import eventlog
import flags
import graphview
import onboard
import proc
import stackconfig
from dashboard_page import ICON, PAGE
from dashboard_state import State

CSP = ("default-src 'none'; style-src 'unsafe-inline'; script-src 'self' 'unsafe-inline'; connect-src 'self'; "
       "img-src 'self'; manifest-src 'self'; frame-ancestors 'none'")
HOSTS = ("127.0.0.1", "localhost")
MANIFEST = {"name": "agentroof", "short_name": "agentroof", "id": "/", "start_url": "/", "display": "standalone",
            "background_color": "#17211f", "theme_color": "#17211f",
            "icons": [{"src": "/icon.svg", "type": "image/svg+xml", "sizes": "any"}]}
IDLE_CHECK_S, IDLE_CHECKS = 30, 20


def set_quiet(on):
    """Turn every agentroof alert off (the quiet flag, scope all) or back on."""
    if on:
        flags.set_flag("quiet", "alerts turned off in the dashboard")
    else:
        flags.clear("quiet")


def change(body, keys, patch):
    """Preview a change to the config's `keys` or, given back the `diff` it showed, write it; LookupError if the config changed since."""
    sets = body.get("set")
    if not isinstance(sets, list) or not all(isinstance(s, str) for s in sets):
        raise ValueError("send `set` as a list of step=value strings")
    path = stackconfig.config_path()
    raw = onboard.read_raw_config(path)
    new = patch(raw, sets)
    # The rest of the config can hold secrets, so the diff covers only these keys.
    old, now = (json.dumps({k: c.get(k, {}) for k in keys}, indent=2).splitlines() for c in (raw, new))
    diff = "\n".join(list(difflib.unified_diff(old, now, n=99, lineterm=""))[3:])
    out = {"diff": diff, "warnings": onboard.release_warning(raw, new, stackconfig.load(path)), "applied": False}
    if "diff" in body:
        if not diff or body["diff"] != diff:
            raise LookupError("the config changed since this preview; preview it again")
        rec = onboard.apply_config(path, new, expect=raw)
        eventlog.emit("owner", keys[0], change=diff, source="dashboard", record=rec.as_posix())
        out["applied"] = True
    return out


def page(snapshot=None, token=""):
    """The page with `snapshot` inlined, so the first paint needs no request; without `token` it offers no writes."""
    data = json.dumps(snapshot, allow_nan=False, default=str).replace("<", "\\u003c")
    return PAGE.replace("__TOKEN__", token).replace("__GRAPH__", graphview.STYLE).replace("__SNAPSHOT__", data)


def make_handler(state, token=None):
    """Build the HTTP request handler bound to `state`; writes need `token`, which only the served page carries."""
    token = token or secrets.token_urlsafe(24)

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format, *args):
            return

        def _send(self, code, ctype, body):
            data = body.encode("utf-8")
            tag = f'"{hashlib.sha1(data).hexdigest()}"'
            if code == 200 and self.headers.get("If-None-Match") == tag:
                code, data = 304, b""
            self.send_response(code)
            for k, v in (("Content-Type", ctype), ("Content-Length", str(len(data))), ("ETag", tag),
                         ("Content-Security-Policy", CSP), ("X-Content-Type-Options", "nosniff"),
                         ("Cache-Control", "no-cache")):
                self.send_header(k, v)
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(data)

        def _json(self, code, obj):
            self._send(code, "application/json; charset=utf-8", json.dumps(obj, allow_nan=False, default=str))

        def do_GET(self):
            self.server.idle_checks = 0
            url = urllib.parse.urlsplit(self.path)
            qs = dict(urllib.parse.parse_qsl(url.query))
            try:
                if urllib.parse.urlsplit("//" + self.headers.get("Host", "")).hostname not in HOSTS:
                    return self._json(403, {"error": "this dashboard answers only to 127.0.0.1 and localhost"})
                if url.path == "/":
                    return self._send(200, "text/html; charset=utf-8", page(state.snapshot() if state.warm else None, token))
                if url.path == "/api/snapshot":
                    return self._json(200, state.snapshot(qs.get("refresh") == "1"))
                if url.path == "/api/notes":
                    return self._json(200, state.notes(qs.get("project")))
                if url.path == "/api/ready":
                    return self._json(200, state.ready(qs.get("project"), qs.get("kind")))
                if url.path == "/api/graph":
                    return self._json(200, state.graph(qs.get("project"), qs.get("at"), qs.get("against")))
                if url.path == "/api/trail":
                    return self._json(200, state.trail(qs.get("project"), qs.get("task")))
                if url.path in ("/graph.js", "/elk.bundled.js"):
                    return self._send(200, "text/javascript; charset=utf-8", (graphview.HERE / url.path[1:]).read_text(encoding="utf-8"))
                if url.path == "/manifest.webmanifest":
                    return self._send(200, "application/manifest+json", json.dumps(MANIFEST))
                if url.path == "/icon.svg":
                    return self._send(200, "image/svg+xml", ICON)
                return self._json(404, {"error": "not found"})
            except ValueError as exc:
                return self._json(400, {"error": str(exc)})
            except Exception as exc:  # noqa: BLE001
                return self._json(500, {"error": f"{type(exc).__name__}: {exc}"})

        do_HEAD = do_GET

        def _deny(self):
            self._json(405, {"error": "this dashboard changes records only through its own page"})

        do_PUT = do_PATCH = do_DELETE = do_OPTIONS = _deny

        def do_POST(self):
            self.server.idle_checks = 0
            path, host = urllib.parse.urlsplit(self.path).path, self.headers.get("Host", "")
            if path not in ("/api/answer", "/api/quiet", "/api/loop", "/api/settings", "/api/decide", "/api/ambition"):
                return self._deny()
            # Any web page can POST to 127.0.0.1; only this server's own page sends its origin and token.
            if (urllib.parse.urlsplit("//" + host).hostname not in HOSTS or self.headers.get("Origin") != f"http://{host}"
                    or not hmac.compare_digest(self.headers.get("X-Devloop-Token", ""), token)
                    or self.headers.get_content_type() != "application/json"):
                return self._json(403, {"error": "only this dashboard's own page may change records"})
            try:
                size = int(self.headers.get("Content-Length") or 0)
                if not 0 < size <= 16384:
                    raise ValueError("send a JSON body of at most 16 KB")
                body = json.loads(self.rfile.read(size))
                if not isinstance(body, dict):
                    raise ValueError("send a JSON object")
                if path == "/api/answer":
                    return self._json(200, state.answer(body.get("project"), body.get("question"), body.get("answer")))
                if path == "/api/decide":
                    return self._json(200, {"decision": state.decide(body.get("project"), body.get("task"), body.get("answer"))})
                if path == "/api/ambition":
                    return self._json(200, {"id": state.aim(body.get("project"), body.get("text"))})
                if path == "/api/loop":
                    return self._json(200, change(body, ["loop"], lambda raw, sets: onboard.loop_patch(raw, body.get("preset"), sets)))
                if path == "/api/settings":
                    where = body.get("project") or None
                    if where not in (None, *(p["path"] for p in state.snapshot()["projects"])):
                        raise ValueError("no such project on this page")
                    return self._json(200, change(body, ["settings", "projects"], lambda raw, sets: onboard.settings_patch(raw, sets, where)))
                set_quiet(body.get("on") is True)
                return self._json(200, {"quiet": body.get("on") is True})
            except LookupError as exc:
                return self._json(409, {"error": str(exc)})
            except ValueError as exc:
                return self._json(400, {"error": str(exc)})
            except SystemExit as exc:    # a held record lock
                return self._json(503, {"error": str(exc)})
            except Exception as exc:  # noqa: BLE001
                return self._json(500, {"error": f"{type(exc).__name__}: {exc}"})

    return Handler


class Server(ThreadingHTTPServer):
    """One server per port: on Windows, address reuse would let a second one bind the same port."""
    allow_reuse_address = os.name != "nt"
    daemon_threads = True
    idle_checks = 0

    def stop_when_idle(self):
        """Counts checks, not clock time, so waking from sleep does not stop the server of an open window."""
        while self.idle_checks < IDLE_CHECKS:
            time.sleep(IDLE_CHECK_S)
            self.idle_checks += 1
        self.shutdown()


def already_running(url):
    try:
        with urllib.request.urlopen(url + "manifest.webmanifest", timeout=1) as r:
            return json.load(r).get("name") == MANIFEST["name"]
    except (OSError, ValueError):
        return False


def open_window(url, app):
    """Open `url` in a Chromium window of its own for `app`, else in the default browser."""
    roots = [os.environ.get(k) for k in ("PROGRAMFILES(X86)", "PROGRAMFILES", "LOCALAPPDATA")]
    found = [Path(r, p) for p in ("Microsoft/Edge/Application/msedge.exe", "Google/Chrome/Application/chrome.exe")
             for r in roots if r]
    found += [Path(w) for n in ("microsoft-edge", "google-chrome", "chromium") if (w := shutil.which(n))]
    browser = next((b for b in found if b.is_file()), None)
    if app and browser:
        proc.spawn([str(browser), f"--app={url}"])
    else:
        webbrowser.open(url)


def add_shortcut(folder=None):
    """Write a Start menu shortcut that runs `dashboard --app` without a console; returns its path."""
    if sys.platform != "win32":
        raise SystemExit("--shortcut is for Windows; elsewhere install the open page from the browser's menu")
    link = Path(folder or Path(os.environ["APPDATA"], "Microsoft/Windows/Start Menu/Programs")) / "agentroof.lnk"
    script = ("$s=(New-Object -ComObject WScript.Shell).CreateShortcut($env:DL_LINK);$s.TargetPath=$env:DL_EXE;"
              "$s.Arguments=$env:DL_ARGS;$s.Description='agentroof dashboard';$s.Save()")
    tool = Path(stackconfig.CFG["tools_dir"]) / "devloop.py"
    subprocess.run(["powershell", "-NoProfile", "-Command", script], check=True, env={
        **os.environ, "DL_LINK": str(link), "DL_EXE": str(Path(sys.executable).with_name("pythonw.exe")),
        "DL_ARGS": f'"{tool}" dashboard --app'})
    return link


def main(argv=None):
    ap = argparse.ArgumentParser(prog="dashboard.py", description=__doc__.splitlines()[0])
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--tasks", default=None)
    mode = ap.add_mutually_exclusive_group()
    for flag in ("--no-open", "--app", "--once", "--shortcut"):
        mode.add_argument(flag, action="store_true")
    a = ap.parse_args(argv)
    if a.shortcut:
        print(f"added {add_shortcut()}")
        return 0
    proc.no_popups()
    state = State(a.tasks, scan_code=not a.once)
    if a.once:
        print(json.dumps(state.snapshot(), indent=2, allow_nan=False, default=str))
        return 0
    url = f"http://127.0.0.1:{a.port}/"
    if already_running(url):
        print(f"{url} (already running)")
        if not a.no_open:
            open_window(url, a.app)
        return 0
    try:
        server = Server(("127.0.0.1", a.port), make_handler(state))
    except OSError as exc:
        raise SystemExit(f"port {a.port} is taken by another program ({exc}); choose one with --port")
    url = f"http://127.0.0.1:{server.server_address[1]}/"
    threading.Thread(target=state.slow, daemon=True).start()
    print(url, flush=True)
    if not a.no_open:
        open_window(url, a.app)
    if a.app:
        threading.Thread(target=server.stop_when_idle, daemon=True).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
