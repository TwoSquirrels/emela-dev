use crate::Outcome;
use crate::base64;
use crate::checksum::{checksum, mix};

const MAGIC: [u8; 2] = *b"EM";
const HEADER_LEN: usize = 7;
const CHECKSUM_LEN: usize = 4;

fn encode_frame(id: u32, flags: u32, payload: &str) -> (Vec<u8>, i32) {
    let mut frame = Vec::with_capacity(HEADER_LEN + payload.len() + CHECKSUM_LEN);
    frame.extend_from_slice(&MAGIC);
    frame.push(flags as u8);
    frame.extend_from_slice(&(id as u16).to_be_bytes());
    frame.extend_from_slice(&(payload.len() as u16).to_be_bytes());
    frame.extend_from_slice(payload.as_bytes());
    let tag = checksum(&frame);
    frame.extend_from_slice(&tag.to_be_bytes());
    (frame, tag)
}

fn verify_frame(frame: &[u8], id: u32, flags: u32) -> bool {
    let Some((body, tag)) = frame.split_last_chunk::<CHECKSUM_LEN>() else {
        return false;
    };
    let Some((header, payload)) = body.split_first_chunk::<HEADER_LEN>() else {
        return false;
    };
    header[..2] == MAGIC
        && header[2] == flags as u8
        && u16::from_be_bytes([header[3], header[4]]) == id as u16
        && usize::from(u16::from_be_bytes([header[5], header[6]])) == payload.len()
        && i32::from_be_bytes(*tag) == checksum(body)
}

pub fn run(input: &str) -> Outcome {
    let (mut verified, mut b64_bytes, mut ck) = (0, 0, 0);
    for line in input.lines().filter(|line| !line.is_empty()) {
        let mut fields = line.splitn(3, '|');
        let (Some(id), Some(flags), Some(payload)) = (fields.next(), fields.next(), fields.next())
        else {
            panic!("malformed frame line: {line}");
        };
        let id = id.parse().expect("id must be an integer");
        let flags = flags.parse().expect("flags must be an integer");

        let (frame, tag) = encode_frame(id, flags, payload);
        let b64 = base64::encode(&frame);
        let hex_tag = format!("{tag:08x}");

        if base64::decode(&b64).is_some_and(|decoded| verify_frame(&decoded, id, flags)) {
            verified += 1;
        }
        b64_bytes += b64.len();
        ck = mix(ck, checksum(hex_tag.as_bytes()) & 0xff);
    }
    Outcome {
        summary: format!("frame_codec frames={verified} b64_bytes={b64_bytes} ck={ck}"),
        checksum: ck,
    }
}
