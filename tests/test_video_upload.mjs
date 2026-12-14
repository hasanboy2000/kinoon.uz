import assert from 'node:assert/strict'
import {readFile} from 'node:fs/promises'
import test from 'node:test'

const source = await readFile(new URL('../static/js/video-upload.js', import.meta.url), 'utf8')
const uploader = await import(`data:text/javascript;base64,${Buffer.from(source).toString('base64')}`)

class SuccessfulTusUpload {
  constructor(_file, options) {
    this.options = options
  }

  start() {
    this.options.onSuccess()
  }
}

class SuccessfulXhr {
  constructor() {
    this.listeners = {}
    this.upload = {addEventListener() {}}
  }

  open() {}

  setRequestHeader() {}

  addEventListener(name, callback) {
    this.listeners[name] = callback
  }

  send() {
    this.status = 200
    this.responseText = ''
    this.listeners.load()
  }
}

const jsonResponse = (status, data) => ({
  ok: status >= 200 && status < 300,
  status,
  json: async () => data
})

test('uploads to Bunny only when Bunny succeeds', async () => {
  const requests = []
  globalThis.window = {tus: {Upload: SuccessfulTusUpload}}
  globalThis.fetch = async (url) => {
    requests.push(url)
    return jsonResponse(200, {
      signature: 'signature',
      expirationTime: 123,
      libraryId: 'library',
      videoId: 'video',
      embedUrl: 'https://player.mediadelivery.net/embed/library/video'
    })
  }

  const result = await uploader.uploadVideoWithFallback(
    {},
    'Bunny success',
    () => {},
    () => {},
    () => {}
  )

  assert.equal(result.provider, 'Bunny')
  assert.equal(result.videoUrl, 'https://player.mediadelivery.net/embed/library/video')
  assert.deepEqual(requests, ['/admin/create-video-upload'])
})

test('uploads to R2 only after Bunny fails', async () => {
  const requests = []
  let bunnyFailure = ''
  globalThis.window = {tus: {Upload: SuccessfulTusUpload}}
  globalThis.XMLHttpRequest = SuccessfulXhr
  globalThis.fetch = async (url) => {
    requests.push(url)
    if (url === '/admin/create-video-upload') {
      return jsonResponse(502, {error: 'Bunny unavailable'})
    }
    if (url === '/admin/create-r2-video-upload') {
      return jsonResponse(200, {
        uploadUrl: 'https://r2.example/upload',
        uploadToken: 'signed-token',
        contentType: 'video/mp4',
        publicUrl: 'https://media.example.com/video.mp4',
        expirationTime: Date.now() / 1000 + 600
      })
    }
    if (url === '/admin/register-r2-video-upload') {
      return jsonResponse(200, {publicUrl: 'https://media.example.com/video.mp4'})
    }
    throw new Error(`Unexpected request: ${url}`)
  }

  const result = await uploader.uploadVideoWithFallback(
    {},
    'R2 fallback',
    () => {},
    () => {},
    error => { bunnyFailure = error }
  )

  assert.equal(result.provider, 'R2')
  assert.equal(result.videoUrl, 'https://media.example.com/video.mp4')
  assert.equal(result.fallbackError, 'Bunny unavailable')
  assert.equal(bunnyFailure, 'Bunny unavailable')
  assert.deepEqual(requests, [
    '/admin/create-video-upload',
    '/admin/create-r2-video-upload',
    '/admin/register-r2-video-upload'
  ])
})
