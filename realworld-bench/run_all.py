#!/usr/bin/env python3
"""Build, cross-check and time every realworld-bench implementation (see SPEC.md).

Reported per scenario and target, as medians over `--rounds`:

- cold:   wall time of a whole process running the scenario once (`warmup=0 iters=1`)
- steady: (T(warmup + iters) - T(warmup)) / iters, where T(n) is the wall time of a
          process running the scenario n times, so startup and JIT warmup cancel out

Uses time.monotonic_ns() because the WSL2 wall clock jumps.

Examples:
    python3 run_all.py
    python3 run_all.py --only rust,go,emela,json_pipeline --rounds 5
    python3 run_all.py --emela ../emela-2/target/release/emela
"""

import argparse
import hashlib
import json
import os
import shutil
import statistics
import subprocess
import sys
import time
import urllib.request
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parent
BUILD_DIR = ROOT / "build"
EMELA_DIR = ROOT / "emela"
WORKSPACE_EMELA = ROOT.parent / "emela" / "target" / "release" / "emela"

GSON_VERSION = "2.15.0"
GSON_URL = f"https://repo1.maven.org/maven2/com/google/code/gson/gson/{GSON_VERSION}/gson-{GSON_VERSION}.jar"
GSON_SHA256 = "96d3dd843dc2911de01cdabcd50064cb9e860353102a0a78c96fd833d396fc7d"
GSON_JAR = ROOT / "kotlin" / "libs" / f"gson-{GSON_VERSION}.jar"

# Relative to ROOT, the working directory of every run, so that WASI can preopen it.
SCENARIOS = {
    "json_pipeline": "data/orders.json",
    "log_analyzer": "data/access.log",
    "ast_eval": "data/exprs.txt",
    "frame_codec": "data/frames.txt",
}
PARITY_ARGS = [(0, 1), (1, 2)]

JIT_TARGETS = {
    "kotlin",
    "ts-node",
    "ts-bun",
    "emela-node",
    "emela-bun",
    "gleam-node",
    "gleam-bun",
    "moonbit-node",
    "moonbit-bun",
}


class BenchError(Exception):
    pass


@dataclass(frozen=True)
class Target:
    command: list[str]
    artifacts: list[Path]
    env: dict[str, str] = field(default_factory=dict)

    def size(self) -> int:
        return sum(path.stat().st_size for path in self.artifacts)


def find_tool(name: str) -> str:
    if path := shutil.which(name):
        return path
    moon_candidate = Path.home() / ".moon" / "bin" / name
    if moon_candidate.is_file():
        return str(moon_candidate)
    if shutil.which("mise"):
        result = subprocess.run(["mise", "which", name], cwd=ROOT, capture_output=True, text=True)
        if result.returncode == 0:
            return result.stdout.strip()
    raise BenchError(f"`{name}` was found neither in PATH nor by `mise which`")


