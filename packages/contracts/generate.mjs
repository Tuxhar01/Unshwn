import { execFileSync } from 'node:child_process'
import { writeFile } from 'node:fs/promises'
import { fileURLToPath } from 'node:url'
import { compile } from 'json-schema-to-typescript'

const api = new URL('../../apps/api/', import.meta.url)
const python = new URL(
  process.platform === 'win32' ? '.venv/Scripts/python.exe' : '.venv/bin/python',
  api,
)

export async function renderContracts() {
  const schema = execFileSync(fileURLToPath(python), ['scripts/export_schema.py'], {
    cwd: api,
    encoding: 'utf8',
  })
  const types = await compile(JSON.parse(schema), 'UnshwnContract', {
    bannerComment: '// Generated from Pydantic by pnpm contracts:generate. Do not edit.',
    style: { semi: false, singleQuote: true },
  })
  return { 'schema.json': schema, 'index.ts': types }
}

if (process.argv[1] === fileURLToPath(import.meta.url)) {
  for (const [name, content] of Object.entries(await renderContracts())) {
    await writeFile(new URL(name, import.meta.url), content)
  }
}
