//// Encodes each line as a frame, takes it through Base64, and verifies what
//// comes back.

import gleam/bit_array
import gleam/int
import gleam/list
import gleam/result
import gleam/string
import realworld_bench/checksum
import realworld_bench/frame.{type Frame, Frame}
import realworld_bench/outcome.{type Outcome, Outcome}

type Totals {
  Totals(verified: Int, base64_bytes: Int, checksum: Int)
}

pub fn run(text: String) -> Outcome {
  let totals =
    text
    |> string.split("\n")
    |> list.filter(fn(line) { line != "" })
    |> list.fold(Totals(0, 0, 0), round_trip)
  Outcome(
    summary: "frames="
      <> int.to_string(totals.verified)
      <> " b64_bytes="
      <> int.to_string(totals.base64_bytes),
    checksum: totals.checksum,
  )
}

fn round_trip(totals: Totals, line: String) -> Totals {
  let assert Ok(frame) = parse_line(line)
  let encoded = frame.encode(frame)
  let base64 = bit_array.base64_encode(encoded, True)
  let assert Ok(tag) =
    bit_array.slice(encoded, bit_array.byte_size(encoded), -4)
  let hex_tag = tag |> bit_array.base16_encode |> string.lowercase

  let read_back = bit_array.base64_decode(base64) |> result.try(frame.decode)
  Totals(
    verified: case read_back == Ok(frame) {
      True -> totals.verified + 1
      False -> totals.verified
    },
    base64_bytes: totals.base64_bytes + utf8_size(base64),
    checksum: hex_tag
      |> bit_array.from_string
      |> checksum.of_bytes
      |> int.bitwise_and(0xff)
      |> checksum.mix(totals.checksum, _),
  )
}

fn parse_line(line: String) -> Result(Frame, Nil) {
  case string.split(line, "|") {
    [id, flags, payload] -> {
      use id <- result.try(int.parse(id))
      use flags <- result.map(int.parse(flags))
      Frame(
        id: int.bitwise_and(id, 0xffff),
        flags: int.bitwise_and(flags, 0xff),
        payload: bit_array.from_string(payload),
      )
    }
    _ -> Error(Nil)
  }
}

fn utf8_size(text: String) -> Int {
  text |> bit_array.from_string |> bit_array.byte_size
}
