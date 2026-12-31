#!/usr/bin/env python3
"""Generate deterministic input datasets for realworld-bench."""
from __future__ import annotations

import json
import random
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DATA_DIR = ROOT / "data"


def gen_orders(path: Path) -> None:
    rng = random.Random(20261231_1)
    categories = [
        "audio", "books", "cameras", "clothing", "coffee", "electronics",
        "furniture", "games", "kitchen", "office", "outdoors", "toys",
    ]
    valid_statuses = ["paid", "paid", "paid", "shipped", "shipped", "refunded"]
    orders = []
    for i in range(5000):
        r = rng.random()
        if r < 0.015:
            # Invalid: negative or zero amount
            orders.append({
                "id": f"ord-{i:05d}",
                "category": rng.choice(categories),
                "amount_cents": -rng.randint(1, 5000),
                "status": "paid",
            })
        elif r < 0.030:
            # Invalid: unknown status
            orders.append({
                "id": f"ord-{i:05d}",
                "category": rng.choice(categories),
                "amount_cents": rng.randint(100, 50000),
                "status": rng.choice(["cancelled", "pending", "unknown"]),
            })
        elif r < 0.045:
            # Invalid: empty id
            orders.append({
                "id": "",
                "category": rng.choice(categories),
                "amount_cents": rng.randint(100, 50000),
                "status": "paid",
            })
        elif r < 0.055:
            # Invalid: missing category
            orders.append({
                "id": f"ord-{i:05d}",
                "amount_cents": rng.randint(100, 50000),
                "status": "shipped",
            })
        else:
            orders.append({
                "id": f"ord-{i:05d}",
                "category": rng.choice(categories),
                "amount_cents": rng.randint(199, 89900),
                "status": rng.choice(valid_statuses),
                "region": rng.choice(["jp", "us", "eu", "ap"]),
                "items": rng.randint(1, 6),
            })
    payload = json.dumps({"orders": orders}, separators=(",", ":"))
    path.write_text(payload, encoding="utf-8")


def gen_logs(path: Path) -> None:
    rng = random.Random(20261231_2)
    services = [
        "auth", "billing", "catalog", "checkout", "edge",
        "inventory", "notify", "search", "shipping", "users",
    ]
    levels = ["INFO", "INFO", "INFO", "WARN", "ERROR"]
    statuses = [200, 200, 200, 200, 201, 204, 304, 400, 401, 404, 429, 500, 502, 503]
    paths = [
        "/api/v1/items", "/api/v1/orders", "/api/v1/login", "/api/v1/search",
        "/api/v1/profile", "/api/v1/cart", "/api/v1/checkout", "/healthz",
    ]
    lines = []
    for i in range(50000):
        r = rng.random()
        if r < 0.01:
            lines.append(f"{i} CORRUPTED LINE")
            continue
        if r < 0.02:
            lines.append(f"{i} ERROR {rng.choice(services)} NaN 42 /bad")
            continue
        svc = rng.choice(services)
        lvl = rng.choice(levels)
        st = rng.choice(statuses)
        lat = rng.randint(3, 180) if rng.random() < 0.85 else rng.randint(200, 1400)
        p = f"{rng.choice(paths)}/{i % 97}"
        lines.append(f"{i} {lvl} {svc} {st} {lat} {p}")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def gen_exprs(path: Path) -> None:
    rng = random.Random(20261231_3)
    vars_pool = ["x", "y", "z"]

    def make_expr(depth: int, env: list[str]) -> str:
        if depth <= 0:
            if rng.random() < 0.6:
                return str(rng.randint(1, 25))
            return rng.choice(env)
        kind = rng.random()
        if kind < 0.20:
            name = f"v{depth}"
            rhs = make_expr(depth - 1, env)
            body = make_expr(depth - 1, env + [name])
            return f"let {name} = {rhs} in {body}"
        if kind < 0.35:
            # Mix constant conditions (foldable) and dynamic conditions
            if rng.random() < 0.5:
                cond = f"({rng.randint(1, 5)} - {rng.randint(1, 5)})"
            else:
                cond = make_expr(depth - 1, env)
            t = make_expr(depth - 1, env)
            e = make_expr(depth - 1, env)
            return f"if {cond} then {t} else {e}"
        if kind < 0.45:
            return f"-({make_expr(depth - 1, env)})"
        op = rng.choice(["+", "-", "*", "/"])
        lhs = make_expr(depth - 1, env)
        if op == "*":
            # Keep numbers small so 32-bit signed never overflows
            rhs = str(rng.randint(0, 5))
        elif op == "/":
            rhs = str(rng.randint(1, 7))
        else:
            rhs = make_expr(depth - 1, env)
        return f"({lhs} {op} {rhs})"

    lines = [make_expr(3, vars_pool) for _ in range(4000)]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def gen_frames(path: Path) -> None:
    rng = random.Random(20261231_4)
    alphabet = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_-.:/ "
    lines = []
    for i in range(2500):
        flags = rng.randint(0, 255)
        length = rng.randint(60, 300)
        payload = "".join(rng.choice(alphabet) for _ in range(length))
        lines.append(f"{i}|{flags}|{payload}")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    gen_orders(DATA_DIR / "orders.json")
    gen_logs(DATA_DIR / "access.log")
    gen_exprs(DATA_DIR / "exprs.txt")
    gen_frames(DATA_DIR / "frames.txt")
    for p in sorted(DATA_DIR.iterdir()):
        print(f"{p.name}: {p.stat().st_size:,} bytes")


if __name__ == "__main__":
    main()
