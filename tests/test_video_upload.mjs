import assert from 'node:assert/strict'
import {readFile} from 'node:fs/promises'
import test from 'node:test'

const source = await readFile(new URL('../static/js/video-upload.js', import.meta.url), 'utf8')
const uploader = await import(`data:text/javascript;base64,${Buffer.from(source).toString('base64')}`)
const adminSource = await readFile(new URL('../static/js/admin.js', import.meta.url), 'utf8')

test('admin uploads use Bunny as the primary provider', () => {
  assert.equal((adminSource.match(/preferR2:\s*true/g) || []).length, 0)
  assert.equal((adminSource.match(/queueR2:\s*true/g) || []).length, 0)
  assert.equal((adminSource.match(/preferR2:\s*false/g) || []).length, 3)
  assert.equal((adminSource.match(/queueR2:\s*false/g) || []).length, 3)
})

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
    if (url === '/admin/create-video-upload') {
      return jsonResponse(200, {
        signature: 'signature',
        expirationTime: 123,
        libraryId: 'library',
        videoId: 'video',
        embedUrl: 'https://player.mediadelivery.net/embed/library/video'
      })
    }
    if (url === '/admin/video-upload-status/video') {
      return jsonResponse(200, {status: 4, encodeProgress: 100})
    }
    throw new Error(`Unexpected request: ${url}`)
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
  assert.equal(result.bunnyVideoId, 'video')
  assert.deepEqual(requests, [
    '/admin/create-video-upload',
    '/admin/video-upload-status/video'
  ])
})

test('waits until Bunny finishes transcoding before publishing the embed URL', async () => {
  const statuses = [
    {status: 2, encodeProgress: 15},
    {status: 3, encodeProgress: 78},
    {status: 4, encodeProgress: 100}
  ]
  const progress = []
  globalThis.fetch = async () => jsonResponse(200, statuses.shift())

  await uploader.waitForBunnyVideoReady('video', value => progress.push(value), {intervalMs: 0})

  assert.deepEqual(progress, [15, 78, 100])
  assert.deepEqual(statuses, [])
})

test('returns the embed URL without waiting for background status checks', async () => {
  const requests = []
  globalThis.window = {tus: {Upload: SuccessfulTusUpload}}
  globalThis.fetch = async url => {
    requests.push(url)
    if (url === '/admin/create-video-upload') {
      return jsonResponse(200, {
        signature: 'signature',
        expirationTime: 123,
        libraryId: 'library',
        videoId: 'background-video',
        embedUrl: 'https://player.mediadelivery.net/embed/library/background-video'
      })
    }
    if (url === '/admin/video-upload-status/background-video') {
      throw new Error('Bunny status endpoint unavailable')
    }
    throw new Error(`Unexpected request: ${url}`)
  }

  const result = await uploader.uploadVideoWithFallback(
    {},
    'Background processing',
    () => {},
    () => {},
    () => {},
    () => {},
    {waitForProcessing: false}
  )

  assert.equal(result.provider, 'Bunny')
  assert.equal(result.videoUrl, 'https://player.mediadelivery.net/embed/library/background-video')
  assert.deepEqual(requests, [
    '/admin/create-video-upload',
    '/admin/video-upload-status/background-video'
  ])
})

test('rejects Bunny processing failures instead of treating them as playable', async () => {
  globalThis.fetch = async () => jsonResponse(200, {status: 5, encodeProgress: 0})

  await assert.rejects(
    uploader.waitForBunnyVideoReady('video'),
    /Bunny videoni qayta ishlay olmadi/
  )
})

test('times out a stalled Bunny status request', async () => {
  globalThis.fetch = async (_url, {signal}) => new Promise((resolve, reject) => {
    signal.addEventListener(
      'abort',
      () => reject(new DOMException('Aborted', 'AbortError')),
      {once: true}
    )
  })

  await assert.rejects(
    uploader.waitForBunnyVideoReady('video', () => {}, {
      requestTimeoutMs: 10,
      timeoutMs: 1000
    }),
    /Bunny video holatini tekshirib bo‘lmadi/
  )
})

