/// What one run of a scenario reports: the fields of its output line, and its
/// checksum.
pub type Outcome {
  Outcome(summary: String, checksum: Int)
}
