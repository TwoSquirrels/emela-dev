import gleam/int

const mask = 0x3fffffff

pub fn of_bytes(bytes: BitArray) -> Int {
  of_bytes_loop(bytes, 0)
}

fn of_bytes_loop(bytes: BitArray, hash: Int) -> Int {
  case bytes {
    <<byte, rest:bytes>> -> of_bytes_loop(rest, mix(hash, byte))
    _ -> hash
  }
}

pub fn mix(hash: Int, value: Int) -> Int {
  int.bitwise_and(int.bitwise_and(hash, 0x01ffffff) * 31 + value, mask)
}

/// The sum of `a` and `b`, kept to 30 bits.
pub fn add(a: Int, b: Int) -> Int {
  int.bitwise_and(a + b, mask)
}
