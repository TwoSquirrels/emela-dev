import { readFileSync } from "node:fs";

interface Outcome {
  summary: string;
  checksum: number;
}

// --- checksum ---

const MASK = 0x3fffffff;

function mix(hash: number, byte: number): number {
  return ((hash & 0x01ffffff) * 31 + byte) & MASK;
}

function checksum(bytes: Uint8Array): number {
  let hash = 0;
  for (const byte of bytes) hash = mix(hash, byte);
  return hash;
}

// --- json_pipeline ---

interface Order {
  id: string;
  category: string;
  amount_cents: number;
  status: "paid" | "shipped" | "refunded";
}

function isOrder(value: unknown): value is Order {
  if (typeof value !== "object" || value === null) return false;
  const { id, category, amount_cents, status } = value as Record<string, unknown>;
  return (
    typeof id === "string" &&
    id !== "" &&
    typeof category === "string" &&
    category !== "" &&
    typeof amount_cents === "number" &&
    Number.isInteger(amount_cents) &&
    amount_cents >= 1 &&
    amount_cents <= 1_000_000 &&
    (status === "paid" || status === "shipped" || status === "refunded")
  );
}

function jsonPipeline(input: string): Outcome {
  const { orders } = JSON.parse(input) as { orders: unknown[] };
  let valid = 0;
  let invalid = 0;
  let refunded = 0;
  const byCategory = new Map<string, { count: number; max_cents: number; total_cents: number }>();
  for (const order of orders) {
    if (!isOrder(order)) {
      invalid++;
      continue;
    }
    valid++;
    if (order.status === "refunded") {
      refunded++;
      continue;
    }
    let stats = byCategory.get(order.category);
    if (stats === undefined) {
      stats = { count: 0, max_cents: 0, total_cents: 0 };
      byCategory.set(order.category, stats);
    }
    stats.count++;
    stats.max_cents = Math.max(stats.max_cents, order.amount_cents);
    stats.total_cents += order.amount_cents;
  }

  const categories = [...byCategory.keys()]
    .sort()
    .map((category) => ({ category, ...byCategory.get(category)! }));
  const report = Buffer.from(JSON.stringify({ categories, invalid, refunded, valid }));
  const ck = checksum(report);
  return {
    summary: `json_pipeline valid=${valid} invalid=${invalid} refunded=${refunded} bytes=${report.length} ck=${ck}`,
    checksum: ck,
  };
}

// --- log_analyzer ---

interface LogEntry {
  service: string;
  status: number;
  latencyMs: number;
}

function parseLogLine(line: string): LogEntry | undefined {
  const fields = line.split(" ");
  if (fields.length !== 6) return undefined;
  const [, , service, status, latencyMs] = fields;
  if (!/^\+?\d+$/.test(status) || !/^\+?\d+$/.test(latencyMs)) return undefined;
  return { service, status: Number(status), latencyMs: Number(latencyMs) };
}

function logAnalyzer(input: string): Outcome {
  const lines = input.split("\n");
  if (lines.at(-1) === "") lines.pop();
  let parsed = 0;
  let malformed = 0;
  const byService = new Map<
    string,
    { alerts: number; errors: number; slow: number; maxLatency: number; sumLatency: number }
  >();
  for (const line of lines) {
    const entry = parseLogLine(line);
    if (entry === undefined) {
      malformed++;
      continue;
    }
    parsed++;
    const isError = entry.status >= 400;
    const isSlow = entry.latencyMs >= 200;
    if (!isError && !isSlow) continue;
    let stats = byService.get(entry.service);
    if (stats === undefined) {
      stats = { alerts: 0, errors: 0, slow: 0, maxLatency: 0, sumLatency: 0 };
      byService.set(entry.service, stats);
    }
    stats.alerts++;
    if (isError) stats.errors++;
    if (isSlow) stats.slow++;
    stats.maxLatency = Math.max(stats.maxLatency, entry.latencyMs);
    stats.sumLatency += entry.latencyMs;
  }

  const services = [...byService.keys()].sort();
  const text = services
    .map((service) => {
      const { alerts, errors, slow, maxLatency, sumLatency } = byService.get(service)!;
      const average = Math.floor(sumLatency / alerts);
      return `${service}: errors=${errors} slow=${slow} max_ms=${maxLatency} avg_ms=${average}`;
    })
    .join("\n");
  const report = Buffer.from(text);
  const ck = checksum(report);
  return {
    summary: `log_analyzer parsed=${parsed} malformed=${malformed} services=${services.length} bytes=${report.length} ck=${ck}`,
    checksum: ck,
  };
}

// --- ast_eval ---

type BinaryOp = "+" | "-" | "*" | "/";

