///|
/// What one run of a scenario reports: the fields of its output line, and its
/// checksum.
struct Outcome {
  summary : String
  checksum : Int32
}

///|
fn main raise {
  // How many elements come before the arguments depends on the target.
  guard @env.args() is [.., scenario, data_path, warmup, iters] else {
    fail("usage: <scenario> <data_path> <warmup> <iters>")
  }
  let run : (String) -> Outcome raise = match scenario {
    "json_pipeline" => json_pipeline
    "log_analyzer" => text => log_analyzer(text)
    "ast_eval" => ast_eval
    "frame_codec" => frame_codec
    _ => fail("unknown scenario: \{scenario}")
  }
  let warmup = @string.parse_int(warmup)
  let iters = @string.parse_int(iters)
  let text = @fs.read_file_to_string(data_path)

  for _ in 0..<warmup {
    ignore(run(text))
  }
  let mut summary = ""
  let mut acc = 0
  for _ in 0..<iters {
    let outcome = run(text)
    summary = "\{outcome.summary} ck=\{outcome.checksum}"
    acc = (acc + outcome.checksum) & MASK
  }
  println("\{scenario} \{summary} acc=\{acc}")
}
