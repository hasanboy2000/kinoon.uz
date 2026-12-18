const bunnyUploads = new WeakMap()
const r2Authorizations = new WeakMap()
const r2Uploads = new WeakMap()
let tusClientPromise
const bunnyStatusPollIntervalMs = 10_000
const bunnyProcessingTimeoutMs = 15 * 60 * 1000
const videoApiRequestTimeoutMs = 15_000
const bunnyAuthorizationTimeoutMs = 45_000
const bunnyStatusRequestTimeoutMs = 45_000
const r2AuthorizationTimeoutMs = 60_000
const r2RegistrationTimeoutMs = 60_000

async function fetchWithTimeout(resource, options = {}, timeoutMs = videoApiRequestTimeoutMs) {
  const controller = new AbortController()
  const timeout = setTimeout(() => controller.abort(), timeoutMs)
  try {
    return await fetch(resource, {...options, signal: controller.signal})
  } finally {
    clearTimeout(timeout)
  }
}

async function readJsonResponse(response, provider) {
  const data = await response.json().catch(() => ({}))
  if (!response.ok) {
    const error = new Error(
      response.status === 401 || response.status === 403
        ? 'Admin sessiyasi tugagan. Sahifani yangilang va admin sifatida qayta kiring.'
        : data.error || `${provider} xatosi (HTTP ${response.status}).`
    )
    error.status = response.status
    throw error
  }
  return data
}

function loadTusClient() {
  if (window.tus?.Upload) {
    return Promise.resolve(window.tus)
  }
  if (!tusClientPromise) {
    tusClientPromise = new Promise((resolve, reject) => {
      const script = document.createElement('script')
      script.src = 'https://cdn.jsdelivr.net/npm/tus-js-client@4/dist/tus.min.js'
      script.onload = () => {
        if (window.tus?.Upload) {
          resolve(window.tus)
        } else {
          reject(new Error('TUS yuklash kutubxonasi brauzerda ishga tushmadi.'))
        }
      }
      script.onerror = () => reject(new Error('TUS yuklash kutubxonasini yuklab bo‘lmadi.'))
      document.head.append(script)
    }).catch(error => {
      tusClientPromise = undefined
      throw error
    })
  }
  return tusClientPromise
}

export async function prepareR2VideoUpload(file) {
  const cached = r2Authorizations.get(file)
  if (cached && cached.expirationTime * 1000 > Date.now() + 60_000) {
    return cached
  }

  let response
  try {
    response = await fetchWithTimeout('/admin/create-r2-video-upload', {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({filename: file.name, size: file.size})
    }, r2AuthorizationTimeoutMs)
  } catch (error) {
    const reason = error.name === 'AbortError'
      ? 'R2 serveri 60 soniyada javob bermadi.'
      : error.message
    throw new Error(`R2 yuklash ruxsatini olib bo‘lmadi: ${reason}`)
  }
  const authorization = await readJsonResponse(response, 'R2')
  r2Authorizations.set(file, authorization)
  return authorization
}

export async function waitForBunnyVideoReady(
  videoId,
  onProgress = () => {},
  {
    intervalMs = bunnyStatusPollIntervalMs,
    timeoutMs = bunnyProcessingTimeoutMs,
    requestTimeoutMs = bunnyStatusRequestTimeoutMs
  } = {}
) {
  const deadline = Date.now() + timeoutMs
  while (true) {
    let response
    try {
      response = await fetchWithTimeout(
        `/admin/video-upload-status/${encodeURIComponent(videoId)}`,
        {},
        requestTimeoutMs
      )
    } catch (error) {
      const message = error.name === 'AbortError'
        ? `Bunny serveri ${Math.ceil(requestTimeoutMs / 1000)} soniyada javob bermadi.`
        : error.message
      throw new Error(`Bunny video holatini tekshirib bo‘lmadi: ${message}`)
    }
    const data = await readJsonResponse(response, 'Bunny')
    if (data.status === 4) {
      onProgress(100)
      return
    }
    if (data.status === 5) {
      const error = new Error('Bunny videoni qayta ishlay olmadi. Bunny Stream’dagi video holatini tekshiring.')
      error.bunnyProcessingFailed = true
      throw error
    }
    if (!Number.isInteger(data.status) || data.status < 0 || data.status > 3) {
      throw new Error('Bunny video holati noto‘g‘ri javob qaytardi.')
    }

    onProgress(Math.max(0, Math.min(99, Number(data.encodeProgress) || 0)))
    const remaining = deadline - Date.now()
    if (remaining <= 0) {
      throw new Error('Bunny video 15 daqiqada tayyor bo‘lmadi.')
    }
    await new Promise(resolve => setTimeout(resolve, Math.min(intervalMs, remaining)))
  }
}

