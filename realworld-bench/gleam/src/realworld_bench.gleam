import argv
import gleam/int
import gleam/io
import realworld_bench/ast_eval
import realworld_bench/checksum
import realworld_bench/frame_codec
import realworld_bench/json_pipeline
import realworld_bench/log_analyzer
import realworld_bench/outcome.{type Outcome, Outcome}
import simplifile

pub fn main() -> Nil {
  case argv.load().arguments {
    [scenario, data_path, warmup, iters] -> {
      let run = case scenario {
        "json_pipeline" -> json_pipeline.run
        "log_analyzer" -> log_analyzer.run
        "ast_eval" -> ast_eval.run
        "frame_codec" -> frame_codec.run
        _ -> panic as { "unknown scenario: " <> scenario }
      }
      let assert Ok(warmup) = int.parse(warmup)
      let assert Ok(iters) = int.parse(iters)
      let assert Ok(text) = simplifile.read(data_path)

      let #(Outcome(summary:, checksum:), acc) =
        repeat(fn() { run(text) }, warmup:, iters:, acc: 0)
      io.println(
        scenario
        <> " "
        <> summary
        <> " ck="
        <> int.to_string(checksum)
        <> " acc="
        <> int.to_string(acc),
      )
    }
    _ -> panic as "usage: <scenario> <data_path> <warmup> <iters>"
  }
}

/// Runs the scenario `warmup + iters` times. Returns the last outcome and the
/// sum of the checksums of the `iters` runs after the warmup.
fn repeat(
  run: fn() -> Outcome,
  warmup warmup: Int,
  iters iters: Int,
  acc acc: Int,
) -> #(Outcome, Int) {
  let outcome = run()
  case warmup > 0 {
    True -> repeat(run, warmup: warmup - 1, iters:, acc:)
    False -> {
      let acc = checksum.add(acc, outcome.checksum)
      case iters > 1 {
        True -> repeat(run, warmup: 0, iters: iters - 1, acc:)
        False -> #(outcome, acc)
      }
    }
  }
}
