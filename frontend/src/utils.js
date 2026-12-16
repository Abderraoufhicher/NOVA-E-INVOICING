import { LOCALE_TAGS } from './i18n.js';

// Decimal-ish money math: work in integer minor units (cents) with
// round-half-up at each line, so displayed totals never drift by a cent.
export function round2(n) {
  const x = Number(n) || 0;
  return Math.sign(x) * Math.round(Math.abs(x) * 100 + 1e-9) / 100;
}

export function lineAmounts(line = {}) {
  const qty = Number(line.quantity) || 0;
  const price = Number(line.unit_price) || 0;
  const discount = Number(line.discount_percent) || 0;
  const taxRate = Number(line.tax_rate) || 0;
  const gross = qty * price;
  const net = round2(gross * (1 - discount / 100));
  const tax = round2(net * (taxRate / 100));
  return { net, tax, total: round2(net + tax) };
}

export function computeTotals(lines = []) {
  let subtotal = 0;
  let taxTotal = 0;
  const enriched = lines.map((line) => {
    const a = lineAmounts(line);
    subtotal = round2(subtotal + a.net);
    taxTotal = round2(taxTotal + a.tax);
    return { ...line, line_total: a.total };
  });
  return { lines: enriched, subtotal, tax_total: taxTotal, total: round2(subtotal + taxTotal) };
}

export function fmtMoney(locale, amount, currency = 'USD') {
  const n = Number(amount) || 0;
  try {
    return new Intl.NumberFormat(LOCALE_TAGS[locale] || 'en-US', {
      style: 'currency', currency: currency || 'USD', maximumFractionDigits: 2,
    }).format(n);
  } catch {
    return `${n.toFixed(2)} ${currency || ''}`.trim();
  }
}

export function fmtNumber(locale, amount) {
  return new Intl.NumberFormat(LOCALE_TAGS[locale] || 'en-US', { maximumFractionDigits: 2 }).format(Number(amount) || 0);
}

export function fmtDate(locale, value) {
  if (!value) return '—';
  const d = new Date(value);
  if (Number.isNaN(d.getTime())) return String(value);
  return new Intl.DateTimeFormat(LOCALE_TAGS[locale] || 'en-US', { dateStyle: 'medium' }).format(d);
}

export function fmtDateTime(locale, value) {
  if (!value) return '—';
  const d = new Date(value);
  if (Number.isNaN(d.getTime())) return String(value);
  return new Intl.DateTimeFormat(LOCALE_TAGS[locale] || 'en-US', { dateStyle: 'medium', timeStyle: 'short' }).format(d);
}

export function asArray(data) {
  if (Array.isArray(data)) return data;
  if (!data || typeof data !== 'object') return [];
  for (const k of ['items', 'results', 'data', 'documents', 'customers', 'suppliers', 'products', 'purchases', 'payments', 'logs', 'members', 'team', 'plans', 'rows', 'entries', 'recurring', 'audit_logs']) {
    if (Array.isArray(data[k])) return data[k];
  }
  return [];
}

export const DOC_TYPES = ['invoice', 'quotation', 'proforma', 'credit_note', 'debit_note', 'delivery_note'];
export const CURRENCIES = ['USD', 'EUR', 'AED', 'SAR', 'EGP', 'MAD', 'DZD', 'TND', 'KWD', 'QAR', 'GBP'];
export const COUNTRIES = ['AE', 'SA', 'EG', 'MA', 'DZ', 'TN', 'KW', 'QA', 'FR', 'GB', 'US'];
