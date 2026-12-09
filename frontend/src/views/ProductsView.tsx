import { useDeferredValue, useMemo, useState } from 'react';
import { Archive, ArchiveRestore, Edit3, FileSpreadsheet, LineChart, Plus, Search } from 'lucide-react';
import type { ProductItem, SupplierDiagnostic } from '../types';
import { formatDeltaBadge, formatExactMoney, formatUtcTimestamp } from '../utils/format';
import { StatusBadge } from '../components/StatusBadge';

interface ProductsViewProps {
  products: ProductItem[];
  suppliers: SupplierDiagnostic[];
  statusFilter: string;
  onStatusFilterChange: (next: string) => void;
  supplierFilter: number | null;
  onSupplierFilterChange: (next: number | null) => void;
  onOpenAdd: () => void;
  onOpenEdit: (product: ProductItem) => void;
  onOpenCsvImport: () => void;
  onOpenHistory: (productId: number) => void;
  onToggleArchive: (product: ProductItem) => void;
}

const FILTER_TABS = [
  { key: 'ACTIVE', label: 'Active Catalog' },
  { key: 'VERIFIED', label: 'Verified' },
  { key: 'ISSUES', label: 'Quarantined / Blocked' },
  { key: 'STALE', label: 'Stale (> SLA)' },
  { key: 'ARCHIVED', label: 'Archived' },
];

