package main

const checksumMask = 0x3fffffff

func mix(hash, b int32) int32 {
	return ((hash&0x01ffffff)*31 + b) & checksumMask
}

func checksum(data []byte) int32 {
	var hash int32
	for _, b := range data {
		hash = mix(hash, int32(b))
	}
	return hash
}
