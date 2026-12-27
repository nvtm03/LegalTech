import test from 'node:test'
import assert from 'node:assert/strict'
import { request } from '../src/analysis-state.js'

test('successful empty delete allows the caller to clear its state',async()=>{
  const original=globalThis.fetch
  globalThis.fetch=async()=>new Response(null,{status:204})
  try { assert.equal(await request('/api/analyses/example',{method:'DELETE'}),null) }
  finally {globalThis.fetch=original}
})

test('expired session interrupts polling even when the response is HTML', async t => {
  t.mock.method(globalThis, 'fetch', async () => new Response('<html>', { status: 401 }))
  await assert.rejects(request('/api/analyses/example'), { status: 401 })
})

test('editor requests notify the login handler only on expired sessions', async t => {
  let expired = 0
  let status = 401
  t.mock.method(globalThis, 'fetch', async () => Response.json({}, {status}))
  for (const route of ['suggest-block', 'edit-block', 'edit-block']) {
    await assert.rejects(request('/api/analyses/example/' + route, {method:'POST'}, () => expired++), {status})
  }
  status = 502
  await assert.rejects(request('/api/analyses/example/edit-block', {method:'POST'}, () => expired++), {status})
  assert.equal(expired, 3)
})
