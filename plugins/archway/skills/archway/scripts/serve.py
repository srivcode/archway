#!/usr/bin/env python3
"""Live architecture server: watch the model, re-validate and re-render on every save,
and refresh open browsers automatically (Server-Sent Events). View state (zoom, overlay,
drill-down, selection) survives the refresh.

Usage:
    python serve.py model.yaml [--baseline asis.yaml] [--out out/] [--port 8765] [--level lld] [--elk elk.bundled.js]

Open http://127.0.0.1:8765 and edit model.yaml in your editor: the map updates as you save.
"""
import argparse
import http.server
import queue
import subprocess
import sys
import threading
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
clients, lock = [], threading.Lock()
MAX_CLIENTS = 32
SERVED = {"/architecture.html", "/ARCHITECTURE.md", "/validation.txt"}


def render(args):
    cmd = [sys.executable, str(HERE / "render.py"), args.model, "--out", args.out, "--live"]
    if args.baseline:
        cmd += ["--baseline", args.baseline]
    if args.level:
        cmd += ["--level", args.level]
    if args.elk:
        cmd += ["--elk", args.elk]
    if args.mermaid:
        cmd += ["--mermaid", args.mermaid]
    r = subprocess.run(cmd, capture_output=True, text=True)
    stamp = time.strftime("%H:%M:%S")
    msg = (r.stdout.strip().splitlines() or [""])[-1] if r.returncode == 0 else r.stderr.strip()
    print(f"[{stamp}] {'rendered' if r.returncode == 0 else 'render FAILED'}: {msg}", flush=True)
    return r.returncode == 0


def broadcast(msg):
    with lock:
        for q in list(clients):
            q.put(msg)


def watch(args):
    files = [Path(p) for p in (args.model, args.baseline) if p]
    last = {f: f.stat().st_mtime for f in files}
    while True:
        time.sleep(0.5)
        try:
            now = {f: f.stat().st_mtime for f in files}
        except FileNotFoundError:
            continue  # editors sometimes replace files atomically
        if now != last:
            last = now
            time.sleep(0.15)  # let the editor finish writing
            if render(args):
                broadcast("reload")


def handler_for(directory, allowed_hosts):
    class Handler(http.server.SimpleHTTPRequestHandler):
        def __init__(self, *a, **kw):
            super().__init__(*a, directory=directory, **kw)

        def do_GET(self):
            # DNS-rebinding guard: a web page on another origin must not be able to read the map
            if (self.headers.get("Host") or "").lower() not in allowed_hosts:
                self.send_error(403, "Host not allowed")
                return
            path = self.path.split("?", 1)[0]
            if path == "/__events":
                with lock:
                    if len(clients) >= MAX_CLIENTS:
                        self.send_error(503, "Too many live-reload clients")
                        return
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream")
                self.send_header("Cache-Control", "no-cache")
                self.end_headers()
                q = queue.Queue()
                with lock:
                    clients.append(q)
                try:
                    while True:
                        try:
                            self.wfile.write(f"data: {q.get(timeout=15)}\n\n".encode())
                        except queue.Empty:
                            self.wfile.write(b": ping\n\n")
                        self.wfile.flush()
                except (BrokenPipeError, ConnectionResetError):
                    pass
                finally:
                    with lock:
                        if q in clients:
                            clients.remove(q)
                return
            if path in ("/", ""):
                self.send_response(302)
                self.send_header("Location", "/architecture.html")
                self.end_headers()
                return
            if path not in SERVED:  # only the rendered outputs: no directory listing, nothing else in the folder
                self.send_error(404)
                return
            return super().do_GET()

        def do_HEAD(self):
            self.send_error(405)

        def end_headers(self):
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Referrer-Policy", "no-referrer")
            super().end_headers()

        def log_message(self, *a):
            pass
    return Handler


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("model")
    ap.add_argument("--baseline")
    ap.add_argument("--out", default="out")
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--level", choices=["hla", "lld"])
    ap.add_argument("--elk", help="inline a local elk.bundled.js (offline use)")
    ap.add_argument("--mermaid", help="inline a local mermaid.min.js (offline use)")
    args = ap.parse_args()
    if args.host not in ("127.0.0.1", "localhost", "::1"):
        print(f"Warning: serving on {args.host} exposes the architecture (and its threat model) to your network, "
              "with no authentication.", flush=True)
    Path(args.out).mkdir(parents=True, exist_ok=True)
    render(args)
    threading.Thread(target=watch, args=(args,), daemon=True).start()
    names = {"127.0.0.1", "localhost", "[::1]", args.host.lower()} | ({f"[{args.host}]"} if ":" in args.host else set())
    allowed = {f"{n}:{args.port}" for n in names} | ({"localhost", "127.0.0.1"} if args.port == 80 else set())
    srv = http.server.ThreadingHTTPServer((args.host, args.port), handler_for(str(Path(args.out).resolve()), allowed))
    srv.daemon_threads = True
    print(f"Live architecture at http://{args.host}:{args.port}  (watching {args.model}; Ctrl+C to stop)", flush=True)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
