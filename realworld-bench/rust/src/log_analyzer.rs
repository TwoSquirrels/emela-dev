use std::collections::HashMap;

use crate::Outcome;
use crate::checksum::checksum;

struct Entry<'a> {
    service: &'a str,
    status: u32,
    latency_ms: u32,
}

#[derive(Default)]
struct AlertStats {
    alerts: u32,
    errors: u32,
    slow: u32,
    max_latency: u32,
    sum_latency: u32,
}

fn parse_line(line: &str) -> Option<Entry<'_>> {
    let fields: Vec<&str> = line.split(' ').collect();
    let [_seq, _level, service, status, latency_ms, _path] = fields[..] else {
        return None;
    };
    Some(Entry {
        service,
        status: status.parse().ok()?,
        latency_ms: latency_ms.parse().ok()?,
    })
}

pub fn run(input: &str) -> Outcome {
    let (mut parsed, mut malformed) = (0, 0);
    let mut by_service: HashMap<&str, AlertStats> = HashMap::new();
    for line in input.lines() {
        let Some(entry) = parse_line(line) else {
            malformed += 1;
            continue;
        };
        parsed += 1;
        let is_error = entry.status >= 400;
        let is_slow = entry.latency_ms >= 200;
        if is_error || is_slow {
            let stats = by_service.entry(entry.service).or_default();
            stats.alerts += 1;
            stats.errors += u32::from(is_error);
            stats.slow += u32::from(is_slow);
            stats.max_latency = stats.max_latency.max(entry.latency_ms);
            stats.sum_latency += entry.latency_ms;
        }
    }

    let mut services: Vec<_> = by_service.into_iter().collect();
    services.sort_unstable_by_key(|&(service, _)| service);
    let report = services
        .iter()
        .map(|(service, stats)| {
            format!(
                "{service}: errors={} slow={} max_ms={} avg_ms={}",
                stats.errors,
                stats.slow,
                stats.max_latency,
                stats.sum_latency / stats.alerts
            )
        })
        .collect::<Vec<_>>()
        .join("\n");

    let ck = checksum(report.as_bytes());
    Outcome {
        summary: format!(
            "log_analyzer parsed={parsed} malformed={malformed} services={} bytes={} ck={ck}",
            services.len(),
            report.len()
        ),
        checksum: ck,
    }
}
