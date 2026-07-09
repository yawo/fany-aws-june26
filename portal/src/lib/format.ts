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
