package main

import (
	"fmt"
	"maps"
	"slices"
	"strconv"
	"strings"
)

type logEntry struct {
	service   string
	status    int
	latencyMs int
}

type alertStats struct {
	alerts     int
	errors     int
	slow       int
	maxLatency int
	sumLatency int
}

func parseLogLine(line string) (logEntry, bool) {
	fields := strings.Split(line, " ")
	if len(fields) != 6 {
		return logEntry{}, false
	}
	status, err := strconv.Atoi(fields[3])
	if err != nil || status < 0 {
		return logEntry{}, false
	}
	latencyMs, err := strconv.Atoi(fields[4])
	if err != nil || latencyMs < 0 {
		return logEntry{}, false
	}
	return logEntry{service: fields[2], status: status, latencyMs: latencyMs}, true
}

func runLogAnalyzer(input string) (outcome, error) {
	parsed, malformed := 0, 0
	byService := make(map[string]*alertStats)
	for line := range strings.SplitSeq(strings.TrimSuffix(input, "\n"), "\n") {
		entry, ok := parseLogLine(line)
		if !ok {
			malformed++
			continue
		}
		parsed++
		isError := entry.status >= 400
		isSlow := entry.latencyMs >= 200
		if !isError && !isSlow {
			continue
		}
		stats, ok := byService[entry.service]
		if !ok {
			stats = &alertStats{}
			byService[entry.service] = stats
		}
		stats.alerts++
		if isError {
			stats.errors++
		}
		if isSlow {
			stats.slow++
		}
		stats.maxLatency = max(stats.maxLatency, entry.latencyMs)
		stats.sumLatency += entry.latencyMs
	}

	services := slices.Sorted(maps.Keys(byService))
	lines := make([]string, 0, len(services))
	for _, service := range services {
		stats := byService[service]
		lines = append(lines, fmt.Sprintf("%s: errors=%d slow=%d max_ms=%d avg_ms=%d",
			service, stats.errors, stats.slow, stats.maxLatency, stats.sumLatency/stats.alerts))
	}
	report := strings.Join(lines, "\n")

	ck := checksum([]byte(report))
	return outcome{
		summary: fmt.Sprintf("log_analyzer parsed=%d malformed=%d services=%d bytes=%d ck=%d",
			parsed, malformed, len(services), len(report), ck),
		checksum: ck,
	}, nil
}
