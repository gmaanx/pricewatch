import { useState } from 'react';
import { Clock, Pause, Play, Plus, Trash2 } from 'lucide-react';
import { StatusBadge } from '../components/StatusBadge';
import type { ScheduleItem, SupplierDiagnostic } from '../types';
import { formatUtcTimestamp } from '../utils/format';

interface SchedulerViewProps {
  schedules: ScheduleItem[];
  suppliers: SupplierDiagnostic[];
  onCreate: (payload: {
    name: string;
    interval_minutes: number;
    supplier_filter_id: number | null;
    is_enabled: boolean;
  }) => Promise<void>;
  onToggle: (schedule: ScheduleItem) => Promise<void>;
  onDelete: (scheduleId: number) => Promise<void>;
}

const INTERVAL_PRESETS = [
  { label: 'Every 1 Hour (60 min)', value: 60 },
  { label: 'Every 4 Hours (240 min)', value: 240 },
  { label: 'Every 6 Hours (360 min)', value: 360 },
  { label: 'Every 12 Hours (720 min)', value: 720 },
  { label: 'Daily (1440 min)', value: 1440 },
];

export function SchedulerView({
  schedules,
  suppliers,
  onCreate,
  onToggle,
  onDelete,
}: SchedulerViewProps) {
  const [name, setName] = useState('Morning Contract Valve Check');
  const [intervalMinutes, setIntervalMinutes] = useState(360);
  const [supplierId, setSupplierId] = useState<number | null>(null);
  const [creating, setCreating] = useState(false);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!name.trim()) return;
    setCreating(true);
    try {
      await onCreate({
        name: name.trim(),
        interval_minutes: intervalMinutes,
        supplier_filter_id: supplierId,
        is_enabled: true,
      });
      setName('');
    } finally {
      setCreating(false);
    }
  };

  return (
    <>
      <div className="page-header">
        <div>
          <h1 className="page-title">Recurring Monitoring Schedules</h1>
          <p className="page-desc">
            SQLite-persisted recurring checks that survive service restarts, enforce conservative supplier
            rate limits, and defer automatically if an active run is already executing.
          </p>
        </div>
      </div>

      <section className="panel" aria-labelledby="new-schedule-heading">
        <div className="panel-header">
          <h2 id="new-schedule-heading" className="panel-title">
            Create Recurring Procurement Schedule
          </h2>
        </div>
        <div className="panel-body">
          <form
            onSubmit={handleSubmit}
            style={{
              display: 'grid',
              gridTemplateColumns: '1.5fr 1fr 1fr auto',
              gap: '12px',
              alignItems: 'end',
            }}
          >
            <div className="field">
              <label htmlFor="sched-name">Schedule Label</label>
              <input
                id="sched-name"
                name="schedule_name"
                autoComplete="off"
                className="input"
                placeholder="Daily European Catalog Sync…"
                value={name}
                onChange={(e) => setName(e.target.value)}
                required
              />
            </div>

            <div className="field">
              <label htmlFor="sched-interval">Cadence</label>
              <select
                id="sched-interval"
                className="select"
                value={intervalMinutes}
                onChange={(e) => setIntervalMinutes(Number(e.target.value))}
              >
                {INTERVAL_PRESETS.map((p) => (
                  <option key={p.value} value={p.value}>
                    {p.label}
                  </option>
                ))}
              </select>
            </div>

            <div className="field">
              <label htmlFor="sched-supplier">Supplier Scope</label>
              <select
                id="sched-supplier"
                className="select"
                value={supplierId ?? ''}
                onChange={(e) => setSupplierId(e.target.value ? Number(e.target.value) : null)}
              >
                <option value="">All Active Suppliers</option>
                {suppliers.map((s) => (
                  <option key={s.id} value={s.id}>
                    {s.supplier_name}
                  </option>
                ))}
              </select>
            </div>

            <button type="submit" className="btn btn-primary" disabled={creating || !name.trim()}>
              <Plus size={14} aria-hidden="true" />
              {creating ? 'Saving…' : 'Save Schedule'}
            </button>
          </form>
        </div>
      </section>

      <section className="panel" aria-labelledby="schedules-table-heading">
        <div className="panel-header">
          <h2 id="schedules-table-heading" className="panel-title">
            Configured Recurring Schedules ({schedules.length})
          </h2>
        </div>
        <div tabIndex={0} role="region" aria-labelledby="schedules-table-heading" className="table-wrapper">
          <table className="ledger-table">
            <thead>
              <tr>
                <th>Schedule Name</th>
                <th>Supplier Scope</th>
                <th>Cadence</th>
                <th>State</th>
                <th>Last Executed</th>
                <th>Last Outcome</th>
                <th>Next Scheduled Run</th>
                <th>Actions</th>
              </tr>
            </thead>
            <tbody>
              {schedules.length === 0 ? (
                <tr>
                  <td colSpan={8} style={{ padding: '18px 14px', color: 'var(--ink-muted)' }}>
                    No recurring schedules configured. Add a schedule above for automated checks.
                  </td>
                </tr>
              ) : (
                schedules.map((sc) => (
                  <tr key={sc.id}>
                    <th scope="row">
                      <span style={{ display: 'inline-flex', alignItems: 'center', gap: '6px', fontFamily: 'var(--font-sans)' }}>
                        <Clock size={14} aria-hidden="true" style={{ color: 'var(--accent-brand)' }} />
                        {sc.name}
                      </span>
                    </th>
                    <td>{sc.supplier_name}</td>
                    <td className="mono">Every {sc.interval_minutes} min</td>
                    <td>
                      <span className={`badge ${sc.is_enabled ? 'badge-ok' : 'badge-neutral'}`}>
                        {sc.is_enabled ? 'Enabled' : 'Paused'}
                      </span>
                    </td>
                    <td style={{ fontSize: '12px', color: 'var(--ink-secondary)' }}>
                      {formatUtcTimestamp(sc.last_run_at)}
                    </td>
                    <td>
                      {sc.last_run_status ? <StatusBadge status={sc.last_run_status} /> : '—'}
                    </td>
                    <td className="mono" style={{ fontSize: '12px' }}>
                      {sc.is_enabled ? formatUtcTimestamp(sc.next_run_at) : 'Paused'}
                    </td>
                    <td>
                      <div style={{ display: 'flex', gap: '6px' }}>
                        <button
                          type="button"
                          className="btn btn-sm"
                          onClick={() => onToggle(sc)}
                        >
                          {sc.is_enabled ? (
                            <>
                              <Pause size={12} aria-hidden="true" />
                              Pause
                            </>
                          ) : (
                            <>
                              <Play size={12} aria-hidden="true" />
                              Enable
                            </>
                          )}
                        </button>
                        <button
                          type="button"
                          className="btn btn-danger btn-sm"
                          aria-label={`Delete schedule ${sc.name}`}
                          onClick={() => onDelete(sc.id)}
                        >
                          <Trash2 size={12} aria-hidden="true" />
                        </button>
                      </div>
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
