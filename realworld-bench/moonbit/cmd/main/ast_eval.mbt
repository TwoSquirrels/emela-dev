///|
/// Parses, folds and evaluates one expression per line.
fn ast_eval(text : String) -> Outcome raise {
  let env = @hashmap.HashMap([("x", 7), ("y", 13), ("z", 5)])
  let mut exprs = 0
  let mut nodes = 0
  let mut total = 0
  let mut hash = 0
  for line in text.split("\n") {
    if line.is_empty() {
      continue
    }
    let expr = Expr::parse(line).fold()
    let value = expr.eval(env)
    exprs += 1
    nodes += expr.count_nodes()
    total = (total + value.abs()) & MASK
    hash = mix(hash, value & 0xff)
  }
  { summary: "exprs=\{exprs} nodes=\{nodes} val=\{total}", checksum: hash, }
}