test('stops provider fallback when the admin session has expired', async () => {
  const requests = []
  globalThis.window = {tus: {Upload: SuccessfulTusUpload}}
  globalThis.fetch = async url => {
    requests.push(url)
    return jsonResponse(401, {error: 'Admin sifatida tizimga kiring'})
  }

  await assert.rejects(
    uploader.uploadVideoWithFallback({}, 'Expired session', () => {}, () => {}, () => {}),
    error => error.status === 401 && /Admin sessiyasi tugagan/.test(error.message)
  )

  assert.deepEqual(requests, ['/admin/create-video-upload'])
})

test('does not continue to server fallback after R2 reports an expired admin session', async () => {
  const requests = []
  globalThis.window = {tus: {Upload: SuccessfulTusUpload}}
  globalThis.fetch = async url => {
    requests.push(url)
    if (url === '/admin/create-video-upload') {
      return jsonResponse(502, {error: 'Bunny unavailable'})
    }
    return jsonResponse(403, {error: 'Admin sessiyasi kerak'})
  }

  await assert.rejects(
    uploader.uploadVideoWithFallback({}, 'Expired session', () => {}, () => {}, () => {}),
    error => error.status === 403 && /Admin sessiyasi tugagan/.test(error.message)
  )

  assert.deepEqual(requests, [
    '/admin/create-video-upload',
    '/admin/create-r2-video-upload'
  ])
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

test('keeps a successful Bunny upload when its status endpoint is temporarily unavailable', async () => {
  const requests = []
  globalThis.window = {tus: {Upload: SuccessfulTusUpload}}
  globalThis.XMLHttpRequest = SuccessfulXhr
  globalThis.fetch = async url => {
    requests.push(url)
    if (url === '/admin/create-video-upload') {
      return jsonResponse(200, {
        signature: 'signature',
        expirationTime: 123,
        libraryId: 'library',
        videoId: 'status-timeout-video',
        embedUrl: 'https://player.mediadelivery.net/embed/library/status-timeout-video'
      })
    }
    if (url === '/admin/video-upload-status/status-timeout-video') {
      return jsonResponse(502, {error: 'Bunny status timeout'})
    }
    if (url === '/admin/create-r2-video-upload') {
      return jsonResponse(200, {
        uploadUrl: 'https://r2.example/upload',
        uploadToken: 'r2-token',
        contentType: 'video/mp4',
        publicUrl: 'https://media.example.com/fallback.mp4',
        expirationTime: Date.now() / 1000 + 600
      })
    }
    if (url === '/admin/register-r2-video-upload') {
      return jsonResponse(200, {publicUrl: 'https://media.example.com/fallback.mp4'})
    }
    throw new Error(`Unexpected request: ${url}`)
  }

  const result = await uploader.uploadVideoWithFallback(
    {name: 'fallback.mp4', size: 12},
    'Bunny status failed',
    () => {},
    () => {},
    () => {},
    () => {}
  )

  assert.equal(result.provider, 'Bunny')
  assert.equal(result.videoUrl, 'https://player.mediadelivery.net/embed/library/status-timeout-video')
  assert.equal(result.processingPending, true)
  assert.match(result.processingError, /Bunny status timeout/)
  assert.deepEqual(requests, [
    '/admin/create-video-upload',
    '/admin/video-upload-status/status-timeout-video'
  ])
})

test('retries Bunny processing checks without uploading the same file again', async () => {
  const requests = []
  const statuses = [
    jsonResponse(502, {error: 'Bunny status temporarily unavailable'}),
    jsonResponse(200, {status: 4, encodeProgress: 100})
  ]
  const file = {name: 'retry-status.mp4', size: 12}
  globalThis.window = {tus: {Upload: SuccessfulTusUpload}}
  globalThis.fetch = async url => {
    requests.push(url)
    if (url === '/admin/create-video-upload') {
      return jsonResponse(200, {
        signature: 'signature',
        expirationTime: 123,
        libraryId: 'library',
        videoId: 'retry-status-video',
        embedUrl: 'https://player.mediadelivery.net/embed/library/retry-status-video'
      })
    }
    if (url === '/admin/video-upload-status/retry-status-video') return statuses.shift()
    throw new Error(`Unexpected request: ${url}`)
  }

  const firstResult = await uploader.uploadVideoWithFallback(
    file,
    'Retry status',
    () => {},
    () => {},
    () => {}
  )
  const secondResult = await uploader.uploadVideoWithFallback(
    file,
    'Retry status',
    () => {},
    () => {},
    () => {}
  )

  assert.equal(firstResult.processingPending, true)
  assert.equal(secondResult.processingPending, undefined)
  assert.equal(secondResult.videoUrl, 'https://player.mediadelivery.net/embed/library/retry-status-video')
  assert.deepEqual(requests, [
    '/admin/create-video-upload',
    '/admin/video-upload-status/retry-status-video',
    '/admin/video-upload-status/retry-status-video'
  ])
})

test('does not retry through the app server when Bunny and R2 both fail', async () => {
  const requests = []
  globalThis.fetch = async url => {
    requests.push(url)
    if (url === '/admin/create-video-upload') {
      return jsonResponse(502, {error: 'Bunny unavailable'})
    }
    if (url === '/admin/create-r2-video-upload') {
      return jsonResponse(503, {error: 'R2 unavailable'})
    }
    throw new Error(`Unexpected request: ${url}`)
  }

  await assert.rejects(
    uploader.uploadVideoWithFallback(
      {name: 'movie.mp4', size: 12},
      'No app server fallback',
      () => {},
      () => {},
      () => {},
      () => {}
    ),
    error => error.noServerFallback === true && /R2 zaxira yuklashi ham ishlamadi/.test(error.message)
  )

  assert.deepEqual(requests, [
    '/admin/create-video-upload',
    '/admin/create-r2-video-upload'
  ])
})

test('uses R2 immediately when direct playback is preferred', async () => {
  const requests = []
  globalThis.XMLHttpRequest = SuccessfulXhr
  globalThis.fetch = async url => {
    requests.push(url)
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
    {name: 'movie.mp4'},
    'Direct playback',
    () => {},
    () => {},
    () => {},
    () => {},
    {preferR2: true}
  )

  assert.equal(result.provider, 'R2')
  assert.equal(result.videoUrl, 'https://media.example.com/video.mp4')
  assert.deepEqual(requests, [
    '/admin/create-r2-video-upload',
    '/admin/register-r2-video-upload'
  ])
})

test('uploads non-direct video formats to R2 before queuing Bunny processing', async () => {
  const requests = []
  globalThis.window = {}
  globalThis.XMLHttpRequest = SuccessfulXhr
  globalThis.fetch = async url => {
    requests.push(url)
    if (url === '/admin/create-r2-video-upload') {
      return jsonResponse(200, {
        uploadUrl: 'https://r2.example/upload',
        uploadToken: 'signed-token',
        contentType: 'video/x-matroska',
        publicUrl: 'https://media.example.com/movie.mkv',
        expirationTime: Date.now() / 1000 + 600
      })
    }
    if (url === '/admin/register-r2-video-upload') {
      return jsonResponse(200, {publicUrl: 'https://media.example.com/movie.mkv'})
    }
    throw new Error(`Unexpected request: ${url}`)
  }

  const result = await uploader.uploadVideoWithFallback(
    {name: 'movie.mkv', type: 'video/x-matroska'},
    'Transcode MKV',
    () => {},
    () => {},
    () => {},
    () => {},
    {preferR2: true, queueR2: true, waitForProcessing: false}
  )

  assert.equal(result.provider, 'R2')
  assert.equal(result.videoUrl, 'https://media.example.com/movie.mkv')
  assert.deepEqual(requests, [
    '/admin/create-r2-video-upload',
    '/admin/register-r2-video-upload'
  ])
})

test('does not save an untranscoded fallback when Bunny rejects a non-direct format', async () => {
  const requests = []
  globalThis.window = {tus: {Upload: SuccessfulTusUpload}}
  globalThis.fetch = async url => {
    requests.push(url)
    return jsonResponse(502, {error: 'Bunny unavailable'})
  }

  await assert.rejects(
    uploader.uploadVideoWithFallback(
      {name: 'movie.mkv'},
      'Untranscodable MKV',
      () => {},
      () => {},
      () => {},
      () => {},
      {preferR2: true, queueR2: true}
    ),
    error => error.noServerFallback === true && /Bunny zaxirasida ham xato/.test(error.message)
  )

  assert.deepEqual(requests, [
    '/admin/create-r2-video-upload',
    '/admin/create-video-upload'
  ])
})

test('retries an R2 upload after a network error', async () => {
  let attempts = 0
  globalThis.window = {}
  globalThis.XMLHttpRequest = class {
    constructor() {
      attempts += 1
      this.listeners = {}
      this.upload = {addEventListener() {}}
      this.status = attempts === 1 ? 0 : 200
      this.responseText = ''
    }
    open() {}
    setRequestHeader() {}
    addEventListener(name, callback) {
      this.listeners[name] = callback
    }
    abort() {}
    send() {
      if (attempts === 1) {
        this.listeners.error()
      } else {
        this.listeners.load()
      }
    }
  }

  const result = await uploader.uploadVideoToR2(
    {name: 'retry.mp4'},
    {
      uploadUrl: 'https://r2.example/upload',
      contentType: 'video/mp4',
      uploadToken: 'token',
      publicUrl: 'https://media.example.com/retry.mp4',
      expirationTime: Date.now() / 1000 + 600
    },
    () => {}
  )

  assert.equal(attempts, 2)
  assert.equal(result.publicUrl, 'https://media.example.com/retry.mp4')
})

test('starts Bunny only after R2 upload fails', async () => {
  const requests = []
  globalThis.window = {tus: {Upload: SuccessfulTusUpload}}
  globalThis.fetch = async url => {
    requests.push(url)
    if (url === '/admin/create-r2-video-upload') {
      return jsonResponse(503, {error: 'R2 unavailable'})
    }
    if (url === '/admin/create-video-upload') {
      return jsonResponse(200, {
        signature: 'signature',
        expirationTime: 123,
        libraryId: 'library',
        videoId: 'fallback-video',
        embedUrl: 'https://player.mediadelivery.net/embed/library/fallback-video'
      })
    }
    if (url === '/admin/video-upload-status/fallback-video') {
      return jsonResponse(200, {status: 4, encodeProgress: 100})
    }
    throw new Error(`Unexpected request: ${url}`)
  }

  const result = await uploader.uploadVideoWithFallback(
    {name: 'episode.mp4', size: 12},
    'R2 then Bunny',
    () => {},
    () => {},
    () => {},
    () => {},
    {preferR2: true}
  )

  assert.equal(result.provider, 'Bunny')
  assert.equal(result.videoUrl, 'https://player.mediadelivery.net/embed/library/fallback-video')
  assert.deepEqual(requests, [
    '/admin/create-r2-video-upload',
    '/admin/create-video-upload',
    '/admin/video-upload-status/fallback-video'
  ])
})

test('does not retry a failed R2 and Bunny upload through the application server', async () => {
  const requests = []
  globalThis.fetch = async url => {
    requests.push(url)
    if (url === '/admin/create-r2-video-upload') {
      return jsonResponse(503, {error: 'R2 unavailable'})
    }
    if (url === '/admin/create-video-upload') {
      return jsonResponse(502, {error: 'Bunny unavailable'})
    }
    throw new Error(`Unexpected request: ${url}`)
  }

  await assert.rejects(
    uploader.uploadVideoWithFallback(
      {name: 'movie.mp4', size: 12},
      'R2 and Bunny unavailable',
      () => {},
      () => {},
      () => {},
      () => {},
      {preferR2: true, queueR2: true}
    ),
    error => error.noServerFallback === true && /R2 yuklashida xato/.test(error.message)
  )

  assert.deepEqual(requests, [
    '/admin/create-r2-video-upload',
    '/admin/create-video-upload'
  ])
})