export function ProductsView({
  products,
  suppliers,
  statusFilter,
  onStatusFilterChange,
  supplierFilter,
  onSupplierFilterChange,
  onOpenAdd,
  onOpenEdit,
  onOpenCsvImport,
  onOpenHistory,
  onToggleArchive,
}: ProductsViewProps) {
  const [searchInput, setSearchInput] = useState('');
  const deferredQuery = useDeferredValue(searchInput.trim().toLowerCase());

  const visibleProducts = useMemo(() => {
    if (!deferredQuery) return products;
    return products.filter(
      (p) =>
        p.supplier_sku.toLowerCase().includes(deferredQuery) ||
        (p.buyer_sku && p.buyer_sku.toLowerCase().includes(deferredQuery)) ||
        (p.gtin && p.gtin.toLowerCase().includes(deferredQuery)) ||
        p.name.toLowerCase().includes(deferredQuery) ||
        (p.category && p.category.toLowerCase().includes(deferredQuery)),
    );
  }, [products, deferredQuery]);

  return (
    <>
      <div className="page-header">
        <div>
          <h1 className="page-title">Tracked Supplier Catalog &amp; Comparability Specs</h1>
          <p className="page-desc">
            Exact leading-zero SKUs, variant attributes, orderable pack quantities, and reference tier
            volumes. Failed or mismatched checks quarantine safely without overwriting verified prices.
          </p>
        </div>
        <div style={{ display: 'flex', gap: '8px', flexWrap: 'wrap' }}>
          <button type="button" className="btn" onClick={onOpenCsvImport}>
            <FileSpreadsheet size={14} aria-hidden="true" />
            Import CSV
          </button>
          <button type="button" className="btn btn-primary" onClick={onOpenAdd}>
            <Plus size={14} aria-hidden="true" />
            Add Product SKU
          </button>
        </div>
      </div>

      <section className="panel" aria-labelledby="catalog-table-heading">
        <div className="toolbar">
          <div className="pill-tabs" role="tablist" aria-label="Filter products by monitoring status">
            {FILTER_TABS.map((t) => (
              <button
                key={t.key}
                type="button"
                role="tab"
                aria-selected={statusFilter === t.key}
                className={`pill-tab ${statusFilter === t.key ? 'active' : ''}`}
                onClick={() => onStatusFilterChange(t.key)}
              >
                {t.label}
              </button>
            ))}
          </div>

          <div style={{ display: 'flex', gap: '8px', alignItems: 'center', flexWrap: 'wrap' }}>
            <label htmlFor="supplier-filter-select" style={{ fontSize: '12px', fontWeight: 600, color: 'var(--ink-secondary)' }}>
              Supplier:
            </label>
            <select
              id="supplier-filter-select"
              className="select"
              style={{ width: '220px' }}
              value={supplierFilter ?? ''}
              onChange={(e) => onSupplierFilterChange(e.target.value ? Number(e.target.value) : null)}
            >
              <option value="">All Configured Suppliers</option>
              {suppliers.map((s) => (
                <option key={s.id} value={s.id}>
                  {s.supplier_name}
                </option>
              ))}
            </select>

            <div style={{ position: 'relative', width: '250px' }}>
              <Search
                size={14}
                aria-hidden="true"
                style={{ position: 'absolute', left: '9px', top: '9px', color: 'var(--ink-muted)' }}
              />
              <input
                type="search"
                name="catalog_search"
                autoComplete="off"
                spellCheck={false}
                aria-label="Search SKU, GTIN, or product name"
                placeholder="Search SKU, GTIN, product…"
                className="input"
                style={{ paddingLeft: '29px' }}
                value={searchInput}
                onChange={(e) => setSearchInput(e.target.value)}
              />
            </div>
          </div>
        </div>

        <h2 id="catalog-table-heading" style={{ position: 'absolute', left: '-9999px' }}>
          Tracked B2B Products Table
        </h2>

        <div tabIndex={0} role="region" aria-labelledby="catalog-table-heading" className="table-wrapper">
          <table className="ledger-table">
            <thead>
              <tr>
                <th>Supplier SKU</th>
                <th>Product &amp; Variant Spec</th>
                <th>Supplier</th>
                <th>Pack / Tier Basis</th>
                <th className="num">Last Verified Price</th>
                <th className="num">Unit Price</th>
                <th className="num">Delta</th>
                <th>Latest Check Status</th>
                <th>Actions</th>
              </tr>
            </thead>
            <tbody>
              {visibleProducts.length === 0 ? (
                <tr>
                  <td colSpan={9} style={{ padding: '24px 16px', color: 'var(--ink-secondary)' }}>
                    No tracked products match the current filter. Import a CSV or add a product SKU to start monitoring.
                  </td>
                </tr>
              ) : (
                visibleProducts.map((p) => {
                  const delta = formatDeltaBadge(p.last_delta_pct);
                  const variantPairs = Object.entries(p.variants || {});
                  return (
                    <tr key={p.id}>
                      <th scope="row" translate="no">
                        <div>{p.supplier_sku}</div>
                        {p.buyer_sku ? (
                          <div style={{ fontSize: '11px', color: 'var(--ink-muted)', fontWeight: 400 }}>
                            Int: {p.buyer_sku}
                          </div>
                        ) : null}
                      </th>
                      <td>
                        <div style={{ fontWeight: 600, color: 'var(--ink-primary)' }}>{p.name}</div>
                        <div style={{ fontSize: '11.5px', color: 'var(--ink-secondary)', display: 'flex', gap: '6px', flexWrap: 'wrap', marginTop: '2px' }}>
                          {p.category ? <span>{p.category}</span> : null}
                          {variantPairs.map(([k, v]) => (
                            <span
                              key={k}
                              className="mono"
                              translate="no"
                              style={{
                                backgroundColor: 'var(--bg-subtle)',
                                padding: '0 5px',
                                borderRadius: '3px',
                                fontSize: '11px',
                              }}
                            >
                              {k}={v}
                            </span>
                          ))}
                        </div>
                      </td>
                      <td>
                        <div style={{ fontSize: '12.5px' }}>{p.supplier_name}</div>
                        <div className="mono" style={{ fontSize: '11px', color: 'var(--ink-muted)' }}>
                          {p.pricing_scope} · {p.expected_tax_basis}
                        </div>
                      </td>
                      <td className="mono" style={{ fontSize: '12px' }}>
                        <div>
                          Pack: {p.pack_quantity}&nbsp;{p.base_uom}
                        </div>
                        <div style={{ color: 'var(--ink-muted)', fontSize: '11px' }}>
                          Ref Qty: {p.reference_quantity}
                        </div>
                      </td>
                      <td className="num">
                        <div style={{ fontWeight: 600 }}>
                          {formatExactMoney(p.last_verified_price, p.expected_currency)}
                        </div>
                        <div style={{ fontSize: '11px', color: p.is_stale ? 'var(--status-warn-fg)' : 'var(--ink-muted)' }}>
                          {p.last_verified_at
                            ? `${p.is_stale ? 'Stale · ' : ''}${formatUtcTimestamp(p.last_verified_at)}`
                            : 'Never verified'}
                        </div>
                      </td>
                      <td className="num" style={{ color: 'var(--ink-secondary)' }}>
                        {p.last_normalized_unit_price
                          ? `${p.last_normalized_unit_price} / ${p.base_uom}`
                          : '—'}
                      </td>
                      <td className="num">
                        <span className={`badge badge-${delta.tone}`}>{delta.label}</span>
                      </td>
                      <td>
                        <StatusBadge status={p.last_attempt_status} />
                        {p.last_diagnostic && p.last_attempt_status !== 'SUCCEEDED' ? (
                          <div
                            style={{
                              fontSize: '11px',
                              color: 'var(--ink-secondary)',
                              maxWidth: '230px',
                              marginTop: '3px',
                            }}
                            title={p.last_diagnostic}
                          >
                            {p.last_diagnostic.slice(0, 72)}
                            {p.last_diagnostic.length > 72 ? '…' : ''}
                          </div>
                        ) : null}
                      </td>
                      <td>
                        <div style={{ display: 'flex', gap: '5px' }}>
                          <button
                            type="button"
                            className="btn btn-sm"
                            aria-label={`View price history for SKU ${p.supplier_sku}`}
                            onClick={() => onOpenHistory(p.id)}
                          >
                            <LineChart size={13} aria-hidden="true" />
                            History
                          </button>
                          <button
                            type="button"
                            className="btn btn-sm"
                            aria-label={`Edit SKU ${p.supplier_sku}`}
                            onClick={() => onOpenEdit(p)}
                          >
                            <Edit3 size={13} aria-hidden="true" />
                            Edit
                          </button>
                          <button
                            type="button"
                            className="btn btn-sm"
                            aria-label={
                              p.is_archived
                                ? `Restore archived SKU ${p.supplier_sku}`
                                : `Archive SKU ${p.supplier_sku}`
                            }
                            onClick={() => onToggleArchive(p)}
                          >
                            {p.is_archived ? (
                              <ArchiveRestore size={13} aria-hidden="true" />
                            ) : (
                              <Archive size={13} aria-hidden="true" />
                            )}
                          </button>
                        </div>
                      </td>
                    </tr>
                  );
                })
              )}
            </tbody>
          </table>
        </div>
      </section>
    </>
  );
}
