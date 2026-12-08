import type { AuditEvent } from '../hooks/useReview';

/** One-line summary of an audit entry's details. */
export function describeAuditEvent(e: AuditEvent): string {
  const d = e.details ?? {};
  const changes = d.changes as Record<string, [unknown, unknown]> | undefined;
  if (changes) {
    return Object.entries(changes).map(([k, [a, b]]) => `${k}: ${a ?? '—'} → ${b ?? '—'}`).join(', ');
  }
  return Object.entries(d).filter(([, v]) => v !== null && v !== '' && typeof v !== 'object')
    .map(([k, v]) => `${k}: ${v}`).join(', ');
}
