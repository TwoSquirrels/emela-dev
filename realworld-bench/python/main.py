#!/usr/bin/env python3
"""Real-world benchmark scenarios in Python (standard library only)."""

import base64
import json
import re
import struct
import sys
from collections import defaultdict
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

MASK = 0x3FFFFFFF


@dataclass
class Outcome:
    summary: str
    checksum: int


def mix(h: int, value: int) -> int:
    return ((h & 0x01FFFFFF) * 31 + value) & MASK


def checksum(data: bytes) -> int:
    h = 0
    for b in data:
        h = mix(h, b)
    return h


# ---- json_pipeline ----


@dataclass(slots=True)
class Sales:
    count: int = 0
    total_cents: int = 0
    max_cents: int = 0


def is_valid_order(order: object) -> bool:
    match order:
        case {
            "id": str(order_id),
            "category": str(category),
            "amount_cents": int(amount),
            "status": "paid" | "shipped" | "refunded",
        }:
            # `bool` is a subclass of `int`, but `true` is not an integer in JSON.
            return (
                order_id != ""
                and category != ""
                and not isinstance(amount, bool)
                and 1 <= amount <= 1_000_000
            )
        case _:
            return False


def json_pipeline(text: str) -> Outcome:
    valid = invalid = refunded = 0
    sales: defaultdict[str, Sales] = defaultdict(Sales)
    for order in json.loads(text)["orders"]:
        if not is_valid_order(order):
            invalid += 1
            continue
        valid += 1
        if order["status"] == "refunded":
            refunded += 1
            continue
        amount = order["amount_cents"]
        entry = sales[order["category"]]
        entry.count += 1
        entry.total_cents += amount
        entry.max_cents = max(entry.max_cents, amount)

    summary = {
        "categories": [
            {
                "category": category,
                "count": entry.count,
                "max_cents": entry.max_cents,
                "total_cents": entry.total_cents,
            }
            for category, entry in sorted(sales.items())
        ],
        "invalid": invalid,
        "refunded": refunded,
        "valid": valid,
    }
    encoded = json.dumps(summary, ensure_ascii=False, separators=(",", ":")).encode()
    return Outcome(
        f"valid={valid} invalid={invalid} refunded={refunded} bytes={len(encoded)}",
        checksum(encoded),
    )


# ---- log_analyzer ----


@dataclass(slots=True)
class Alerts:
    count: int = 0
    errors: int = 0
    slow: int = 0
    max_latency: int = 0
    sum_latency: int = 0


def log_analyzer(text: str) -> Outcome:
    parsed = malformed = 0
    services: defaultdict[str, Alerts] = defaultdict(Alerts)
    for line in text.removesuffix("\n").split("\n"):
        fields = line.split(" ")
        if len(fields) != 6 or not (fields[3].isdecimal() and fields[4].isdecimal()):
            malformed += 1
            continue
        parsed += 1
        service, status, latency = fields[2], int(fields[3]), int(fields[4])
        if status < 400 and latency < 200:
            continue
        alerts = services[service]
        alerts.count += 1
        alerts.errors += status >= 400
        alerts.slow += latency >= 200
        alerts.max_latency = max(alerts.max_latency, latency)
        alerts.sum_latency += latency

    report = "\n".join(
        f"{service}: errors={a.errors} slow={a.slow} "
        f"max_ms={a.max_latency} avg_ms={a.sum_latency // a.count}"
        for service, a in sorted(services.items())
    ).encode()
    return Outcome(
        f"parsed={parsed} malformed={malformed} services={len(services)} bytes={len(report)}",
        checksum(report),
    )


# ---- ast_eval ----


@dataclass(slots=True)
class IntLit:
    value: int


@dataclass(slots=True)
class Var:
    name: str


@dataclass(slots=True)
class Neg:
    operand: "Expr"


@dataclass(slots=True)
class Binary:
    op: str
    left: "Expr"
    right: "Expr"


