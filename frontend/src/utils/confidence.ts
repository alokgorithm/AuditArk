/** Colour for an OCR confidence value: below the threshold is highlighted. */
export function confidenceClass(conf: number | undefined, threshold = 0.8) {
  if (conf === undefined) return '';
  if (conf < threshold * 0.75) return 'ring-2 ring-red-300 bg-red-50/60';
  if (conf < threshold) return 'ring-2 ring-amber-300 bg-amber-50/60';
  return '';
}
