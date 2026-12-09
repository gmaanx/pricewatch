import { useEffect, useState } from 'react';
import { NativeModal } from '../components/NativeModal';
import type { ProductItem, SupplierDiagnostic } from '../types';

interface ProductFormModalProps {
  open: boolean;
  editingProduct: ProductItem | null;
  suppliers: SupplierDiagnostic[];
  onClose: () => void;
  onSave: (payload: Record<string, unknown>, editingId: number | null) => Promise<void>;
}

function serializeVariantsField(v: Record<string, string> | undefined): string {
  if (!v) return '';
  return Object.entries(v)
    .map(([k, val]) => `${k}=${val}`)
    .join(';');
}

function parseVariantsField(raw: string): Record<string, string> {
  const out: Record<string, string> = {};
  for (const part of raw.split(';')) {
    const trimmed = part.trim();
    if (!trimmed) continue;
    const eqIdx = trimmed.indexOf('=');
    if (eqIdx > 0) {
      out[trimmed.slice(0, eqIdx).trim()] = trimmed.slice(eqIdx + 1).trim();
    }
  }
  return out;
}

export function ProductFormModal({
  open,
  editingProduct,
  suppliers,
  onClose,
  onSave,
}: ProductFormModalProps) {
  const [supplierId, setSupplierId] = useState<number>(suppliers[0]?.id ?? 1);
  const [supplierSku, setSupplierSku] = useState('');
  const [buyerSku, setBuyerSku] = useState('');
  const [gtin, setGtin] = useState('');
  const [name, setName] = useState('');
  const [category, setCategory] = useState('');
  const [packQty, setPackQty] = useState('1');
  const [baseUom, setBaseUom] = useState('EA');
  const [refQty, setRefQty] = useState('1');
  const [currency, setCurrency] = useState('EUR');
  const [taxBasis, setTaxBasis] = useState('EX_TAX');
  const [pricingScope, setPricingScope] = useState('PUBLIC_LIST');
  const [accountContext, setAccountContext] = useState('PUBLIC');
  const [variantsText, setVariantsText] = useState('');
  const [saving, setSaving] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  useEffect(() => {
    if (editingProduct) {
      setSupplierId(editingProduct.supplier_id);
      setSupplierSku(editingProduct.supplier_sku);
      setBuyerSku(editingProduct.buyer_sku ?? '');
      setGtin(editingProduct.gtin ?? '');
      setName(editingProduct.name);
      setCategory(editingProduct.category ?? '');
      setPackQty(editingProduct.pack_quantity);
      setBaseUom(editingProduct.base_uom);
      setRefQty(editingProduct.reference_quantity);
      setCurrency(editingProduct.expected_currency);
      setTaxBasis(editingProduct.expected_tax_basis);
      setPricingScope(editingProduct.pricing_scope);
      setAccountContext(editingProduct.account_context);
      setVariantsText(serializeVariantsField(editingProduct.variants));
    } else {
      setSupplierId(suppliers[0]?.id ?? 1);
      setSupplierSku('');
      setBuyerSku('');
      setGtin('');
      setName('');
      setCategory('Process Valves');
      setPackQty('1');
      setBaseUom('EA');
      setRefQty('10');
      setCurrency('EUR');
      setTaxBasis('EX_TAX');
      setPricingScope('PUBLIC_LIST');
      setAccountContext('PUBLIC');
      setVariantsText('');
    }
    setErrorMsg(null);
  }, [editingProduct, open, suppliers]);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setErrorMsg(null);
    if (!supplierSku.trim() || !name.trim()) {
      setErrorMsg('Supplier SKU and Product Name are required.');
      return;
    }
    setSaving(true);
    try {
      const payload: Record<string, unknown> = {
        supplier_sku: supplierSku.trim(),
        buyer_sku: buyerSku.trim() || null,
        gtin: gtin.trim() || null,
        name: name.trim(),
        category: category.trim() || null,
        pack_quantity: packQty.trim(),
        base_uom: baseUom.trim().toUpperCase(),
        reference_quantity: refQty.trim(),
        expected_currency: currency.trim().toUpperCase(),
        expected_tax_basis: taxBasis,
        pricing_scope: pricingScope,
        account_context: accountContext.trim() || 'PUBLIC',
        variants: parseVariantsField(variantsText),
      };
      if (!editingProduct) {
        payload.supplier_id = supplierId;
      }
      await onSave(payload, editingProduct ? editingProduct.id : null);
      onClose();
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : 'Unable to save product.');
    } finally {
      setSaving(false);
    }
  };

  return (
    <NativeModal
      open={open}
      title={editingProduct ? `Edit Tracked SKU ${editingProduct.supplier_sku}` : 'Add Tracked B2B Product SKU'}
      onClose={onClose}
      maxWidthPx={720}
      footer={
        <>
          <button type="button" className="btn" onClick={onClose}>
            Cancel
          </button>
          <button type="submit" form="product-spec-form" className="btn btn-primary" disabled={saving}>
            {saving ? 'Saving…' : editingProduct ? 'Save Specification Changes' : 'Add Tracked SKU'}
          </button>
        </>
      }
    >
      <form id="product-spec-form" onSubmit={handleSubmit} className="form-grid">
        {errorMsg ? (
          <div className="callout callout-warn field span-2" role="alert">
            {errorMsg}
          </div>
        ) : null}

        <div className="field">
          <label htmlFor="pf-supplier">Supplier Source</label>
          <select
            id="pf-supplier"
            name="supplier_id"
            className="select"
            disabled={Boolean(editingProduct)}
            value={supplierId}
            onChange={(e) => setSupplierId(Number(e.target.value))}
          >
            {suppliers.map((s) => (
              <option key={s.id} value={s.id}>
                {s.supplier_name}
              </option>
            ))}
          </select>
        </div>

        <div className="field">
          <label htmlFor="pf-sku">Exact Supplier SKU (Leading Zeros Preserved)</label>
          <input
            id="pf-sku"
            name="supplier_sku"
            autoComplete="off"
            spellCheck={false}
            className="input mono"
            placeholder="00048210…"
            value={supplierSku}
            onChange={(e) => setSupplierSku(e.target.value)}
            required
          />
        </div>

        <div className="field span-2">
          <label htmlFor="pf-name">Product Description</label>
          <input
            id="pf-name"
            name="product_name"
            autoComplete="off"
            className="input"
            placeholder="DN25 Stainless Ball Valve 24V SS316…"
            value={name}
            onChange={(e) => setName(e.target.value)}
            required
          />
        </div>

        <div className="field">
          <label htmlFor="pf-buyer-sku">Internal / Buyer SKU</label>
          <input
            id="pf-buyer-sku"
            name="buyer_sku"
            autoComplete="off"
            spellCheck={false}
            className="input mono"
            placeholder="BV-0048…"
            value={buyerSku}
            onChange={(e) => setBuyerSku(e.target.value)}
          />
        </div>

        <div className="field">
          <label htmlFor="pf-gtin">GTIN / EAN (Text Identifier)</label>
          <input
            id="pf-gtin"
            name="gtin"
            autoComplete="off"
            spellCheck={false}
            className="input mono"
            placeholder="04006381333931…"
            value={gtin}
            onChange={(e) => setGtin(e.target.value)}
          />
        </div>

        <div className="field">
          <label htmlFor="pf-category">Procurement Category</label>
          <input
            id="pf-category"
            name="category"
            autoComplete="off"
            className="input"
            placeholder="Process Valves…"
            value={category}
            onChange={(e) => setCategory(e.target.value)}
          />
        </div>

        <div className="field">
          <label htmlFor="pf-variants">Strict Variant Attributes (key=value;…)</label>
          <input
            id="pf-variants"
            name="variants"
            autoComplete="off"
            spellCheck={false}
            className="input mono"
            placeholder="voltage=24V;material=SS316…"
            value={variantsText}
            onChange={(e) => setVariantsText(e.target.value)}
          />
        </div>

        <div className="field">
          <label htmlFor="pf-pack-qty">Pack Quantity</label>
          <input
            id="pf-pack-qty"
            name="pack_quantity"
            type="number"
            step="any"
            min="0.0001"
            className="input mono"
            value={packQty}
            onChange={(e) => setPackQty(e.target.value)}
            required
          />
        </div>

        <div className="field">
          <label htmlFor="pf-uom">Base Unit of Measure (UoM)</label>
          <select id="pf-uom" name="base_uom" className="select" value={baseUom} onChange={(e) => setBaseUom(e.target.value)}>
            <option value="EA">EA (Each)</option>
            <option value="KG">KG (Kilogram)</option>
            <option value="G">G (Gram)</option>
            <option value="L">L (Liter)</option>
            <option value="M">M (Meter)</option>
          </select>
        </div>

        <div className="field">
          <label htmlFor="pf-ref-qty">Reference Order Quantity (Volume Tier Basis)</label>
          <input
            id="pf-ref-qty"
            name="reference_quantity"
            type="number"
            step="any"
            min="0.0001"
            className="input mono"
            value={refQty}
            onChange={(e) => setRefQty(e.target.value)}
            required
          />
        </div>

        <div className="field">
          <label htmlFor="pf-currency">Expected Currency &amp; Tax Basis</label>
          <div style={{ display: 'flex', gap: '8px' }}>
            <select
              id="pf-currency"
              name="expected_currency"
              aria-label="Expected currency"
              className="select"
              value={currency}
              onChange={(e) => setCurrency(e.target.value)}
            >
              <option value="EUR">EUR</option>
              <option value="USD">USD</option>
              <option value="GBP">GBP</option>
              <option value="CHF">CHF</option>
            </select>
            <select
              name="expected_tax_basis"
              aria-label="Expected tax basis"
              className="select"
              value={taxBasis}
              onChange={(e) => setTaxBasis(e.target.value)}
            >
              <option value="EX_TAX">EX_TAX (Net)</option>
              <option value="INC_TAX">INC_TAX (Gross)</option>
            </select>
          </div>
        </div>
      </form>
    </NativeModal>
  );
}
