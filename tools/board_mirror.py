#!/usr/bin/env python3
"""Show the board's own menu on the laptop screen (no VGA monitor needed).

Usage (from the project folder):
    python tools/board_mirror.py --port COM6     # real board
    python tools/board_mirror.py --demo          # no board, cycles screens
    python tools/board_mirror.py --port COM6 --lan   # also show on a 2nd laptop

Then open http://127.0.0.1:8080

The board stays in board button mode: this program only READS the serial port
(LEGACY_STATE, LEGACY_SPEAK and HEARTBEAT frames), it never sends anything.
Do not run it together with the IntelliComm backend; both need the same port.
"""

import argparse
import json
import pathlib
import re
import socket
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))

from intellicomm_backend import protocol as P  # noqa: E402

CATEGORIES = ["BASIC", "NEEDS", "HEALTH", "EMERGENCY"]


def load_messages():
    src = (ROOT / "rtl" / "message_mem.v").read_text(encoding="utf-8")
    found = {int(n): t.strip() for n, t in
             re.findall(r"5'd(\d+):\s+msg_text\s*=\s*\"([^\"]*)\";", src)}
    return [found[i] for i in range(24)]


class Board:
    """What the board is showing, rebuilt from its frames."""

    def __init__(self):
        self.lock = threading.Lock()
        self.state, self.cat, self.msg = 0, 0, 0
        self.confirmed = False
        self.host = False
        self.last_seen = 0.0
        self.error = ""

    def apply(self, frame):
        with self.lock:
            self.last_seen = time.monotonic()
            if isinstance(frame, P.LegacyState):
                if frame.state != 2 or frame.msg_id != self.msg:
                    self.confirmed = False
                self.state, self.cat, self.msg = frame.state, frame.cat_id, frame.msg_id
            elif isinstance(frame, P.LegacySpeak):
                self.confirmed = True
            elif isinstance(frame, P.Heartbeat):
                self.host = frame.host_mode

    def snapshot(self):
        with self.lock:
            return {
                "state": self.state, "cat": self.cat, "msg": self.msg,
                "confirmed": self.confirmed, "host": self.host,
                "connected": time.monotonic() - self.last_seen < 3.0,
                "error": self.error,
            }


def read_serial(board, port):
    import serial  # pyserial

    while True:
        try:
            with serial.Serial(port, 115200, timeout=0.05) as link:
                parser = P.FrameParser(P.FPGA_TO_PC)
                board.error = ""
                print("reading", port)
                while True:
                    for frame in parser.feed(link.read(64)):
                        board.apply(frame)
        except serial.SerialException as exc:
            board.error = "cannot read %s" % port
            print("%s: %s (retrying)" % (port, exc))
            time.sleep(2)


def demo(board):
    steps = [P.LegacyState(0, 0, 0), P.LegacyState(0, 1, 6), P.LegacyState(1, 1, 6),
             P.LegacyState(1, 1, 7), P.LegacyState(2, 1, 7), P.LegacySpeak(7, 1),
             P.LegacyState(3, 3, 18), P.LegacyState(3, 3, 19)]
    while True:
        for frame in steps:
            board.apply(frame)
            for _ in range(5):
                time.sleep(0.5)
                board.apply(P.Heartbeat())


