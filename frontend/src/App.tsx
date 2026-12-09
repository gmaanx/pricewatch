import { useCallback, useEffect, useState } from 'react';
import {
  Activity,
  CalendarClock,
  Download,
  FlaskConical,
  LayoutDashboard,
  PackageSearch,
  Play,
  RefreshCw,
  ShieldCheck,
} from 'lucide-react';
import { api } from './api';
import type {
  DashboardPayload,
  ExportJobItem,
  MonitoringRunItem,
  NavTab,
  PriceObservationItem,
  ProductItem,
  RetrievalAttemptItem,
  ScheduleItem,
  SupplierDiagnostic,
} from './types';
import { OverviewView } from './views/OverviewView';
import { ProductsView } from './views/ProductsView';
import { ProductFormModal } from './views/ProductFormModal';
import { CsvImportModal } from './views/CsvImportModal';
import { ProductHistoryModal } from './views/ProductHistoryModal';
import { RunsView } from './views/RunsView';
import { SchedulerView } from './views/SchedulerView';
import { DiagnosticsView } from './views/DiagnosticsView';
import { ExportsView } from './views/ExportsView';

const VALID_TABS: NavTab[] = ['overview', 'products', 'runs', 'schedules', 'diagnostics', 'exports'];

function readTabFromUrl(): NavTab {
  const sp = new URLSearchParams(window.location.search);
  const raw = sp.get('tab') as NavTab | null;
  return raw && VALID_TABS.includes(raw) ? raw : 'overview';
}

