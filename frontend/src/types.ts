export type NavTab =
  | 'overview'
  | 'products'
  | 'runs'
  | 'schedules'
  | 'diagnostics'
  | 'exports';

export interface SupplierDiagnostic {
  id: number;
  name: string;
  supplier_id: number;
  supplier_key: string;
  supplier_name: string;
  provider_type: string;
  base_url: string | null;
  is_demo: boolean;
  access_classification: string;
  validation_state: string;
  auth_status: string;
  rate_limit_rpm: number;
  max_concurrency: number;
  circuit_state: string;
  consecutive_failures: number;
  trip_reason: string | null;
  risk_level: string;
  recommended_action: string;
}

export interface ProductItem {
  id: number;
  supplier_id: number;
  supplier_name: string | null;
  supplier_key: string | null;
  supplier_sku: string;
  buyer_sku: string | null;
  gtin: string | null;
  mpn: string | null;
  name: string;
  category: string | null;
  target_url: string | null;
  variants: Record<string, string>;
  pack_quantity: string;
  base_uom: string;
  reference_quantity: string;
  expected_currency: string;
  expected_tax_basis: string;
  account_context: string;
  pricing_scope: string;
  freshness_sla_hours: number;
  alert_threshold_pct: string;
  is_archived: boolean;
  is_stale: boolean;
  last_verified_price: string | null;
  last_normalized_unit_price: string | null;
  previous_verified_price: string | null;
  last_delta_abs: string | null;
  last_delta_pct: string | null;
  last_verified_at: string | null;
  last_attempt_at: string | null;
  last_attempt_status: string | null;
  last_diagnostic: string | null;
}

export interface PriceObservationItem {
  id: number;
  run_id: number | null;
  comparability_key: string;
  observed_price: string;
  normalized_unit_price: string;
  currency: string;
  tax_basis: string;
  pack_quantity: string;
  base_uom: string;
  applied_tier_min_qty: string;
  delta_abs: string | null;
  delta_pct: string | null;
  raw_price_text: string | null;
  evidence_snippet: string | null;
  observed_at: string;
}

export interface RetrievalAttemptItem {
  id: number;
  run_id: number;
  product_id?: number;
  supplier_sku?: string;
  product_name?: string;
  supplier_name?: string;
  status: string;
  http_status: number | null;
  latency_ms: number;
  observed_price: string | null;
  last_verified_price?: string | null;
  currency: string | null;
  raw_price_text: string | null;
  diagnostic_message: string | null;
  attempted_at: string;
}

export interface MonitoringRunItem {
  id: number;
  trigger_source: string;
  supplier_filter_id: number | null;
  schedule_id: number | null;
  status: string;
  total_products: number;
  processed_count: number;
  succeeded_count: number;
  missing_or_mismatch_count: number;
  failed_count: number;
  alerts_created_count: number;
  started_at: string;
  completed_at: string | null;
  duration_ms: number | null;
  summary_note: string | null;
}

export interface PriceAlertItem {
  id: number;
  product_id: number;
  supplier_sku: string;
  product_name: string;
  supplier_name: string;
  direction: 'INCREASE' | 'DECREASE';
  previous_price: string;
  new_price: string;
  currency: string;
  delta_abs: string;
  delta_pct: string;
  created_at: string;
}

export interface DashboardPayload {
  demo_mode: boolean;
  kpis: {
    active_products: number;
    verified_products: number;
    verified_fresh_products: number;
    stale_products: number;
    issue_products: number;
    total_observations: number;
    recent_alerts_count: number;
  };
  recent_alerts: PriceAlertItem[];
  recent_runs: MonitoringRunItem[];
  suppliers: SupplierDiagnostic[];
}

export interface CsvPreviewRow {
  row_number: number;
  action: 'CREATE' | 'UPDATE' | 'INVALID';
  is_valid: boolean;
  errors: string[];
  supplier_key: string;
  supplier_name: string;
  supplier_sku: string;
  buyer_sku: string | null;
  gtin: string | null;
  name: string;
  category: string | null;
  pack_quantity: string;
  base_uom: string;
  reference_quantity: string;
  expected_currency: string;
  expected_tax_basis: string;
}

export interface CsvPreviewResponse {
  columns_detected: string[];
  total_rows: number;
  valid_count: number;
  error_count: number;
  rows: CsvPreviewRow[];
}

export interface ScheduleItem {
  id: number;
  name: string;
  interval_minutes: number;
  supplier_filter_id: number | null;
  supplier_name: string;
  is_enabled: boolean;
  last_run_at: string | null;
  next_run_at: string;
  last_run_status: string | null;
}

export interface ExportJobItem {
  id: number;
  dataset: 'snapshot' | 'history';
  file_format: 'xlsx' | 'csv';
  file_name: string;
  row_count: number;
  file_size_bytes: number;
  created_at: string;
}
