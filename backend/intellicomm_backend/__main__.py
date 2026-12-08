"""Command line entry point.

    python -m intellicomm_backend --simulate            # mock FPGA, no hardware
    python -m intellicomm_backend --port COM5           # real Nexys A7
    python -m intellicomm_backend --list-ports

Run from the ``backend/`` folder, or after ``pip install -e backend``.
"""

from __future__ import annotations

import argparse
import asyncio
import logging
import sys
from pathlib import Path

from .controller import Controller
from .link import SimLink
from .paths import DEFAULT_DATA_DIR
from .prediction import load_ngram_predictor
from .serial_link import SerialLink, list_ports
from .speech import make_speech
from .storage import ProfileStore
from .vocabulary import Vocabulary
from .ws_server import WsServer

log = logging.getLogger("intellicomm_backend")


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="intellicomm_backend",
                                 description="IntelliComm 2.0 backend")
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--simulate", action="store_true",
                      help="use the software mock FPGA (no hardware)")
    mode.add_argument("--port", help="serial port of the Nexys A7, e.g. COM5 or /dev/ttyUSB1")
    mode.add_argument("--list-ports", action="store_true", help="list serial ports and exit")
    ap.add_argument("--ws-port", type=int, default=8765, help="WebSocket port (default 8765)")
    ap.add_argument("--ws-host", default="127.0.0.1", help=argparse.SUPPRESS)
    ap.add_argument("--profile", default="sample", help="profile id (default: sample)")
    ap.add_argument("--data-dir", type=Path, default=DEFAULT_DATA_DIR,
                    help="runtime data folder (default: <repo>/data)")
    ap.add_argument("--no-speech", action="store_true", help="log speech instead of speaking")
    ap.add_argument("--log-level", default="INFO",
                    choices=["DEBUG", "INFO", "WARNING", "ERROR"])
    return ap


async def run(args: argparse.Namespace) -> None:
    store = ProfileStore(args.data_dir)
    if not store.exists(args.profile):
        raise SystemExit(f"unknown profile {args.profile!r}; known: "
                         f"{[p['id'] for p in store.list_profiles()]}")
    voice = Vocabulary(store, args.profile).settings.get("voice", {})
    speech = make_speech(not args.no_speech, voice)
    link = SimLink() if args.simulate else SerialLink(args.port)
    controller = Controller(store, args.profile, link, speech, load_ngram_predictor())
    server = WsServer(controller, args.ws_host, args.ws_port)
    await server.start()
    controller.start()
    link.poke()
    log.info("mode=%s profile=%s speech=%s", link.mode, args.profile,
             "on" if getattr(speech, "available", False) else "log-only")

    async def ticker() -> None:
        while True:
            controller.tick()
            link.poke()
            await asyncio.sleep(0.1)

    tasks = [asyncio.create_task(link.run()), asyncio.create_task(ticker())]
    try:
        await asyncio.gather(*tasks)
    finally:
        for t in tasks:
            t.cancel()
        link.close()
        speech.close()
        await server.close()


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    logging.basicConfig(level=getattr(logging, args.log_level),
                        format="%(asctime)s %(levelname)-7s %(name)s: %(message)s")
    if args.list_ports:
        ports = list_ports()
        if not ports:
            print("no serial ports found")
        for p in ports:
            print(f"{p['device']}\t{p['description']}\t{p['hwid']}")
        return 0
    try:
        asyncio.run(run(args))
    except KeyboardInterrupt:
        log.info("stopped")
    except OSError as exc:
        log.error("%s", exc)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
