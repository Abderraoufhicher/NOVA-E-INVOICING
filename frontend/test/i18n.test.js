import { test } from 'node:test';
import assert from 'node:assert/strict';
import { messages, LOCALES, DEFAULT_LOCALE, translate } from '../src/i18n.js';
import { readFileSync } from 'node:fs';

test('all locales have identical, complete key sets (220+)', () => {
  const reference = Object.keys(messages.en).sort();
  assert.ok(reference.length >= 220, `expected 220+ keys, got ${reference.length}`);
  for (const loc of LOCALES) {
    assert.deepEqual(Object.keys(messages[loc]).sort(), reference, `locale ${loc} key parity`);
    for (const [key, value] of Object.entries(messages[loc])) {
      assert.equal(typeof value, 'string', `${loc}.${key} is a string`);
      assert.ok(value.trim().length > 0, `${loc}.${key} is non-empty`);
    }
  }
});

test('default locale is Arabic and translate falls back safely', () => {
  assert.equal(DEFAULT_LOCALE, 'ar');
  assert.equal(translate('ar', 'dashboard'), messages.ar.dashboard);
  assert.equal(translate('fr', 'dashboard'), messages.fr.dashboard);
  assert.equal(translate('xx', 'dashboard'), messages.en.dashboard);
});

test('Arabic and French are actually translated, not copies of English', () => {
  const keys = Object.keys(messages.en);
  for (const loc of ['ar', 'fr']) {
    const same = keys.filter((k) => messages[loc][k] === messages.en[k]);
    // Only proper nouns / codes / symbols may coincide (brand, SKU, prices, FAQ...).
    assert.ok(same.length / keys.length < 0.08, `${loc}: ${same.length} untranslated keys: ${same.join(',')}`);
  }
});

test('every t() key used in App.jsx exists in all locales', () => {
  const src = readFileSync(new URL('../src/App.jsx', import.meta.url), 'utf8');
  const used = new Set();
  for (const m of src.matchAll(/\bt\('([A-Za-z0-9_]+)'\)/g)) used.add(m[1]);
  for (const m of src.matchAll(/label(?:Key)?:\s*'([A-Za-z0-9_]+)'/g)) used.add(m[1]);
  for (const m of src.matchAll(/label:\s*'([A-Za-z0-9_]+)'/g)) used.add(m[1]);
  // Dynamic families are generated from these prefixes in code.
  for (const dt of ['invoice', 'quotation', 'proforma', 'credit_note', 'debit_note', 'delivery_note']) used.add(`doc_${dt}`);
  for (const s of ['draft', 'issued', 'sent', 'paid', 'partially_paid', 'overdue', 'cancelled', 'accepted', 'rejected', 'converted', 'pending', 'active', 'inactive', 'refunded', 'completed', 'failed', 'unpaid']) used.add(`status_${s}`);
  for (const r of ['owner', 'admin', 'accountant', 'member', 'viewer']) used.add(`role_${r}`);
  for (const r of ['sales', 'tax', 'customers', 'payments', 'expenses', 'aging']) used.add(`report_${r}`);
  const missing = [...used].filter((k) => !(k in messages.en));
  assert.deepEqual(missing, [], `missing i18n keys: ${missing.join(', ')}`);
});
