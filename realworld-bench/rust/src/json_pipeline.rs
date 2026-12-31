use std::collections::HashMap;

use serde_json::{Value, json};

use crate::Outcome;
use crate::checksum::checksum;

struct Order<'a> {
    category: &'a str,
    amount_cents: i64,
    status: &'a str,
}

#[derive(Default)]
struct CategoryStats {
    count: i64,
    total_cents: i64,
    max_cents: i64,
}

fn validate(value: &Value) -> Option<Order<'_>> {
    let id = value.get("id")?.as_str()?;
    let category = value.get("category")?.as_str()?;
    let amount_cents = value.get("amount_cents")?.as_i64()?;
    let status = value.get("status")?.as_str()?;
    let valid = !id.is_empty()
        && !category.is_empty()
        && (1..=1_000_000).contains(&amount_cents)
        && matches!(status, "paid" | "shipped" | "refunded");
    valid.then_some(Order { category, amount_cents, status })
}

pub fn run(input: &str) -> Outcome {
    let document: Value = serde_json::from_str(input).expect("input must be valid JSON");
    let orders = document["orders"].as_array().expect("`orders` must be an array");

    let (mut valid, mut invalid, mut refunded) = (0, 0, 0);
    let mut by_category: HashMap<&str, CategoryStats> = HashMap::new();
    for value in orders {
        let Some(order) = validate(value) else {
            invalid += 1;
            continue;
        };
        valid += 1;
        if order.status == "refunded" {
            refunded += 1;
            continue;
        }
        let stats = by_category.entry(order.category).or_default();
        stats.count += 1;
        stats.total_cents += order.amount_cents;
        stats.max_cents = stats.max_cents.max(order.amount_cents);
    }

    let mut categories: Vec<_> = by_category.into_iter().collect();
    categories.sort_unstable_by_key(|&(category, _)| category);
    let categories: Vec<Value> = categories
        .into_iter()
        .map(|(category, stats)| {
            json!({
                "category": category,
                "count": stats.count,
                "max_cents": stats.max_cents,
                "total_cents": stats.total_cents,
            })
        })
        .collect();
    let report = json!({
        "categories": categories,
        "invalid": invalid,
        "refunded": refunded,
        "valid": valid,
    })
    .to_string();

    let ck = checksum(report.as_bytes());
    Outcome {
        summary: format!(
            "json_pipeline valid={valid} invalid={invalid} refunded={refunded} bytes={} ck={ck}",
            report.len()
        ),
        checksum: ck,
    }
}
