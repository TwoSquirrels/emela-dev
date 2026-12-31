//// Aggregates the failed and slow requests of an access log by service.

import gleam/bit_array
import gleam/dict.{type Dict}
import gleam/int
import gleam/list
import gleam/option.{None, Some}
import gleam/string
import realworld_bench/checksum
import realworld_bench/outcome.{type Outcome, Outcome}

type Entry {
  Entry(service: String, status: Int, latency: Int)
}

type Alerts {
  Alerts(count: Int, errors: Int, slow: Int, max_latency: Int, sum_latency: Int)
}

type Totals {
  Totals(parsed: Int, malformed: Int, services: Dict(String, Alerts))
}

pub fn run(text: String) -> Outcome {
  let totals =
    text
    |> string.remove_suffix("\n")
    |> string.split("\n")
    |> list.fold(Totals(0, 0, dict.new()), fn(totals, line) {
      case parse_line(line) {
        Ok(entry) ->
          Totals(
            ..totals,
            parsed: totals.parsed + 1,
            services: record(totals.services, entry),
          )
        Error(Nil) -> Totals(..totals, malformed: totals.malformed + 1)
      }
    })

  let report =
    totals.services
    |> dict.to_list
    |> list.sort(fn(a, b) { string.compare(a.0, b.0) })
    |> list.map(report_line)
    |> string.join("\n")
    |> bit_array.from_string
  Outcome(
    summary: "parsed="
      <> int.to_string(totals.parsed)
      <> " malformed="
      <> int.to_string(totals.malformed)
      <> " services="
      <> int.to_string(dict.size(totals.services))
      <> " bytes="
      <> int.to_string(bit_array.byte_size(report)),
    checksum: checksum.of_bytes(report),
  )
}

fn parse_line(line: String) -> Result(Entry, Nil) {
  case string.split(line, " ") {
    [_seq, _level, service, status, latency, _path] ->
      case int.parse(status), int.parse(latency) {
        Ok(status), Ok(latency) if status >= 0 && latency >= 0 ->
          Ok(Entry(service:, status:, latency:))
        _, _ -> Error(Nil)
      }
    _ -> Error(Nil)
  }
}

fn record(
  services: Dict(String, Alerts),
  entry: Entry,
) -> Dict(String, Alerts) {
  let Entry(service:, status:, latency:) = entry
  let error = status >= 400
  let slow = latency >= 200
  case error || slow {
    False -> services
    True ->
      dict.upsert(services, service, fn(found) {
        let alerts = case found {
          Some(alerts) -> alerts
          None -> Alerts(0, 0, 0, 0, 0)
        }
        Alerts(
          count: alerts.count + 1,
          errors: alerts.errors + one_if(error),
          slow: alerts.slow + one_if(slow),
          max_latency: int.max(alerts.max_latency, latency),
          sum_latency: alerts.sum_latency + latency,
        )
      })
  }
}

fn one_if(condition: Bool) -> Int {
  case condition {
    True -> 1
    False -> 0
  }
}

fn report_line(entry: #(String, Alerts)) -> String {
  let #(service, alerts) = entry
  service
  <> ": errors="
  <> int.to_string(alerts.errors)
  <> " slow="
  <> int.to_string(alerts.slow)
  <> " max_ms="
  <> int.to_string(alerts.max_latency)
  <> " avg_ms="
  <> int.to_string(alerts.sum_latency / alerts.count)
}
