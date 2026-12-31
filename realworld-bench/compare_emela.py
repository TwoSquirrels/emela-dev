#!/usr/bin/env python3
"""Compare two Emela compiler versions across the 4 realworld-bench scenarios.

Builds realworld-bench/emela with --old and --new for native, wasm, and js
(plus an EMELA_ALLOC_STATS native build for heap allocation counts), verifies
byte-for-byte stdout parity across all 8 runtime configurations, and runs
interleaved cold + steady timing rounds.

Example:
    python3 realworld-bench/compare_emela.py \
      --old emela/.claude/v0293/target/release/emela \
      --new emela/target/release/emela \
      --old-label v0.29.3 \
      --new-label v0.30.0 \
      --rounds 5 --target-ms 350
"""

import argparse
import json
import math
import os
import shutil
import statistics
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

import run_all  # noqa: E402

RUNTIMES = ("native", "wasm", "node", "bun")


def build_version(compiler: str, out_root: Path) -> tuple[dict[str, run_all.Target], Path]:
    out_root.mkdir(parents=True, exist_ok=True)
    for backend in ("native", "wasm", "js"):
        run_all.run_build(
            [
                compiler,
                "build",
                "--target",
                backend,
                "--out-dir",
                str(out_root / backend),
                str(run_all.EMELA_DIR),
            ]
        )

    alloc_dir = out_root / "native_alloc"
    run_all.run_build(
        [
            compiler,
            "build",
            "--target",
            "native",
            "--out-dir",
            str(alloc_dir),
            str(run_all.EMELA_DIR),
        ],
        extra_env={"EMELA_CC_ARGS": "-DEMELA_ALLOC_STATS"},
    )
    alloc_bin = alloc_dir / "main"

    native = out_root / "native" / "main"
    wasm = out_root / "wasm" / "main.wasm"
    js_dir = out_root / "js"
    targets = {
        "native": run_all.Target([str(native)], [native]),
        "wasm": run_all.Target(
            [run_all.find_tool("wasmtime"), "run", "-S", "p3=y", "--dir", ".", str(wasm)],
            [wasm],
        ),
        "node": run_all.Target(
            [run_all.find_tool("node"), str(js_dir / "main.mjs")],
            sorted(js_dir.rglob("*.mjs")),
        ),
        "bun": run_all.Target(
            [run_all.find_tool("bun"), str(js_dir / "main.mjs")],
            sorted(js_dir.rglob("*.mjs")),
        ),
    }
    return targets, alloc_bin


def measure_allocs(alloc_bin: Path, scenario: str) -> int:
    cmd = [str(alloc_bin), scenario, run_all.SCENARIOS[scenario], "0", "1"]
    result = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True, check=True)
    for line in result.stderr.splitlines():
        if line.startswith("emela-alloc-total "):
            return int(line.split()[1])
    return -1