def run_build(command: list[str], cwd: Path = ROOT, extra_env: dict[str, str] | None = None) -> None:
    env = os.environ.copy()
    if extra_env:
        env.update(extra_env)
    result = subprocess.run(command, cwd=cwd, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    if result.returncode != 0:
        raise BenchError(f"`{' '.join(command)}` exited with {result.returncode}\n{result.stdout}")


def ensure_data() -> None:
    if not all((ROOT / path).exists() for path in SCENARIOS.values()):
        print("[data] generating", flush=True)
        subprocess.run([sys.executable, str(ROOT / "gen_data.py")], check=True)


def ensure_gson() -> None:
    if GSON_JAR.exists():
        return
    print(f"[kotlin] downloading {GSON_URL}", flush=True)
    with urllib.request.urlopen(GSON_URL, timeout=60) as response:
        content = response.read()
    if hashlib.sha256(content).hexdigest() != GSON_SHA256:
        raise BenchError(f"checksum mismatch: {GSON_URL}")
    GSON_JAR.parent.mkdir(parents=True, exist_ok=True)
    partial = GSON_JAR.with_suffix(".part")
    partial.write_bytes(content)
    partial.rename(GSON_JAR)


def build_rust(_names: list[str], build: bool) -> dict[str, Target]:
    if build:
        run_build([find_tool("cargo"), "build", "--release", "--locked"], ROOT / "rust")
    binary = ROOT / "rust" / "target" / "release" / "realworld-bench"
    return {"rust": Target([str(binary)], [binary])}


def build_go(_names: list[str], build: bool) -> dict[str, Target]:
    binary = ROOT / "go" / "bench-go"
    if build:
        run_build([find_tool("go"), "build", "-o", binary.name, "."], ROOT / "go")
    return {"go": Target([str(binary)], [binary])}


def build_kotlin(_names: list[str], build: bool) -> dict[str, Target]:
    jar = ROOT / "kotlin" / "build" / "bench.jar"
    if build:
        ensure_gson()
        run_build([
            find_tool("kotlinc"), str(ROOT / "kotlin" / "Main.kt"),
            "-cp", str(GSON_JAR), "-include-runtime", "-d", str(jar),
        ])
    command = [find_tool("java"), "-cp", f"{jar}:{GSON_JAR}", "MainKt"]
    return {"kotlin": Target(command, [jar, GSON_JAR])}


def build_ts(names: list[str], _build: bool) -> dict[str, Target]:
    source = ROOT / "ts" / "main.ts"
    return {name: Target([find_tool(name.removeprefix("ts-")), str(source)], [source]) for name in names}


def build_python(_names: list[str], _build: bool) -> dict[str, Target]:
    source = ROOT / "python" / "main.py"
    return {"python": Target([find_tool("python3"), str(source)], [source])}


def build_gleam(names: list[str], build: bool) -> dict[str, Target]:
    gleam_dir = ROOT / "gleam"
    gleam_bin = find_tool("gleam")
    erl_dir = str(Path(find_tool("erl")).parent)
    gleam_bin_dir = str(Path(gleam_bin).parent)
    extra_path = f"{erl_dir}:{gleam_bin_dir}:{os.environ.get('PATH', '')}"
    extra_env = {"PATH": extra_path}
    if build:
        if "gleam-beam" in names:
            run_build([gleam_bin, "export", "erlang-shipment"], gleam_dir, extra_env)
        if any(n in names for n in ("gleam-node", "gleam-bun")):
            run_build([gleam_bin, "build", "--target", "javascript"], gleam_dir, extra_env)
    targets: dict[str, Target] = {}
    for name in names:
        if name == "gleam-beam":
            entry = gleam_dir / "build" / "erlang-shipment" / "entrypoint.sh"
            beam_files = sorted((gleam_dir / "build" / "erlang-shipment").rglob("*.beam"))
            targets[name] = Target([str(entry), "run"], beam_files or [entry], extra_env)
        else:
            runtime = find_tool(name.removeprefix("gleam-"))
            entry = gleam_dir / "main.mjs"
            js_files = sorted((gleam_dir / "build" / "dev" / "javascript").rglob("*.mjs"))
            targets[name] = Target([runtime, str(entry)], [entry, *js_files])
    return targets


def build_moonbit(names: list[str], build: bool) -> dict[str, Target]:
    mb_dir = ROOT / "moonbit"
    moon_bin = find_tool("moon")
    target_map = {
        "moonbit-native": "native",
        "moonbit-node": "js",
        "moonbit-bun": "js",
        "moonbit-wasm": "wasm",
        "moonbit-wasm-gc": "wasm-gc",
    }
    if build:
        for mb_target in sorted({target_map[n] for n in names}):
            run_build([moon_bin, "-C", str(mb_dir), "build", "--release", "--target", mb_target], ROOT)
    targets: dict[str, Target] = {}
    for name in names:
        if name == "moonbit-native":
            exe = mb_dir / "_build" / "native" / "release" / "build" / "cmd" / "main" / "main.exe"
            targets[name] = Target([str(exe)], [exe])
        elif name in ("moonbit-node", "moonbit-bun"):
            js = mb_dir / "_build" / "js" / "release" / "build" / "cmd" / "main" / "main.js"
            runtime = find_tool(name.removeprefix("moonbit-"))
            targets[name] = Target([runtime, str(js)], [js])
        elif name == "moonbit-wasm":
            wasm = mb_dir / "_build" / "wasm" / "release" / "build" / "cmd" / "main" / "main.wasm"
            targets[name] = Target([find_tool("moonrun"), str(wasm)], [wasm])
        elif name == "moonbit-wasm-gc":
            wasm = mb_dir / "_build" / "wasm-gc" / "release" / "build" / "cmd" / "main" / "main.wasm"
            targets[name] = Target([find_tool("moonrun"), str(wasm)], [wasm])
    return targets


def build_emela(names: list[str], build: bool, compiler: str) -> dict[str, Target]:
    backends = {"emela-native": "native", "emela-wasm": "wasm", "emela-node": "js", "emela-bun": "js"}
    if build:
        for backend in sorted({backends[name] for name in names}):
            run_build([
                compiler, "build", "--target", backend,
                "--out-dir", str(BUILD_DIR / "emela" / backend), str(EMELA_DIR),
            ])
    native = BUILD_DIR / "emela" / "native" / "main"
    wasm = BUILD_DIR / "emela" / "wasm" / "main.wasm"
    js_dir = BUILD_DIR / "emela" / "js"
    targets = {}
    for name in names:
        if name == "emela-native":
            targets[name] = Target([str(native)], [native])
        elif name == "emela-wasm":
            command = [find_tool("wasmtime"), "run", "-S", "p3=y", "--dir", ".", str(wasm)]
            targets[name] = Target(command, [wasm])
        else:
            runtime = find_tool(name.removeprefix("emela-"))
            targets[name] = Target([runtime, str(js_dir / "main.mjs")], sorted(js_dir.rglob("*.mjs")))
    return targets


LANGUAGES: dict[str, list[str]] = {
    "emela": ["emela-native", "emela-wasm", "emela-node", "emela-bun"],
    "rust": ["rust"],
    "go": ["go"],
    "kotlin": ["kotlin"],
    "ts": ["ts-node", "ts-bun"],
    "python": ["python"],
    "gleam": ["gleam-beam", "gleam-node", "gleam-bun"],
    "moonbit": ["moonbit-native", "moonbit-wasm", "moonbit-wasm-gc", "moonbit-node", "moonbit-bun"],
}


def parse_only(only: str | None) -> tuple[list[str], list[str]]:
    """Split `--only` into the selected scenarios and targets; an unmentioned kind means all."""
    all_targets = [name for names in LANGUAGES.values() for name in names]
    scenarios, targets = set(), set()
    for word in filter(None, (w.strip() for w in (only or "").split(","))):
        if word in SCENARIOS:
            scenarios.add(word)
        elif word in LANGUAGES:
            targets.update(LANGUAGES[word])
        elif word in all_targets:
            targets.add(word)
        else:
            known = ", ".join(dict.fromkeys([*SCENARIOS, *LANGUAGES, *all_targets]))
            raise BenchError(f"unknown --only value `{word}` (known: {known})")
    return (
        [name for name in SCENARIOS if name in scenarios or not scenarios],
        [name for name in all_targets if name in targets or not targets],
    )


def resolve_emela(path: str | None) -> str:
    if path is not None:
        compiler = Path(path).resolve()
        if not compiler.is_file():
            raise BenchError(f"--emela: no such file: {compiler}")
        return str(compiler)
    return str(WORKSPACE_EMELA) if WORKSPACE_EMELA.exists() else find_tool("emela")


def build_all(selected: list[str], build: bool, emela: str | None) -> tuple[dict[str, Target], bool]:
    """Build the languages in parallel. Returns the usable targets and whether everything succeeded."""
    builders: dict[str, Callable[[list[str], bool], dict[str, Target]]] = {
        "emela": lambda names, b: build_emela(names, b, resolve_emela(emela)),
        "rust": build_rust,
        "go": build_go,
        "kotlin": build_kotlin,
        "ts": build_ts,
        "python": build_python,
        "gleam": build_gleam,
        "moonbit": build_moonbit,
    }
    dirs = {
        "emela": EMELA_DIR,
        "rust": ROOT / "rust",
        "go": ROOT / "go",
        "kotlin": ROOT / "kotlin",
        "ts": ROOT / "ts",
        "python": ROOT / "python",
        "gleam": ROOT / "gleam",
        "moonbit": ROOT / "moonbit",
    }
    targets: dict[str, Target] = {}
    ok = True
    with ThreadPoolExecutor() as pool:
        jobs = {}
        for language, all_names in LANGUAGES.items():
            names = [name for name in all_names if name in selected]
            if not names:
                continue
            if not dirs[language].is_dir():
                print(f"[{language}] skipped: {language}/ does not exist", flush=True)
                continue
            jobs[language] = pool.submit(builders[language], names, build)
        for language, job in jobs.items():
            try:
                built = job.result()
                missing = [str(p) for t in built.values() for p in t.artifacts if not p.exists()]
                if missing:
                    raise BenchError(f"missing build output: {', '.join(missing)}")
                targets.update(built)
                print(f"[{language}] ready", flush=True)
            except (BenchError, OSError) as error:
                ok = False
                print(f"[{language}] FAILED: {error}", file=sys.stderr, flush=True)
    # Preserve canonical LANGUAGES order
    ordered = {name: targets[name] for names in LANGUAGES.values() for name in names if name in targets}
    return ordered, ok


def execute(target: Target, scenario: str, warmup: int, iters: int) -> tuple[float, bytes]:
    """Run once and return the elapsed milliseconds and the raw stdout."""
    command = [*target.command, scenario, SCENARIOS[scenario], str(warmup), str(iters)]
    env = None
    if target.env:
        env = os.environ.copy()
        env.update(target.env)
    start = time.monotonic_ns()
    result = subprocess.run(command, cwd=ROOT, env=env, capture_output=True)
    elapsed_ms = (time.monotonic_ns() - start) / 1e6
    if result.returncode != 0:
        stderr = result.stderr.decode(errors="replace")
        raise BenchError(f"`{' '.join(command)}` exited with {result.returncode}\n{stderr}")
    return elapsed_ms, result.stdout


def check_parity(targets: dict[str, Target], scenarios: list[str]) -> bool:
    print("\n== stdout parity ==")
    ok = True

    def output_of(target: Target, scenario: str, warmup: int, iters: int) -> bytes:
        try:
            return execute(target, scenario, warmup, iters)[1]
        except BenchError as error:
            return f"FAILED: {error}".encode()

    with ThreadPoolExecutor(max_workers=4) as pool:
        for scenario in scenarios:
            for warmup, iters in PARITY_ARGS:
                outputs = pool.map(lambda t: output_of(t, scenario, warmup, iters), targets.values())
                by_output: dict[bytes, list[str]] = {}
                for name, output in zip(targets, outputs):
                    by_output.setdefault(output, []).append(name)
                agreed = len(by_output) == 1 and not next(iter(by_output)).startswith(b"FAILED")
                ok &= agreed
                print(f"[{'ok' if agreed else 'MISMATCH'}] {scenario} warmup={warmup} iters={iters}", flush=True)
                for output, names in by_output.items():
                    text = repr(output) if not agreed else output.decode().rstrip("\n")
                    print(f"  {text}" + ("" if agreed else f"  <- {', '.join(names)}"), flush=True)
    return ok


def calibrate(name: str, target: Target, scenario: str, target_ms: float) -> tuple[int, int]:
    """Choose (warmup, iters) so that the measured delta is ~target_ms and JITs are warm."""
    t1, _ = execute(target, scenario, 0, 1)
    t2, _ = execute(target, scenario, 0, 3)
    per_iter = max((t2 - t1) / 2.0, 0.2)
    iters = max(3, min(200, int(round(target_ms / per_iter))))
    if name == "kotlin":
        # JVM C2 JIT needs enough iterations to tier up cleanly, capped to keep runtime reasonable.
        warmup = max(20, min(80, int(round(800.0 / per_iter))))
    elif name in JIT_TARGETS:
        warmup = max(8, min(40, int(round(300.0 / per_iter))))
    elif name in ("python", "gleam-beam"):
        warmup = 1
    else:
        warmup = 3
    return warmup, iters


def measure(
    targets: dict[str, Target],
    scenario: str,
    fixed_warmup: int | None,
    fixed_iters: int | None,
    rounds: int,
    target_ms: float,
) -> dict[str, dict[str, object]]:
    plan: dict[str, tuple[int, int]] = {}
    for name, target in targets.items():
        if fixed_warmup is not None and fixed_iters is not None:
            plan[name] = (fixed_warmup, fixed_iters)
        else:
            w, it = calibrate(name, target, scenario, target_ms)
            plan[name] = (fixed_warmup or w, fixed_iters or it)

    cold: dict[str, list[float]] = {name: [] for name in targets}
    steady: dict[str, list[float]] = {name: [] for name in targets}
    # Interleaving the targets spreads machine-wide noise evenly over them.
    for _ in range(rounds):
        for name, target in targets.items():
            w, it = plan[name]
            cold[name].append(execute(target, scenario, 0, 1)[0])
            # `iters` must be positive, so T(warmup) runs the last warmup iteration as a measured one.
            base, _ = execute(target, scenario, w - 1, 1)
            full, _ = execute(target, scenario, w - 1, 1 + it)
            steady[name].append((full - base) / it)

    print(f"\n{scenario:<16} {'cold ms':>9} {'steady ms/iter':>15} {'min..max':>17} {'(w,it)':>10}")
    results: dict[str, dict[str, object]] = {}
    for name in targets:
        w, it = plan[name]
        c_med = statistics.median(cold[name])
        s_med = statistics.median(steady[name])
        s_min = min(steady[name])
        s_max = max(steady[name])
        spread = f"{s_min:.2f}..{s_max:.2f}"
        print(
            f"  {name:<15} {c_med:>9.1f} {s_med:>15.2f} {spread:>17} {f'({w},{it})':>10}",
            flush=True,
        )
        results[name] = {
            "cold_ms": round(c_med, 3),
            "steady_ms": round(s_med, 4),
            "steady_min_ms": round(s_min, 4),
            "steady_max_ms": round(s_max, 4),
            "warmup": w,
            "iters": it,
            "cold_samples": [round(x, 3) for x in cold[name]],
            "steady_samples": [round(x, 4) for x in steady[name]],
        }
    return results


def positive_int(text: str) -> int:
    value = int(text)
    if value < 1:
        raise argparse.ArgumentTypeError("must be at least 1")
    return value


def main() -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--only", help="comma-separated scenarios, languages or targets (default: all)")
    parser.add_argument("--emela", metavar="PATH", help="Emela compiler binary (default: ../emela release build, then PATH)")
    parser.add_argument("--warmup", type=positive_int, default=None, help="fixed warmup iterations (default: auto per target)")
    parser.add_argument("--iters", type=positive_int, default=None, help="fixed measured iterations (default: auto per target)")
    parser.add_argument("--target-ms", type=float, default=350.0, help="target measurement window in ms for auto calibration")
    parser.add_argument("--rounds", type=positive_int, default=5)
    parser.add_argument("--no-build", action="store_true", help="reuse existing build outputs")
    parser.add_argument("--parity-only", action="store_true", help="skip the timing runs")
    parser.add_argument("--json-out", metavar="PATH", help="write full benchmark results as JSON")
    args = parser.parse_args()

    try:
        scenarios, selected = parse_only(args.only)
        ensure_data()
        targets, ok = build_all(selected, not args.no_build, args.emela)
        if not targets:
            raise BenchError("nothing to run")
        if not check_parity(targets, scenarios):
            raise BenchError("outputs differ; not timing (use --only to leave a target out)")
        all_results: dict[str, object] = {
            "rounds": args.rounds,
            "target_ms": args.target_ms,
            "scenarios": {},
            "sizes_bytes": {name: target.size() for name, target in targets.items()},
        }
        if not args.parity_only:
            mode = (
                f"warmup={args.warmup} iters={args.iters}"
                if args.warmup and args.iters
                else f"auto (~{args.target_ms:.0f} ms window)"
            )
            print(f"\n== timing: {mode}, median of {args.rounds} rounds ==")
            for scenario in scenarios:
                all_results["scenarios"][scenario] = measure(
                    targets, scenario, args.warmup, args.iters, args.rounds, args.target_ms
                )
        print("\n== output size ==")
        for name, target in targets.items():
            print(f"  {name:<15} {target.size() / 1024:>10.1f} KiB  ({len(target.artifacts)} files)")
        if args.json_out:
            out_path = Path(args.json_out)
            out_path.parent.mkdir(parents=True, exist_ok=True)
            out_path.write_text(json.dumps(all_results, indent=2) + "\n", encoding="utf-8")
            print(f"\n[json] wrote {out_path}")
    except BenchError as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
