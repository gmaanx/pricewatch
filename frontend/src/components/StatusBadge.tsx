import { describeRetrievalStatus } from '../utils/format';

export function StatusBadge({ status }: { status: string | null | undefined }) {
  const { label, tone } = describeRetrievalStatus(status);
  return <span className={`badge badge-${tone}`}>{label}</span>;
}
