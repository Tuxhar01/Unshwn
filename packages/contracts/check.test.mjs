import assert from 'node:assert/strict'
import { readFile } from 'node:fs/promises'
import { test } from 'node:test'
import { renderContracts } from './generate.mjs'

const generated = await renderContracts()

test('two independent exports produce identical schema and types', async () => {
  assert.deepEqual(await renderContracts(), generated)
})

for (const [name, content] of Object.entries(generated)) {
  test(`${name} matches the canonical models`, async () => {
    const file = await readFile(new URL(name, import.meta.url))
    assert.ok(file.equals(Buffer.from(content)), `Stale ${name}. Run pnpm contracts:generate.`)
  })
}
