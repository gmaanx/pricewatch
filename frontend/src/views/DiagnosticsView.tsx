import { useState } from 'react';
import { Download, FileText, RotateCcw, ShieldCheck } from 'lucide-react';
import type { SupplierDiagnostic } from '../types';

interface DiagnosticsViewProps {
  clientPortalStatus: string;
  zeroBypassPolicy: string;
  suppliers: SupplierDiagnostic[];
  onResetCircuit: (supplierKey: string) => Promise<void>;
  onGenerateReport: (targetName: string, targetUrl: string) => Promise<string>;
}

export function DiagnosticsView({
  clientPortalStatus,
  zeroBypassPolicy,
  suppliers,
  onResetCircuit,
  onGenerateReport,
}: DiagnosticsViewProps) {
  const [targetName, setTargetName] = useState('Client Target B2B Supplier Portal');
  const [targetUrl, setTargetUrl] = useState('https://portal.client-supplier.example');
  const [reportMarkdown, setReportMarkdown] = useState<string | null>(null);
  const [generating, setGenerating] = useState(false);

  const handleGenerate = async (e: React.FormEvent) => {
    e.preventDefault();
    setGenerating(true);
    try {
      const md = await onGenerateReport(targetName, targetUrl);
      setReportMarkdown(md);
    } finally {
      setGenerating(false);
    }
  };

  const handleDownloadMarkdown = () => {
    if (!reportMarkdown) return;
    const blob = new Blob([reportMarkdown], { type: 'text/markdown;charset=utf-8' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = 'PriceWatch_Access_Feasibility_Report.md';
    a.click();
    URL.revokeObjectURL(url);
  };

  return (
    <>
      <div className="page-header">
        <div>
          <h1 className="page-title">Access Diagnostics &amp; Supplier Feasibility Assessment</h1>
          <p className="page-desc">
            Transparent authorization status, conservative rate quotas, circuit-breaker safeguards, and
            client handover feasibility reporting.
          </p>
        </div>
      </div>

      <div className="callout callout-warn">
        <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
          <ShieldCheck size={16} aria-hidden="true" />
          <strong>Client Portal Status: {clientPortalStatus}</strong>
        </div>
        <span>{zeroBypassPolicy}</span>
      </div>

      <section className="panel" aria-labelledby="diag-suppliers-heading">
        <div className="panel-header">
          <h2 id="diag-suppliers-heading" className="panel-title">
            Provider Authorization &amp; Circuit-Breaker Matrix
          </h2>
        </div>
        <div tabIndex={0} role="region" aria-labelledby="diag-suppliers-heading" className="table-wrapper">
          <table className="ledger-table">
            <thead>
              <tr>
                <th>Supplier Source</th>
                <th>Classification</th>
                <th>Validation Evidence</th>
                <th>Auth Environment</th>
                <th className="num">Quota</th>
                <th>Circuit Breaker</th>
                <th>Recommended Procurement / IT Action</th>
                <th>Control</th>
              </tr>
            </thead>
            <tbody>
              {suppliers.map((s) => {
                const isOpen = s.circuit_state === 'OPEN';
                return (
                  <tr key={s.supplier_key}>
                    <th scope="row" style={{ fontFamily: 'var(--font-sans)' }}>
                      <div>{s.supplier_name}</div>
                      <div className="mono" style={{ fontSize: '11px', color: 'var(--ink-muted)', fontWeight: 400 }}>
                        {s.base_url}
                      </div>
                    </th>
                    <td>
                      <span className="badge badge-neutral mono">{s.access_classification}</span>
                    </td>
                    <td>
                      <span className={`badge ${s.validation_state === 'VALIDATED' ? 'badge-ok' : 'badge-warn'}`}>
                        {s.validation_state}
                      </span>
                    </td>
                    <td className="mono" style={{ fontSize: '11.8px' }}>
                      {s.auth_status}
                    </td>
                    <td className="num">
                      {s.rate_limit_rpm} RPM ({s.max_concurrency}x)
                    </td>
                    <td>
                      <span className={`badge ${isOpen ? 'badge-err' : 'badge-ok'}`}>
                        {s.circuit_state}
                      </span>
                    </td>
                    <td style={{ fontSize: '12px', color: 'var(--ink-secondary)', maxWidth: '300px' }}>
                      {s.trip_reason ? (
                        <div style={{ color: 'var(--status-err-fg)', fontWeight: 500, marginBottom: '2px' }}>
                          {s.trip_reason}
                        </div>
                      ) : null}
                      {s.recommended_action}
                    </td>
                    <td>
                      {isOpen ? (
                        <button
                          type="button"
                          className="btn btn-sm"
                          onClick={() => onResetCircuit(s.supplier_key)}
                        >
                          <RotateCcw size={12} aria-hidden="true" />
                          Reset Circuit
                        </button>
                      ) : (
                        <span style={{ fontSize: '11.5px', color: 'var(--ink-muted)' }}>Healthy</span>
                      )}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      </section>

      <section className="panel" aria-labelledby="feasibility-heading">
        <div className="panel-header">
          <h2 id="feasibility-heading" className="panel-title">
            Generate Sample Technical Feasibility &amp; Onboarding Report
          </h2>
          {reportMarkdown ? (
            <button type="button" className="btn btn-sm" onClick={handleDownloadMarkdown}>
              <Download size={13} aria-hidden="true" />
              Download Report (.md)
            </button>
          ) : null}
        </div>
        <div className="panel-body" style={{ display: 'flex', flexDirection: 'column', gap: '14px' }}>
          <form
            onSubmit={handleGenerate}
            style={{
              display: 'grid',
              gridTemplateColumns: '1fr 1.2fr auto',
              gap: '12px',
              alignItems: 'end',
            }}
          >
            <div className="field">
              <label htmlFor="fb-portal-name">Target Supplier / Portal Name</label>
              <input
                id="fb-portal-name"
                className="input"
                value={targetName}
                onChange={(e) => setTargetName(e.target.value)}
                required
              />
            </div>
            <div className="field">
              <label htmlFor="fb-portal-url">Target Supplier Endpoint / Portal URL</label>
              <input
                id="fb-portal-url"
                className="input mono"
                value={targetUrl}
                onChange={(e) => setTargetUrl(e.target.value)}
                required
              />
            </div>
            <button type="submit" className="btn btn-primary" disabled={generating}>
              <FileText size={14} aria-hidden="true" />
              {generating ? 'Generating…' : 'Generate Feasibility Report'}
            </button>
          </form>

          {reportMarkdown ? (
            <pre className="report-pre" aria-label="Generated feasibility report">
              {reportMarkdown}
            </pre>
          ) : null}
        </div>
      </section>
    </>
  );
}
