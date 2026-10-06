export function pct(n: number | null | undefined): string {
  if (n === null || n === undefined || Number.isNaN(n)) return "—";
  const sign = n > 0 ? "+" : "";
  return `${sign}${(n * 100).toFixed(1)}%`;
}

/** EUR amount from cents — the one currency formatter every panel shares. */
export function eur(cents: number, fractionDigits = 0): string {
  return (cents / 100).toLocaleString("en", {
    style: "currency",
    currency: "EUR",
    maximumFractionDigits: fractionDigits,
  });
}

/**
 * The PRD's three confidence labels. Confidences are not calibrated against
 * analyst feedback yet, so the UI never shows two-decimal pseudo-precision
 * (REVIEW_OPUS_OCT M3). Same thresholds as fany_output.contracts.confidence_band.
 */
export function confidenceBand(c: number): string {
  if (c >= 0.8) return "High";
  if (c >= 0.6) return "Medium";
  return "Requires Verification";
}
