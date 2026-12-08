#!/usr/bin/env python3
"""Run every IntelliComm FPGA simulation with Icarus Verilog.

Usage (from anywhere):
    python sim/run_all.py

Steps:
  1. Lint: compile all rtl/*.v together with -Wall. Any error or warning fails.
  2. For each testbench: compile with `iverilog -g2001 -Wall` into sim/out/,
     run it with vvp from sim/out/ (so .vcd files land there), and require
     the line `TEST PASSED (N checks)` in its output. Compiler warnings fail.

Exit status is 0 only if every step passes. Standard library only.
"""

import pathlib
import re
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
SIM = ROOT / "sim"
RTL = ROOT / "rtl"
OUT = SIM / "out"

# testbench -> RTL files it needs (relative to rtl/)
TESTS = [
    ("tb_comm_fsm.v", ["comm_fsm.v", "message_mem.v"]),
    ("tb_switch_input.v", ["switch_input.v"]),
    ("tb_scan_engine.v", ["switch_input.v", "scan_engine.v"]),
    ("tb_uart.v", ["uart_tx.v", "uart_rx.v"]),
    ("tb_top_host.v", None),  # None = all rtl/*.v
    ("tb_voice.v", ["comm_fsm.v", "voice_player.v", "voice_table.v"]),
]

PASS_RE = re.compile(r"^TEST PASSED \((\d+) checks\)", re.MULTILINE)


def run(cmd, cwd, timeout=1200):
    proc = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True,
                          timeout=timeout)
    return proc.returncode, (proc.stdout or "") + (proc.stderr or "")


def rtl_files():
    return sorted(str(p) for p in RTL.glob("*.v"))


def main():
    OUT.mkdir(exist_ok=True)
    failures = []

    # 1. lint all RTL together
    rc, text = run(["iverilog", "-g2001", "-Wall", "-o", str(OUT / "rtl_lint.vvp")]
                   + rtl_files(), cwd=OUT)
    if rc != 0 or text.strip():
        print("[FAIL] lint rtl/*.v")
        print(text)
        failures.append("lint")
    else:
        print("[PASS] lint rtl/*.v (iverilog -g2001 -Wall, no messages)")

    # 2. testbenches
    for tb, deps in TESTS:
        name = pathlib.Path(tb).stem
        files = rtl_files() if deps is None else [str(RTL / d) for d in deps]
        vvp_file = OUT / (name + ".vvp")
        rc, text = run(["iverilog", "-g2001", "-Wall", "-o", str(vvp_file),
                        str(SIM / tb)] + files, cwd=OUT)
        if rc != 0 or text.strip():
            print(f"[FAIL] {name}: compile")
            print(text)
            failures.append(name)
            continue
        rc, text = run(["vvp", "-n", str(vvp_file)], cwd=OUT)
        m = PASS_RE.search(text)
        if rc == 0 and m and "TEST FAILED" not in text:
            print(f"[PASS] {name}: {m.group(0)}")
        else:
            print(f"[FAIL] {name}")
            print(text)
            failures.append(name)

    if failures:
        print(f"\n{len(failures)} failure(s): {', '.join(failures)}")
        return 1
    print(f"\nAll {len(TESTS)} testbenches passed.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
