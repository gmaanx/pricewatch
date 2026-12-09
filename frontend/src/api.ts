import type {
  CsvPreviewResponse,
  DashboardPayload,
  ExportJobItem,
  MonitoringRunItem,
  PriceObservationItem,
  ProductItem,
  RetrievalAttemptItem,
  ScheduleItem,
  SupplierDiagnostic,
} from './types';

async function requestJson<T>(url: string, init?: RequestInit): Promise<T> {
  const resp = await fetch(url, {
    ...init,
    headers: {
      'Content-Type': 'application/json',
      ...(init?.headers ?? {}),
    },
  });
  if (!resp.ok) {
    let detail = `HTTP ${resp.status}`;
    try {
      const errJson = (await resp.json()) as { detail?: string };
      if (errJson.detail) detail = errJson.detail;
    } catch {
      // ignore non-json error body
    }
    throw new Error(detail);
  }
  if (resp.status === 204) return undefined as T;
  return (await resp.json()) as T;
}

export const api = {
  getDashboard: () => requestJson<DashboardPayload>('/api/dashboard'),
  getSuppliers: () => requestJson<SupplierDiagnostic[]>('/api/suppliers'),
  getProducts: (params: { q?: string; supplier_id?: number | null; status_filter?: string }) => {
    const sp = new URLSearchParams();
    if (params.q) sp.set('q', params.q);
    if (params.supplier_id) sp.set('supplier_id', String(params.supplier_id));
    if (params.status_filter) sp.set('status_filter', params.status_filter);
    sp.set('limit', '250');
    return requestJson<{ total: number; items: ProductItem[] }>(`/api/products?${sp.toString()}`);
  },
  createProduct: (payload: Record<string, unknown>) =>
    requestJson<ProductItem>('/api/products', { method: 'POST', body: JSON.stringify(payload) }),
  updateProduct: (id: number, payload: Record<string, unknown>) =>
    requestJson<ProductItem>(`/api/products/${id}`, { method: 'PATCH', body: JSON.stringify(payload) }),
  getProductHistory: (id: number) =>
    requestJson<{
      product: ProductItem;
      observations: PriceObservationItem[];
      attempts: RetrievalAttemptItem[];
    }>(`/api/products/${id}/history`),
  previewCsv: (csv_text: string) =>
    requestJson<CsvPreviewResponse>('/api/products/import/preview', {
      method: 'POST',
      body: JSON.stringify({ csv_text }),
    }),
  commitCsv: (csv_text: string) =>
    requestJson<{
      imported_count: number;
      created_count: number;
      updated_count: number;
      skipped_error_count: number;
    }>('/api/products/import/commit', {
      method: 'POST',
      body: JSON.stringify({ csv_text }),
    }),
  getRuns: () => requestJson<MonitoringRunItem[]>('/api/runs'),
  getRunDetail: (id: number) =>
    requestJson<{ run: MonitoringRunItem; attempts: RetrievalAttemptItem[] }>(`/api/runs/${id}`),
  startRun: (payload: { supplier_filter_id?: number | null; item_delay_ms?: number }) =>
    requestJson<MonitoringRunItem>('/api/runs', {
      method: 'POST',
      body: JSON.stringify({ trigger_source: 'manual', ...payload }),
    }),
  cancelRun: (id: number) =>
    requestJson<{ run_id: number; cancel_requested: boolean }>(`/api/runs/${id}/cancel`, {
      method: 'POST',
    }),
  getSchedules: () => requestJson<ScheduleItem[]>('/api/schedules'),
  createSchedule: (payload: {
    name: string;
    interval_minutes: number;
    supplier_filter_id: number | null;
    is_enabled: boolean;
  }) =>
    requestJson<ScheduleItem>('/api/schedules', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  updateSchedule: (id: number, payload: Record<string, unknown>) =>
    requestJson<ScheduleItem>(`/api/schedules/${id}`, {
      method: 'PATCH',
      body: JSON.stringify(payload),
    }),
  deleteSchedule: (id: number) =>
    requestJson<void>(`/api/schedules/${id}`, { method: 'DELETE' }),
  getDiagnostics: () =>
    requestJson<{
      demo_mode: boolean;
      client_portal_status: string;
      zero_bypass_policy: string;
      suppliers: SupplierDiagnostic[];
    }>('/api/diagnostics'),
  resetCircuit: (supplier_key: string) =>
    requestJson<{ supplier_key: string; circuit_state: string }>(
      `/api/diagnostics/reset-circuit/${encodeURIComponent(supplier_key)}`,
      { method: 'POST' },
    ),
  generateFeasibilityReport: (payload: { target_portal_name: string; target_portal_url: string }) =>
    requestJson<{
      generated_at: string;
      verification_status: string;
      markdown: string;
    }>('/api/diagnostics/feasibility-report', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  getExports: () => requestJson<ExportJobItem[]>('/api/exports'),
  createExport: (payload: {
    dataset: 'snapshot' | 'history';
    file_format: 'xlsx' | 'csv';
    include_archived: boolean;
  }) =>
    requestJson<ExportJobItem>('/api/exports', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  resetDemo: () =>
    requestJson<{ status: string; suppliers: number; products: number; observations: number }>(
      '/api/demo/reset',
      { method: 'POST' },
    ),
};
