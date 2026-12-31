///|
#derive(@json.FromJson)
struct Order {
  id : String
  category : String
  amount_cents : Int32
  status : String
}

///|
struct Sales {
  mut count : Int32
  mut max_cents : Int32
  mut total_cents : Int32
}

///|
#derive(@json.ToJson)
struct CategorySummary {
  category : String
  count : Int32
  max_cents : Int32
  total_cents : Int32
}

///|
#derive(@json.ToJson)
struct Summary {
  categories : Array[CategorySummary]
  invalid : Int32
  refunded : Int32
  valid : Int32
}

///|
/// Decodes an order. Gives `None` if it breaks a rule.
fn valid_order(row : Json) -> Order? {
  let order : Order = @json.from_json(row) catch { _ => return None }
  if order.id != "" &&
    order.category != "" &&
    order.amount_cents is (1..<=1000000) &&
    order.status is ("paid" | "shipped" | "refunded") {
    Some(order)
  } else {
    None
  }
}

///|
/// Validates orders, aggregates the sales by category and encodes a summary.
fn json_pipeline(text : String) -> Outcome raise {
  guard @json.parse(text) is { "orders": Array(rows), .. } else {
    fail("expected an object with `orders`")
  }
  let mut valid = 0
  let mut invalid = 0
  let mut refunded = 0
  let sales : Map[String, Sales] = Map([])
  for row in rows {
    guard valid_order(row) is Some(order) else {
      invalid += 1
      continue
    }
    valid += 1
    if order.status == "refunded" {
      refunded += 1
      continue
    }
    let entry = sales.get_or_init(order.category, () => {
      count: 0,
      max_cents: 0,
      total_cents: 0,
    })
    entry.count += 1
    entry.max_cents = entry.max_cents.max(order.amount_cents)
    entry.total_cents += order.amount_cents
  }

  let categories = sales
    .to_array()
    .map(entry => {
      let (category, { count, max_cents, total_cents, }) = entry
      CategorySummary::{ category, count, max_cents, total_cents, }
    })
  // `compare` puts shorter strings first.
  categories.sort_by((a, b) => a.category.lexical_compare(b.category))
  let summary = Summary::{ categories, invalid, refunded, valid, }
  let encoded = @utf8.encode(@json.to_json(summary).stringify())
  {
    summary: "valid=\{valid} invalid=\{invalid} refunded=\{refunded} bytes=\{encoded.length()}",
    checksum: checksum(encoded),
  }
}