export async function uploadVideoToBunny(
  file,
  title,
  onProgress,
  onProcessing,
  {waitForProcessing = true} = {}
) {
  const cached = bunnyUploads.get(file)
  if (cached?.title === title) {
    onProgress(100)
    const uploadResult = {videoUrl: cached.embedUrl, videoId: cached.videoId}
    if (waitForProcessing) {
      try {
        await waitForBunnyVideoReady(cached.videoId, onProcessing)
      } catch (error) {
        if (error.bunnyProcessingFailed) throw error
        return {
          ...uploadResult,
          processingPending: true,
          processingError: error.message
        }
      }
    }
    return uploadResult
  }

  const {Upload} = await loadTusClient()
  let response
  try {
    response = await fetchWithTimeout('/admin/create-video-upload', {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({title})
    }, bunnyAuthorizationTimeoutMs)
  } catch (error) {
    const reason = error.name === 'AbortError'
      ? 'Bunny serveri 45 soniyada javob bermadi.'
      : error.message
    throw new Error(`Bunny upload ruxsatini olib bo‘lmadi: ${reason}`)
  }
  const data = await readJsonResponse(response, 'Bunny')
  return new Promise((resolve, reject) => {
    const upload = new Upload(file, {
      endpoint: 'https://video.bunnycdn.com/tusupload',
      headers: {
        AuthorizationSignature: data.signature,
        AuthorizationExpire: String(data.expirationTime),
        LibraryId: String(data.libraryId),
        VideoId: data.videoId
      },
      metadata: {
        filetype: file.type || 'video/mp4',
        title
      },
      retryDelays: [0, 3000, 5000, 10000, 20000],
      onProgress(bytesUploaded, bytesTotal) {
        onProgress(Math.round(bytesUploaded / bytesTotal * 100))
      },
      onSuccess() {
        const uploadResult = {videoUrl: data.embedUrl, videoId: data.videoId}
        bunnyUploads.set(file, {
          title,
          embedUrl: data.embedUrl,
          videoId: data.videoId
        })
        if (!waitForProcessing) {
          resolve(uploadResult)
          waitForBunnyVideoReady(data.videoId, onProcessing).catch(error => {
            if (onProcessing) {
              onProcessing(null, error)
            } else {
              console.error('Bunny video processing failed:', error)
            }
          })
          return
        }
        waitForBunnyVideoReady(data.videoId, onProcessing)
          .then(() => resolve(uploadResult))
          .catch(error => {
            if (error.bunnyProcessingFailed) {
              reject(error)
              return
            }
            resolve({
              ...uploadResult,
              processingPending: true,
              processingError: error.message
            })
          })
      },
      onError(error) {
        reject(new Error(`Bunny’ga video yuklanmadi: ${error.message}`))
      }
    })
    upload.start()
  })
}

export async function uploadVideoToR2(file, authorization, onProgress) {
  const cached = r2Uploads.get(file)
  if (cached && cached.expirationTime * 1000 > Date.now() + 60_000) {
    onProgress(100)
    return Promise.resolve(cached)
  }

  const uploadOnce = () => new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest()
    let stallTimer
    let lastLoaded = 0
    let maxTimeout

    const clearTimers = () => {
      if (stallTimer) clearInterval(stallTimer)
      if (maxTimeout) clearTimeout(maxTimeout)
    }

    xhr.open('PUT', authorization.uploadUrl)
    xhr.setRequestHeader('Content-Type', authorization.contentType)
    if ('timeout' in xhr) {
      xhr.timeout = 30 * 60 * 1000
    }
    xhr.upload.addEventListener('progress', event => {
      if (event.lengthComputable) {
        lastLoaded = event.loaded
        onProgress(Math.min(100, Math.round((event.loaded / event.total) * 100)))
      }
    })
    xhr.addEventListener('load', () => {
      clearTimers()
      if (xhr.status < 200 || xhr.status >= 300) {
        const code = xhr.responseText.match(/<Code>([^<]+)<\/Code>/i)?.[1]
        const message = xhr.responseText.match(/<Message>([^<]+)<\/Message>/i)?.[1]
        const detail = [code, message].filter(Boolean).join(': ')
        reject(new Error(`R2 faylni qabul qilmadi (HTTP ${xhr.status})${detail ? `: ${detail}` : '.'}`))
        return
      }
      const upload = {
        uploadToken: authorization.uploadToken,
        publicUrl: authorization.publicUrl,
        expirationTime: authorization.expirationTime
      }
      r2Uploads.set(file, upload)
      resolve(upload)
    })
    xhr.addEventListener('error', () => {
      clearTimers()
      reject(new Error(
        'R2’ga ulanish muvaffaqiyatsiz. Internet yoki R2 bucket CORS ruxsatlarini (sayt domeni, PUT, Content-Type) tekshiring.'
      ))
    })
    xhr.addEventListener('timeout', () => {
      clearTimers()
      xhr.abort()
      reject(new Error('R2 yuklashi vaqti tugadi. Internet aloqasi va fayl hajmini tekshirib, qayta urinib ko‘ring.'))
    })
    xhr.addEventListener('abort', () => {
      clearTimers()
      reject(new Error('R2 yuklash bekor qilindi.'))
    })

    let stallLoaded = 0
    stallTimer = setInterval(() => {
      if (lastLoaded === stallLoaded) {
        clearTimers()
        xhr.abort()
        reject(new Error('R2 yuklash tarmoqda 2 daqiqa harakatsiz qoldi. Qayta urinilmoqda.'))
        return
      }
      stallLoaded = lastLoaded
    }, 120_000)
    maxTimeout = setTimeout(() => {
      clearTimers()
      xhr.abort()
      reject(new Error('R2 yuklash 30 daqiqadan ortiq davom etdi.'))
    }, 30 * 60 * 1000)

    xhr.send(file)
  })

  let lastError
  for (let attempt = 1; attempt <= 3; attempt += 1) {
    try {
      return await uploadOnce()
    } catch (error) {
      lastError = error
      if (attempt < 3) {
        onProgress(0)
        await new Promise(resolve => setTimeout(resolve, attempt * 1500))
      }
    }
  }
  throw lastError
}

