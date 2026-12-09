const dtFormatter = new Intl.DateTimeFormat('en-GB', {
  year: 'numeric',
  month: 'short',
  day: '2-digit',
  hour: '2-digit',
  minute: '2-digit',
  timeZone: 'UTC',
});

export function formatUtcTimestamp(iso: string | null | undefined): string {
  if (!iso) return 'Never';
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  return `${dtFormatter.format(d)} UTC`;
}

export function formatExactMoney(
  exactDecimalStr: string | null | undefined,
  currency: string | null | undefined,
): string {
  if (exactDecimalStr === null || exactDecimalStr === undefined || exactDecimalStr === '') {
    return 'Unpriced (POA)';
  }
  // Preserve exact Decimal digits from backend without float rounding errors
  const curr = (currency || 'EUR').toUpperCase();
  return `${exactDecimalStr} ${curr}`;
}

export function formatDeltaBadge(
  deltaPct: string | null | undefined,
): { label: string; tone: 'ok' | 'err' | 'neutral' } {
  if (!deltaPct) return { label: '0.00%', tone: 'neutral' };
  const numeric = Number(deltaPct);
  if (Number.isNaN(numeric) || numeric === 0) {
    return { label: '0.00%', tone: 'neutral' };
  }
  if (numeric > 0) {
    return { label: `+${deltaPct}%`, tone: 'err' }; // B2B procurement: price increase = cost risk
  }
  return { label: `${deltaPct}%`, tone: 'ok' }; // B2B procurement: price decrease = cost savings
}

export function describeRetrievalStatus(status: string | null | undefined): {
  label: string;
  tone: 'ok' | 'warn' | 'err' | 'neutral';
} {
  switch (status) {
    case 'SUCCEEDED':
      return { label: 'Verified', tone: 'ok' };
    case 'PRICE_UNAVAILABLE':
      return { label: 'POA / Unpriced', tone: 'warn' };
    case 'PACK_MISMATCH':
      return { label: 'Pack Size Mismatch', tone: 'warn' };
    case 'VARIANT_MISMATCH':
      return { label: 'Variant Mismatch', tone: 'warn' };
    case 'CURRENCY_MISMATCH':
      return { label: 'Currency Mismatch', tone: 'warn' };
    case 'AMBIGUOUS_MATCH':
      return { label: 'Ambiguous Variant', tone: 'warn' };
    case 'NOT_FOUND':
      return { label: 'SKU Not Found', tone: 'warn' };
    case 'AUTH_REQUIRED':
      return { label: 'Login Required', tone: 'err' };
    case 'AUTH_FAILED':
      return { label: 'Auth Expired (401)', tone: 'err' };
    case 'ACCESS_DENIED':
      return { label: 'Access Denied (403)', tone: 'err' };
    case 'BOT_PROTECTION_BLOCKED':
      return { label: 'Bot Protection Halted', tone: 'err' };
    case 'CIRCUIT_OPEN':
      return { label: 'Circuit Open (Halted)', tone: 'err' };
    case 'RATE_LIMITED':
      return { label: 'Rate Limited (429)', tone: 'warn' };
    case 'UPSTREAM_5XX':
    case 'UPSTREAM_TIMEOUT':
      return { label: 'Supplier Outage', tone: 'err' };
    case 'RUNNING':
      return { label: 'Running…', tone: 'neutral' };
    case 'COMPLETED':
      return { label: 'Completed', tone: 'ok' };
    case 'COMPLETED_WITH_ISSUES':
      return { label: 'Completed w/ Quarantines', tone: 'warn' };
    case 'CANCELLED':
      return { label: 'Cancelled', tone: 'neutral' };
    case 'INTERRUPTED':
      return { label: 'Recovered After Restart', tone: 'warn' };
    default:
      return { label: status || 'Pending Check', tone: 'neutral' };
  }
}

export function formatBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes}\u00A0B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)}\u00A0KB`;
  return `${(bytes / (1024 * 1024)).toFixed(2)}\u00A0MB`;
}
