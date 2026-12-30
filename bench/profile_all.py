#!/usr/bin/env python3
"""Separates startup overhead from compute time across native, wasm, node, bun,
resolving direct binary paths (no mise shim overhead) and using time.monotonic_ns().
"""

import shutil
import statistics
import subprocess
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def resolve_bin(name: str) -> str:
    # Prefer mise which so we skip shim startup overhead completely.
    r = subprocess.run(["mise", "which", name], capture_output=True, text=True)
    if r.returncode == 0 and r.stdout.strip():
        return r.stdout.strip()
    p = shutil.which(name)
    if not p:
        raise RuntimeError(f"cannot find {name}")
    return p


def run_med(cmd: list[str], warmup: int = 1, runs: int = 3) -> tuple[float, str]:
    out = ""
    for _ in range(warmup):
        r = subprocess.run(cmd, check=True, capture_output=True, text=True)
        out = r.stdout.strip()
    ts = []
    for _ in range(runs):
        t0 = time.monotonic_ns()
        r = subprocess.run(cmd, check=True, capture_output=True, text=True)
        t1 = time.monotonic_ns()
        out = r.stdout.strip()
        ts.append((t1 - t0) / 1e6)
    return statistics.median(ts), out


def main() -> None:
    bins = {
        "native": [str(ROOT / "target" / "emela" / "native" / "main")],
        "wasm": [resolve_bin("wasmtime"), "-S", "p3=y", str(ROOT / "target" / "emela" / "wasm" / "main.wasm")],
        "node": [resolve_bin("node"), str(ROOT / "target" / "emela" / "js" / "main.mjs")],
        "bun": [resolve_bin("bun"), str(ROOT / "target" / "emela" / "js" / "main.mjs")],
    }
    print("Resolved binaries:")
    for k, v in bins.items():
        print(f"  {k:<6}: {v[0]}")

    # Measure startup (unknown bench returns -1 immediately)
    startup = {}
    print("\nStartup overhead (noop):")
    for k, cmd in bins.items():
        ms, _ = run_med(cmd + ["noop", "1"], warmup=1, runs=5)
        startup[k] = ms
        print(f"  {k:<6}: {ms:6.1f} ms")

    # Scaled workloads so even native takes meaningful compute time
    benches = [
        ("vm_match", 20000),
        ("array_chain_fold", 2000),
        ("array_sort_int", 80),
        ("array_sort_str", 40),
        ("list_ops", 60),
        ("map_int", 100000),
        ("map_str", 50000),
        ("json_roundtrip", 40),
        ("bytes_codec", 100),
        ("string_ops", 15000),
        ("records_escape", 2000000),
    ]

    print(f"\n{'bench':<18} | {'native':>10} | {'wasm':>10} | {'node':>10} | {'bun':>10} | ratios (W/N, Node/N, Bun/N)")
    print("-" * 102)
    for bench, n in benches:
        net = {}
        expected = None
        for k, cmd in bins.items():
            tot, out = run_med(cmd + [bench, str(n)], warmup=1, runs=3)
            if expected is None:
                expected = out
            elif out != expected:
                raise RuntimeError(f"MISMATCH {bench} {k}: {out} != {expected}")
            net[k] = max(0.1, tot - startup[k])
        rn = net["native"]
        print(
            f"{bench:<18} | {net['native']:7.1f} ms | {net['wasm']:7.1f} ms | {net['node']:7.1f} ms | {net['bun']:7.1f} ms"
            f" | {net['wasm']/rn:5.1f}x, {net['node']/rn:5.1f}x, {net['bun']/rn:5.1f}x",
            flush=True,
        )


if __name__ == "__main__":
    main()
