#!/usr/bin/env python3
"""Interleaved A/B benchmark comparing baseline (git HEAD) runtime.mjs vs modified runtime.mjs
on Node 26 (V8) and Bun 1.5 (JSC) using time.monotonic_ns().
"""

import shutil
import statistics
import subprocess
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
EMELA_DIR = ROOT.parent / "emela"
JS_DIR = ROOT / "target" / "emela" / "js"
AB_DIR = ROOT / "target" / "ab-scmp"


def resolve_bin(name: str) -> str:
    r = subprocess.run(["mise", "which", name], capture_output=True, text=True)
    if r.returncode == 0 and r.stdout.strip():
        return r.stdout.strip()
    return shutil.which(name) or name


def setup_dirs() -> tuple[Path, Path]:
    old_dir = AB_DIR / "old"
    new_dir = AB_DIR / "new"
    for d in (old_dir, new_dir):
        if d.exists():
            shutil.rmtree(d)
        shutil.copytree(JS_DIR, d)
    # Restore git HEAD runtime.mjs into old_dir
    old_rt = subprocess.run(
        ["git", "-C", str(EMELA_DIR), "show", "HEAD:crates/emela-codegen-js/src/runtime.mjs"],
        check=True,
        capture_output=True,
        text=True,
    ).stdout
    (old_dir / "emela_runtime.mjs").write_text(old_rt)
    return old_dir, new_dir


def run_once(cmd: list[str]) -> tuple[float, str]:
    t0 = time.monotonic_ns()
    r = subprocess.run(cmd, check=True, capture_output=True, text=True)
    t1 = time.monotonic_ns()
    return (t1 - t0) / 1e6, r.stdout.strip()


def interleaved_ab(bin_path: str, old_dir: Path, new_dir: Path, bench: str, n: int, rounds: int = 7):
    old_cmd = [bin_path, str(old_dir / "main.mjs"), bench, str(n)]
    new_cmd = [bin_path, str(new_dir / "main.mjs"), bench, str(n)]
    # Startup measurement (interleaved)
    s_old, s_new = [], []
    for _ in range(3):
        t, _ = run_once([bin_path, str(old_dir / "main.mjs"), "noop", "1"])
        s_old.append(t)
        t, _ = run_once([bin_path, str(new_dir / "main.mjs"), "noop", "1"])
        s_new.append(t)
    base_old = statistics.median(s_old)
    base_new = statistics.median(s_new)

    # Warmup
    _, out_o = run_once(old_cmd)
    _, out_n = run_once(new_cmd)
    assert out_o == out_n, f"Output mismatch: {out_o} != {out_n}"

    old_ts, new_ts = [], []
    for r in range(rounds):
        if r % 2 == 0:
            to, oo = run_once(old_cmd)
            tn, on = run_once(new_cmd)
        else:
            tn, on = run_once(new_cmd)
            to, oo = run_once(old_cmd)
        assert oo == on == out_o
        old_ts.append(max(0.1, to - base_old))
        new_ts.append(max(0.1, tn - base_new))
    mo = statistics.median(old_ts)
    mn = statistics.median(new_ts)
    return mo, mn, mo / mn


def micro_unicode_ab(bin_path: str, old_dir: Path, new_dir: Path) -> None:
    script = f"""
import {{ $scmp as oldCmp }} from {str(old_dir / "emela_runtime.mjs")!r};
import {{ $scmp as newCmp }} from {str(new_dir / "emela_runtime.mjs")!r};

const cases = [
  ["ascii_map_keys", "general/project_17/channel_512", "general/project_17/channel_513", 2_000_000],
  ["ascii_equal", "general/project_17/channel_512", "general/project_17/channel_512", 5_000_000],
  ["bmp_vs_emoji", "prefix_｡_suffix", "prefix_😀_suffix", 2_000_000],
  ["emoji_low_surr", "prefix_😀_suffix", "prefix_😁_suffix", 2_000_000],
  ["japanese_cjk", "東京工業大学データ構造とアルゴリズム", "東京工業大学データ構造とアルゴリズミ", 1_000_000],
];

function bench(fn, a, b, n) {{
  let s = 0;
  const t0 = performance.now();
  for (let i = 0; i < n; i++) s += fn(a, b) < 0 ? 1 : 0;
  return [performance.now() - t0, s];
}}

for (const [name, a, b, n] of cases) {{
  bench(oldCmp, a, b, 50_000);
  bench(newCmp, a, b, 50_000);
  const oTimes = [], nTimes = [];
  let so = 0, sn = 0;
  for (let r = 0; r < 5; r++) {{
    const [to, s1] = bench(oldCmp, a, b, n);
    const [tn, s2] = bench(newCmp, a, b, n);
    so = s1; sn = s2;
    oTimes.push(to); nTimes.push(tn);
  }}
  if (so !== sn) throw new Error(`mismatch on ${{name}}`);
  oTimes.sort((x, y) => x - y);
  nTimes.sort((x, y) => x - y);
  const mo = oTimes[2], mn = nTimes[2];
  console.log(`  ${{name.padEnd(16)}} old=${{mo.toFixed(1).padStart(7)}} ms  new=${{mn.toFixed(1).padStart(7)}} ms  speedup=${{(mo / mn).toFixed(1).padStart(5)}}x`);
}}
"""
    r = subprocess.run([bin_path, "--input-type=module", "-e", script] if "node" in Path(bin_path).name else [bin_path, "-e", script], check=True, capture_output=True, text=True)
    print(r.stdout.rstrip())


def main() -> None:
    old_dir, new_dir = setup_dirs()
    for rt in ("node", "bun"):
        bin_path = resolve_bin(rt)
        print(f"=== {rt.upper()} ({bin_path}) — End-to-End Emela Benchmarks (net compute, median of 7) ===")
        for bench, n in [("map_str", 50000), ("array_sort_str", 40), ("json_roundtrip", 40)]:
            mo, mn, sp = interleaved_ab(bin_path, old_dir, new_dir, bench, n)
            print(f"  {bench:<16} old={mo:7.1f} ms  new={mn:7.1f} ms  speedup={sp:5.2f}x", flush=True)
        print(f"--- {rt.upper()} — Micro Unicode Cases (median of 5) ---")
        micro_unicode_ab(bin_path, old_dir, new_dir)
        print()


if __name__ == "__main__":
    main()
