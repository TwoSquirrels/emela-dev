package main

import (
	"fmt"
	"log"
	"os"
	"strconv"
)

type outcome struct {
	summary  string
	checksum int32
}

var scenarios = map[string]func(input string) (outcome, error){
	"json_pipeline": runJSONPipeline,
	"log_analyzer":  runLogAnalyzer,
	"ast_eval":      runASTEval,
	"frame_codec":   runFrameCodec,
}

func main() {
	log.SetFlags(0)
	if len(os.Args) != 5 {
		log.Fatal("usage: bench-go <scenario> <data_path> <warmup> <iters>")
	}
	run, ok := scenarios[os.Args[1]]
	if !ok {
		log.Fatalf("unknown scenario: %s", os.Args[1])
	}
	warmup, err := strconv.Atoi(os.Args[3])
	if err != nil {
		log.Fatal(err)
	}
	iters, err := strconv.Atoi(os.Args[4])
	if err != nil {
		log.Fatal(err)
	}
	data, err := os.ReadFile(os.Args[2])
	if err != nil {
		log.Fatal(err)
	}
	input := string(data)

	for range warmup {
		if _, err := run(input); err != nil {
			log.Fatal(err)
		}
	}
	var acc int32
	var summary string
	for range iters {
		result, err := run(input)
		if err != nil {
			log.Fatal(err)
		}
		acc = (acc + result.checksum) & checksumMask
		summary = result.summary
	}
	fmt.Printf("%s acc=%d\n", summary, acc)
}
