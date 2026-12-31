//// Validates orders, aggregates the sales by category and encodes a summary.

import gleam/bit_array
import gleam/dict.{type Dict}
import gleam/dynamic.{type Dynamic}
import gleam/dynamic/decode.{type Decoder}
import gleam/int
import gleam/json.{type Json}
import gleam/list
import gleam/option.{None, Some}
import gleam/string
import realworld_bench/checksum
import realworld_bench/outcome.{type Outcome, Outcome}

type Order {
  Order(id: String, category: String, amount_cents: Int, status: String)
}

type Checked {
  Sale(category: String, amount_cents: Int)
  Refund
  Invalid
}

type Sales {
  Sales(count: Int, total_cents: Int, max_cents: Int)
}

type Totals {
  Totals(valid: Int, invalid: Int, refunded: Int, sales: Dict(String, Sales))
}

pub fn run(text: String) -> Outcome {
  let assert Ok(rows) =
    json.parse(text, decode.at(["orders"], decode.list(decode.dynamic)))
  let totals =
    list.fold(rows, Totals(0, 0, 0, dict.new()), fn(totals, row) {
      count(totals, check(row))
    })

  let encoded =
    totals |> encode_summary |> json.to_string |> bit_array.from_string
  Outcome(
    summary: "valid="
      <> int.to_string(totals.valid)
      <> " invalid="
      <> int.to_string(totals.invalid)
      <> " refunded="
      <> int.to_string(totals.refunded)
      <> " bytes="
      <> int.to_string(bit_array.byte_size(encoded)),
    checksum: checksum.of_bytes(encoded),
  )
}

fn order_decoder() -> Decoder(Order) {
  use id <- decode.field("id", decode.string)
  use category <- decode.field("category", decode.string)
  use amount_cents <- decode.field("amount_cents", decode.int)
  use status <- decode.field("status", decode.string)
  decode.success(Order(id:, category:, amount_cents:, status:))
}

fn check(row: Dynamic) -> Checked {
  case decode.run(row, order_decoder()) {
    Ok(Order(id:, category:, amount_cents:, status:))
      if id != ""
      && category != ""
      && amount_cents >= 1
      && amount_cents <= 1_000_000
    ->
      case status {
        "paid" | "shipped" -> Sale(category:, amount_cents:)
        "refunded" -> Refund
        _ -> Invalid
      }
    _ -> Invalid
  }
}

fn count(totals: Totals, checked: Checked) -> Totals {
  case checked {
    Invalid -> Totals(..totals, invalid: totals.invalid + 1)
    Refund ->
      Totals(..totals, valid: totals.valid + 1, refunded: totals.refunded + 1)
    Sale(category:, amount_cents:) ->
      Totals(
        ..totals,
        valid: totals.valid + 1,
        sales: dict.upsert(totals.sales, category, fn(found) {
          case found {
            None -> Sales(1, amount_cents, amount_cents)
            Some(sales) ->
              Sales(
                count: sales.count + 1,
                total_cents: sales.total_cents + amount_cents,
                max_cents: int.max(sales.max_cents, amount_cents),
              )
          }
        }),
      )
  }
}

fn encode_summary(totals: Totals) -> Json {
  let categories =
    totals.sales
    |> dict.to_list
    |> list.sort(fn(a, b) { string.compare(a.0, b.0) })
  json.object([
    #("categories", json.array(categories, encode_category)),
    #("invalid", json.int(totals.invalid)),
    #("refunded", json.int(totals.refunded)),
    #("valid", json.int(totals.valid)),
  ])
}

fn encode_category(entry: #(String, Sales)) -> Json {
  let #(category, sales) = entry
  json.object([
    #("category", json.string(category)),
    #("count", json.int(sales.count)),
    #("max_cents", json.int(sales.max_cents)),
    #("total_cents", json.int(sales.total_cents)),
  ])
}
