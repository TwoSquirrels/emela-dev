#!/usr/bin/env python3
"""Multi-target benchmark runner for Emela (native, wasm, node, bun).

Uses time.monotonic_ns() so measurements are unaffected by WSL2 wall-clock jumps.
Verifies that all runtimes produce identical output checksums for every benchmark.
"""

import argparse
import statistics
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
EMELA_BIN = ROOT.parent / "emela" / "target" / "release" / "emela"

BENCHES = [
    ("vm_match", 4000),
    ("array_chain_fold", 400),
    ("array_sort_int", 40),
    ("array_sort_str", 20),
    ("list_ops", 40),
    ("map_int", 80000),
    ("map_str", 40000),
    ("json_roundtrip", 30),
    ("bytes_codec", 80),
    ("string_ops", 8000),
    ("records_escape", 500000),
]


def build_targets(targets: list[str]) -> None:
    build_map = {"native": "native", "wasm": "wasm", "node": "js", "bun": "js"}
    needed = []
    for t in targets:
        bt = build_map[t]
        if bt not in needed:
            needed.append(bt)
    for bt in needed:
        cmd = [str(EMELA_BIN), "build", "--target", bt, str(ROOT)]
        print(f"[build] {' '.join(cmd)}", flush=True)
        subprocess.run(cmd, check=True)


def target_command(target: str, bench: str, n: int) -> list[str]:
    if target == "native":
        return [str(ROOT / "target" / "emela" / "native" / "main"), bench, str(n)]
    if target == "wasm":
        return [
            "wasmtime",
            "-S",
            "p3=y",
            str(ROOT / "target" / "emela" / "wasm" / "main.wasm"),
            bench,
            str(n),
        ]
    if target == "node":
        return ["node", str(ROOT / "target" / "emela" / "js" / "main.mjs"), bench, str(n)]
    if target == "bun":
        return ["bun", str(ROOT / "target" / "emela" / "js" / "main.mjs"), bench, str(n)]
    raise ValueError(f"unknown target: {target}")


def measure_one(cmd: list[str], warmup: int, runs: int) -> tuple[float, float, str]:
    out = ""
    for _ in range(warmup):
        res = subprocess.run(cmd, check=True, capture_output=True, text=True)
        out = res.stdout.strip()
    times_ms = []
    for _ in range(runs):
        t0 = time.monotonic_ns()
        res = subprocess.run(cmd, check=True, capture_output=True, text=True)
        t1 = time.monotonic_ns()
        cur = res.stdout.strip()
        if out and cur != out:
            raise RuntimeError(f"Non-deterministic output: {out!r} vs {cur!r}")
        out = cur
        times_ms.append((t1 - t0) / 1e6)
    return min(times_ms), statistics.median(times_ms), out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--targets", default="native,wasm,node,bun")
    ap.add_argument("--benches", default="all")
    ap.add_argument("--warmup", type=int, default=1)
    ap.add_argument("--runs", type=int, default=5)
    ap.add_argument("--no-build", action="store_true")
    args = ap.parse_args()

    targets = [t.strip() for t in args.targets.split(",") if t.strip()]
    if args.benches == "all":
        benches = BENCHES
    else:
        wanted = set(b.strip() for b in args.benches.split(","))
        benches = [(b, n) for b, n in BENCHES if b in wanted]

    if not args.no_build:
        build_targets(targets)

    header = f"{'bench':<18} | " + " | ".join(f"{t:>12}" for t in targets) + " | checksum"
    print("\n" + header)
    print("-" * len(header))

    for bench, n in benches:
        cells = []
        expected = None
        for t in targets:
            cmd = target_command(t, bench, n)
            best_ms, med_ms, out = measure_one(cmd, args.warmup, args.runs)
            if expected is None:
                expected = out
            elif out != expected:
                print(f"MISMATCH on {bench} ({t}): got {out!r}, expected {expected!r}", file=sys.stderr)
                return 1
            cells.append(f"{med_ms:8.1f} ms")
        print(f"{bench:<18} | " + " | ".join(f"{c:>12}" for c in cells) + f" | {expected}", flush=True)

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