def main() -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--old", required=True, metavar="PATH", help="old emela binary")
    parser.add_argument(
        "--new",
        default=None,
        metavar="PATH",
        help="new emela binary (default: ../emela/target/release/emela)",
    )
    parser.add_argument("--old-label", default="old")
    parser.add_argument("--new-label", default="new")
    parser.add_argument("--rounds", type=run_all.positive_int, default=5)
    parser.add_argument("--target-ms", type=float, default=350.0)
    parser.add_argument(
        "--out-dir",
        default=str(run_all.BUILD_DIR / "compare"),
        help="directory for build outputs",
    )
    parser.add_argument("--json-out", metavar="PATH", help="write full results as JSON")
    args = parser.parse_args()

    old_compiler = run_all.resolve_emela(args.old)
    new_compiler = run_all.resolve_emela(args.new)
    out_dir = Path(args.out_dir).resolve()

    run_all.ensure_data()
    print(f"[build] {args.old_label}: {old_compiler}", flush=True)
    old_targets, old_alloc = build_version(old_compiler, out_dir / "old")
    print(f"[build] {args.new_label}: {new_compiler}", flush=True)
    new_targets, new_alloc = build_version(new_compiler, out_dir / "new")

    combined_targets = {
        **{f"old-{r}": old_targets[r] for r in RUNTIMES},
        **{f"new-{r}": new_targets[r] for r in RUNTIMES},
    }
    scenarios = list(run_all.SCENARIOS)
    if not run_all.check_parity(combined_targets, scenarios):
        print("error: stdout parity check failed", file=sys.stderr)
        return 1

    sizes = {}
    print(f"\n== output size ({args.old_label} -> {args.new_label}) ==")
    for rt in ("native", "wasm", "node"):
        label = "js" if rt == "node" else rt
        so = old_targets[rt].size()
        sn = new_targets[rt].size()
        pct = (sn - so) / so * 100.0
        sizes[label] = {"old_bytes": so, "new_bytes": sn, "delta_pct": round(pct, 2)}
        print(f"  {label:<8} {so:>10,} B -> {sn:>10,} B ({pct:+.1f}%)", flush=True)

    results: dict[str, object] = {
        "old_label": args.old_label,
        "new_label": args.new_label,
        "rounds": args.rounds,
        "target_ms": args.target_ms,
        "sizes": sizes,
        "scenarios": {},
    }

    steady_ratios: dict[str, list[float]] = {rt: [] for rt in RUNTIMES}
    cold_ratios: dict[str, list[float]] = {rt: [] for rt in RUNTIMES}

    print(f"\n== timing: auto (~{args.target_ms:.0f} ms window), interleaved median of {args.rounds} rounds ==")
    for scenario in scenarios:
        sc_res: dict[str, object] = {"runtimes": {}}
        print(f"\n[{scenario}]", flush=True)
        for rt in RUNTIMES:
            to = old_targets[rt]
            tn = new_targets[rt]
            wo, ito = run_all.calibrate(f"emela-{rt}", to, scenario, args.target_ms)
            wn, itn = run_all.calibrate(f"emela-{rt}", tn, scenario, args.target_ms)

            cold_o, cold_n = [], []
            steady_o, steady_n = [], []
            for r in range(args.rounds):
                pair = [("old", to, wo, ito), ("new", tn, wn, itn)]
                if r % 2 == 1:
                    pair.reverse()
                for tag, tgt, w, it in pair:
                    c_ms, _ = run_all.execute(tgt, scenario, 0, 1)
                    base, _ = run_all.execute(tgt, scenario, w - 1, 1)
                    full, _ = run_all.execute(tgt, scenario, w - 1, 1 + it)
                    s_ms = (full - base) / it
                    if tag == "old":
                        cold_o.append(c_ms)
                        steady_o.append(s_ms)
                    else:
                        cold_n.append(c_ms)
                        steady_n.append(s_ms)

            co_med = statistics.median(cold_o)
            cn_med = statistics.median(cold_n)
            so_med = statistics.median(steady_o)
            sn_med = statistics.median(steady_n)
            s_ratio = so_med / sn_med
            c_ratio = co_med / cn_med
            steady_ratios[rt].append(s_ratio)
            cold_ratios[rt].append(c_ratio)

            print(
                f"  {rt:<8} steady: {so_med:7.2f} -> {sn_med:7.2f} ms/iter ({s_ratio:5.2f}x)  "
                f"cold: {co_med:6.1f} -> {cn_med:6.1f} ms ({c_ratio:4.2f}x)  "
                f"plan: ({wo},{ito}) vs ({wn},{itn})",
                flush=True,
            )
            sc_res["runtimes"][rt] = {
                "old_steady_ms": round(so_med, 4),
                "new_steady_ms": round(sn_med, 4),
                "steady_speedup": round(s_ratio, 4),
                "old_cold_ms": round(co_med, 3),
                "new_cold_ms": round(cn_med, 3),
                "cold_speedup": round(c_ratio, 4),
                "old_plan": [wo, ito],
                "new_plan": [wn, itn],
                "old_steady_samples": [round(x, 4) for x in steady_o],
                "new_steady_samples": [round(x, 4) for x in steady_n],
                "old_cold_samples": [round(x, 3) for x in cold_o],
                "new_cold_samples": [round(x, 3) for x in cold_n],
            }

        ao = measure_allocs(old_alloc, scenario)
        an = measure_allocs(new_alloc, scenario)
        apct = (an - ao) / ao * 100.0 if ao > 0 else 0.0
        sc_res["native_allocs"] = {
            "old": ao,
            "new": an,
            "delta_pct": round(apct, 2),
        }
        print(f"  allocs   {ao:,} -> {an:,} ({apct:+.1f}%)", flush=True)
        results["scenarios"][scenario] = sc_res

    geomean = {}
    print("\n== geometric mean (steady speedup) ==")
    for rt in RUNTIMES:
        gm = math.exp(sum(math.log(x) for x in steady_ratios[rt]) / len(steady_ratios[rt]))
        geomean[rt] = round(gm, 4)
        print(f"  {rt:<8} {gm:.2f}x", flush=True)
    results["geomean_steady_speedup"] = geomean

    if args.json_out:
        out_path = Path(args.json_out)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(json.dumps(results, indent=2) + "\n", encoding="utf-8")
        print(f"\n[json] wrote {out_path}", flush=True)

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
