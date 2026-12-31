pub const MASK: i32 = 0x3fff_ffff;

pub fn mix(hash: i32, byte: i32) -> i32 {
    ((hash & 0x01ff_ffff) * 31 + byte) & MASK
}

pub fn checksum(bytes: &[u8]) -> i32 {
    bytes.iter().fold(0, |hash, &b| mix(hash, i32::from(b)))
}
