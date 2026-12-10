"""WebSocket integration: real server on a random port, real client."""

import asyncio
import json

from websockets.asyncio.client import connect

from conftest import FakePredictor, FakeSpeech
from intellicomm_backend.controller import Controller
from intellicomm_backend.link import SimLink
from intellicomm_backend.storage import ProfileStore
from intellicomm_backend.ws_server import WsServer

SNAPSHOT = ["status", "vocabulary", "settings", "profiles", "page", "cursor", "sentence",
            "suggestions", "history"]


async def _recv_until(ws, pred, limit=200):
    seen = []
    for _ in range(limit):
        msg = json.loads(await asyncio.wait_for(ws.recv(), 5))
        seen.append(msg)
        if pred(msg):
            return msg, seen
    raise AssertionError("message not received")


async def _scenario(tmp_path):
    link = SimLink()
    speech = FakeSpeech()
    c = Controller(ProfileStore(tmp_path), "sample", link, speech, FakePredictor())
    server = WsServer(c, "127.0.0.1", 0)
    await server.start()
    c.start()
    link.pump()
    url = f"ws://127.0.0.1:{server.port}"
    try:
        async with connect(url) as ws:
            snap = [json.loads(await asyncio.wait_for(ws.recv(), 5)) for _ in SNAPSHOT]
            assert [m["type"] for m in snap] == SNAPSHOT
            assert all(m["v"] == 2 and m["ts"].endswith("Z") for m in snap)
            status = snap[0]
            assert status["mode"] == "simulation" and status["profile_id"] == "sample"
            assert snap[4]["page_id"] == "home"

            async def cmd(name, rid, **args):
                await ws.send(json.dumps({"v": 2, "type": "command", "command": name,
                                          "request_id": rid, **args}))
                return await _recv_until(ws, lambda m: m["type"] == "ack"
                                         and m["request_id"] == rid)

            ack, seen = await cmd("vocab_add", "r1",
                                  item={"text": "Bingo", "type": "name",
                                        "category": "wg.people"})
            assert ack["ok"] and ack["result"]["id"] == "u.bingo"
            assert "vocabulary" in [m["type"] for m in seen]

            ack, seen = await cmd("sim_switch", "r2", action="down")
            assert ack["ok"]
            assert any(m["type"] == "switch" and m["event"] == "down" for m in seen)
            ack, seen = await cmd("sim_switch", "r3", action="up")
            assert ack["ok"]

            ack, seen = await cmd("sim_button", "r3b", button="down")
            assert ack["ok"] and any(m["type"] == "cursor" for m in seen)
            ack, _ = await cmd("sim_button", "r3c", button="sideways")
            assert ack["ok"] is False

            ack, _ = await cmd("vocab_delete", "r4", id="w.want")
            assert ack["ok"] is False and "user-defined" in ack["error"]

            ack, _ = await cmd("no_such_command", "r5")
            assert ack["ok"] is False and "unknown" in ack["error"]

            await ws.send("not json")
            ack, _ = await _recv_until(ws, lambda m: m["type"] == "ack")
            assert ack["ok"] is False

            ack, seen = await cmd("get_state", "r6")
            assert ack["ok"] and [m["type"] for m in seen][-10:-1] == SNAPSHOT

            ack, seen = await cmd("speak_test", "r7", text="Testing")
            assert ack["ok"] and speech.calls == ["Testing"]
            assert any(m["type"] == "spoken" and m["source"] == "test" for m in seen)

            ack, seen = await cmd("sim_select", "r8", index=1)  # Build a sentence
            assert ack["ok"]
            assert any(m["type"] == "page" and m["page_id"] == "builder" for m in seen)

            ack, _ = await cmd("settings_update", "r9",
                               patch={"scanning": {"max_loops": 0}})
            assert ack["ok"] is False

            # server is still alive after all the bad input
            ack, _ = await cmd("get_state", "r10")
            assert ack["ok"]
    finally:
        await server.close()


async def _hardware_reject(tmp_path):
    from conftest import FakeSpeech as FS
    from test_controller import HwLink

    c = Controller(ProfileStore(tmp_path), "sample", HwLink(), FS(), FakePredictor())
    server = WsServer(c, "127.0.0.1", 0)
    await server.start()
    c.start()
    try:
        async with connect(f"ws://127.0.0.1:{server.port}") as ws:
            for _ in SNAPSHOT:
                await ws.recv()
            for cmd in ({"command": "sim_switch", "action": "down"},
                        {"command": "sim_button", "button": "select"}):
                await ws.send(json.dumps({"v": 2, "type": "command", "request_id": "x",
                                          **cmd}))
                err = json.loads(await ws.recv())
                ack = json.loads(await ws.recv())
                assert err["type"] == "error" and err["code"] == "not_in_simulation"
                assert ack["type"] == "ack" and ack["ok"] is False
    finally:
        await server.close()


def test_ws_server_integration(tmp_path):
    asyncio.run(_scenario(tmp_path))


def test_ws_not_in_simulation(tmp_path):
    asyncio.run(_hardware_reject(tmp_path))
