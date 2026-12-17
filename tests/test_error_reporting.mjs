import assert from 'node:assert/strict'
import {readFile} from 'node:fs/promises'
import test from 'node:test'

test('error reporter posts browser failures to the application endpoint', async () => {
  const listeners = {}
  const requests = []
  globalThis.window = {
    location: {pathname: '/watch/example'},
    addEventListener(name, callback) {
      listeners[name] = callback
    }
  }
  globalThis.fetch = async (url, options) => {
    requests.push({url, options})
  }

  const source = await readFile(new URL('../static/js/error-reporting.js', import.meta.url), 'utf8')
  await import(`data:text/javascript;base64,${Buffer.from(source).toString('base64')}#error-reporting-test`)
  listeners.error({
    message: 'Test browser failure',
    filename: '/static/js/app.js',
    lineno: 12,
    colno: 4,
    error: {name: 'TypeError'}
  })
  await new Promise(resolve => setTimeout(resolve, 0))

  assert.equal(requests.length, 1)
  assert.equal(requests[0].url, '/api/client-errors')
  const payload = JSON.parse(requests[0].options.body)
  assert.equal(payload.message, 'Test browser failure')
  assert.equal(payload.path, '/watch/example')
})
