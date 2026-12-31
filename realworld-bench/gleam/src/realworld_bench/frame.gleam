//// The binary frame: magic, flags, id, payload size, payload, checksum.
//// Integers are big-endian.

import gleam/bit_array
import realworld_bench/checksum

/// `id` is a 16-bit integer and `flags` is an 8-bit integer.
pub type Frame {
  Frame(id: Int, flags: Int, payload: BitArray)
}

pub fn encode(frame: Frame) -> BitArray {
  let Frame(id:, flags:, payload:) = frame
  let size = bit_array.byte_size(payload)
  let body = <<"EM", flags, id:16, size:16, payload:bits>>
  <<body:bits, checksum.of_bytes(body):32>>
}

/// Gives an error if the magic, the size or the checksum is wrong.
pub fn decode(encoded: BitArray) -> Result(Frame, Nil) {
  case encoded {
    <<"EM", flags, id:16, size:16, payload:bytes-size(size), tag:32>> -> {
      let body = <<"EM", flags, id:16, size:16, payload:bits>>
      case checksum.of_bytes(body) == tag {
        True -> Ok(Frame(id:, flags:, payload:))
        False -> Error(Nil)
      }
    }
    _ -> Error(Nil)
  }
}
