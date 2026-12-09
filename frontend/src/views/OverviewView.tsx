import { AlertTriangle, ArrowRight, Play, ShieldAlert } from 'lucide-react';
import type { DashboardPayload, NavTab } from '../types';
import { formatExactMoney, formatUtcTimestamp } from '../utils/format';
import { StatusBadge } from '../components/StatusBadge';

interface OverviewViewProps {
  dashboard: DashboardPayload;
  onNavigate: (tab: NavTab) => void;
  onInspectProduct: (productId: number) => void;
  onStartQuickRun: () => void;
  runningNow: boolean;
}

export function OverviewView({
  dashboard,
  onNavigate,
  onInspectProduct,
  onStartQuickRun,
  runningNow,
}: OverviewViewProps) {
  const { kpis, recent_alerts, recent_runs, suppliers } = dashboard;

  return (
    <>
      <div className="page-header">
        <div>
          <h1 className="page-title">Procurement Price Integrity Overview</h1>
          <p className="page-desc">
            Verified comparable supplier pricing, quarantined variant/pack mismatches, and circuit-breaker
            compliance posture across active B2B catalogs.
          </p>
        </div>
        <div style={{ display: 'flex', gap: '8px', flexWrap: 'wrap' }}>
          <button
            type="button"
            className="btn"
            onClick={() => onNavigate('exports')}
          >
            Export Ledger (.xlsx / .csv)
          </button>
          <button
            type="button"
            className="btn btn-primary"
            disabled={runningNow}
            onClick={onStartQuickRun}
          >
            <Play size={14} aria-hidden="true" />
            {runningNow ? 'Monitoring Run Active…' : 'Run Monitoring Check'}
          </button>
        </div>
      </div>

      <section className="kpi-grid" aria-label="Key procurement indicators">
        <div className="kpi-card">
          <span className="kpi-label">Tracked Active SKUs</span>
          <span className="kpi-value">{kpis.active_products}</span>
          <span className="kpi-meta">{kpis.verified_products} with verified baseline price</span>
        </div>
        <div className="kpi-card">
          <span className="kpi-label">Fresh Verified Prices</span>
          <span className="kpi-value" style={{ color: 'var(--status-ok-fg)' }}>
            {kpis.verified_fresh_products}
          </span>
          <span className="kpi-meta">Within configured SLA window (&le;&nbsp;24h)</span>
        </div>
        <div className="kpi-card">
          <span className="kpi-label">Quarantined / Action Needed</span>
          <span
            className="kpi-value"
            style={{ color: kpis.issue_products > 0 ? 'var(--status-warn-fg)' : 'var(--ink-primary)' }}
          >
            {kpis.issue_products}
          </span>
          <span className="kpi-meta">
            {kpis.stale_products} stale · Last verified prices preserved intact
          </span>
        </div>
        <div className="kpi-card">
          <span className="kpi-label">Immutable Price Observations</span>
          <span className="kpi-value">{kpis.total_observations}</span>
          <span className="kpi-meta">Append-only comparable B2B audit trail</span>
        </div>
      </section>

      <div className="two-col-grid">
        <section className="panel" aria-labelledby="alerts-heading">
          <div className="panel-header">
            <h2 id="alerts-heading" className="panel-title">
              Recent Comparable Price Movements
            </h2>
            <button type="button" className="btn btn-sm" onClick={() => onNavigate('products')}>
              View All SKUs
              <ArrowRight size={13} aria-hidden="true" />
            </button>
          </div>
          <div
            tabIndex={0}
            role="region"
            aria-labelledby="alerts-heading"
            className="table-wrapper"
          >
            <table className="ledger-table">
              <thead>
                <tr>
                  <th>Supplier SKU</th>
                  <th>Product</th>
                  <th className="num">Previous</th>
                  <th className="num">New Verified</th>
                  <th className="num">Change</th>
                  <th>Observed</th>
                </tr>
              </thead>
              <tbody>
                {recent_alerts.length === 0 ? (
                  <tr>
                    <td colSpan={6} style={{ color: 'var(--ink-muted)', padding: '18px 12px' }}>
                      No verified comparable price movements have exceeded the alert threshold yet.
                    </td>
                  </tr>
                ) : (
                  recent_alerts.map((al) => {
                    const isUp = al.direction === 'INCREASE';
                    return (
                      <tr key={al.id}>
                        <th scope="row">
                          <button
                            type="button"
                            className="btn btn-sm mono"
                            translate="no"
                            onClick={() => onInspectProduct(al.product_id)}
                          >
                            {al.supplier_sku}
                          </button>
                        </th>
                        <td>
                          <div style={{ fontWeight: 500 }}>{al.product_name}</div>
                          <div style={{ fontSize: '11.5px', color: 'var(--ink-muted)' }}>
                            {al.supplier_name}
                          </div>
                        </td>
                        <td className="num">{formatExactMoney(al.previous_price, al.currency)}</td>
                        <td className="num" style={{ fontWeight: 600 }}>
                          {formatExactMoney(al.new_price, al.currency)}
                        </td>
                        <td className="num">
                          <span className={`badge ${isUp ? 'badge-err' : 'badge-ok'}`}>
                            {isUp ? `+${al.delta_pct}%` : `${al.delta_pct}%`}
                          </span>
                        </td>
                        <td style={{ fontSize: '11.5px', color: 'var(--ink-secondary)' }}>
                          {formatUtcTimestamp(al.created_at)}
                        </td>
                      </tr>
                    );
                  })
                )}
              </tbody>
            </table>
          </div>
        </section>

        <section className="panel" aria-labelledby="supplier-posture-heading">
          <div className="panel-header">
            <h2 id="supplier-posture-heading" className="panel-title">
              Supplier Source Health &amp; Circuit Breakers
            </h2>
            <button type="button" className="btn btn-sm" onClick={() => onNavigate('diagnostics')}>
              Access Diagnostics
            </button>
          </div>
          <div className="panel-body" style={{ display: 'flex', flexDirection: 'column', gap: '10px' }}>
            {suppliers.map((sup) => {
              const isOpen = sup.circuit_state === 'OPEN';
              return (
                <div
                  key={sup.supplier_key}
                  style={{
                    padding: '10px 12px',
                    borderRadius: 'var(--radius-md)',
                    border: `1px solid ${isOpen ? 'var(--status-err-border)' : 'var(--border-subtle)'}`,
                    backgroundColor: isOpen ? '#FFFDFD' : '#FAFBFD',
                    display: 'flex',
                    flexDirection: 'column',
                    gap: '5px',
                  }}
                >
                  <div style={{ display: 'flex', justifyContent: 'space-between', gap: '8px', alignItems: 'center' }}>
                    <strong style={{ fontSize: '13px' }}>{sup.supplier_name}</strong>
                    <span className={`badge ${isOpen ? 'badge-err' : 'badge-ok'}`}>
                      {isOpen ? (
                        <>
                          <ShieldAlert size={12} aria-hidden="true" />
                          Circuit OPEN
                        </>
                      ) : (
                        'Circuit CLOSED'
                      )}
                    </span>
                  </div>
                  <div style={{ fontSize: '11.8px', color: 'var(--ink-secondary)', display: 'flex', gap: '10px', flexWrap: 'wrap' }}>
                    <span className="mono">{sup.access_classification}</span>
                    <span>·</span>
                    <span>{sup.validation_state}</span>
                    <span>·</span>
                    <span className="mono">{sup.rate_limit_rpm}&nbsp;RPM</span>
                  </div>
                  {sup.trip_reason ? (
                    <div style={{ fontSize: '11.5px', color: 'var(--status-err-fg)', display: 'flex', alignItems: 'center', gap: '5px' }}>
                      <AlertTriangle size={12} aria-hidden="true" />
                      <span>{sup.trip_reason}</span>
                    </div>
                  ) : null}
                </div>
              );
            })}
          </div>
        </section>
      </div>

      <section className="panel" aria-labelledby="recent-runs-heading">
        <div className="panel-header">
          <h2 id="recent-runs-heading" className="panel-title">
            Recent Monitoring Runs
          </h2>
          <button type="button" className="btn btn-sm" onClick={() => onNavigate('runs')}>
            Open Run Inspector
          </button>
        </div>
        <div tabIndex={0} role="region" aria-labelledby="recent-runs-heading" className="table-wrapper">
          <table className="ledger-table">
            <thead>
              <tr>
                <th>Run ID</th>
                <th>Trigger</th>
                <th>Status</th>
                <th className="num">Checked</th>
                <th className="num">Verified</th>
                <th className="num">Quarantined</th>
                <th className="num">Halted / Failed</th>
                <th>Started (UTC)</th>
                <th>Summary</th>
              </tr>
            </thead>
            <tbody>
              {recent_runs.map((r) => (
                <tr key={r.id}>
                  <th scope="row" translate="no">
                    #{r.id}
                  </th>
                  <td className="mono">{r.trigger_source}</td>
                  <td>
                    <StatusBadge status={r.status} />
                  </td>
                  <td className="num">
                    {r.processed_count}/{r.total_products}
                  </td>
                  <td className="num" style={{ color: 'var(--status-ok-fg)', fontWeight: 600 }}>
                    {r.succeeded_count}
                  </td>
                  <td className="num" style={{ color: 'var(--status-warn-fg)' }}>
                    {r.missing_or_mismatch_count}
                  </td>
                  <td className="num" style={{ color: r.failed_count > 0 ? 'var(--status-err-fg)' : undefined }}>
                    {r.failed_count}
                  </td>
                  <td style={{ fontSize: '12px', color: 'var(--ink-secondary)' }}>
                    {formatUtcTimestamp(r.started_at)}
                  </td>
                  <td style={{ fontSize: '12px', color: 'var(--ink-secondary)', maxWidth: '340px' }}>
                    {r.summary_note || '—'}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>
    </>
  );
}