type Expr =
  | { kind: "int"; value: number }
  | { kind: "var"; name: string }
  | { kind: "neg"; operand: Expr }
  | { kind: "binary"; op: BinaryOp; lhs: Expr; rhs: Expr }
  | { kind: "let"; name: string; value: Expr; body: Expr }
  | { kind: "if"; cond: Expr; then: Expr; otherwise: Expr };

function tokenize(line: string): string[] {
  return line.match(/\d+|[A-Za-z][A-Za-z0-9]*|\S/g) ?? [];
}

class Parser {
  private readonly tokens: string[];
  private pos = 0;

  constructor(line: string) {
    this.tokens = tokenize(line);
  }

  parse(): Expr {
    const expr = this.expr();
    if (this.pos !== this.tokens.length) throw new Error(`trailing token: ${this.peek()}`);
    return expr;
  }

  private peek(): string | undefined {
    return this.tokens[this.pos];
  }

  private next(): string {
    const token = this.peek();
    if (token === undefined) throw new Error("unexpected end of input");
    this.pos++;
    return token;
  }

  private expect(expected: string): void {
    const token = this.next();
    if (token !== expected) throw new Error(`expected ${expected}, got ${token}`);
  }

  private expr(): Expr {
    switch (this.peek()) {
      case "let": {
        this.next();
        const name = this.next();
        this.expect("=");
        const value = this.expr();
        this.expect("in");
        return { kind: "let", name, value, body: this.expr() };
      }
      case "if": {
        this.next();
        const cond = this.expr();
        this.expect("then");
        const then = this.expr();
        this.expect("else");
        return { kind: "if", cond, then, otherwise: this.expr() };
      }
      default:
        return this.add();
    }
  }

  private add(): Expr {
    let lhs = this.mul();
    for (let op = this.peek(); op === "+" || op === "-"; op = this.peek()) {
      this.next();
      lhs = { kind: "binary", op, lhs, rhs: this.mul() };
    }
    return lhs;
  }

  private mul(): Expr {
    let lhs = this.atom();
    for (let op = this.peek(); op === "*" || op === "/"; op = this.peek()) {
      this.next();
      lhs = { kind: "binary", op, lhs, rhs: this.atom() };
    }
    return lhs;
  }

  private atom(): Expr {
    if (this.peek() === "let" || this.peek() === "if") return this.expr();
    const token = this.next();
    if (token === "-") return { kind: "neg", operand: this.atom() };
    if (token === "(") {
      const inner = this.expr();
      this.expect(")");
      return inner;
    }
    if (/^\d/.test(token)) return { kind: "int", value: Number(token) };
    if (/^[A-Za-z]/.test(token)) return { kind: "var", name: token };
    throw new Error(`unexpected token: ${token}`);
  }
}

function applyOp(op: BinaryOp, a: number, b: number): number {
  switch (op) {
    case "+":
      return (a + b) | 0;
    case "-":
      return (a - b) | 0;
    case "*":
      return Math.imul(a, b);
    case "/":
      return b === 0 ? 0 : Math.trunc(a / b) | 0;
  }
}

function isInt(expr: Expr, value: number): boolean {
  return expr.kind === "int" && expr.value === value;
}

function foldBinary(op: BinaryOp, lhs: Expr, rhs: Expr): Expr {
  if (lhs.kind === "int" && rhs.kind === "int") {
    return { kind: "int", value: applyOp(op, lhs.value, rhs.value) };
  }
  if (op === "+") {
    if (isInt(rhs, 0)) return lhs;
    if (isInt(lhs, 0)) return rhs;
  }
  if (op === "*") {
    if (isInt(rhs, 1)) return lhs;
    if (isInt(lhs, 1)) return rhs;
    if (isInt(lhs, 0) || isInt(rhs, 0)) return { kind: "int", value: 0 };
  }
  return { kind: "binary", op, lhs, rhs };
}

function fold(expr: Expr): Expr {
  switch (expr.kind) {
    case "int":
    case "var":
      return expr;
    case "neg": {
      const operand = fold(expr.operand);
      return operand.kind === "int"
        ? { kind: "int", value: -operand.value | 0 }
        : { kind: "neg", operand };
    }
    case "binary":
      return foldBinary(expr.op, fold(expr.lhs), fold(expr.rhs));
    case "let":
      return { kind: "let", name: expr.name, value: fold(expr.value), body: fold(expr.body) };
    case "if": {
      const cond = fold(expr.cond);
      if (cond.kind === "int") return fold(cond.value !== 0 ? expr.then : expr.otherwise);
      return { kind: "if", cond, then: fold(expr.then), otherwise: fold(expr.otherwise) };
    }
  }
}

function countNodes(expr: Expr): number {
  switch (expr.kind) {
    case "int":
    case "var":
      return 1;
    case "neg":
      return 1 + countNodes(expr.operand);
    case "binary":
      return 1 + countNodes(expr.lhs) + countNodes(expr.rhs);
    case "let":
      return 1 + countNodes(expr.value) + countNodes(expr.body);
    case "if":
      return 1 + countNodes(expr.cond) + countNodes(expr.then) + countNodes(expr.otherwise);
  }
}

