import { useState } from 'react';
import { CheckCircle2, Upload } from 'lucide-react';
import { NativeModal } from '../components/NativeModal';
import { api } from '../api';
import type { CsvPreviewResponse } from '../types';

const SAMPLE_CSV = `supplier_sku,buyer_sku,gtin,name,supplier_key,category,pack_quantity,base_uom,reference_quantity,currency,tax_basis,account_context,pricing_scope,variants
00039100,CV-0391,04006381391009,Spring-Loaded Check Valve DN32 PN40 SS316,eurovalve_api,Process Valves,5,EA,25,EUR,EX_TAX,CONTRACT-EU-01,CONTRACT_FIXED,material=SS316;cracking_bar=0.5
00419820,FN-4198,07312345419827,DIN 933 Hex Bolt M10x40 A4-70 (Box 100),nordic_fasteners_feed,Fasteners,100,EA,100,EUR,EX_TAX,TIER-NORDIC-A,ACCOUNT_TIER,grade=A4-70;thread=M10x40
00889120,LB-8891,07312345889122,Synthetic Compressor Fluid ISO VG 46 (1 KG),nordic_fasteners_feed,Lubricants,1,KG,10,EUR,EX_TAX,PUBLIC,PUBLIC_LIST,viscosity=VG46`;

interface CsvImportModalProps {
  open: boolean;
  onClose: () => void;
  onImported: (summaryMsg: string) => Promise<void>;
}

export function CsvImportModal({ open, onClose, onImported }: CsvImportModalProps) {
  const [csvText, setCsvText] = useState(SAMPLE_CSV);
  const [preview, setPreview] = useState<CsvPreviewResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const handleFileUpload = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    const text = await file.text();
    setCsvText(text);
    setPreview(null);
  };

  const handlePreview = async () => {
    setErrorMsg(null);
    setLoading(true);
    try {
      const res = await api.previewCsv(csvText);
      setPreview(res);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : 'CSV preview failed.');
    } finally {
      setLoading(false);
    }
  };

  const handleCommit = async () => {
    setErrorMsg(null);
    setLoading(true);
    try {
      const res = await api.commitCsv(csvText);
      await onImported(
        `Imported ${res.imported_count} SKUs (${res.created_count} created, ${res.updated_count} updated).`,
      );
      setPreview(null);
      onClose();
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : 'CSV commit failed.');
    } finally {
      setLoading(false);
    }
  };

  return (
    <NativeModal
      open={open}
      title="Import Procurement Product Catalog (CSV)"
      onClose={onClose}
      maxWidthPx={880}
      footer={
        <>
          <button type="button" className="btn" onClick={onClose}>
            Cancel
          </button>
          <button type="button" className="btn" disabled={loading || !csvText.trim()} onClick={handlePreview}>
            {loading ? 'Validating…' : 'Validate & Preview Rows'}
          </button>
          <button
            type="button"
            className="btn btn-primary"
            disabled={loading || !preview || preview.valid_count === 0}
            onClick={handleCommit}
          >
            <CheckCircle2 size={14} aria-hidden="true" />
            {preview ? `Commit ${preview.valid_count} Valid SKUs` : 'Commit Import'}
          </button>
        </>
      }
    >
      <div className="callout callout-info">
        <strong>Leading-Zero &amp; Column Mapping Protection</strong>
        <span>
          SKUs and GTINs (e.g., <code className="mono">00039100</code>) are parsed strictly as exact strings.
          Recognized headers: <code className="mono">supplier_sku</code>, <code className="mono">buyer_sku</code>,{' '}
          <code className="mono">gtin</code>, <code className="mono">name</code>,{' '}
          <code className="mono">supplier_key</code>, <code className="mono">pack_quantity</code>,{' '}
          <code className="mono">base_uom</code>, <code className="mono">reference_quantity</code>,{' '}
          <code className="mono">currency</code>, <code className="mono">tax_basis</code>,{' '}
          <code className="mono">variants</code>.
        </span>
      </div>

      {errorMsg ? (
        <div className="callout callout-warn" role="alert">
          {errorMsg}
        </div>
      ) : null}

      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: '12px', flexWrap: 'wrap' }}>
        <label htmlFor="csv-upload-input" className="btn btn-sm" style={{ cursor: 'pointer' }}>
          <Upload size={13} aria-hidden="true" />
          Choose Local .CSV File
          <input
            id="csv-upload-input"
            type="file"
            accept=".csv,text/csv"
            style={{ display: 'none' }}
            onChange={handleFileUpload}
          />
        </label>
        <button
          type="button"
          className="btn btn-sm"
          onClick={() => {
            setCsvText(SAMPLE_CSV);
            setPreview(null);
          }}
        >
          Load Sample Procurement CSV
        </button>
      </div>

      <div className="field">
        <label htmlFor="csv-raw-textarea">CSV Content</label>
        <textarea
          id="csv-raw-textarea"
          rows={5}
          spellCheck={false}
          className="textarea mono"
          style={{ fontSize: '12px' }}
          value={csvText}
          onChange={(e) => {
            setCsvText(e.target.value);
            setPreview(null);
          }}
        />
      </div>

      {preview ? (
        <div className="panel">
          <div className="panel-header">
            <span className="panel-title">
              Validation Preview: {preview.valid_count} valid · {preview.error_count} invalid
            </span>
          </div>
          <div className="table-wrapper" style={{ maxHeight: '240px' }}>
            <table className="ledger-table">
              <thead>
                <tr>
                  <th>Row</th>
                  <th>Action</th>
                  <th>Supplier SKU</th>
                  <th>Product Name</th>
                  <th>Supplier</th>
                  <th>Pack / Ref</th>
                  <th>Validation</th>
                </tr>
              </thead>
              <tbody>
                {preview.rows.map((r) => (
                  <tr key={r.row_number}>
                    <td className="mono">{r.row_number}</td>
                    <td>
                      <span
                        className={`badge ${
                          r.action === 'CREATE'
                            ? 'badge-ok'
                            : r.action === 'UPDATE'
                              ? 'badge-neutral'
                              : 'badge-err'
                        }`}
                      >
                        {r.action}
                      </span>
                    </td>
                    <td className="mono" translate="no">
                      {r.supplier_sku || '—'}
                    </td>
                    <td>{r.name || '—'}</td>
                    <td>{r.supplier_name}</td>
                    <td className="mono">
                      {r.pack_quantity} {r.base_uom} (ref {r.reference_quantity})
                    </td>
                    <td style={{ fontSize: '11.5px', color: r.is_valid ? 'var(--status-ok-fg)' : 'var(--status-err-fg)' }}>
                      {r.is_valid ? 'Ready to import' : r.errors.join(' ')}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      ) : null}
    </NativeModal>
  );
}
