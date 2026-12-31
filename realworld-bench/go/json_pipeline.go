package main

import (
	"encoding/json"
	"errors"
	"fmt"
	"maps"
	"slices"
)

type order struct {
	ID          string `json:"id"`
	Category    string `json:"category"`
	AmountCents int    `json:"amount_cents"`
	Status      string `json:"status"`
}

type categorySummary struct {
	Category   string `json:"category"`
	Count      int    `json:"count"`
	MaxCents   int    `json:"max_cents"`
	TotalCents int    `json:"total_cents"`
}

type orderReport struct {
	Categories []*categorySummary `json:"categories"`
	Invalid    int                `json:"invalid"`
	Refunded   int                `json:"refunded"`
	Valid      int                `json:"valid"`
}

func (o order) valid() bool {
	if o.ID == "" || o.Category == "" || o.AmountCents < 1 || o.AmountCents > 1_000_000 {
		return false
	}
	return o.Status == "paid" || o.Status == "shipped" || o.Status == "refunded"
}

func runJSONPipeline(input string) (outcome, error) {
	var document struct {
		Orders []order `json:"orders"`
	}
	// Unmarshal leaves mistyped fields zeroed and keeps going, so valid() rejects those orders.
	var typeErr *json.UnmarshalTypeError
	if err := json.Unmarshal([]byte(input), &document); err != nil && !errors.As(err, &typeErr) {
		return outcome{}, err
	}

	var report orderReport
	byCategory := make(map[string]*categorySummary)
	for _, o := range document.Orders {
		if !o.valid() {
			report.Invalid++
			continue
		}
		report.Valid++
		if o.Status == "refunded" {
			report.Refunded++
			continue
		}
		summary, ok := byCategory[o.Category]
		if !ok {
			summary = &categorySummary{Category: o.Category}
			byCategory[o.Category] = summary
		}
		summary.Count++
		summary.TotalCents += o.AmountCents
		summary.MaxCents = max(summary.MaxCents, o.AmountCents)
	}
	for _, category := range slices.Sorted(maps.Keys(byCategory)) {
		report.Categories = append(report.Categories, byCategory[category])
	}

	encoded, err := json.Marshal(report)
	if err != nil {
		return outcome{}, err
	}
	ck := checksum(encoded)
	return outcome{
		summary: fmt.Sprintf("json_pipeline valid=%d invalid=%d refunded=%d bytes=%d ck=%d",
			report.Valid, report.Invalid, report.Refunded, len(encoded), ck),
		checksum: ck,
	}, nil
}