function evaluate(expr: Expr, env: Map<string, number>): number {
  switch (expr.kind) {
    case "int":
      return expr.value;
    case "var":
      return env.get(expr.name) ?? 0;
    case "neg":
      return -evaluate(expr.operand, env) | 0;
    case "binary":
      return applyOp(expr.op, evaluate(expr.lhs, env), evaluate(expr.rhs, env));
    case "let": {
      const value = evaluate(expr.value, env);
      const previous = env.get(expr.name);
      env.set(expr.name, value);
      const result = evaluate(expr.body, env);
      if (previous === undefined) env.delete(expr.name);
      else env.set(expr.name, previous);
      return result;
    }
    case "if":
      return evaluate(evaluate(expr.cond, env) !== 0 ? expr.then : expr.otherwise, env);
  }
}

function astEval(input: string): Outcome {
  const env = new Map([["x", 7], ["y", 13], ["z", 5]]);
  let exprs = 0;
  let nodes = 0;
  let total = 0;
  let ck = 0;
  for (const line of input.split("\n")) {
    if (line === "") continue;
    const expr = fold(new Parser(line).parse());
    const value = evaluate(expr, env);
    exprs++;
    nodes += countNodes(expr);
    total = (total + Math.abs(value)) & MASK;
    ck = mix(ck, value & 0xff);
  }
  return { summary: `ast_eval exprs=${exprs} nodes=${nodes} val=${total} ck=${ck}`, checksum: ck };
}

// --- frame_codec ---

const HEADER_LENGTH = 7;
const CHECKSUM_LENGTH = 4;

function encodeFrame(id: number, flags: number, payloadText: string): Buffer {
  const payload = Buffer.from(payloadText);
  const bodyLength = HEADER_LENGTH + payload.length;
  const frame = Buffer.alloc(bodyLength + CHECKSUM_LENGTH);
  frame.write("EM", 0);
  frame.writeUInt8(flags & 0xff, 2);
  frame.writeUInt16BE(id & 0xffff, 3);
  frame.writeUInt16BE(payload.length, 5);
  payload.copy(frame, HEADER_LENGTH);
  frame.writeUInt32BE(checksum(frame.subarray(0, bodyLength)), bodyLength);
  return frame;
}

function verifyFrame(frame: Buffer, id: number, flags: number): boolean {
  const bodyLength = frame.length - CHECKSUM_LENGTH;
  return (
    bodyLength >= HEADER_LENGTH &&
    frame[0] === 0x45 &&
    frame[1] === 0x4d &&
    frame[2] === (flags & 0xff) &&
    frame.readUInt16BE(3) === (id & 0xffff) &&
    frame.readUInt16BE(5) === bodyLength - HEADER_LENGTH &&
    frame.readUInt32BE(bodyLength) === checksum(frame.subarray(0, bodyLength))
  );
}

function frameCodec(input: string): Outcome {
  let verified = 0;
  let b64Bytes = 0;
  let ck = 0;
  for (const line of input.split("\n")) {
    if (line === "") continue;
    const [idText, flagsText, payload] = line.split("|");
    const id = Number(idText);
    const flags = Number(flagsText);

    const frame = encodeFrame(id, flags, payload);
    const b64 = frame.toString("base64");
    const hexTag = frame.toString("hex", frame.length - CHECKSUM_LENGTH);

    if (verifyFrame(Buffer.from(b64, "base64"), id, flags)) verified++;
    b64Bytes += b64.length;
    ck = mix(ck, checksum(Buffer.from(hexTag)) & 0xff);
  }
  return { summary: `frame_codec frames=${verified} b64_bytes=${b64Bytes} ck=${ck}`, checksum: ck };
}

// --- entry point ---

const scenarios = new Map<string, (input: string) => Outcome>([
  ["json_pipeline", jsonPipeline],
  ["log_analyzer", logAnalyzer],
  ["ast_eval", astEval],
  ["frame_codec", frameCodec],
]);

const [scenario, dataPath, warmupText, itersText] = process.argv.slice(2);
const run = scenarios.get(scenario);
if (run === undefined || itersText === undefined) {
  console.error("usage: main.ts <scenario> <data_path> <warmup> <iters>");
  process.exit(1);
}
const warmup = Number(warmupText);
const iters = Number(itersText);
const input = readFileSync(dataPath, "utf8");

for (let i = 0; i < warmup; i++) run(input);

let acc = 0;
let summary = "";
for (let i = 0; i < iters; i++) {
  const outcome = run(input);
  acc = (acc + outcome.checksum) & MASK;
  summary = outcome.summary;
}
console.log(`${summary} acc=${acc}`);
