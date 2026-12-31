import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';

import * as analysisState from '../src/analysis-state.js';

const appVuePath = path.resolve(import.meta.dirname, '../src/App.vue');
const appVue = fs.readFileSync(appVuePath, 'utf8');

function parseQuadPath(d) {
  const m = /^M\s+(-?\d+(?:\.\d+)?)\s+(-?\d+(?:\.\d+)?)\s+Q\s+(-?\d+(?:\.\d+)?)\s+(-?\d+(?:\.\d+)?)\s+(-?\d+(?:\.\d+)?)\s+(-?\d+(?:\.\d+)?)$/.exec(d.trim());
  assert.ok(m, `Expected quadratic Bézier path, got: ${d}`);
  return {
    x0: Number(m[1]),
    y0: Number(m[2]),
    cx: Number(m[3]),
    cy: Number(m[4]),
    x1: Number(m[5]),
    y1: Number(m[6]),
  };
}

test('riskCategoryLabel shows "Отказ от договора" for service_refusal_blocked_782 regardless of category', () => {
  assert.equal(typeof analysisState.riskCategoryLabel, 'function');
  assert.equal(
    analysisState.riskCategoryLabel({ criterion_id: 'service_refusal_blocked_782', category: 'withdrawal' }),
    'Отказ от договора',
  );
  assert.equal(
    analysisState.riskCategoryLabel({ criterion_id: 'service_refusal_blocked_782', category: 'other' }),
    'Отказ от договора',
  );
  assert.equal(
    analysisState.riskCategoryLabel({ criterion_id: 'withdrawal_blocked_or_penalized', category: 'withdrawal' }),
    'Отзыв согласия',
  );
});

test('buildGraphLayout routes non-adjacent same-row edges cleanly above blocks without clipping', () => {
  assert.equal(typeof analysisState.buildGraphLayout, 'function');
  const blocks = [
    { id: 'b001', title: '1. Предмет' },
    { id: 'b002', title: '2. Оплата' },
    { id: 'b003', title: '3. Приёмка' },
    { id: 'b004', title: '4. Отказ' },
  ];
  const relations = [
    { id: 'e-1-3', kind: 'contradiction', left_id: 'b001', right_id: 'b003' },
    { id: 'e-1-4', kind: 'contradiction', left_id: 'b001', right_id: 'b004' },
    { id: 'e-2-3', kind: 'dependency', left_id: 'b002', right_id: 'b003' },
  ];
  const layout = analysisState.buildGraphLayout({
    blocks,
    relations,
    risks: [],
    blockTitles: Object.fromEntries(blocks.map(b => [b.id, b.title])),
    selectedEdge: null,
    relationColor: { contradiction: '#b93822', exception: '#1f6e5c', dependency: '#9a6c16' },
    relationLabel: { contradiction: 'Противоречие', exception: 'Исключение', dependency: 'Зависимость' },
  });

  const byId = Object.fromEntries(layout.nodes.map(n => [n.id, n]));
  for (const edgeId of ['e-1-3', 'e-1-4']) {
    const edge = layout.edges.find(e => e.id === edgeId);
    assert.ok(edge, `Missing edge ${edgeId}`);
    const a = byId[edge.left_id];
    const b = byId[edge.right_id];
    const p = parseQuadPath(edge.d);
    assert.equal(p.x0, a.cx, `${edgeId} should start at left node center x`);
    assert.equal(p.y0, a.y, `${edgeId} should start at left node top edge`);
    assert.equal(p.x1, b.cx, `${edgeId} should end at right node center x`);
    assert.equal(p.y1, b.y, `${edgeId} should end at right node top edge`);
    assert.ok(p.cy < a.y, `${edgeId} control point must be above row top edge`);
    const apexY = a.y - (a.y - p.cy) / 2;
    assert.ok(apexY <= a.y - 18, `${edgeId} apex (${apexY}) must clear intermediate blocks above ${a.y}`);
    assert.ok(apexY >= 4, `${edgeId} apex (${apexY}) must not be clipped above viewBox top`);
  }
  assert.ok(byId.b001.y > 20, 'Top padding must be increased for arcs above row 0');
});

test('App.vue uses riskCategoryLabel, buildGraphLayout, and keeps clickable edges', () => {
  assert.match(appVue, /riskCategoryLabel/);
  assert.match(appVue, /buildGraphLayout/);
  assert.match(appVue, /@click="selectGraphEdge\(edge\)"/);
});
