import type { VoucherConfig } from '../../types';

/** Saved voucher settings merged over the server defaults (missing keys filled in). */
export function mergeVoucherConfig(defaults: VoucherConfig, raw?: string | null): VoucherConfig {
  let saved: Partial<VoucherConfig> = {};
  try {
    saved = raw ? JSON.parse(raw) : {};
  } catch {
    saved = {};
  }
  return {
    ...defaults,
    ...saved,
    numbering: { ...defaults.numbering, ...(saved.numbering || {}) },
    certificate: saved.certificate ?? defaults.certificate,
  };
}

/** Same rules as the backend's fill_pattern: [optional parts] vanish when a placeholder inside is empty. */
export function fillPattern(pattern: string, values: Record<string, string>): string {
  const valueOf = (name: string) => (values[name] ?? '').trim();
  let text = (pattern || '').replace(/\[([^[\]]*)\]/g, (_, part: string) => {
    const names = [...part.matchAll(/\{(\w+)\}/g)].map(m => m[1]);
    return names.some(n => !valueOf(n)) ? '' : part.replace(/\{(\w+)\}/g, (_m, n) => valueOf(n));
  });
  text = text.replace(/\{(\w+)\}/g, (_m, n) => valueOf(n)).replace(/\s{2,}/g, ' ');
  return text.replace(/^[\s—,;|]+|[\s—,;|]+$/g, '');
}

export const formatVoucherNo = (n: VoucherConfig['numbering'], value = n.next) =>
  `${n.prefix}${String(value).padStart(Math.max(1, n.pad), '0')}`;
