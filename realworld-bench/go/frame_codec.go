package main

import (
	"encoding/base64"
	"encoding/binary"
	"encoding/hex"
	"fmt"
	"strconv"
	"strings"
)

const (
	frameMagic       = "EM"
	frameHeaderLen   = 7
	frameChecksumLen = 4
)

func encodeFrame(id, flags int, payload string) []byte {
	frame := make([]byte, 0, frameHeaderLen+len(payload)+frameChecksumLen)
	frame = append(frame, frameMagic...)
	frame = append(frame, byte(flags))
	frame = binary.BigEndian.AppendUint16(frame, uint16(id))
	frame = binary.BigEndian.AppendUint16(frame, uint16(len(payload)))
	frame = append(frame, payload...)
	return binary.BigEndian.AppendUint32(frame, uint32(checksum(frame)))
}

func verifyFrame(frame []byte, id, flags int) bool {
	if len(frame) < frameHeaderLen+frameChecksumLen {
		return false
	}
	bodyLen := len(frame) - frameChecksumLen
	body, tag := frame[:bodyLen], frame[bodyLen:]
	return string(body[:2]) == frameMagic &&
		body[2] == byte(flags) &&
		binary.BigEndian.Uint16(body[3:]) == uint16(id) &&
		int(binary.BigEndian.Uint16(body[5:])) == bodyLen-frameHeaderLen &&
		binary.BigEndian.Uint32(tag) == uint32(checksum(body))
}

func runFrameCodec(input string) (outcome, error) {
	verified, b64Bytes := 0, 0
	var ck int32
	for line := range strings.SplitSeq(input, "\n") {
		if line == "" {
			continue
		}
		fields := strings.SplitN(line, "|", 3)
		if len(fields) != 3 {
			return outcome{}, fmt.Errorf("malformed frame line: %q", line)
		}
		id, err := strconv.Atoi(fields[0])
		if err != nil {
			return outcome{}, err
		}
		flags, err := strconv.Atoi(fields[1])
		if err != nil {
			return outcome{}, err
		}

		frame := encodeFrame(id, flags, fields[2])
		b64 := base64.StdEncoding.EncodeToString(frame)
		hexTag := hex.EncodeToString(frame[len(frame)-frameChecksumLen:])

		decoded, err := base64.StdEncoding.DecodeString(b64)
		if err == nil && verifyFrame(decoded, id, flags) {
			verified++
		}
		b64Bytes += len(b64)
		ck = mix(ck, checksum([]byte(hexTag))&0xff)
	}
	return outcome{
		summary:  fmt.Sprintf("frame_codec frames=%d b64_bytes=%d ck=%d", verified, b64Bytes, ck),
		checksum: ck,
	}, nil
}
