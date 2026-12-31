mod ast_eval;
mod base64;
mod checksum;
mod frame_codec;
mod json_pipeline;
mod log_analyzer;

use std::hint::black_box;
use std::process::ExitCode;
use std::{env, fs};

use checksum::MASK;

pub struct Outcome {
    pub summary: String,
    pub checksum: i32,
}

fn main() -> ExitCode {
    let args: Vec<String> = env::args().skip(1).collect();
    let [scenario, data_path, warmup, iters] = &args[..] else {
        eprintln!("usage: realworld-bench <scenario> <data_path> <warmup> <iters>");
        return ExitCode::FAILURE;
    };
    let run = match scenario.as_str() {
        "json_pipeline" => json_pipeline::run,
        "log_analyzer" => log_analyzer::run,
        "ast_eval" => ast_eval::run,
        "frame_codec" => frame_codec::run,
        _ => {
            eprintln!("unknown scenario: {scenario}");
            return ExitCode::FAILURE;
        }
    };
    let warmup: u32 = warmup.parse().expect("warmup must be a non-negative integer");
    let iters: u32 = iters.parse().expect("iters must be a positive integer");
    let input = fs::read_to_string(data_path).expect("failed to read the input file");

    for _ in 0..warmup {
        black_box(run(&input));
    }
    let mut acc = 0;
    let mut summary = String::new();
    for _ in 0..iters {
        let outcome = run(&input);
        acc = (acc + outcome.checksum) & MASK;
        summary = outcome.summary;
    }
    println!("{summary} acc={acc}");
    ExitCode::SUCCESS
}
