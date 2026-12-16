import { test } from 'node:test';
import assert from 'node:assert/strict';
import { computeTotals, lineAmounts, round2 } from '../src/utils.js';

test('simple line with tax', () => {
  const r = computeTotals([{ description: 'a', quantity: 2, unit_price: 100, tax_rate: 15, discount_percent: 0 }]);
  assert.equal(r.subtotal, 200);
  assert.equal(r.tax_total, 30);
  assert.equal(r.total, 230);
  assert.equal(r.lines[0].line_total, 230);
});

test('discount applies before tax', () => {
  const a = lineAmounts({ quantity: 1, unit_price: 100, discount_percent: 10, tax_rate: 10 });
  assert.equal(a.net, 90);
  assert.equal(a.tax, 9);
  assert.equal(a.total, 99);
});

test('multi-line totals sum rounded lines without cent drift', () => {
  const lines = Array.from({ length: 3 }, () => ({ quantity: 1, unit_price: 0.1, tax_rate: 0, discount_percent: 0 }));
  const r = computeTotals(lines);
  assert.equal(r.subtotal, 0.3);
  assert.equal(r.total, 0.3);
});

test('fractional quantity and rounding half-up', () => {
  assert.equal(round2(1.005), 1.01);
  assert.equal(round2(2.675), 2.68);
  const r = computeTotals([{ quantity: 2.5, unit_price: 33.33, tax_rate: 5, discount_percent: 0 }]);
  assert.equal(r.subtotal, 83.33); // 83.325 -> 83.33
  assert.equal(r.tax_total, 4.17); // 83.33 * 5% = 4.1665 -> 4.17
  assert.equal(r.total, 87.5);
});

test('empty and invalid lines are safe', () => {
  assert.deepEqual(computeTotals([]), {
    lines: [], subtotal: 0, discount_total: 0, tax_total: 0, shipping: 0, total: 0,
  });
  const r = computeTotals([{ quantity: '', unit_price: 'x' }]);
  assert.equal(r.total, 0);
});

test('tax inclusive, reverse charge, document discount and shipping match backend totals', () => {
  const inclusive = computeTotals(
    [{ quantity: 1, unit_price: 110, tax_rate: 10 }],
    { taxInclusive: true },
  );
  assert.equal(inclusive.subtotal, 100);
  assert.equal(inclusive.tax_total, 10);
  assert.equal(inclusive.total, 110);

  const reverse = computeTotals(
    [{ quantity: 1, unit_price: 100, tax_rate: 10 }],
    { reverseCharge: true },
  );
  assert.equal(reverse.tax_total, 0);
  assert.equal(reverse.total, 100);

  const discounted = computeTotals(
    [{ quantity: 1, unit_price: 100, tax_rate: 10 }],
    { discountPercent: 10, shipping: 5 },
  );
  assert.equal(discounted.subtotal, 100);
  assert.equal(discounted.discount_total, 10);
  assert.equal(discounted.tax_total, 9);
  assert.equal(discounted.shipping, 5);
  assert.equal(discounted.total, 104);
});
