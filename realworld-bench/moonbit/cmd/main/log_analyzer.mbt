///|
struct Entry {
  service : String
  status : Int32
  latency : Int32
}

///|
struct Alerts {
  mut count : Int32
  mut errors : Int32
  mut slow : Int32
  mut max_latency : Int32
  mut sum_latency : Int32
}

///|
/// Gives `None` if the line is malformed.
fn parse_entry(line : StringView) -> Entry? {
  guard line.split(" ").to_array()
    is [_seq, _level, service, status, latency, _path] else {
    return None
  }
  let status = @string.parse_int(status, radix=10) catch { _ => return None }
  let latency = @string.parse_int(latency, radix=10) catch { _ => return None }
  guard status >= 0 && latency >= 0 else { return None }
  Some({ service: service.to_owned(), status, latency, })
}

///|
/// Aggregates the failed and slow requests of an access log by service.
fn log_analyzer(text : String) -> Outcome {
  let mut parsed = 0
  let mut malformed = 0
  let services : Map[String, Alerts] = Map([])
  for line in text.strip_suffix("\n").unwrap_or(text).split("\n") {
    guard parse_entry(line) is Some({ service, status, latency, }) else {
      malformed += 1
      continue
    }
    parsed += 1
    let error = status >= 400
    let slow = latency >= 200
    guard error || slow else { continue }
    let alerts = services.get_or_init(service, () => {
      count: 0,
      errors: 0,
      slow: 0,
      max_latency: 0,
      sum_latency: 0,
    })
    alerts.count += 1
    if error {
      alerts.errors += 1
    }
    if slow {
      alerts.slow += 1
    }
    alerts.max_latency = alerts.max_latency.max(latency)
    alerts.sum_latency += latency
  }

  let entries = services.to_array()
  // `compare` puts shorter strings first.
  entries.sort_by((a, b) => a.0.lexical_compare(b.0))
  let lines = entries.map(entry => {
    let (service, alerts) = entry
    let average = alerts.sum_latency / alerts.count
    "\{service}: errors=\{alerts.errors} slow=\{alerts.slow} max_ms=\{alerts.max_latency} avg_ms=\{average}"
  })
  let report = @utf8.encode(lines.join("\n"))
  {
    summary: "parsed=\{parsed} malformed=\{malformed} services=\{services.length()} bytes=\{report.length()}",
    checksum: checksum(report),
  }
}
