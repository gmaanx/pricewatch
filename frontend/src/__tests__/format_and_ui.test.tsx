import { render, screen } from '@testing-library/react';
import { describe, expect, it } from 'vitest';
import {
  describeRetrievalStatus,
  formatDeltaBadge,
  formatExactMoney,
} from '../utils/format';
import { StatusBadge } from '../components/StatusBadge';
import { PriceHistoryChart } from '../components/PriceHistoryChart';

describe('PriceWatch B2B Frontend Formatting & Integrity UI', () => {
  it('never formats null/missing price as zero and preserves exact zero offers', () => {
    expect(formatExactMoney(null, 'EUR')).toBe('Unpriced (POA)');
    expect(formatExactMoney(undefined, 'USD')).toBe('Unpriced (POA)');
    expect(formatExactMoney('0.00', 'EUR')).toBe('0.00 EUR');
    expect(formatExactMoney('119.5000', 'EUR')).toBe('119.5000 EUR');
  });

  it('treats price increases as procurement cost risk (err) and decreases as savings (ok)', () => {
    expect(formatDeltaBadge('4.25')).toEqual({ label: '+4.25%', tone: 'err' });
    expect(formatDeltaBadge('-3.10')).toEqual({ label: '-3.10%', tone: 'ok' });
    expect(formatDeltaBadge('0.00')).toEqual({ label: '0.00%', tone: 'neutral' });
  });

  it('maps quarantine and security halt statuses to clear non-technical buyer labels', () => {
    expect(describeRetrievalStatus('PACK_MISMATCH')).toEqual({
      label: 'Pack Size Mismatch',
      tone: 'warn',
    });
    expect(describeRetrievalStatus('BOT_PROTECTION_BLOCKED')).toEqual({
      label: 'Bot Protection Halted',
      tone: 'err',
    });

    render(<StatusBadge status="AUTH_FAILED" />);
    expect(screen.getByText('Auth Expired (401)')).toBeInTheDocument();
  });

  it('renders comparable SVG price history chart or safe empty-state explanation', () => {
    const { rerender } = render(<PriceHistoryChart observations={[]} currency="EUR" />);
    expect(
      screen.getByText(/No verified comparable price observations yet/i),
    ).toBeInTheDocument();

    rerender(
      <PriceHistoryChart
        currency="EUR"
        observations={[
          {
            id: 1,
            run_id: 1,
            comparability_key: '00048210|v1',
            observed_price: '124.00',
            normalized_unit_price: '12.40',
            currency: 'EUR',
            tax_basis: 'EX_TAX',
            pack_quantity: '10',
            base_uom: 'EA',
            applied_tier_min_qty: '50',
            delta_abs: null,
            delta_pct: null,
            raw_price_text: '124,00 €',
            evidence_snippet: null,
            observed_at: '2026-11-15T10:00:00Z',
          },
          {
            id: 2,
            run_id: 2,
            comparability_key: '00048210|v1',
            observed_price: '119.50',
            normalized_unit_price: '11.95',
            currency: 'EUR',
            tax_basis: 'EX_TAX',
            pack_quantity: '10',
            base_uom: 'EA',
            applied_tier_min_qty: '50',
            delta_abs: '-4.50',
            delta_pct: '-3.63',
            raw_price_text: '119,50 €',
            evidence_snippet: null,
            observed_at: '2026-12-09T10:00:00Z',
          },
        ]}
      />,
    );
    expect(
      screen.getByRole('img', {
        name: /Comparable price history chart in EUR across 2 verified observations/i,
      }),
    ).toBeInTheDocument();
  });
});
