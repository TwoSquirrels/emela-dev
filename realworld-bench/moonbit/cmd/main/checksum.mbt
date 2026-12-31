///|
const MASK = 0x3fffffff

///|
fn mix(hash : Int32, value : Int32) -> Int32 {
  ((hash & 0x01ffffff) * 31 + value) & MASK
}

///|
fn checksum(bytes : BytesView) -> Int32 {
  let mut hash = 0
  for byte in bytes {
    hash = mix(hash, byte.to_int())
  }
  hash
}
