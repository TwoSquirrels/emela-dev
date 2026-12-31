//// Parses, folds and evaluates one expression per line.

import gleam/dict
import gleam/int
import gleam/list
import gleam/string
import realworld_bench/checksum
import realworld_bench/expr
import realworld_bench/outcome.{type Outcome, Outcome}

type Totals {
  Totals(exprs: Int, nodes: Int, value: Int, checksum: Int)
}

pub fn run(text: String) -> Outcome {
  let env = dict.from_list([#("x", 7), #("y", 13), #("z", 5)])
  let totals =
    text
    |> string.split("\n")
    |> list.filter(fn(line) { line != "" })
    |> list.fold(Totals(0, 0, 0, 0), fn(totals, line) {
      let assert Ok(parsed) = expr.parse(line)
      let folded = expr.fold(parsed)
      let value = expr.eval(folded, env)
      Totals(
        exprs: totals.exprs + 1,
        nodes: totals.nodes + expr.count_nodes(folded),
        value: checksum.add(totals.value, int.absolute_value(value)),
        checksum: checksum.mix(totals.checksum, int.bitwise_and(value, 0xff)),
      )
    })
  Outcome(
    summary: "exprs="
      <> int.to_string(totals.exprs)
      <> " nodes="
      <> int.to_string(totals.nodes)
      <> " val="
      <> int.to_string(totals.value),
    checksum: totals.checksum,
  )
}
