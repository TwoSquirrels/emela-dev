///|
/// `id` is kept to 16 bits and `flags` to 8 bits.
#derive(Eq)
struct Frame {
  id : Int32
  flags : Int32
  payload : Bytes
}

///|
/// The layout is magic, flags, id, payload size, payload, checksum. Integers
/// are big-endian.
fn Frame::encode(self : Frame) -> Bytes {
  let buffer = @buffer.Buffer()
  buffer.write_bytesview(b"EM")
  buffer.write_byte(self.flags.to_byte())
  buffer.write_uint16_be(self.id.to_uint16())
  buffer.write_uint16_be(self.payload.length().to_uint16())
  buffer.write_bytesview(self.payload)
  buffer.write_int_be(checksum(buffer.to_bytes()))
  buffer.to_bytes()
}

///|
/// Gives `None` if the magic, the size or the checksum is wrong.
fn Frame::decode(encoded : Bytes) -> Frame? {
  guard encoded
    is [.. b"EM", u8be(flags), u16be(id), u16be(size), .. payload, _, _, _, _] else {
    return None
  }
  let body_size = encoded.length() - 4
  guard encoded[body_size:] is [u32be(tag)] &&
    payload.length() == size.reinterpret_as_int() &&
    checksum(encoded[:body_size]) == tag.reinterpret_as_int() else {
    return None
  }
  Some({
    id: id.reinterpret_as_int(),
    flags: flags.reinterpret_as_int(),
    payload: payload.to_owned(),
  })
}

///|
fn Frame::parse(line : StringView) -> Frame raise {
  guard line.split("|").to_array() is [id, flags, payload] else {
    fail("malformed line: \{line}")
  }
  {
    id: @string.parse_int(id, radix=10) & 0xffff,
    flags: @string.parse_int(flags, radix=10) & 0xff,
    payload: @utf8.encode(payload),
  }
}

///|
/// Encodes each line as a frame, takes it through Base64, and verifies what
/// comes back.
fn frame_codec(text : String) -> Outcome raise {
  let mut verified = 0
  let mut base64_bytes = 0
  let mut hash = 0
  for line in text.split("\n") {
    if line.is_empty() {
      continue
    }
    let frame = Frame::parse(line)
    let encoded = frame.encode()
    let base64 = @base64.encode(encoded)
    let hex_tag = @hex.encode(encoded[encoded.length() - 4:])

    if Frame::decode(@base64.decode(base64)) == Some(frame) {
      verified += 1
    }
    base64_bytes += @utf8.encode(base64).length()
    hash = mix(hash, checksum(@utf8.encode(hex_tag)) & 0xff)
  }
  { summary: "frames=\{verified} b64_bytes=\{base64_bytes}", checksum: hash, }
}
