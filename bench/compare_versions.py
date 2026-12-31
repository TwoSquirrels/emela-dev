#!/usr/bin/env python3
"""Compare two Emela compiler binaries across native, WASM, Node, and Bun.

Uses interleaved alternating runs, startup-time subtraction (`noop 1`), and
`time.monotonic_ns()` to measure compute time without wall-clock jitter.
Also collects native heap allocation totals via `-DEMELA_ALLOC_STATS` and
output artifact sizes.

Example:
    python3 bench/compare_versions.py \
        --old /path/to/emela-v0.29.3 \
        --new /path/to/emela-v0.30.0 \
        --old-label v0.29.3 \
        --new-label v0.30.0
"""

import argparse
import math
import os
import shutil
import statistics
import subprocess
import tempfile
import time
from pathlib import Path

BENCH_DIR = Path(__file__).resolve().parent

CORE_BENCHES = [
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

PATTERN_BENCHES = [
    ("array_set_loop", 40000),
    ("string_concat_loop", 50000),
    ("map_union", 1000),
    ("record_array_update", 40000),
]


def resolve_bin(name: str) -> str:
    r = subprocess.run(["mise", "which", name], capture_output=True, text=True)
    if r.returncode == 0 and r.stdout.strip():
        return r.stdout.strip()
    p = shutil.which(name)
    if not p:
        raise RuntimeError(f"cannot find `{name}` in PATH or mise")
    return p


def build_version(dest: Path, emela: Path) -> dict[str, Path]:
    if dest.exists():
        shutil.rmtree(dest)
    shutil.copytree(BENCH_DIR, dest, ignore=shutil.ignore_patterns("target", "*.py"))
    paths: dict[str, Path] = {}
    for target, rel in [
        ("native", "target/emela/native/main"),
        ("wasm", "target/emela/wasm/main.wasm"),
        ("js", "target/emela/js/main.mjs"),
    ]:
        subprocess.run(
            [str(emela), "build", "--target", target],
            cwd=dest,
            check=True,
            capture_output=True,
            text=True,
        )
        paths[target] = dest / rel

    # Build a separate native binary with EMELA_ALLOC_STATS enabled.
    alloc_bin = dest / "main_alloc"
    env = os.environ.copy()
    env["EMELA_CC_ARGS"] = "-DEMELA_ALLOC_STATS"
    subprocess.run(
        [str(emela), "build", "--target", "native"],
        cwd=dest,
        env=env,
        check=True,
        capture_output=True,
        text=True,
    )
    shutil.copy2(dest / "target/emela/native/main", alloc_bin)
    paths["alloc"] = alloc_bin

    # Rebuild plain native so timing has no alloc-stats overhead.
    subprocess.run(
        [str(emela), "build", "--target", "native"],
        cwd=dest,
        check=True,
        capture_output=True,
        text=True,
    )
    return paths


def time_once(cmd: list[str]) -> tuple[float, str]:
    t0 = time.monotonic_ns()
    r = subprocess.run(cmd, check=True, capture_output=True, text=True)
    t1 = time.monotonic_ns()
    return (t1 - t0) / 1e6, r.stdout.strip()


def interleaved(cmd_old: list[str], cmd_new: list[str], rounds: int) -> tuple[float, float, str]:
    _, out_o = time_once(cmd_old)
    _, out_n = time_once(cmd_new)
    if out_o != out_n:
        raise RuntimeError(f"OUTPUT MISMATCH: old={out_o!r} new={out_n!r}")
    ts_o, ts_n = [], []
    for i in range(rounds):
        if i % 2 == 0:
            to, _ = time_once(cmd_old)
            tn, _ = time_once(cmd_new)
        else:
            tn, _ = time_once(cmd_new)
            to, _ = time_once(cmd_old)
        ts_o.append(to)
        ts_n.append(tn)
    return statistics.median(ts_o), statistics.median(ts_n), out_n


def alloc_total(bin_path: Path, bench: str, n: int) -> int:
    r = subprocess.run([str(bin_path), bench, str(n)], check=True, capture_output=True, text=True)
    for line in r.stderr.splitlines():
        if line.startswith("emela-alloc-total "):
            return int(line.split()[1])
    return -1


def run_group(
    title: str,
    benches: list[tuple[str, int]],
    cmds_old: dict[str, list[str]],
    cmds_new: dict[str, list[str]],
    startup_old: dict[str, float],
    startup_new: dict[str, float],
    alloc_old: Path,
    alloc_new: Path,
    rounds: int,
) -> dict[str, list[float]]:
    print(f"\n## {title} (startup subtracted, interleaved median of {rounds} runs, ms)")
    print(
        "| Workload | N | native | wasm | node | bun | native allocs |"
    )
    print("| --- | ---: | --- | --- | --- | --- | --- |")

    ratios: dict[str, list[float]] = {t: [] for t in ["native", "wasm", "node", "bun"]}
    for bench, n in benches:
        cells = {}
        expected = None
        for t in ["native", "wasm", "node", "bun"]:
            to, tn, out = interleaved(
                cmds_old[t] + [bench, str(n)],
                cmds_new[t] + [bench, str(n)],
                rounds=rounds,
            )
            if expected is None:
                expected = out
            elif out != expected:
                raise RuntimeError(f"TARGET MISMATCH {bench} {t}: {out} != {expected}")
            no = max(0.05, to - startup_old[t])
            nn = max(0.05, tn - startup_new[t])
            r = no / nn
            ratios[t].append(r)
            cells[t] = f"{no:.1f} -> {nn:.1f} (**{r:.2f}x**)"

        ao = alloc_total(alloc_old, bench, n)
        an = alloc_total(alloc_new, bench, n)
        if ao > 0:
            pct = (an - ao) / ao * 100.0
            alloc_str = f"{ao:,} -> {an:,} ({pct:+.1f}%)"
        else:
            alloc_str = f"{ao:,} -> {an:,}"

        print(
            f"| `{bench}` | {n:,} | {cells['native']} | {cells['wasm']} | {cells['node']} | {cells['bun']} | {alloc_str} |",
            flush=True,
        )

    print(f"\n### Geometric mean ({title})")
    for t in ["native", "wasm", "node", "bun"]:
        gm = math.exp(sum(math.log(x) for x in ratios[t]) / len(ratios[t]))
        print(f"- {t}: {gm:.2f}x (min {min(ratios[t]):.2f}x, max {max(ratios[t]):.2f}x)")
    return ratios


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--old", required=True, type=Path, help="Path to baseline emela binary")
    parser.add_argument("--new", required=True, type=Path, help="Path to candidate emela binary")
    parser.add_argument("--old-label", default="old", help="Display label for baseline")
    parser.add_argument("--new-label", default="new", help="Display label for candidate")
    parser.add_argument("--rounds", type=int, default=5, help="Interleaved measurement rounds")
    parser.add_argument("--out-dir", type=Path, default=None, help="Build scratch directory")
    args = parser.parse_args()

    wasmtime = resolve_bin("wasmtime")
    node = resolve_bin("node")
    bun = resolve_bin("bun")

    tmp_ctx = None
    if args.out_dir is None:
        tmp_ctx = tempfile.TemporaryDirectory(prefix="emela-bench-cmp-")
        out_dir = Path(tmp_ctx.name)
    else:
        out_dir = args.out_dir
        out_dir.mkdir(parents=True, exist_ok=True)

    try:
        print(f"Building {BENCH_DIR} with {args.old_label} and {args.new_label}...", flush=True)
        p_old = build_version(out_dir / "old", args.old.resolve())
        p_new = build_version(out_dir / "new", args.new.resolve())

        print(f"\n## Output sizes (bytes)")
        print(f"| Target | {args.old_label} | {args.new_label} | Delta |")
        print("| --- | ---: | ---: | ---: |")
        for t in ["native", "wasm", "js"]:
            so = p_old[t].stat().st_size
            sn = p_new[t].stat().st_size
            pct = (sn - so) / so * 100.0
            print(f"| {t} | {so:,} | {sn:,} | {pct:+.1f}% |")

        cmds_old = {
            "native": [str(p_old["native"])],
            "wasm": [wasmtime, "-S", "p3=y", str(p_old["wasm"])],
            "node": [node, str(p_old["js"])],
            "bun": [bun, str(p_old["js"])],
        }
        cmds_new = {
            "native": [str(p_new["native"])],
            "wasm": [wasmtime, "-S", "p3=y", str(p_new["wasm"])],
            "node": [node, str(p_new["js"])],
            "bun": [bun, str(p_new["js"])],
        }

        startup_old, startup_new = {}, {}
        print("\n## Startup overhead (noop 1, median ms)")
        for t in ["native", "wasm", "node", "bun"]:
            so, sn, _ = interleaved(cmds_old[t] + ["noop", "1"], cmds_new[t] + ["noop", "1"], rounds=7)
            startup_old[t] = so
            startup_new[t] = sn
            print(f"- {t}: {so:.1f} ms -> {sn:.1f} ms", flush=True)

        run_group(
            "Core 11 workloads",
            CORE_BENCHES,
            cmds_old,
            cmds_new,
            startup_old,
            startup_new,
            p_old["alloc"],
            p_new["alloc"],
            args.rounds,
        )
        run_group(
            "Targeted v0.30.0 optimization patterns",
            PATTERN_BENCHES,
            cmds_old,
            cmds_new,
            startup_old,
            startup_new,
            p_old["alloc"],
            p_new["alloc"],
            args.rounds,
        )
    finally:
        if tmp_ctx is not None:
            tmp_ctx.cleanup()


if __name__ == "__main__":
    main()
