import type { PriceObservationItem } from '../types';

interface PriceHistoryChartProps {
  observations: PriceObservationItem[];
  currency: string;
}

export function PriceHistoryChart({ observations, currency }: PriceHistoryChartProps) {
  if (observations.length === 0) {
    return (
      <div className="callout">
        <strong>No verified comparable price observations yet.</strong>
        <span>
          Failed retrievals and POA/missing prices are excluded from historical trend calculations so
          zero or invalid values never distort procurement baselines.
        </span>
      </div>
    );
  }

  const width = 740;
  const height = 210;
  const padLeft = 64;
  const padRight = 22;
  const padTop = 20;
  const padBottom = 34;

  const values = observations.map((o) => Number(o.observed_price));
  const rawMin = Math.min(...values);
  const rawMax = Math.max(...values);
  const spread = rawMax - rawMin;
  const yMin = spread === 0 ? Math.max(0, rawMin * 0.92) : Math.max(0, rawMin - spread * 0.18);
  const yMax = spread === 0 ? rawMax * 1.08 + 1 : rawMax + spread * 0.18;

  const plotW = width - padLeft - padRight;
  const plotH = height - padTop - padBottom;

  const toX = (idx: number) =>
    observations.length === 1
      ? padLeft + plotW / 2
      : padLeft + (idx / (observations.length - 1)) * plotW;

  const toY = (val: number) =>
    padTop + plotH - ((val - yMin) / Math.max(0.0001, yMax - yMin)) * plotH;

  const pathPoints = observations
    .map((obs, idx) => `${idx === 0 ? 'M' : 'L'} ${toX(idx).toFixed(1)} ${toY(Number(obs.observed_price)).toFixed(1)}`)
    .join(' ');

  const gridTicks = [yMin, (yMin + yMax) / 2, yMax];

  return (
    <div style={{ width: '100%', overflowX: 'auto' }}>
      <svg
        viewBox={`0 0 ${width} ${height}`}
        style={{ width: '100%', height: 'auto', display: 'block' }}
        role="img"
        aria-label={`Comparable price history chart in ${currency} across ${observations.length} verified observations`}
      >
        {gridTicks.map((tick, i) => {
          const y = toY(tick);
          return (
            <g key={i}>
              <line
                x1={padLeft}
                x2={width - padRight}
                y1={y}
                y2={y}
                stroke="var(--border-strong)"
                strokeDasharray="3 3"
              />
              <text
                x={padLeft - 8}
                y={y + 4}
                textAnchor="end"
                fontSize="11"
                fontFamily="IBM Plex Mono, monospace"
                fill="var(--ink-muted)"
              >
                {tick.toFixed(2)}
              </text>
            </g>
          );
        })}

        <path d={pathPoints} fill="none" stroke="var(--status-warn-fg)" strokeWidth="2.4" />

        {observations.map((obs, idx) => {
          const cx = toX(idx);
          const cy = toY(Number(obs.observed_price));
          const shortDate = obs.observed_at.slice(5, 10);
          const showLabel =
            observations.length <= 7 ||
            idx === 0 ||
            idx === observations.length - 1 ||
            idx % Math.ceil(observations.length / 5) === 0;

          return (
            <g key={obs.id}>
              <circle cx={cx} cy={cy} r="4.2" fill="var(--bg-surface)" stroke="var(--status-warn-fg)" strokeWidth="2.2" />
              {showLabel ? (
                <text
                  x={cx}
                  y={height - 10}
                  textAnchor="middle"
                  fontSize="10.5"
                  fontFamily="IBM Plex Mono, monospace"
                  fill="var(--ink-secondary)"
                >
                  {shortDate}
                </text>
              ) : null}
            </g>
          );
        })}
      </svg>
    </div>
  );
}