export function App() {
  const [activeTab, setActiveTab] = useState<NavTab>(readTabFromUrl);
  const [dashboard, setDashboard] = useState<DashboardPayload | null>(null);
  const [suppliers, setSuppliers] = useState<SupplierDiagnostic[]>([]);
  const [products, setProducts] = useState<ProductItem[]>([]);
  const [productStatusFilter, setProductStatusFilter] = useState('ACTIVE');
  const [productSupplierFilter, setProductSupplierFilter] = useState<number | null>(null);

  const [runs, setRuns] = useState<MonitoringRunItem[]>([]);
  const [selectedRunDetail, setSelectedRunDetail] = useState<{
    run: MonitoringRunItem;
    attempts: RetrievalAttemptItem[];
  } | null>(null);

  const [schedules, setSchedules] = useState<ScheduleItem[]>([]);
  const [diagnosticsMeta, setDiagnosticsMeta] = useState<{
    client_portal_status: string;
    zero_bypass_policy: string;
  }>({
    client_portal_status: 'UNVERIFIED — Pending Authorized API Credentials or Supplier CSV Export',
    zero_bypass_policy:
      'PriceWatch prohibits CAPTCHA solving, Cloudflare/Turnstile circumvention, stealth fingerprinting, and unauthorized session reuse.',
  });
  const [exportsList, setExportsList] = useState<ExportJobItem[]>([]);

  // Modals
  const [productModalOpen, setProductModalOpen] = useState(false);
  const [editingProduct, setEditingProduct] = useState<ProductItem | null>(null);
  const [csvModalOpen, setCsvModalOpen] = useState(false);
  const [historyModalOpen, setHistoryModalOpen] = useState(false);
  const [historyData, setHistoryData] = useState<{
    product: ProductItem;
    observations: PriceObservationItem[];
    attempts: RetrievalAttemptItem[];
  } | null>(null);

  const [notice, setNotice] = useState<string | null>(null);
  const [loadingError, setLoadingError] = useState<string | null>(null);

  const navigateTab = useCallback((tab: NavTab) => {
    setActiveTab(tab);
    const url = new URL(window.location.href);
    url.searchParams.set('tab', tab);
    window.history.replaceState(null, '', url.toString());
  }, []);

  const refreshCore = useCallback(async () => {
    try {
      const [dashData, prodsData, runsData, schedData, diagData, expData] = await Promise.all([
        api.getDashboard(),
        api.getProducts({
          supplier_id: productSupplierFilter,
          status_filter: productStatusFilter,
        }),
        api.getRuns(),
        api.getSchedules(),
        api.getDiagnostics(),
        api.getExports(),
      ]);
      setDashboard(dashData);
      setSuppliers(diagData.suppliers);
      setProducts(prodsData.items);
      setRuns(runsData);
      setSchedules(schedData);
      setDiagnosticsMeta({
        client_portal_status: diagData.client_portal_status,
        zero_bypass_policy: diagData.zero_bypass_policy,
      });
      setExportsList(expData);
      setLoadingError(null);

      if (runsData.length > 0) {
        const targetId =
          runsData.find((r) => r.status === 'RUNNING')?.id ??
          selectedRunDetail?.run.id ??
          runsData[0].id;
        const detail = await api.getRunDetail(targetId);
        setSelectedRunDetail(detail);
      }
    } catch (err) {
      setLoadingError(err instanceof Error ? err.message : 'Unable to connect to PriceWatch API.');
    }
  }, [productStatusFilter, productSupplierFilter, selectedRunDetail?.run.id]);

  useEffect(() => {
    void refreshCore();
  }, [refreshCore]);

  const activeRun = runs.find((r) => r.status === 'RUNNING') ?? null;
  const activeRunId = activeRun?.id ?? null;

  // Poll live progress while a monitoring run is RUNNING (primitive dependency per react-best-practices)
  useEffect(() => {
    if (activeRunId === null) return;
    let cancelled = false;
    const timer = window.setInterval(async () => {
      try {
        const [runsData, detail] = await Promise.all([
          api.getRuns(),
          api.getRunDetail(activeRunId),
        ]);
        if (cancelled) return;
        setRuns(runsData);
        setSelectedRunDetail(detail);
        if (detail.run.status !== 'RUNNING') {
          void refreshCore();
        }
      } catch {
        // transient poll error ignored while server busy
      }
    }, 300);
    return () => {
      cancelled = true;
      window.clearInterval(timer);
    };
  }, [activeRunId, refreshCore]);

  const handleOpenHistory = async (productId: number) => {
    setHistoryData(null);
    setHistoryModalOpen(true);
    const detail = await api.getProductHistory(productId);
    setHistoryData(detail);
  };

  const handleStartRun = async (supplierId: number | null = null, itemDelayMs = 0) => {
    const started = await api.startRun({ supplier_filter_id: supplierId, item_delay_ms: itemDelayMs });
    setRuns((prev) => [started, ...prev]);
    const detail = await api.getRunDetail(started.id);
    setSelectedRunDetail(detail);
    navigateTab('runs');
  };

  const handleSaveProduct = async (payload: Record<string, unknown>, editingId: number | null) => {
    if (editingId !== null) {
      await api.updateProduct(editingId, payload);
      setNotice('Updated product comparability specification.');
    } else {
      await api.createProduct(payload);
      setNotice('Added new tracked B2B SKU.');
    }
    await refreshCore();
  };

  const handleToggleArchive = async (prod: ProductItem) => {
    await api.updateProduct(prod.id, { is_archived: !prod.is_archived });
    setNotice(
      prod.is_archived
        ? `Restored SKU ${prod.supplier_sku} to active monitoring.`
        : `Archived SKU ${prod.supplier_sku} (historical observations preserved).`,
    );
    await refreshCore();
  };

  const handleResetDemo = async () => {
    const res = await api.resetDemo();
    setNotice(
      `Demo dataset reloaded (${res.products} SKUs across ${res.suppliers} suppliers, ${res.observations} observations).`,
    );
    await refreshCore();
  };

  return (
    <div className="app-shell">
      <a href="#main-workspace" className="skip-link">
        Skip to main workspace
      </a>

      <aside className="sidebar" aria-label="Primary navigation">
        <div className="brand-lockup">
          <span className="brand-mark" translate="no">
            PW
          </span>
          <div>
            <div className="brand-title" translate="no">
              PriceWatch
            </div>
            <div className="brand-subtitle">B2B Price Integrity</div>
          </div>
        </div>

        <nav className="nav-list">
          <button
            type="button"
            className={`nav-item ${activeTab === 'overview' ? 'active' : ''}`}
            onClick={() => navigateTab('overview')}
          >
            <span className="nav-item-left">
              <LayoutDashboard size={15} aria-hidden="true" />
              Overview
            </span>
          </button>

          <button
            type="button"
            className={`nav-item ${activeTab === 'products' ? 'active' : ''}`}
            onClick={() => navigateTab('products')}
          >
            <span className="nav-item-left">
              <PackageSearch size={15} aria-hidden="true" />
              Products &amp; SKUs
            </span>
            {dashboard ? <span className="nav-count">{dashboard.kpis.active_products}</span> : null}
          </button>

          <button
            type="button"
            className={`nav-item ${activeTab === 'runs' ? 'active' : ''}`}
            onClick={() => navigateTab('runs')}
          >
            <span className="nav-item-left">
              <Activity size={15} aria-hidden="true" />
              Monitoring Runs
            </span>
            {activeRun ? <span className="nav-count">LIVE</span> : null}
          </button>

          <button
            type="button"
            className={`nav-item ${activeTab === 'schedules' ? 'active' : ''}`}
            onClick={() => navigateTab('schedules')}
          >
            <span className="nav-item-left">
              <CalendarClock size={15} aria-hidden="true" />
              Schedules
            </span>
            <span className="nav-count">{schedules.filter((s) => s.is_enabled).length}</span>
          </button>

          <button
            type="button"
            className={`nav-item ${activeTab === 'diagnostics' ? 'active' : ''}`}
            onClick={() => navigateTab('diagnostics')}
          >
            <span className="nav-item-left">
              <ShieldCheck size={15} aria-hidden="true" />
              Access Diagnostics
            </span>
          </button>

          <button
            type="button"
            className={`nav-item ${activeTab === 'exports' ? 'active' : ''}`}
            onClick={() => navigateTab('exports')}
          >
            <span className="nav-item-left">
              <Download size={15} aria-hidden="true" />
              Exports (.xlsx / .csv)
            </span>
            {exportsList.length > 0 ? <span className="nav-count">{exportsList.length}</span> : null}
          </button>
        </nav>

        <div className="sidebar-footer">
          <div>SQLite WAL · Decimal Exactness</div>
          <div>Zero-Bypass Authorized Policy</div>
        </div>
      </aside>

      <div className="workspace">
        <header className="topbar">
          <div className="demo-banner-pill">
            <FlaskConical size={14} aria-hidden="true" />
            <span>
              <strong>Demo Mode Active:</strong> Simulated B2B supplier responses · Client production
              portal remains unverified pending authorized credentials
            </span>
          </div>

          <div className="topbar-actions">
            <button type="button" className="btn btn-sm" onClick={handleResetDemo}>
              <RefreshCw size={13} aria-hidden="true" />
              Reload Demo Dataset
            </button>
            <button
              type="button"
              className="btn btn-primary btn-sm"
              disabled={Boolean(activeRun)}
              onClick={() => void handleStartRun(null, 120)}
            >
              <Play size={13} aria-hidden="true" />
              {activeRun ? 'Run Active…' : 'Quick Check All SKUs'}
            </button>
          </div>
        </header>

        <main id="main-workspace" className="main-content">
          {notice ? (
            <div className="toast-banner" role="status" aria-live="polite">
              <span>{notice}</span>
              <button type="button" className="btn btn-sm" onClick={() => setNotice(null)}>
                Dismiss
              </button>
            </div>
          ) : null}

          {loadingError ? (
            <div className="callout callout-warn" role="alert">
              <strong>API Connection Error:</strong> {loadingError}
            </div>
          ) : null}

          {activeTab === 'overview' && dashboard ? (
            <OverviewView
              dashboard={dashboard}
              onNavigate={navigateTab}
              onInspectProduct={(pid) => void handleOpenHistory(pid)}
              onStartQuickRun={() => void handleStartRun(null, 120)}
              runningNow={Boolean(activeRun)}
            />
          ) : null}

          {activeTab === 'products' ? (
            <ProductsView
              products={products}
              suppliers={suppliers}
              statusFilter={productStatusFilter}
              onStatusFilterChange={setProductStatusFilter}
              supplierFilter={productSupplierFilter}
              onSupplierFilterChange={setProductSupplierFilter}
              onOpenAdd={() => {
                setEditingProduct(null);
                setProductModalOpen(true);
              }}
              onOpenEdit={(prod) => {
                setEditingProduct(prod);
                setProductModalOpen(true);
              }}
              onOpenCsvImport={() => setCsvModalOpen(true)}
              onOpenHistory={(pid) => void handleOpenHistory(pid)}
              onToggleArchive={(prod) => void handleToggleArchive(prod)}
            />
          ) : null}

          {activeTab === 'runs' ? (
            <RunsView
              runs={runs}
              selectedRunDetail={selectedRunDetail}
              suppliers={suppliers}
              onSelectRun={async (rid) => {
                const detail = await api.getRunDetail(rid);
                setSelectedRunDetail(detail);
              }}
              onStartRun={handleStartRun}
              onCancelRun={async (rid) => {
                await api.cancelRun(rid);
                setNotice(`Requested cooperative cancellation for Run #${rid}.`);
              }}
            />
          ) : null}

          {activeTab === 'schedules' ? (
            <SchedulerView
              schedules={schedules}
              suppliers={suppliers}
              onCreate={async (payload) => {
                await api.createSchedule(payload);
                setNotice(`Saved recurring schedule “${payload.name}”.`);
                await refreshCore();
              }}
              onToggle={async (sc) => {
                await api.updateSchedule(sc.id, { is_enabled: !sc.is_enabled });
                setNotice(`${sc.is_enabled ? 'Paused' : 'Enabled'} schedule “${sc.name}”.`);
                await refreshCore();
              }}
              onDelete={async (id) => {
                await api.deleteSchedule(id);
                setNotice('Removed recurring schedule.');
                await refreshCore();
              }}
            />
          ) : null}

          {activeTab === 'diagnostics' ? (
            <DiagnosticsView
              clientPortalStatus={diagnosticsMeta.client_portal_status}
              zeroBypassPolicy={diagnosticsMeta.zero_bypass_policy}
              suppliers={suppliers}
              onResetCircuit={async (key) => {
                await api.resetCircuit(key);
                setNotice(`Reset circuit breaker for ${key} to CLOSED.`);
                await refreshCore();
              }}
              onGenerateReport={async (targetName, targetUrl) => {
                const res = await api.generateFeasibilityReport({
                  target_portal_name: targetName,
                  target_portal_url: targetUrl,
                });
                return res.markdown;
              }}
            />
          ) : null}

          {activeTab === 'exports' ? (
            <ExportsView
              exportsList={exportsList}
              onGenerateExport={async (dataset, fmt, includeArchived) => {
                const created = await api.createExport({
                  dataset,
                  file_format: fmt,
                  include_archived: includeArchived,
                });
                setNotice(`Generated ${created.file_name} (${created.row_count} rows).`);
                await refreshCore();
              }}
            />
          ) : null}
        </main>
      </div>

      <ProductFormModal
        open={productModalOpen}
        editingProduct={editingProduct}
        suppliers={suppliers}
        onClose={() => setProductModalOpen(false)}
        onSave={handleSaveProduct}
      />

      <CsvImportModal
        open={csvModalOpen}
        onClose={() => setCsvModalOpen(false)}
        onImported={async (msg) => {
          setNotice(msg);
          await refreshCore();
        }}
      />

      <ProductHistoryModal
        open={historyModalOpen}
        data={historyData}
        onClose={() => setHistoryModalOpen(false)}
      />
    </div>
  );
}