@dataclass(slots=True)
class Let:
    name: str
    value: "Expr"
    body: "Expr"


@dataclass(slots=True)
class If:
    cond: "Expr"
    then: "Expr"
    otherwise: "Expr"


Expr = IntLit | Var | Neg | Binary | Let | If

TOKEN = re.compile(r"[0-9]+|[A-Za-z_][A-Za-z0-9_]*|\S")


class Parser:
    def __init__(self, source: str) -> None:
        self.tokens = TOKEN.findall(source)
        self.pos = 0

    def parse(self) -> Expr:
        parsed = self.expr()
        if self.peek() is not None:
            raise SyntaxError(f"unexpected {self.peek()!r}")
        return parsed

    def peek(self) -> str | None:
        return self.tokens[self.pos] if self.pos < len(self.tokens) else None

    def advance(self) -> str:
        token = self.peek()
        if token is None:
            raise SyntaxError("unexpected end of the expression")
        self.pos += 1
        return token

    def expect(self, expected: str) -> None:
        token = self.advance()
        if token != expected:
            raise SyntaxError(f"expected {expected!r}, found {token!r}")

    def expr(self) -> Expr:
        match self.peek():
            case "let":
                self.advance()
                name = self.advance()
                self.expect("=")
                value = self.expr()
                self.expect("in")
                return Let(name, value, self.expr())
            case "if":
                self.advance()
                cond = self.expr()
                self.expect("then")
                then = self.expr()
                self.expect("else")
                return If(cond, then, self.expr())
            case _:
                return self.add()

    def add(self) -> Expr:
        left = self.mul()
        while self.peek() in ("+", "-"):
            left = Binary(self.advance(), left, self.mul())
        return left

    def mul(self) -> Expr:
        left = self.atom()
        while self.peek() in ("*", "/"):
            left = Binary(self.advance(), left, self.atom())
        return left

    def atom(self) -> Expr:
        # The inputs also have `let` and `if` as operands without parentheses.
        if self.peek() in ("let", "if"):
            return self.expr()
        token = self.advance()
        if token == "-":
            return Neg(self.atom())
        if token == "(":
            inner = self.expr()
            self.expect(")")
            return inner
        if token.isdecimal():
            return IntLit(int(token))
        if token.isidentifier():
            return Var(token)
        raise SyntaxError(f"unexpected {token!r}")


def apply(op: str, a: int, b: int) -> int:
    match op:
        case "+":
            return a + b
        case "-":
            return a - b
        case "*":
            return a * b
        case _:
            # `//` rounds toward negative infinity, but the language truncates toward zero.
            return int(a / b) if b != 0 else 0


def fold(expr: Expr) -> Expr:
    match expr:
        case Neg(operand):
            match fold(operand):
                case IntLit(n):
                    return IntLit(-n)
                case folded:
                    return Neg(folded)
        case Binary(op, left, right):
            return fold_binary(op, fold(left), fold(right))
        case Let(name, value, body):
            return Let(name, fold(value), fold(body))
        case If(cond, then, otherwise):
            match fold(cond):
                case IntLit(n):
                    return fold(then if n != 0 else otherwise)
                case folded:
                    return If(folded, fold(then), fold(otherwise))
        case _:
            return expr


def fold_binary(op: str, left: Expr, right: Expr) -> Expr:
    match op, left, right:
        case _, IntLit(a), IntLit(b):
            return IntLit(apply(op, a, b))
        case ("+", x, IntLit(0)) | ("+", IntLit(0), x):
            return x
        case ("*", _, IntLit(0)) | ("*", IntLit(0), _):
            return IntLit(0)
        case ("*", x, IntLit(1)) | ("*", IntLit(1), x):
            return x
        case _:
            return Binary(op, left, right)


def count_nodes(expr: Expr) -> int:
    match expr:
        case Neg(operand):
            return 1 + count_nodes(operand)
        case Binary(_, a, b) | Let(_, a, b):
            return 1 + count_nodes(a) + count_nodes(b)
        case If(cond, then, otherwise):
            return 1 + count_nodes(cond) + count_nodes(then) + count_nodes(otherwise)
        case _:
            return 1


