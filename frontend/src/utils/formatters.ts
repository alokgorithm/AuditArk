export const formatCurrency = (amount: number | null | undefined): string => {
  if (amount == null) return "0.00";
  return amount.toLocaleString('en-IN', {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  });
};

export const formatDate = (dateString: string | null | undefined): string => {
  if (!dateString) return "N/A";
  const [year, month, day] = dateString.split("-");
  return `${day}-${month}-${year}`;
};

const SYMBOLS: Record<string, string> = {
  INR: '₹', USD: '$', EUR: '€', GBP: '£', JPY: '¥', AUD: 'A$', CAD: 'C$', SGD: 'S$', AED: 'AED ',
};

/** Amount in its own currency: "$ 20.27", "₹ 3,500.00". Rupees when none was read. */
export const formatMoney = (amount: number | null | undefined, currency?: string | null, digits = 2): string => {
  const code = (currency || 'INR').toUpperCase();
  const sym = SYMBOLS[code] ?? `${code} `;
  const n = (amount ?? 0).toLocaleString(code === 'INR' ? 'en-IN' : 'en-US', {
    minimumFractionDigits: digits, maximumFractionDigits: digits,
  });
  return `${sym}${n}`;
};

/** Whole rupees, Indian grouping: ₹1,84,620 */
export const formatInr = (amount: number | null | undefined): string =>
  `₹${Math.round(amount ?? 0).toLocaleString('en-IN')}`;