PAGE = """<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>IntelliComm board</title>
<style>
  * { box-sizing: border-box; margin: 0; }
  body { background:#0a0e13; color:#f4f6f8; min-height:100vh;
         font-family:"Segoe UI",system-ui,sans-serif; display:flex; flex-direction:column; }
  header { display:flex; align-items:center; gap:1rem; padding:1.2vh 2vw;
           background:#121821; border-bottom:2px solid #334155; }
  .logo { background:linear-gradient(135deg,#2f6bea,#7c3aed); border-radius:12px;
          padding:.5rem .8rem; font-weight:800; }
  h1 { font-size:clamp(1.1rem,3vh,1.8rem); flex:1; }
  .pill { border:1px solid #334155; border-radius:999px; padding:.4rem 1rem; }
  main { flex:1; width:min(1000px,94vw); margin:0 auto; display:flex;
         flex-direction:column; gap:1.6vh; padding:2vh 0; }
  #title { text-align:center; color:#b8c2ce; font-size:clamp(1rem,3vh,1.8rem); }
  #card { background:#121821; border:3px solid #334155; border-radius:20px;
          text-align:center; padding:1.5vh; font-weight:800;
          font-size:clamp(2rem,9vh,5.5rem); }
  ul { list-style:none; padding:0; display:flex; flex-direction:column; gap:1vh; }
  li { background:#121821; border:3px solid transparent; border-radius:14px;
       padding:.6vh 1.5rem; font-weight:700; font-size:clamp(1.1rem,4vh,2.4rem); }
  li::before { content:"\\25B6"; visibility:hidden; margin-right:1rem; }
  li.on { background:#ffd400; color:#000; border-color:#fff; }
  li.on::before { visibility:visible; }
  body.done li.on, body.done #card { background:#0b6b3a; color:#fff; }
  body.alarm { background:#400010; }
  body.alarm #title { color:#fff; }
  body.alarm #card, body.alarm li { background:#b3001b; border-color:#fff; }
  body.alarm li.on { background:#fff; color:#b3001b; }
</style></head><body>
<header><span class="logo">IC</span><h1>IntelliComm 2.0</h1>
  <span class="pill" id="link">Connecting</span></header>
<main><p id="title"></p><div id="card" aria-live="assertive"></div><ul id="list"></ul></main>
<script>
const CATS = __CATS__, MSGS = __MSGS__;
const el = id => document.getElementById(id);
let last = "";
function draw(s) {
  el("link").textContent = s.error ? s.error
    : !s.connected ? "Waiting for board" : s.host ? "PC control" : "Board connected";
  const key = [s.state, s.cat, s.msg, s.confirmed, s.host].join();
  if (key === last) return;
  last = key;
  let title, big, items = [], on = -1;
  if (s.host) {
    title = "The PC app is in control"; big = "SEE THE PC APP";
  } else if (s.state === 0) {
    title = "Choose a category"; big = CATS[s.cat]; items = CATS; on = s.cat;
  } else {
    title = s.state === 3 ? "Emergency help" : s.state === 1 ? "Choose a message"
          : s.confirmed ? "Message confirmed" : "Press OK to confirm";
    big = MSGS[s.msg]; items = MSGS.slice(s.cat * 6, s.cat * 6 + 6); on = s.msg - s.cat * 6;
  }
  document.body.className = !s.host && s.state === 3 ? "alarm" : s.confirmed ? "done" : "";
  el("title").textContent = title;
  el("card").textContent = big;
  el("list").replaceChildren(...items.map((text, i) => {
    const li = document.createElement("li");
    li.textContent = text;
    if (i === on) li.className = "on";
    return li;
  }));
}
async function poll() {
  try { draw(await (await fetch("/state", {cache: "no-store"})).json()); }
  catch (e) { el("link").textContent = "Mirror program stopped"; }
  setTimeout(poll, 100);
}
poll();
</script></body></html>
"""


def make_handler(board):
    page = (PAGE.replace("__CATS__", json.dumps(CATEGORIES))
                .replace("__MSGS__", json.dumps(load_messages()))).encode("utf-8")

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path == "/state":
                body, kind = json.dumps(board.snapshot()).encode(), "application/json"
            elif self.path == "/":
                body, kind = page, "text/html; charset=utf-8"
            else:
                self.send_error(404)
                return
            self.send_response(200)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass

    return Handler


def lan_address():
    """This laptop's address on the local network (sends no data)."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        try:
            s.connect(("192.0.2.1", 80))
            return s.getsockname()[0]
        except OSError:
            return None


def main():
    ap = argparse.ArgumentParser(description="Mirror the board menu in a browser")
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--port", help="serial port of the board, e.g. COM6")
    mode.add_argument("--demo", action="store_true", help="no board, cycle screens")
    ap.add_argument("--http-port", type=int, default=8080)
    ap.add_argument("--lan", action="store_true",
                    help="let other devices on the same network view the page")
    args = ap.parse_args()

    board = Board()
    server = ThreadingHTTPServer(("0.0.0.0" if args.lan else "127.0.0.1", args.http_port), make_handler(board))
    worker = (threading.Thread(target=demo, args=(board,), daemon=True) if args.demo
              else threading.Thread(target=read_serial, args=(board, args.port), daemon=True))
    worker.start()
    print("open http://127.0.0.1:%d   (Ctrl+C to stop)" % args.http_port)
    if args.lan:
        address = lan_address()
        print("2nd laptop (same Wi-Fi): http://%s:%d" % (address, args.http_port)
              if address else "no network found for the 2nd laptop")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
