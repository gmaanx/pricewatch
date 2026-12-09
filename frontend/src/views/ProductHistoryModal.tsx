import { NativeModal } from '../components/NativeModal';
import { PriceHistoryChart } from '../components/PriceHistoryChart';
import { StatusBadge } from '../components/StatusBadge';
import type { PriceObservationItem, ProductItem, RetrievalAttemptItem } from '../types';
import { formatExactMoney, formatUtcTimestamp } from '../utils/format';

interface ProductHistoryModalProps {
  open: boolean;
  data: {
    product: ProductItem;
    observations: PriceObservationItem[];
    attempts: RetrievalAttemptItem[];
  } | null;
  onClose: () => void;
}

export function ProductHistoryModal({ open, data, onClose }: ProductHistoryModalProps) {
  const product = data?.product;

  return (
    <NativeModal
      open={open}
      title={
        product
          ? `Price History & Audit Trail — SKU ${product.supplier_sku}`
          : 'Product Price History'
      }
      onClose={onClose}
      maxWidthPx={920}
    >
      {!data || !product ? (
        <p>Loading price history…</p>
      ) : (
        <>
          <div
            style={{
              display: 'grid',
              gridTemplateColumns: 'repeat(4, minmax(0, 1fr))',
              gap: '10px',
            }}
          >
            <div className="callout">
              <span style={{ fontSize: '11px', color: 'var(--ink-secondary)' }}>Product</span>
              <strong>{product.name}</strong>
              <span className="mono" style={{ fontSize: '11.5px', color: 'var(--ink-muted)' }}>
                {product.supplier_name}
              </span>
            </div>
            <div className="callout">
              <span style={{ fontSize: '11px', color: 'var(--ink-secondary)' }}>Last Verified Price</span>
              <strong className="mono" style={{ fontSize: '15px' }}>
                {formatExactMoney(product.last_verified_price, product.expected_currency)}
              </strong>
              <span style={{ fontSize: '11px', color: 'var(--ink-muted)' }}>
                {formatUtcTimestamp(product.last_verified_at)}
              </span>
            </div>
            <div className="callout">
              <span style={{ fontSize: '11px', color: 'var(--ink-secondary)' }}>Comparability Basis</span>
              <strong className="mono">
                {product.pack_quantity} {product.base_uom} · Tier &ge; {product.reference_quantity}
              </strong>
              <span className="mono" style={{ fontSize: '11px', color: 'var(--ink-muted)' }}>
                {product.expected_tax_basis} · {product.account_context}
              </span>
            </div>
            <div className="callout">
              <span style={{ fontSize: '11px', color: 'var(--ink-secondary)' }}>Latest Attempt</span>
              <div>
                <StatusBadge status={product.last_attempt_status} />
              </div>
              <span style={{ fontSize: '11px', color: 'var(--ink-muted)' }}>
                {formatUtcTimestamp(product.last_attempt_at)}
              </span>
            </div>
          </div>

          <div className="panel">
            <div className="panel-header">
              <h2 className="panel-title">
                Comparable Verified Price Trajectory ({product.expected_currency})
              </h2>
              <span style={{ fontSize: '12px', color: 'var(--ink-secondary)' }}>
                {data.observations.length} comparable observations
              </span>
            </div>
            <div className="panel-body">
              <PriceHistoryChart
                observations={data.observations}
                currency={product.expected_currency}
              />
            </div>
          </div>

          <div className="panel">
            <div className="panel-header">
              <h2 className="panel-title">Retrieval Attempts &amp; Raw Evidence Audit Log</h2>
              <span style={{ fontSize: '12px', color: 'var(--ink-secondary)' }}>
                Failed / mismatched checks never overwrite Last Verified Price
              </span>
            </div>
            <div className="table-wrapper" style={{ maxHeight: '220px' }}>
              <table className="ledger-table">
                <thead>
                  <tr>
                    <th>Attempted (UTC)</th>
                    <th>Status</th>
                    <th className="num">HTTP</th>
                    <th className="num">Observed Price</th>
                    <th>Raw Source Text / Diagnostic</th>
                  </tr>
                </thead>
                <tbody>
                  {data.attempts.map((att) => (
                    <tr key={att.id}>
                      <td className="mono" style={{ fontSize: '11.5px' }}>
                        {formatUtcTimestamp(att.attempted_at)}
                      </td>
                      <td>
                        <StatusBadge status={att.status} />
                      </td>
                      <td className="num">{att.http_status ?? '—'}</td>
                      <td className="num">
                        {att.observed_price
                          ? formatExactMoney(att.observed_price, att.currency)
                          : 'Preserved prior'}
                      </td>
                      <td style={{ fontSize: '11.8px', color: 'var(--ink-secondary)' }}>
                        {att.diagnostic_message || att.raw_price_text || 'Verified exact match'}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        </>
      )}
    </NativeModal>
  );
}
