import { useState } from 'react';
import { Download, FileSpreadsheet, FileText } from 'lucide-react';
import type { ExportJobItem } from '../types';
import { formatBytes, formatUtcTimestamp } from '../utils/format';

interface ExportsViewProps {
  exportsList: ExportJobItem[];
  onGenerateExport: (
    dataset: 'snapshot' | 'history',
    format: 'xlsx' | 'csv',
    includeArchived: boolean,
  ) => Promise<void>;
}

export function ExportsView({ exportsList, onGenerateExport }: ExportsViewProps) {
  const [includeArchived, setIncludeArchived] = useState(false);
  const [busyKey, setBusyKey] = useState<string | null>(null);

  const trigger = async (dataset: 'snapshot' | 'history', fmt: 'xlsx' | 'csv') => {
    const key = `${dataset}:${fmt}`;
    setBusyKey(key);
    try {
      await onGenerateExport(dataset, fmt, includeArchived);
    } finally {
      setBusyKey(null);
    }
  };

  return (
    <>
      <div className="page-header">
        <div>
          <h1 className="page-title">Exports</h1>
        </div>
        <label
          style={{
            display: 'inline-flex',
            alignItems: 'center',
            gap: '7px',
            fontSize: '13px',
            cursor: 'pointer',
          }}
        >
          <input
            type="checkbox"
            checked={includeArchived}
            onChange={(e) => setIncludeArchived(e.target.checked)}
          />
          Include archived SKUs
        </label>
      </div>

      <div className="two-col-grid export-grid">
        <section className="panel">
          <div className="panel-header">
            <h2 className="panel-title">Catalog snapshot</h2>
          </div>
          <div className="panel-body" style={{ display: 'flex', flexDirection: 'column', gap: '12px' }}>
            <p style={{ fontSize: '13px', color: 'var(--ink-secondary)' }}>
              Latest verified price per SKU.
            </p>
            <div style={{ display: 'flex', gap: '8px', flexWrap: 'wrap' }}>
              <button
                type="button"
                className="btn btn-primary"
                disabled={busyKey !== null}
                onClick={() => trigger('snapshot', 'xlsx')}
              >
                <FileSpreadsheet size={14} aria-hidden="true" />
                {busyKey === 'snapshot:xlsx' ? 'Generating XLSX…' : 'Generate Excel (.xlsx)'}
              </button>
              <button
                type="button"
                className="btn"
                disabled={busyKey !== null}
                onClick={() => trigger('snapshot', 'csv')}
              >
                <FileText size={14} aria-hidden="true" />
                {busyKey === 'snapshot:csv' ? 'Generating CSV…' : 'Generate UTF-8 BOM (.csv)'}
              </button>
            </div>
          </div>
        </section>

        <section className="panel">
          <div className="panel-header">
            <h2 className="panel-title">Price history</h2>
          </div>
          <div className="panel-body" style={{ display: 'flex', flexDirection: 'column', gap: '12px' }}>
            <p style={{ fontSize: '13px', color: 'var(--ink-secondary)' }}>
              All verified observations and their source evidence.
            </p>
            <div style={{ display: 'flex', gap: '8px', flexWrap: 'wrap' }}>
              <button
                type="button"
                className="btn btn-primary"
                disabled={busyKey !== null}
                onClick={() => trigger('history', 'xlsx')}
              >
                <FileSpreadsheet size={14} aria-hidden="true" />
                {busyKey === 'history:xlsx' ? 'Generating XLSX…' : 'Generate History (.xlsx)'}
              </button>
              <button
                type="button"
                className="btn"
                disabled={busyKey !== null}
                onClick={() => trigger('history', 'csv')}
              >
                <FileText size={14} aria-hidden="true" />
                {busyKey === 'history:csv' ? 'Generating CSV…' : 'Generate History (.csv)'}
              </button>
            </div>
          </div>
        </section>
      </div>

      <details className="help-note">
        <summary>Keep leading zeros in Excel</summary>
        <p>
          XLSX preserves SKU and GTIN zeros. For CSV, use Data &rarr; From Text/CSV and set those columns to Text.
        </p>
      </details>

      <section className="panel" aria-labelledby="generated-exports-heading">
        <div className="panel-header">
          <h2 id="generated-exports-heading" className="panel-title">
            Export files ({exportsList.length})
          </h2>
        </div>
        <div tabIndex={0} role="region" aria-labelledby="generated-exports-heading" className="table-wrapper">
          <table className="ledger-table">
            <thead>
              <tr>
                <th>File Name</th>
                <th>Dataset</th>
                <th>Format</th>
                <th className="num">Rows</th>
                <th className="num">Size</th>
                <th>Created (UTC)</th>
                <th>Download</th>
              </tr>
            </thead>
            <tbody>
              {exportsList.length === 0 ? (
                <tr>
                  <td colSpan={7} style={{ padding: '18px 14px', color: 'var(--ink-muted)' }}>
                    No exports yet.
                  </td>
                </tr>
              ) : (
                exportsList.map((ex) => (
                  <tr key={ex.id}>
                    <th scope="row" translate="no">
                      {ex.file_name}
                    </th>
                    <td style={{ textTransform: 'capitalize' }}>{ex.dataset}</td>
                    <td>
                      <span className={`badge ${ex.file_format === 'xlsx' ? 'badge-ok' : 'badge-neutral'} mono`}>
                        .{ex.file_format.toUpperCase()}
                      </span>
                    </td>
                    <td className="num">{ex.row_count}</td>
                    <td className="num">{formatBytes(ex.file_size_bytes)}</td>
                    <td style={{ fontSize: '12px', color: 'var(--ink-secondary)' }}>
                      {formatUtcTimestamp(ex.created_at)}
                    </td>
                    <td>
                      <a
                        className="btn btn-sm"
                        href={`/api/exports/${ex.id}/download`}
                        download={ex.file_name}
                      >
                        <Download size={12} aria-hidden="true" />
                        Download
                      </a>
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      </section>
    </>
  );
}
