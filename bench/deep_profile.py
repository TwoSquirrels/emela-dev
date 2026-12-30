#!/usr/bin/env python3
"""Collects:
1. Native per-type heap allocation stats (-DEMELA_ALLOC_STATS) for every benchmark.
2. Node.js V8 CPU profiles (--cpu-prof) summarizing top self-time JS functions per benchmark.
"""

import json
import os
import shutil
import subprocess
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent
EMELA_BIN = ROOT.parent / "emela" / "target" / "release" / "emela"
ALLOC_DIR = ROOT / "target" / "emela" / "native-alloc"
PROF_DIR = ROOT / "target" / "profiles"

BENCHES = [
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


def resolve_bin(name: str) -> str:
    r = subprocess.run(["mise", "which", name], capture_output=True, text=True)
    if r.returncode == 0 and r.stdout.strip():
        return r.stdout.strip()
    return shutil.which(name) or name


def build_alloc_native() -> Path:
    env = os.environ.copy()
    env["EMELA_CC_ARGS"] = "-O2 -DEMELA_ALLOC_STATS"
    subprocess.run(
        [str(EMELA_BIN), "build", "--target", "native", "--out-dir", str(ALLOC_DIR), str(ROOT)],
        check=True,
        env=env,
    )
    return ALLOC_DIR / "main"


def collect_allocs(native_bin: Path) -> None:
    print("=== NATIVE HEAP ALLOCATIONS (-DEMELA_ALLOC_STATS) ===")
    for bench, n in BENCHES:
        r = subprocess.run([str(native_bin), bench, str(n)], check=True, capture_output=True, text=True)
        total = 0
        top = []
        for line in r.stderr.splitlines():
            if line.startswith("emela-alloc-total "):
                total = int(line.split()[1])
            elif line.startswith("emela-alloc "):
                parts = line.split()
                top.append((parts[1], int(parts[2])))
        top_s = ", ".join(f"{k}:{v:,}" for k, v in top[:5])
        print(f"  {bench:<18} total={total:>11,} | {top_s}", flush=True)


def collect_node_profiles() -> None:
    node = resolve_bin("node")
    js_main = str(ROOT / "target" / "emela" / "js" / "main.mjs")
    PROF_DIR.mkdir(parents=True, exist_ok=True)
    print("\n=== NODE.JS (V8) CPU PROFILE TOP HOTSPOTS ===")
    for bench, n in BENCHES:
        prof_file = PROF_DIR / f"{bench}.cpuprofile"
        if prof_file.exists():
            prof_file.unlink()
        subprocess.run(
            [
                node,
                "--cpu-prof",
                f"--cpu-prof-dir={PROF_DIR}",
                f"--cpu-prof-name={bench}.cpuprofile",
                js_main,
                bench,
                str(n),
            ],
            check=True,
            capture_output=True,
            text=True,
        )
        data = json.load(open(prof_file))
        nodes = {nd["id"]: nd for nd in data["nodes"]}
        counts = defaultdict(int)
        total_samples = 0
        for sid in data.get("samples", []):
            nd = nodes[sid]
            cf = nd["callFrame"]
            fn = cf.get("functionName") or "(anon)"
            url = Path(cf.get("url") or "").name
            label = f"{fn} ({url}:{cf.get('lineNumber', 0) + 1})" if url else fn
            counts[label] += 1
            total_samples += 1
        top = sorted(counts.items(), key=lambda x: -x[1])[:6]
        top_s = ", ".join(f"{k} {100.0 * v / max(1, total_samples):.1f}%" for k, v in top)
        print(f"  {bench:<18} ({total_samples:>4} samples) | {top_s}", flush=True)


def main() -> None:
    native_bin = build_alloc_native()
    collect_allocs(native_bin)
    collect_node_profiles()


if __name__ == "__main__":
    main()
