import assert from 'node:assert/strict'
import { test } from 'node:test'
import type { Item } from '../src/api/types.ts'
import { mergeItems } from '../src/hooks/mergeItems.ts'

function item(id: number, status: Item['status'], second: number): Item {
  const updated_at = `2026-12-20T10:15:0${second}.000Z`
  return { id, type: 'note', status, title: null, url: null, preview: null, error: null, created_at: '', updated_at }
}

test('a newer version replaces an older one', () => {
  assert.deepEqual(mergeItems([item(1, 'processing', 1)], [item(1, 'ready', 2)]), [item(1, 'ready', 2)])
})

test('an older response never overwrites a newer update', () => {
  assert.deepEqual(mergeItems([item(1, 'ready', 2)], [item(1, 'processing', 1)]), [item(1, 'ready', 2)])
})

test('an item missing from an older list response is kept', () => {
  const merged = mergeItems([item(2, 'processing', 3)], [item(1, 'ready', 1)])
  assert.deepEqual(merged.map(({ id }) => id), [2, 1])
})

test('new items are added with the newest first', () => {
  const merged = mergeItems([item(2, 'ready', 1)], [item(1, 'ready', 1), item(3, 'ready', 1)])
  assert.deepEqual(merged.map(({ id }) => id), [3, 2, 1])
})
