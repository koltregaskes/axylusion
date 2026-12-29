import {test} from 'node:test'
import assert from 'node:assert/strict'
import {readFileSync} from 'node:fs'
import {fileURLToPath} from 'node:url'

test('every homepage picture points at its own credit and original', () => {
  const html = readFileSync(fileURLToPath(new URL('../index.html', import.meta.url)), 'utf8')
  const openers = [...html.matchAll(/<a class="cn-open[^"]*" href="([^"]+)" data-facts="([^"]+)"/g)]
  assert.equal(openers.length, 27)
  for (const [, original, id] of openers) {
    const block = html.match(new RegExp(`id="${id}" hidden>.*?</(?:details|p)></div>`, 's'))?.[0]
    assert.match(block || '', /Kol Tregaskes .*AI-generated/s)
    assert.ok(block.includes(original), `${id} keeps its full-size link`)
  }
})