export async function registerR2VideoUpload(uploadToken) {
  let response
  try {
    response = await fetchWithTimeout('/admin/register-r2-video-upload', {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({uploadToken})
    }, r2RegistrationTimeoutMs)
  } catch (error) {
    const reason = error.name === 'AbortError'
      ? 'R2 serveri 60 soniyada javob bermadi.'
      : error.message
    throw new Error(`R2 fayl manzilini saqlab bo‘lmadi: ${reason}`)
  }
  return readJsonResponse(response, 'R2')
}

async function uploadAndRegisterVideoWithR2(file, onProgress) {
  const authorization = await prepareR2VideoUpload(file)
  const upload = await uploadVideoToR2(file, authorization, onProgress)
  const registeredUpload = await registerR2VideoUpload(upload.uploadToken)
  return registeredUpload.publicUrl
}

export async function uploadVideoWithFallback(
  file,
  title,
  onBunnyProgress,
  onR2Progress,
  onBunnyFailure,
  onBunnyProcessing,
  {waitForProcessing = true, preferR2 = false, queueR2 = false} = {}
) {
  const isDirectR2Format = /\.(mp4|webm)$/i.test(String(file?.name || ''))
  const requiresTranscoding = (preferR2 || queueR2) && !isDirectR2Format
  if (queueR2 || (preferR2 && isDirectR2Format)) {
    try {
      const videoUrl = await uploadAndRegisterVideoWithR2(file, onR2Progress)
      return {videoUrl, provider: 'R2'}
    } catch (r2Error) {
      if (r2Error.status === 401 || r2Error.status === 403) throw r2Error
      const r2Message = r2Error instanceof Error ? r2Error.message : String(r2Error)
      onBunnyFailure?.(r2Message)
      try {
        const upload = await uploadVideoToBunny(
          file,
          title,
          onBunnyProgress,
          onBunnyProcessing,
          {waitForProcessing: waitForProcessing || requiresTranscoding}
        )
        const result = {
          videoUrl: upload.videoUrl,
          bunnyVideoId: upload.videoId,
          provider: 'Bunny'
        }
        if (upload.processingPending) {
          result.processingPending = true
          result.processingError = upload.processingError
        }
        result.fallbackError = r2Message
        return result
      } catch (bunnyError) {
        if (bunnyError.status === 401 || bunnyError.status === 403) throw bunnyError
        const bunnyMessage = bunnyError instanceof Error ? bunnyError.message : String(bunnyError)
        const error = new Error(
          `R2 yuklashida xato: ${r2Message}. Bunny zaxirasida ham xato: ${bunnyMessage}`
        )
        if (queueR2 || requiresTranscoding) error.noServerFallback = true
        throw error
      }
    }
  }

  try {
    const upload = await uploadVideoToBunny(
      file,
      title,
      onBunnyProgress,
      onBunnyProcessing,
      {waitForProcessing: waitForProcessing || requiresTranscoding}
    )
    const result = {
      videoUrl: upload.videoUrl,
      bunnyVideoId: upload.videoId,
      provider: 'Bunny'
    }
    if (upload.processingPending) {
      result.processingPending = true
      result.processingError = upload.processingError
    }
    return result
  } catch (bunnyError) {
    if (bunnyError.status === 401 || bunnyError.status === 403) throw bunnyError
    const bunnyMessage = bunnyError instanceof Error ? bunnyError.message : String(bunnyError)
    onBunnyFailure?.(bunnyMessage)
    if (queueR2 || requiresTranscoding) {
      const error = new Error(
        queueR2
          ? `R2’ga va Bunny’ga bevosita yuklab bo‘lmadi: ${bunnyMessage}`
          : `Bu video formati R2’da bevosita ijro etilmaydi va Bunny transkodlashi ishlamadi: ${bunnyMessage}`
      )
      error.noServerFallback = true
      throw error
    }
    try {
      const videoUrl = await uploadAndRegisterVideoWithR2(file, onR2Progress)
      return {
        videoUrl,
        provider: 'R2',
        fallbackError: bunnyMessage
      }
    } catch (r2Error) {
      if (r2Error.status === 401 || r2Error.status === 403) throw r2Error
      const r2Message = r2Error instanceof Error ? r2Error.message : String(r2Error)
      const error = new Error(
        `Bunny yuklashda xato: ${bunnyMessage}. R2 zaxira yuklashi ham ishlamadi: ${r2Message}`
      )
      error.noServerFallback = true
      throw error
    }
  }
}
