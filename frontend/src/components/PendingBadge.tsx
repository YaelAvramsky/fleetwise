import { STATUS_LABELS } from '../strings.he'

export function PendingBadge() {
  return <span className="badge badge-pending">{STATUS_LABELS.pending_rep}</span>
}
