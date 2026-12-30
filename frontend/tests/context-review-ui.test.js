import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';

const appVuePath = path.resolve(import.meta.dirname, '../src/App.vue');
const appVue = fs.readFileSync(appVuePath, 'utf8');

test('App.vue renders conflict_with_other_clause note and related_clause_quote', () => {
  assert.match(appVue, /conflict_with_other_clause/);
  assert.match(appVue, /related_clause_quote/);
  assert.match(appVue, /context_note/);
});

test('App.vue auto-expands removed reviews when high or critical risk was removed and shows severity badge', () => {
  assert.match(appVue, /:open="[^"]*high[^"]*critical|:open="hasHighOrCriticalRemoved/);
  assert.match(appVue, /severity\[r\.severity\]/);
  assert.match(appVue, /Снятые замечания/);
});
