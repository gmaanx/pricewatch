import { useState } from 'react';
import { Play, Square } from 'lucide-react';
import { StatusBadge } from '../components/StatusBadge';
import type { MonitoringRunItem, RetrievalAttemptItem, SupplierDiagnostic } from '../types';
import { formatExactMoney, formatUtcTimestamp } from '../utils/format';

interface RunsViewProps {
  runs: MonitoringRunItem[];
  selectedRunDetail: { run: MonitoringRunItem; attempts: RetrievalAttemptItem[] } | null;
  suppliers: SupplierDiagnostic[];
  onSelectRun: (runId: number) => void;
  onStartRun: (supplierId: number | null, itemDelayMs: number) => Promise<void>;
  onCancelRun: (runId: number) => Promise<void>;
}

export function RunsView({
  runs,
  selectedRunDetail,
  suppliers,
  onSelectRun,
  onStartRun,
  onCancelRun,
}: RunsViewProps) {
  const [supplierFilter, setSupplierFilter] = useState<number | null>(null);
  const [pacedMode, setPacedMode] = useState(false);

  const activeRun = runs.find((r) => r.status === 'RUNNING') ?? null;
  const detailRun = selectedRunDetail?.run;
  const pct =
    activeRun && activeRun.total_products > 0
      ? Math.round((activeRun.processed_count / activeRun.total_products) * 100)
      : 0;

  return (
    <>
      <div className="page-header">
        <div>
          <h1 className="page-title">Monitoring Run Execution &amp; Quarantine Inspector</h1>
          <p className="page-desc">
            Execute bounded-concurrency supplier checks with overlap protection, live progress telemetry,
            cooperative cancellation, and item-by-item retrieval evidence.
          </p>
        </div>
        <div style={{ display: 'flex', gap: '10px', alignItems: 'center', flexWrap: 'wrap' }}>
          <select
            aria-label="Filter run by supplier"
            className="select"
            style={{ width: '220px' }}
            value={supplierFilter ?? ''}
            onChange={(e) => setSupplierFilter(e.target.value ? Number(e.target.value) : null)}
          >
            <option value="">All Active Suppliers</option>
            {suppliers.map((s) => (
              <option key={s.id} value={s.id}>
                {s.supplier_name}
              </option>
            ))}
          </select>

          <label
            style={{
              display: 'inline-flex',
              alignItems: 'center',
              gap: '6px',
              fontSize: '12.5px',
              cursor: 'pointer',
              color: 'var(--ink-secondary)',
            }}
          >
            <input
              type="checkbox"
              checked={pacedMode}
              onChange={(e) => setPacedMode(e.target.checked)}
            />
            Paced Live Step Mode (350ms/SKU)
          </label>

          <button
            type="button"
            className="btn btn-primary"
            disabled={Boolean(activeRun)}
            onClick={() => onStartRun(supplierFilter, pacedMode ? 350 : 0)}
          >
            <Play size={14} aria-hidden="true" />
            {activeRun ? `Run #${activeRun.id} In Progress…` : 'Start Monitoring Run'}
          </button>
        </div>
      </div>

      {activeRun ? (
        <section
          className="panel"
          aria-live="polite"
          style={{ borderColor: '#93C5FD', backgroundColor: '#F8FBFF' }}
        >
          <div className="panel-body" style={{ display: 'flex', flexDirection: 'column', gap: '10px' }}>
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: '12px' }}>
              <div>
                <strong style={{ fontSize: '14px' }}>
                  Active Monitoring Run #{activeRun.id} — Checking {activeRun.processed_count} of{' '}
                  {activeRun.total_products} SKUs ({pct}%)
                </strong>
                <div style={{ fontSize: '12px', color: 'var(--ink-secondary)' }}>
                  Verified: {activeRun.succeeded_count} · Quarantined: {activeRun.missing_or_mismatch_count} ·
                  Blocked/Failed: {activeRun.failed_count}
                </div>
              </div>
              <button
                type="button"
                className="btn btn-danger btn-sm"
                onClick={() => onCancelRun(activeRun.id)}
              >
                <Square size={12} aria-hidden="true" />
                Cancel Run
              </button>
            </div>
            <div className="progress-track" role="progressbar" aria-valuenow={pct} aria-valuemin={0} aria-valuemax={100}>
              <div className="progress-fill" style={{ width: `${pct}%` }} />
            </div>
          </div>
        </section>
      ) : null}

      <div className="two-col-grid" style={{ gridTemplateColumns: '0.78fr 1.62fr' }}>
        <section className="panel" aria-labelledby="run-history-heading">
          <div className="panel-header">
            <h2 id="run-history-heading" className="panel-title">
              Execution History
            </h2>
          </div>
          <div tabIndex={0} role="region" aria-labelledby="run-history-heading" className="table-wrapper">
            <table className="ledger-table">
              <thead>
                <tr>
                  <th>Run</th>
                  <th>Status</th>
                  <th className="num">Verified</th>
                  <th className="num">Issues</th>
                  <th>Started</th>
                </tr>
              </thead>
              <tbody>
                {runs.map((r) => {
                  const isSelected = detailRun?.id === r.id;
                  return (
                    <tr
                      key={r.id}
                      style={{
                        backgroundColor: isSelected ? 'var(--accent-brand-soft)' : undefined,
                      }}
                    >
                      <th scope="row">
                        <button
                          type="button"
                          className="btn btn-sm mono"
                          onClick={() => onSelectRun(r.id)}
                        >
                          #{r.id}
                        </button>
                      </th>
                      <td>
                        <StatusBadge status={r.status} />
                      </td>
                      <td className="num" style={{ color: 'var(--status-ok-fg)', fontWeight: 600 }}>
                        {r.succeeded_count}/{r.total_products}
                      </td>
                      <td className="num">
                        {r.missing_or_mismatch_count + r.failed_count}
                      </td>
                      <td style={{ fontSize: '11.5px', color: 'var(--ink-secondary)' }}>
                        {formatUtcTimestamp(r.started_at)}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </section>

        <section className="panel" aria-labelledby="run-detail-heading">
          <div className="panel-header">
            <h2 id="run-detail-heading" className="panel-title">
              {detailRun
                ? `Run #${detailRun.id} Item-by-Item Retrieval Outcomes (${selectedRunDetail?.attempts.length ?? 0} SKUs)`
                : 'Select a Run to Inspect Outcomes'}
            </h2>
            {detailRun ? <StatusBadge status={detailRun.status} /> : null}
          </div>
          {detailRun && detailRun.summary_note ? (
            <div style={{ padding: '10px 16px', borderBottom: '1px solid var(--border-subtle)', fontSize: '12.5px', color: 'var(--ink-secondary)', backgroundColor: '#FAFBFD' }}>
              {detailRun.summary_note}
            </div>
          ) : null}
          <div tabIndex={0} role="region" aria-labelledby="run-detail-heading" className="table-wrapper" style={{ maxHeight: '480px' }}>
            <table className="ledger-table">
              <thead>
                <tr>
                  <th>SKU</th>
                  <th>Product</th>
                  <th>Outcome</th>
                  <th className="num">Observed</th>
                  <th className="num">Preserved Baseline</th>
                  <th>Diagnostic / Raw Evidence</th>
                </tr>
              </thead>
              <tbody>
                {!selectedRunDetail || selectedRunDetail.attempts.length === 0 ? (
                  <tr>
                    <td colSpan={6} style={{ padding: '18px 14px', color: 'var(--ink-muted)' }}>
                      No retrieval attempts recorded for this run yet.
                    </td>
                  </tr>
                ) : (
                  selectedRunDetail.attempts.map((a) => (
                    <tr key={a.id}>
                      <th scope="row" translate="no">
                        {a.supplier_sku}
                      </th>
                      <td>
                        <div style={{ fontWeight: 500 }}>{a.product_name}</div>
                        <div style={{ fontSize: '11px', color: 'var(--ink-muted)' }}>{a.supplier_name}</div>
                      </td>
                      <td>
                        <StatusBadge status={a.status} />
                      </td>
                      <td className="num">
                        {a.observed_price ? formatExactMoney(a.observed_price, a.currency) : '—'}
                      </td>
                      <td className="num" style={{ color: 'var(--ink-secondary)' }}>
                        {formatExactMoney(a.last_verified_price, a.currency)}
                      </td>
                      <td style={{ fontSize: '11.8px', color: 'var(--ink-secondary)', maxWidth: '280px' }}>
                        {a.diagnostic_message || a.raw_price_text || 'Exact match verified'}
                      </td>
                    </tr>
                  ))
                )}
              </tbody>
            </table>
          </div>
        </section>
      </div>
    </>
  );
}