def evaluate(expr: Expr, env: dict[str, int]) -> int:
    match expr:
        case IntLit(n):
            return n
        case Var(name):
            return env.get(name, 0)
        case Neg(operand):
            return -evaluate(operand, env)
        case Binary(op, left, right):
            return apply(op, evaluate(left, env), evaluate(right, env))
        case Let(name, value, body):
            return evaluate(body, {**env, name: evaluate(value, env)})
        case If(cond, then, otherwise):
            return evaluate(then if evaluate(cond, env) != 0 else otherwise, env)


def ast_eval(text: str) -> Outcome:
    env = {"x": 7, "y": 13, "z": 5}
    exprs = nodes = total = ck = 0
    for line in text.split("\n"):
        if not line:
            continue
        expr = fold(Parser(line).parse())
        value = evaluate(expr, env)
        exprs += 1
        nodes += count_nodes(expr)
        total = (total + abs(value)) & MASK
        ck = mix(ck, value & 0xFF)
    return Outcome(f"exprs={exprs} nodes={nodes} val={total}", ck)


# ---- frame_codec ----

MAGIC = b"EM"
HEADER = struct.Struct(">2sBHH")
CHECKSUM = struct.Struct(">I")


def encode_frame(frame_id: int, flags: int, payload: bytes) -> bytes:
    body = HEADER.pack(MAGIC, flags & 0xFF, frame_id & 0xFFFF, len(payload)) + payload
    return body + CHECKSUM.pack(checksum(body))


def is_intact(frame: bytes, frame_id: int, flags: int) -> bool:
    if len(frame) < HEADER.size + CHECKSUM.size:
        return False
    body, tag = frame[: -CHECKSUM.size], frame[-CHECKSUM.size :]
    magic, read_flags, read_id, size = HEADER.unpack_from(body)
    return (
        magic == MAGIC
        and size == len(body) - HEADER.size
        and CHECKSUM.unpack(tag)[0] == checksum(body)
        and read_flags == flags & 0xFF
        and read_id == frame_id & 0xFFFF
    )


def frame_codec(text: str) -> Outcome:
    verified = b64_bytes = ck = 0
    for line in text.split("\n"):
        if not line:
            continue
        id_field, flags_field, payload = line.split("|")
        frame_id, flags = int(id_field), int(flags_field)

        frame = encode_frame(frame_id, flags, payload.encode())
        b64 = base64.b64encode(frame)
        hex_tag = frame[-CHECKSUM.size :].hex()

        if is_intact(base64.b64decode(b64), frame_id, flags):
            verified += 1
        b64_bytes += len(b64)
        ck = mix(ck, checksum(hex_tag.encode()) & 0xFF)
    return Outcome(f"frames={verified} b64_bytes={b64_bytes}", ck)


SCENARIOS: dict[str, Callable[[str], Outcome]] = {
    "json_pipeline": json_pipeline,
    "log_analyzer": log_analyzer,
    "ast_eval": ast_eval,
    "frame_codec": frame_codec,
}


def main() -> None:
    if len(sys.argv) != 5 or sys.argv[1] not in SCENARIOS:
        sys.exit(f"usage: main.py <{'|'.join(SCENARIOS)}> <data_path> <warmup> <iters>")
    scenario, data_path = sys.argv[1:3]
    warmup, iters = int(sys.argv[3]), int(sys.argv[4])
    run = SCENARIOS[scenario]
    text = Path(data_path).read_text(encoding="utf-8")

    for _ in range(warmup):
        run(text)
    acc = 0
    for _ in range(iters):
        outcome = run(text)
        acc = (acc + outcome.checksum) & MASK
    print(f"{scenario} {outcome.summary} ck={outcome.checksum} acc={acc}")


if __name__ == "__main__":
    main()
