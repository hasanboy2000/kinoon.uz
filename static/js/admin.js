const panelTitles = {
  dashboard: 'Boshqaruv paneli',
  shorts: 'Shorts',
  movies: 'Kinolar',
  serials: 'Seriallar',
  'serial-episodes': 'Serial qismlari',
  'movie-episodes': 'Kino qismlari',
  anime: 'Anime',
  'all-videos': 'Barcha videolar',
  premium: 'Premium videolar',
  contacts: 'Murojaatlar',
  errors: 'Xatoliklar',
  bot: 'Telegram bot',
  stats: 'Statistika',
  settings: 'Sozlamalar'
}

document.addEventListener('error', event => {
  const image = event.target
  if (!(image instanceof HTMLImageElement)) return
  const fallback = document.createElement('span')
  fallback.className = 'video-list-poster-fallback'
  fallback.textContent = (image.alt || image.closest('[data-title]')?.dataset.title || 'V').trim().charAt(0).toUpperCase() || 'V'
  image.replaceWith(fallback)
}, true)

const adminNavItems = [...document.querySelectorAll('[data-panel]')]
const adminSidebar = document.getElementById('adminSidebar')
const mobileNavToggle = document.getElementById('mobileNavToggle')
const mobileNavClose = document.getElementById('mobileNavClose')
const mobileNavBackdrop = document.getElementById('mobileNavBackdrop')
const mobileMoreButton = document.getElementById('mobileMoreButton')
const adminSessionRefreshIntervalMs = 5 * 60 * 1000

async function refreshAdminSession() {
  try {
    const response = await fetch('/admin/session', {
      cache: 'no-store',
      credentials: 'same-origin'
    })
    if (!response.ok) {
      console.error(`Admin sessiyasini yangilab bo‘lmadi (HTTP ${response.status}).`)
    }
  } catch (error) {
    console.error('Admin sessiyasini yangilashda tarmoq xatosi.', error)
  }
}

refreshAdminSession()
setInterval(refreshAdminSession, adminSessionRefreshIntervalMs)

let adminCatalogRevision = null
let adminCatalogStatus = null
let adminCatalogReloadTimer = null
let lastAdminCatalogReloadAt = 0
let adminReloadingRevision = null

function scheduleAdminCatalogReload(delayMs = 700, revision = null) {
  if (adminCatalogReloadTimer) window.clearTimeout(adminCatalogReloadTimer)
  const nextRevision = Number(revision)
  if (Number.isInteger(nextRevision)) {
    if (adminReloadingRevision === nextRevision) return
    adminReloadingRevision = nextRevision
  }
  adminCatalogReloadTimer = window.setTimeout(() => {
    adminCatalogReloadTimer = null
    const now = Date.now()
    if (!episodeModal?.hidden || document.querySelector('.content-modal-backdrop:not([hidden])')) return
    if (now - lastAdminCatalogReloadAt < 1000) return
    lastAdminCatalogReloadAt = now
    if (revision) {
      try {
        sessionStorage.setItem('kinoon-pending-admin-revision', String(revision))
        sessionStorage.setItem('kinoon-admin-retry-count', '0')
      } catch (_) {}
    }
    window.location.reload()
  }, delayMs)
}

async function checkAdminCatalogConnection() {
  try {
    const response = await fetch('/api/catalog-status', {
      cache: 'no-store',
      credentials: 'same-origin'
    })
    if (!response.ok) return
    const data = await response.json()
    const revision = Number(data.revision)
    if (!Number.isInteger(revision)) return
    const nextStatus = `${revision}:${data.content_count}:${data.episode_count}`
    if (adminCatalogRevision === null) {
      adminCatalogRevision = revision
      adminCatalogStatus = nextStatus
    } else if (revision !== adminCatalogRevision) {
      adminCatalogRevision = revision
      adminCatalogStatus = nextStatus
      document.body.dataset.serverConnected = 'true'
      scheduleAdminCatalogReload(300, revision)
    } else if (nextStatus !== adminCatalogStatus) {
      adminCatalogStatus = nextStatus
      document.body.dataset.serverConnected = 'true'
    }
  } catch (_) {
    document.body.dataset.serverConnected = 'false'
  }
}

async function verifyAdminCatalogReload() {
  let targetRevision = ''
  let retryCount = 0
  try {
    targetRevision = sessionStorage.getItem('kinoon-pending-admin-revision') || ''
    retryCount = Number(sessionStorage.getItem('kinoon-admin-retry-count') || 0)
  } catch (_) {}
  if (!targetRevision) return
  try {
    const response = await fetch('/api/catalog-status', {cache: 'no-store', credentials: 'same-origin'})
    if (!response.ok) throw new Error('catalog status unavailable')
    const data = await response.json()
    if (String(data.revision) === targetRevision) {
      sessionStorage.removeItem('kinoon-pending-admin-revision')
      sessionStorage.removeItem('kinoon-admin-retry-count')
      return
    }
    if (retryCount < 12) {
      sessionStorage.setItem('kinoon-admin-retry-count', String(retryCount + 1))
      window.setTimeout(() => window.location.reload(), 750)
    } else {
      sessionStorage.removeItem('kinoon-pending-admin-revision')
      sessionStorage.removeItem('kinoon-admin-retry-count')
    }
  } catch (_) {}
}

checkAdminCatalogConnection()
verifyAdminCatalogReload()
setInterval(checkAdminCatalogConnection, 5_000)

async function refreshApplicationErrors() {
  const list = document.getElementById('applicationErrorList')
  const count = document.getElementById('applicationErrorCount')
  if (!list) return
  try {
    const response = await fetch('/admin/errors', {cache: 'no-store', credentials: 'same-origin'})
    const data = await readAdminJsonResponse(response)
    if (!response.ok) throw new Error(data.error || 'Xatoliklar olinmadi.')
    const unresolved = (data.errors || []).filter(item => !item.resolved)
    if (count) count.textContent = `${unresolved.length} ta`
    list.replaceChildren()
    if (!data.errors?.length) {
      const empty = document.createElement('p')
      empty.className = 'empty-row'
      empty.textContent = 'Hozircha yangi xatolik yo‘q.'
      list.append(empty)
      return
    }
    data.errors.forEach(item => {
      const row = document.createElement('article')
      row.className = `application-error-row${item.resolved ? ' resolved' : ''}`
      row.dataset.errorId = item.id
      const heading = document.createElement('div')
      const title = document.createElement('b')
      title.textContent = item.error_type
      const meta = document.createElement('small')
      meta.textContent = `${item.source} · ${String(item.created_at || '').slice(0, 16).replace('T', ' ')}`
      heading.append(title, meta)
      const message = document.createElement('p')
      message.textContent = item.message
      const path = document.createElement('small')
      path.textContent = item.path || '-'
      row.append(heading, message, path)
      if (!item.resolved) {
        const resolve = document.createElement('button')
        resolve.type = 'button'
        resolve.className = 'resolve-application-error'
        resolve.dataset.errorId = item.id
        resolve.textContent = 'Yechildi'
        row.append(resolve)
      }
      list.append(row)
    })
  } catch (error) {
    console.error('Xatoliklar panelini yangilab bo‘lmadi:', error)
  }
}

refreshApplicationErrors()
setInterval(refreshApplicationErrors, 15_000)
document.addEventListener('click', async event => {
  const button = event.target.closest('.resolve-application-error')
  if (!button) return
  button.disabled = true
  try {
    const response = await fetch(
      `/admin/errors/${encodeURIComponent(button.dataset.errorId)}/resolve`,
      {method: 'POST', credentials: 'same-origin'}
    )
    const data = await readAdminJsonResponse(response)
    if (!response.ok) throw new Error(data.error || 'Xatolik yechildi deb belgilanmadi.')
    button.closest('.application-error-row')?.classList.add('resolved')
    button.remove()
    await refreshApplicationErrors()
  } catch (error) {
    button.disabled = false
    window.alert(error.message || 'Xatolik holatini yangilab bo‘lmadi.')
  }
})

function updateVideoSyncStatus(element, job) {
  const labels = {
    queued: 'R2’dan Bunny’ga yuborish navbatda',
    sending: 'R2’dan Bunny’ga yuborilmoqda',
    transcoding: `Bunny’da qayta ishlanmoqda: ${Math.max(0, Math.min(100, Number(job.progress) || 0))}%`,
    retrying: 'Bunny’ga yuborish qayta urinilmoqda',
    ready: 'Bunny’da tayyor',
    failed: 'Bunny’ga yuborilmadi'
  }
  element.dataset.videoSyncStatus = job.status
  element.dataset.videoSyncProgress = String(job.progress || 0)
  element.textContent = labels[job.status] || 'Video sinxronlash holati noma’lum'
  element.title = job.last_error || ''
  const row = element.closest('.video-list-info')
  const existingButton = row?.querySelector('[data-video-sync-retry]')
  if (job.status === 'failed' && !existingButton) {
    const retryButton = document.createElement('button')
    retryButton.type = 'button'
    retryButton.className = 'video-sync-retry'
    retryButton.dataset.videoSyncRetry = job.id
    retryButton.textContent = 'Bunny’ga qayta yuborish'
    row.append(retryButton)
  } else if (job.status !== 'failed') {
    existingButton?.remove()
  }
}

async function refreshVideoSyncStatuses() {
  const statusElements = [...document.querySelectorAll('[data-video-sync-job]')]
  statusElements.forEach(element => {
    updateVideoSyncStatus(element, {
      id: element.dataset.videoSyncJob,
      status: element.dataset.videoSyncStatus,
      progress: element.dataset.videoSyncProgress
    })
  })
  if (!statusElements.length) return
  try {
    const response = await fetch('/admin/video-sync', {
      cache: 'no-store',
      credentials: 'same-origin'
    })
    const data = await readAdminJsonResponse(response)
    if (!response.ok) throw new Error(data.error || 'Video sinxronlash holatini olib bo‘lmadi.')
    const jobsById = new Map((data.jobs || []).map(job => [job.id, job]))
    statusElements.forEach(element => {
      const job = jobsById.get(element.dataset.videoSyncJob)
      if (job) updateVideoSyncStatus(element, job)
    })
  } catch (error) {
    console.error('Video sinxronlash holatini tekshirib bo‘lmadi:', error)
  }
}

refreshVideoSyncStatuses()
setInterval(refreshVideoSyncStatuses, 10_000)
document.addEventListener('click', async event => {
  const button = event.target.closest('[data-video-sync-retry]')
  if (!button) return
  button.disabled = true
  try {
    const response = await fetch(
      `/admin/video-sync/${encodeURIComponent(button.dataset.videoSyncRetry)}/retry`,
      {method: 'POST', credentials: 'same-origin'}
    )
    const data = await readAdminJsonResponse(response)
    if (!response.ok) throw new Error(data.error || 'Video qayta yuborilmadi.')
    const element = button.closest('.video-list-info')?.querySelector('[data-video-sync-job]')
    if (element) updateVideoSyncStatus(element, {id: button.dataset.videoSyncRetry, status: 'queued', progress: 0})
    else button.remove()
  } catch (error) {
    button.disabled = false
    console.error(error)
    window.alert(error.message || 'Video qayta yuborilmadi.')
  }
})

function setMobileNavigationOpen(isOpen) {
  adminSidebar.classList.toggle('mobile-nav-open', isOpen)
  document.body.classList.toggle('mobile-nav-open', isOpen)
  mobileNavBackdrop.hidden = !isOpen
  mobileNavToggle.setAttribute('aria-expanded', String(isOpen))
  mobileMoreButton.setAttribute('aria-expanded', String(isOpen))
}

mobileNavToggle.addEventListener('click', () => setMobileNavigationOpen(true))
mobileMoreButton.addEventListener('click', () => {
  setMobileNavigationOpen(!adminSidebar.classList.contains('mobile-nav-open'))
})
mobileNavClose.addEventListener('click', () => {
  setMobileNavigationOpen(false)
  mobileNavToggle.focus()
})
mobileNavBackdrop.addEventListener('click', () => setMobileNavigationOpen(false))
document.addEventListener('keydown', event => {
  if (event.key === 'Escape' && adminSidebar.classList.contains('mobile-nav-open')) {
    setMobileNavigationOpen(false)
    mobileNavToggle.focus()
  }
})

adminNavItems.forEach(button => {
  button.addEventListener('click', () => {
    adminNavItems.forEach(item => {
      item.classList.toggle('active', item.dataset.panel === button.dataset.panel)
    })
    document.querySelectorAll('.admin-panel').forEach(panel => panel.classList.remove('active'))
    document.getElementById(`${button.dataset.panel}-panel`).classList.add('active')
    document.getElementById('panelTitle').textContent = button.dataset.title || panelTitles[button.dataset.panel]
    setMobileNavigationOpen(false)
  })
})

const lastCreatedContentKey = 'kinoon-admin-last-created-content'

async function readAdminJsonResponse(response) {
  const contentType = response.headers.get('content-type') || ''
  if (!contentType.includes('application/json')) {
    if (response.redirected && new URL(response.url).pathname === '/admin/login') {
      throw new Error('Admin sessiyasi tugagan. Sahifani yangilang va qayta kiring.')
    }
    if (response.status === 413) {
      throw new Error('Hosting server faylni qabul qilmadi (HTTP 413). Fayl hajmi hosting limitidan oshgan bo‘lishi mumkin.')
    }
    if (response.status >= 500) {
      throw new Error(`Serverda ichki xatolik (HTTP ${response.status}). Server loglarini tekshiring.`)
    }
    throw new Error(`Server JSON o‘rniga HTML javobi qaytardi (HTTP ${response.status}).`)
  }
  return response.json()
}

function postAdminFormWithProgress(url, data, onProgress) {
  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest()
    xhr.open('POST', url)
    xhr.timeout = 30 * 60 * 1000
    xhr.upload.addEventListener('progress', event => {
      if (event.lengthComputable) {
        onProgress(Math.min(100, Math.round((event.loaded / event.total) * 100)))
      }
    })
    xhr.upload.addEventListener('load', () => onProgress(100))
    xhr.addEventListener('load', () => resolve(xhr))
    xhr.addEventListener('error', () => reject(new Error('Tarmoq xatosi. Internet aloqasini tekshirib qayta urinib ko‘ring.')))
    xhr.addEventListener('timeout', () => reject(new Error('Yuklash 30 daqiqada tugamadi. Internetni tekshirib, faylni qayta yuboring.')))
    xhr.addEventListener('abort', () => reject(new Error('Yuklash bekor qilindi.')))
    xhr.send(data)
  })
}

function readAdminXhrJsonResponse(xhr) {
  const contentType = xhr.getResponseHeader('content-type') || ''
  if (!contentType.includes('application/json')) {
    if (xhr.responseURL && new URL(xhr.responseURL).pathname === '/admin/login') {
      throw new Error('Admin sessiyasi tugagan. Sahifani yangilang va qayta kiring.')
    }
    if (xhr.status === 413) {
      throw new Error('Hosting server faylni qabul qilmadi (HTTP 413). Fayl hajmi hosting limitidan oshgan bo‘lishi mumkin.')
    }
    if (xhr.status >= 500) {
      throw new Error(`Serverda ichki xatolik (HTTP ${xhr.status}). Server loglarini tekshiring.`)
    }
    throw new Error(`Server JSON o‘rniga HTML javobi qaytardi (HTTP ${xhr.status}).`)
  }
  let result
  try {
    result = JSON.parse(xhr.responseText)
  } catch {
    throw new Error('Serverdan noto‘g‘ri javob keldi. Qayta urinib ko‘ring.')
  }
  if (xhr.status < 200 || xhr.status >= 300) {
    if (xhr.status === 401 || xhr.status === 403) {
      throw new Error('Admin sessiyasi tugagan. Sahifani yangilang va admin sifatida qayta kiring.')
    }
    throw new Error(result.error || `Saqlashda xatolik (HTTP ${xhr.status}).`)
  }
  return result
}

function updateUploadStatus(status, progress, message, state, percent = null) {
  status.textContent = message
  status.dataset.state = state
  progress.hidden = state !== 'loading'
  if (percent === null) {
    progress.removeAttribute('value')
  } else {
    progress.value = percent
  }
}

async function saveSettings(form, resultId) {
  const data = Object.fromEntries(new FormData(form).entries())
  const response = await fetch('/admin/settings', {
    method: 'POST',
    headers: {'Content-Type': 'application/json'},
    body: JSON.stringify(data)
  })
  const dataResponse = await response.json()
  const result = document.getElementById(resultId)
  if (result) result.textContent = response.ok ? 'Sozlamalar saqlandi' : dataResponse.error
}

document.getElementById('botForm')?.addEventListener('submit', event => {
  event.preventDefault()
  saveSettings(event.currentTarget, 'saveResult')
})

const telegramBotForm = document.getElementById('telegramBotForm')
const telegramBotList = document.getElementById('telegramBotList')

function resetTelegramBotForm() {
  telegramBotForm?.reset()
  if (!telegramBotForm) return
  telegramBotForm.elements.id.value = ''
  document.getElementById('telegramBotSave').textContent = 'Botni saqlash'
  document.getElementById('telegramBotCancel').hidden = true
}

function renderTelegramBotCard(bot) {
  const card = document.createElement('article')
  card.className = 'telegram-bot-card'
  card.dataset.botId = bot.id
  card.dataset.username = bot.username
  card.dataset.link = bot.link
  card.dataset.adminIds = bot.admin_ids || ''
  const heading = document.createElement('div')
  heading.className = 'telegram-bot-card-heading'
  const username = document.createElement('strong')
  username.textContent = `@${bot.username}`
  const state = document.createElement('span')
  state.className = `telegram-bot-state ${bot.webhook_active ? 'is-active' : 'is-inactive'}`
  const dot = document.createElement('i')
  state.append(dot, document.createTextNode(bot.webhook_active ? 'Faol' : 'Ulanmagan'))
  heading.append(username, state)
  const link = document.createElement('a')
  link.href = bot.link
  link.target = '_blank'
  link.rel = 'noopener noreferrer'
  link.textContent = bot.link
  const admins = document.createElement('small')
  admins.textContent = `Admin ID’lari: ${bot.admin_ids || 'kiritilmagan'}`
  const actions = document.createElement('div')
  actions.className = 'telegram-bot-actions'
  const edit = document.createElement('button')
  edit.type = 'button'
  edit.className = 'save-button telegram-bot-edit'
  edit.textContent = 'Tahrirlash'
  const setup = document.createElement('button')
  setup.type = 'button'
  setup.className = 'save-button telegram-bot-setup'
  setup.dataset.active = bot.webhook_active ? '1' : '0'
  setup.textContent = bot.webhook_active ? 'Ulangan' : 'Botni ulash'
  const remove = document.createElement('button')
  remove.type = 'button'
  remove.className = 'telegram-bot-delete'
  remove.textContent = 'O‘chirish'
  actions.append(edit, setup, remove)
  card.append(heading, link, admins, actions)
  return card
}

telegramBotForm?.addEventListener('submit', async event => {
  event.preventDefault()
  const submit = document.getElementById('telegramBotSave')
  const result = document.getElementById('telegramBotSaveResult')
  submit.disabled = true
  result.textContent = 'Bot saqlanmoqda...'
  try {
    const formData = new FormData(telegramBotForm)
    const response = await fetch('/admin/telegram/bots', {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify(Object.fromEntries(formData.entries()))
    })
    const data = await response.json()
    if (!response.ok) throw new Error(data.error || 'Botni saqlab bo‘lmadi.')
    const empty = telegramBotList.querySelector('.telegram-bot-empty')
    empty?.remove()
    const oldCard = [...telegramBotList.children].find(card => card.dataset.botId === data.bot.id)
    const card = renderTelegramBotCard(data.bot)
    if (oldCard) oldCard.replaceWith(card)
    else telegramBotList.append(card)
    resetTelegramBotForm()
    result.textContent = 'Bot saqlandi. Endi “Botni ulash” tugmasini bosing.'
  } catch (error) {
    result.textContent = error.message || 'Botni saqlab bo‘lmadi.'
  } finally {
    submit.disabled = false
  }
})
telegramBotList?.addEventListener('click', async event => {
  const button = event.target.closest('button')
  const card = button?.closest('.telegram-bot-card')
  if (!button || !card) return
  const botId = card.dataset.botId
  const result = document.getElementById('telegramBotSaveResult')
  if (button.classList.contains('telegram-bot-edit')) {
    telegramBotForm.elements.id.value = botId
    telegramBotForm.elements.username.value = card.dataset.username
    telegramBotForm.elements.link.value = card.dataset.link
    telegramBotForm.elements.token.value = ''
    telegramBotForm.elements.admin_ids.value = card.dataset.adminIds
    document.getElementById('telegramBotSave').textContent = 'O‘zgarishlarni saqlash'
    document.getElementById('telegramBotCancel').hidden = false
    telegramBotForm.elements.username.focus()
    return
  }
  if (button.classList.contains('telegram-bot-setup')) {
    button.disabled = true
    const state = card.querySelector('.telegram-bot-state')
    state.className = 'telegram-bot-state is-pending'
    state.lastChild.textContent = 'Ulanmoqda...'
    try {
      const response = await fetch(`/admin/telegram/bots/${encodeURIComponent(botId)}/webhook/setup`, {method: 'POST'})
      const data = await response.json()
      if (!response.ok) throw new Error(data.error || 'Webhookni ulab bo‘lmadi.')
      state.className = 'telegram-bot-state is-active'
      state.lastChild.textContent = 'Faol'
      button.dataset.active = '1'
      button.textContent = 'Ulangan'
      result.textContent = `@${card.dataset.username} bot ulandi.`
    } catch (error) {
      state.className = 'telegram-bot-state is-inactive'
      state.lastChild.textContent = 'Ulanmagan'
      result.textContent = error.message || 'Webhookni ulab bo‘lmadi.'
    } finally {
      button.disabled = false
    }
    return
  }
  if (button.classList.contains('telegram-bot-delete')) {
    if (!window.confirm(`@${card.dataset.username} botni ro‘yxatdan o‘chirasizmi?`)) return
    button.disabled = true
    try {
      const response = await fetch(`/admin/telegram/bots/${encodeURIComponent(botId)}`, {method: 'DELETE'})
      const data = await response.json()
      if (!response.ok) throw new Error(data.error || 'Botni o‘chirib bo‘lmadi.')
      card.remove()
      if (!telegramBotList.children.length) {
        const empty = document.createElement('p')
        empty.className = 'telegram-bot-empty'
        empty.textContent = 'Hali bot qo‘shilmagan.'
        telegramBotList.append(empty)
      }
      result.textContent = 'Bot o‘chirildi.'
    } catch (error) {
      button.disabled = false
      result.textContent = error.message || 'Botni o‘chirib bo‘lmadi.'
    }
  }
})
document.getElementById('telegramBotCancel')?.addEventListener('click', resetTelegramBotForm)
document.getElementById('settingsForm')?.addEventListener('submit', event => {
  event.preventDefault()
  saveSettings(event.currentTarget, 'settingsSaveResult')
})
document.getElementById('adminPasswordForm')?.addEventListener('submit', async event => {
  event.preventDefault()
  const form = event.currentTarget
  const status = document.getElementById('adminPasswordSaveResult')
  const button = form.querySelector('button[type="submit"]')
  button.disabled = true
  status.textContent = 'Parol o‘zgartirilmoqda...'
  try {
    const response = await fetch('/admin/change-password', {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      credentials: 'same-origin',
      body: JSON.stringify(Object.fromEntries(new FormData(form).entries()))
    })
    const data = await response.json()
    if (!response.ok) throw new Error(data.error || 'Admin parolini o‘zgartirib bo‘lmadi.')
    status.textContent = data.message || 'Admin paroli o‘zgartirildi.'
    form.reset()
  } catch (error) {
    status.textContent = error.message || 'Admin parolini o‘zgartirib bo‘lmadi.'
  } finally {
    button.disabled = false
  }
})
document.getElementById('restoreMediaFiles')?.addEventListener('click', async event => {
  const button = event.currentTarget
  const input = document.getElementById('mediaRestoreFiles')
  const status = document.getElementById('mediaRestoreStatus')
  const files = [...input.files]
  if (!files.length) {
    status.textContent = 'Avval static/uploads/content papkasini tanlang.'
    return
  }

  button.disabled = true
  let restored = 0
  let existing = 0
  let skipped = 0
  try {
    for (let index = 0; index < files.length; index += 1) {
      const file = files[index]
      status.textContent = `Yuklanmoqda ${index + 1}/${files.length}: ${file.name}`
      const data = new FormData()
      data.append('media_file', file, file.name)
      const response = await fetch('/admin/media/restore', {method: 'POST', body: data})
      const result = await readAdminJsonResponse(response)
      if (!response.ok) throw new Error(result.error || 'Faylni serverga ko‘chirib bo‘lmadi.')
      if (result.restored) restored += 1
      else if (result.already_exists) existing += 1
      else skipped += 1
    }
    status.textContent = `Tugadi: ${restored} ta fayl ko‘chirildi, ${existing} tasi serverda bor, ${skipped} tasi bazada ishlatilmaydi. Saytni yangilang.`
  } catch (error) {
    status.textContent = `To‘xtadi (${restored} ta ko‘chirildi). ${error.message || 'Yuklash xatosi.'} Davom ettirish uchun papkani qayta tanlab tugmani bosing.`
  } finally {
    button.disabled = false
  }
})
document.getElementById('footerSettingsForm')?.addEventListener('submit', async event => {
  event.preventDefault()
  const form = event.currentTarget
  const status = document.getElementById('footerSettingsResult')
  const button = form.querySelector('button[type="submit"]')
  button.disabled = true
  status.textContent = 'Saqlanmoqda...'
  try {
    const response = await fetch('/admin/footer-settings', {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify(Object.fromEntries(new FormData(form).entries()))
    })
    const data = await response.json()
    if (!response.ok) throw new Error(data.error || 'Footer sozlamalarini saqlab bo‘lmadi.')
    status.textContent = 'Footer sozlamalari saqlandi.'
  } catch (error) {
    status.textContent = error.message || 'Footer sozlamalarini saqlab bo‘lmadi.'
  } finally {
    button.disabled = false
  }
})

document.querySelectorAll('.delete-contact-request').forEach(button => {
  button.addEventListener('click', async () => {
    if (!window.confirm('Ushbu murojaatni o‘chirilsinmi?')) return
    button.disabled = true
    try {
      const response = await fetch(`/admin/contact/${encodeURIComponent(button.dataset.id)}/delete`, {method: 'POST'})
      const data = await response.json()
      if (!response.ok) throw new Error(data.error || 'Murojaatni o‘chirib bo‘lmadi.')
      button.closest('tr').remove()
    } catch (error) {
      button.disabled = false
      window.alert(error.message || 'Murojaatni o‘chirib bo‘lmadi.')
    }
  })
})

const contentModal = document.getElementById('contentModal')
const contentForm = document.getElementById('contentForm')
const contentScreenshots = contentForm?.elements.screenshots
const contentScreenshotCount = document.getElementById('contentScreenshotCount')

function syncContentScreenshotCount() {
  if (!contentScreenshots || !contentScreenshotCount) return
  const count = contentScreenshots.value.split(/\r?\n/).filter(line => line.trim()).length
  contentScreenshotCount.textContent = count > 15
    ? `${count} / 15 ta rasm — 15 tadan oshirmang`
    : `${count} / 15 ta rasm`
  contentScreenshotCount.classList.toggle('over-limit', count > 15)
}

document.getElementById('importCatalog')?.addEventListener('click', async () => {
  const button = document.getElementById('importCatalog')
  const status = document.getElementById('catalogImportStatus')
  if (button.dataset.imported === 'true' || localStorage.getItem('zenvioCatalogImported') === 'true') {
    status.textContent = 'Katalog allaqachon bir marta yangilangan.'
    button.disabled = true
    button.textContent = '✓ Katalog yangilangan'
    return
  }
  button.disabled = true
  status.textContent = 'Katalog yuklanmoqda...'
  try {
    const response = await fetch('/admin/catalog/import', {method: 'POST'})
    const data = await response.json()
    if (!response.ok) throw new Error(data.error || 'Yuklash xatoligi')
    if (data.already_imported) {
      status.textContent = 'Katalog allaqachon bir marta yangilangan.'
    } else {
      status.textContent = `Qo'shildi: ${data.imported.movie} kino, ${data.imported.serial} serial, ${data.imported.anime} anime va ${data.imported.episodes} ta qism`
    }
    if (data.warnings?.length) status.textContent += ` | ${data.warnings.join('; ')}`
    localStorage.setItem('zenvioCatalogImported', 'true')
    button.dataset.imported = 'true'
    button.textContent = '✓ Katalog yangilangan'
  } catch (error) {
    status.textContent = error.message
    button.disabled = false
  }
})

const catalogImportButton = document.getElementById('importCatalog')
const catalogImportStatus = document.getElementById('catalogImportStatus')
async function syncCatalogImportState() {
  if (!catalogImportButton) return
  try {
    const response = await fetch('/admin/catalog/status')
    const data = await response.json()
    if (response.ok && data.completed) {
      catalogImportButton.disabled = true
      catalogImportButton.dataset.imported = 'true'
      catalogImportButton.textContent = '✓ Katalog yangilangan'
      localStorage.setItem('zenvioCatalogImported', 'true')
      if (catalogImportStatus) catalogImportStatus.textContent = 'Katalog allaqachon bir marta yangilangan.'
    }
  } catch (_) {}
}
syncCatalogImportState()

document.getElementById('premiereForm')?.addEventListener('submit', async event => {
  event.preventDefault()
  const select = document.getElementById('premiereContent')
  const status = document.getElementById('premiereSaveStatus')
  const contentIds = [...select.selectedOptions].map(option => option.value)
  if (contentIds.length > 8) {
    status.textContent = 'Ko‘pi bilan 8 ta kontent tanlang.'
    return
  }
  try {
    const response = await fetch('/admin/homepage/premieres', {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({content_ids: contentIds})
    })

    document.getElementById('shortForm')?.addEventListener('submit', async event => {
      event.preventDefault()
      const form = event.currentTarget
      const status = document.getElementById('shortSaveStatus')
      const button = form.querySelector('button[type="submit"]')
      const data = Object.fromEntries(new FormData(form).entries())
      data.start_seconds = Number(data.start_seconds)
      data.end_seconds = Number(data.end_seconds)
      button.disabled = true
      status.textContent = 'Saqlanmoqda...'
      try {
        const response = await fetch('/admin/shorts', {
          method: 'POST',
          headers: {'Content-Type': 'application/json'},
          body: JSON.stringify(data)
        })
        const result = await response.json()
        if (!response.ok) throw new Error(result.error || 'Shorts saqlanmadi.')
        status.textContent = `Saqlandi: ${result.count} ta premyera.`
        button.disabled = false
      } catch (error) {
        status.textContent = error.message || 'Shorts saqlanmadi.'
        button.disabled = false
      }
    })

    document.querySelectorAll('.short-delete').forEach(button => {
      button.addEventListener('click', async () => {
        if (!window.confirm('Ushbu Shorts qismi o‘chirilsinmi?')) return
        button.disabled = true
        try {
          const response = await fetch('/admin/shorts/delete', {
            method: 'POST',
            headers: {'Content-Type': 'application/json'},
            body: JSON.stringify({id: button.dataset.id})
          })
          const result = await response.json()
          if (!response.ok) throw new Error(result.error || 'Shorts o‘chirilmadi.')
          button.closest('tr').remove()
        } catch (error) {
          button.disabled = false
          window.alert(error.message || 'Shorts o‘chirilmadi.')
        }
      })
    })
    const data = await response.json()
    if (!response.ok) throw new Error(data.error || 'Premyeralarni saqlab bo‘lmadi.')
    status.textContent = `Saqlandi: ${data.count} ta premyera.`
  } catch (error) {
    status.textContent = error.message
  }
})

function openContent(row, type, language) {
  contentForm.reset()
  updateUploadStatus(
    document.getElementById('contentSaveStatus'),
    document.getElementById('contentUploadProgress'),
    '',
    'idle'
  )
  contentForm.elements.id.value = row?.id || ''
  contentForm.elements.type.value = row?.type || type || 'movie'
  if (contentForm.elements.language) {
    contentForm.elements.language.value = row?.language || language || ''
  }
  if (row) {
    const optionalValues = {
      title: row.title,
      year: row.year,
      min_age: row.minAge || '0',
      genre: row.genre,
      summary: row.summary || '',
      poster: row.poster,
      video_url: row.video,
      quality: row.quality,
      sort_order: row.sort,
      active: row.active,
      original_title: row.originalTitle || '',
      russian_title: row.russianTitle || '',
      country: row.country || '',
      release_date: row.releaseDate || '',
      world_premiere: row.worldPremiere || '',
      duration: row.duration || '',
      kp_rating: row.kpRating || '',
      imdb_rating: row.imdbRating || '',
      kinochilar_rating: row.kinochilarRating || '',
      director: row.director || '',
      writer: row.writer || '',
      producer: row.producer || '',
      operator: row.operator || '',
      editor: row.editor || '',
      cast: row.cast || '',
      screenshots: row.screenshots || '',
      backdrop: row.backdrop || '',
      download_url: row.downloadUrl || '',
      telegram_download_url: row.telegramDownloadUrl || '',
      google_play_url: row.googlePlayUrl || '',
      app_store_url: row.appStoreUrl || ''
    }
    Object.entries(optionalValues).forEach(([name, value]) => {
      if (contentForm.elements[name]) contentForm.elements[name].value = value
    })
  }
  syncContentScreenshotCount()
  updateUploadStatus(
    document.getElementById('contentSaveStatus'),
    document.getElementById('contentUploadProgress'),
    '',
    'idle'
  )
  contentModal.hidden = false
  contentModal.style.display = 'grid'
  document.body.style.overflow = 'hidden'
  window.setTimeout(() => contentForm.querySelector('#contentTitle')?.focus(), 0)
}

document.querySelectorAll('.open-content').forEach(button => {
  button.addEventListener('click', () => openContent(null, button.dataset.type, button.dataset.language))
})
function closeContentModal() {
  if (!contentModal) return
  contentModal.hidden = true
  contentModal.style.display = ''
  document.body.style.overflow = ''
}

document.getElementById('closeContentModal')?.addEventListener('click', closeContentModal)
contentModal?.addEventListener('click', event => {
  if (event.target === contentModal) closeContentModal()
})
document.addEventListener('keydown', event => {
  if (event.key === 'Escape' && contentModal && !contentModal.hidden) {
    closeContentModal()
  }
})

contentForm?.addEventListener('submit', async event => {
  event.preventDefault()
  const data = new FormData(contentForm)
  const screenshotCount = String(data.get('screenshots') || '').split(/\r?\n/).filter(line => line.trim()).length
  if (screenshotCount > 15) {
    syncContentScreenshotCount()
    contentScreenshots.focus()
    return
  }
  const videoFile = contentForm.elements.video_file.files[0]
  const posterFile = contentForm.elements.poster_file.files[0]
  const status = document.getElementById('contentSaveStatus')
  const progress = document.getElementById('contentUploadProgress')
  if (videoFile && videoFile.size > 5 * 1024 ** 3) {
    updateUploadStatus(status, progress, 'Xatolik: Video fayli 5 GB dan oshmasligi kerak.', 'error')
    return
  }
  if (posterFile && posterFile.size > 10 * 1024 ** 2) {
    updateUploadStatus(status, progress, 'Xatolik: Poster rasmi 10 MB dan oshmasligi kerak.', 'error')
    return
  }
  data.set('active', Number(data.get('active')))
  data.set('sort_order', Number(data.get('sort_order')))
  const button = contentForm.querySelector('button[type="submit"]')
  const isNewContent = !data.get('id')
  const hasUpload = Boolean(videoFile || posterFile)
  let saveComplete = false
  const uploadLabel = videoFile
    ? 'Video va ma’lumotlar'
    : posterFile ? 'Poster va ma’lumotlar' : 'Ma’lumotlar'
  button.disabled = true
  let videoUploadResult = null
  let videoProviderFallbackError = ''
  updateUploadStatus(
    status,
    progress,
    hasUpload ? `${uploadLabel} yuklashga tayyorlanmoqda...` : 'Ma’lumotlar saqlanmoqda...',
    'loading'
  )
  try {
    if (videoFile) {
      const {uploadVideoWithFallback} =
        await import('/static/js/video-upload.js?v=bunny-failover-3')
      const videoTitle = String(data.get('title') || '').trim()
      updateUploadStatus(status, progress, 'Bunny’ga video yuklanmoqda: 0%', 'loading', 0)
      try {
        videoUploadResult = await uploadVideoWithFallback(
          videoFile,
          videoTitle,
          percent => updateUploadStatus(
            status,
            progress,
            `"${videoFile.name}" yuklanmoqda: ${percent}%`,
            'loading',
            percent
          ),
          percent => updateUploadStatus(
            status,
            progress,
            `"${videoFile.name}" yuklanmoqda: ${percent}%`,
            'loading',
            percent
          ),
          reason => updateUploadStatus(
            status,
            progress,
            `"${videoFile.name}" Bunny’da xato. R2’ga zaxira yuklanmoqda...`,
            'loading',
            0
          ),
          (percent, error) => {
            if (error) {
              updateUploadStatus(
                status,
                progress,
                `"${videoFile.name}" qayta ishlashda xato: ${error.message}`,
                'error'
              )
            } else if (!saveComplete) {
              updateUploadStatus(
                status,
                progress,
                saveComplete
                  ? `Ma’lumot saqlandi. "${videoFile.name}" qayta ishlanmoqda: ${percent}%.`
                  : `"${videoFile.name}" tayyorlanmoqda: ${percent}%. Ma’lumotlar birga saqlanmoqda...`,
                saveComplete ? 'success' : 'loading',
                percent
              )
            }
          },
          {
            waitForProcessing: true,
            preferR2: false
          }
        )
        data.set('video_url', videoUploadResult.videoUrl)
        if (videoUploadResult.bunnyVideoId) {
          data.set('bunny_video_id', videoUploadResult.bunnyVideoId)
        } else {
          data.delete('bunny_video_id')
        }
        data.delete('backup_video_token')
        data.delete('video_file')
      } catch (providerError) {
        if (providerError.noServerFallback) throw providerError
        if (providerError.status === 401 || providerError.status === 403) throw providerError
        videoProviderFallbackError = providerError.message || 'Video yuklanmadi.'
        videoUploadResult = {provider: 'Server', fallbackError: videoProviderFallbackError}
        data.delete('server_media_fallback')
        data.set('video_file', videoFile)
        data.set('video_url', '')
        data.delete('backup_video_token')
        updateUploadStatus(
          status,
          progress,
          `"${videoFile.name}" serverga qayta yuklanmoqda...`,
          'loading',
          0
        )
      }
      updateUploadStatus(
        status,
        progress,
        videoUploadResult.provider === 'Server'
          ? 'Video ilova serveriga yuborilmoqda. Ma’lumotlar saqlanmoqda...'
          : videoUploadResult.provider === 'Bunny'
            ? `"${videoFile.name}" Bunny’da tayyor. Ma’lumotlar saqlanmoqda...`
            : `"${videoFile.name}" yuklandi. Ma’lumotlar saqlanmoqda...`,
        'loading',
        videoUploadResult.provider === 'Server' ? 0 : 100
      )
    }
    const xhr = await postAdminFormWithProgress('/admin/content', data, percent => {
      updateUploadStatus(
        status,
        progress,
        percent < 100
          ? `${uploadLabel} yuklanmoqda: ${percent}%`
          : 'Fayl yuborildi. Serverda saqlanmoqda...',
        'loading',
        percent
      )
    })
    const result = readAdminXhrJsonResponse(xhr)
    saveComplete = true
    updateUploadStatus(
      status,
      progress,
      result.sync
        ? `"${videoFile?.name || 'Video'}" R2’da saqlandi va Bunny’ga navbatga qo‘yildi.`
        : videoUploadResult?.fallbackError
          ? `Bunny ishlamadi; "${videoFile?.name || 'Video'}" R2’ga yuklandi va ma’lumotlari saqlandi.`
        : videoUploadResult?.processingPending
          ? `"${videoFile.name}" Bunny’ga yuklandi, tayyorligi tekshirilmay qoldi; ma’lumotlari saqlandi.`
        : videoUploadResult?.provider === 'Server'
          ? `"${videoFile?.name || 'Video'}" server orqali saqlandi.`
          : videoUploadResult?.provider === 'Bunny'
            ? `"${videoFile.name}" Bunny’da tayyor va ma’lumotlari saqlandi.`
          : videoFile
            ? `"${videoFile.name}" yuklandi va ma’lumotlar saqlandi.`
            : 'Kontent muvaffaqiyatli saqlandi.',
      'success'
    )
    if (isNewContent && result.id) {
      sessionStorage.setItem(lastCreatedContentKey, JSON.stringify({
        id: result.id,
        type: data.get('type')
      }))
    }
    if (result.content) {
      upsertEpisodeContentOption(result.content)
      appendSavedContentRow(result.content)
    }
    if (isNewContent) {
      const savedType = String(data.get('type') || 'movie')
      contentForm.reset()
      contentForm.elements.type.value = savedType
      syncContentScreenshotCount()
      closeContentModal()
    }
    if (!isNewContent) closeContentModal()
    scheduleAdminCatalogReload(350)
    button.disabled = false
  } catch (error) {
    const saveError = error.message || "Kontentni saqlab bo'lmadi."
    updateUploadStatus(
      status,
      progress,
      videoProviderFallbackError
        ? `Bevosita yuklash xatosi: ${videoProviderFallbackError}. Server orqali saqlash ham muvaffaqiyatsiz: ${saveError}`
        : `Xatolik: ${saveError}`,
      'error'
    )
    button.disabled = false
  }
})

contentScreenshots?.addEventListener('input', syncContentScreenshotCount)

document.getElementById('premiumContentForm')?.addEventListener('submit', async event => {
  event.preventDefault()
  const form = event.currentTarget
  const status = document.getElementById('premiumContentStatus')
  const button = form.querySelector('button[type="submit"]')
  const contentIds = [...form.querySelectorAll('input[name="content_ids"]:checked')]
    .map(input => input.value)
  button.disabled = true
  status.textContent = 'Saqlanmoqda...'
  try {
    const response = await fetch('/admin/premium-content', {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({content_ids: contentIds})
    })
    const result = await response.json()
    if (!response.ok) throw new Error(result.error || 'Premium ro‘yxatini saqlab bo‘lmadi.')
    status.textContent = `Premium ro‘yxati saqlandi: ${result.count} ta video.`
  } catch (error) {
    status.textContent = error.message || 'Premium ro‘yxatini saqlab bo‘lmadi.'
  } finally {
    button.disabled = false
  }
})

document.addEventListener('click', event => {
  const button = event.target.closest('.row-edit')
  if (button) {
    const row = button.closest('[data-content-row], tr')
    if (!row) return
    openContent({
      id: row.dataset.id,
      type: row.dataset.type,
      title: row.dataset.title,
      year: row.dataset.year,
      genre: row.dataset.genre,
      language: row.dataset.language,
      poster: row.dataset.poster,
      video: row.dataset.video,
      quality: row.dataset.quality,
      sort: row.dataset.sort,
      active: row.dataset.active,
      minAge: row.dataset.minAge,
      originalTitle: row.dataset.originalTitle,
      russianTitle: row.dataset.russianTitle,
      country: row.dataset.country,
      releaseDate: row.dataset.releaseDate,
      worldPremiere: row.dataset.worldPremiere,
      duration: row.dataset.duration,
      kpRating: row.dataset.kpRating,
      imdbRating: row.dataset.imdbRating,
      kinochilarRating: row.dataset.kinochilarRating,
      director: row.dataset.director,
      writer: row.dataset.writer,
      producer: row.dataset.producer,
      operator: row.dataset.operator,
      editor: row.dataset.editor,
      cast: row.dataset.cast,
      screenshots: row.dataset.screenshots,
      backdrop: row.dataset.backdrop,
      downloadUrl: row.dataset.downloadUrl,
      telegramDownloadUrl: row.dataset.telegramDownloadUrl,
      googlePlayUrl: row.dataset.googlePlayUrl,
      appStoreUrl: row.dataset.appStoreUrl
    })
    return
  }
  const deleteButton = event.target.closest('.row-delete')
  if (deleteButton) showDeleteConfirmation(deleteButton, 'content')
})

const videoManager = document.getElementById('allVideosManager')
const videoList = document.getElementById('allVideosList')
const videoSearch = document.getElementById('videoSearch')
const videoListEmpty = document.getElementById('videoListEmpty')
let activeVideoFilter = 'all'

function filterVideoList() {
  if (!videoList) return
  const search = (videoSearch?.value || '').trim().toLocaleLowerCase()
  const rows = [...videoList.querySelectorAll('[data-video-row]')]
  let visibleRows = 0

  rows.forEach(row => {
    const matchesSearch = (row.dataset.search || '').toLocaleLowerCase().includes(search)
    const matchesFilter = activeVideoFilter === 'all'
      || (activeVideoFilter === 'inactive' && row.dataset.active === '0')
      || row.dataset.videoKind === activeVideoFilter
    row.hidden = !(matchesSearch && matchesFilter)
    if (!row.hidden) visibleRows += 1
  })

  if (videoListEmpty) {
    videoListEmpty.hidden = visibleRows > 0
    videoListEmpty.textContent = rows.length
      ? 'Qidiruv bo‘yicha video topilmadi.'
      : 'Hali video qo‘shilmagan.'
  }
}

function appendSavedContentRow(item) {
  if (!videoList || !item) return
  const typeLabels = {movie: 'Kino', serial: 'Serial', anime: 'Anime'}
  const row = document.createElement('article')
  row.className = 'video-list-row'
  row.dataset.videoRow = ''
  row.dataset.contentRow = ''
  row.dataset.id = item.id
  row.dataset.type = item.type
  row.dataset.videoKind = item.type
  row.dataset.displayType = typeLabels[item.type] || item.type
  row.dataset.active = String(item.active ?? 1)
  row.dataset.title = item.title || ''
  row.dataset.year = item.year || ''
  row.dataset.genre = item.genre || ''
  row.dataset.summary = item.summary || ''
  row.dataset.language = item.language || ''
  row.dataset.poster = item.poster || ''
  row.dataset.video = item.video_url || ''
  row.dataset.quality = item.quality || ''
  row.dataset.sort = String(item.sort_order || 0)
  row.dataset.minAge = String(item.min_age || 0)
  row.dataset.originalTitle = item.original_title || ''
  row.dataset.russianTitle = item.russian_title || ''
  row.dataset.country = item.country || ''
  row.dataset.releaseDate = item.release_date || ''
  row.dataset.worldPremiere = item.world_premiere || ''
  row.dataset.duration = item.duration || ''
  row.dataset.kpRating = item.kp_rating || ''
  row.dataset.imdbRating = item.imdb_rating || ''
  row.dataset.kinochilarRating = item.kinochilar_rating || ''
  row.dataset.director = item.director || ''
  row.dataset.writer = item.writer || ''
  row.dataset.producer = item.producer || ''
  row.dataset.operator = item.operator || ''
  row.dataset.editor = item.editor || ''
  row.dataset.cast = item.cast || ''
  row.dataset.screenshots = item.screenshots || ''
  row.dataset.backdrop = item.backdrop || ''
  row.dataset.downloadUrl = item.download_url || ''
  row.dataset.telegramDownloadUrl = item.telegram_download_url || ''
  row.dataset.googlePlayUrl = item.google_play_url || ''
  row.dataset.appStoreUrl = item.app_store_url || ''
  row.dataset.search = `${item.title || ''} ${item.type || ''} ${item.year || ''} ${item.genre || ''} ${item.language || ''}`

  const checkbox = document.createElement('input')
  checkbox.type = 'checkbox'
  checkbox.className = 'video-list-checkbox'
  checkbox.setAttribute('aria-label', `${item.title || 'Video'} tanlash`)
  row.append(checkbox)

  if (item.poster) {
    const poster = document.createElement('img')
    poster.className = 'video-list-poster'
    poster.src = item.poster
    poster.alt = ''
    poster.loading = 'lazy'
    poster.decoding = 'async'
    row.append(poster)
  } else {
    const fallback = document.createElement('span')
    fallback.className = 'video-list-poster-fallback'
    fallback.textContent = (item.title || 'K').charAt(0)
    row.append(fallback)
  }

  const info = document.createElement('div')
  info.className = 'video-list-info'
  const title = document.createElement('b')
  title.textContent = item.title || ''
  const meta = document.createElement('small')
  meta.textContent = `${typeLabels[item.type] || item.type} · ${item.min_age || 0}+ · ${item.quality || 'HD'}`
  info.append(title, meta)
  if (item.video_sync_job) {
    const syncStatus = document.createElement('small')
    syncStatus.className = 'video-sync-status'
    syncStatus.dataset.videoSyncJob = item.video_sync_job.id
    info.append(syncStatus)
    updateVideoSyncStatus(syncStatus, item.video_sync_job)
  }
  row.append(info)

  const activeStatus = document.createElement('span')
  activeStatus.className = `video-list-status ${Number(item.active) ? 'is-active' : 'is-inactive'}`
  activeStatus.textContent = Number(item.active) ? 'Faol' : 'Nofaol'
  row.append(activeStatus)

  const actions = document.createElement('div')
  actions.className = 'video-list-actions'
  for (const [className, label] of [
    ['video-edit-button row-edit', 'Tahrir'],
    ['video-delete-button row-delete', 'O‘chir']
  ]) {
    const button = document.createElement('button')
    button.type = 'button'
    button.className = className
    button.dataset.id = item.id
    button.textContent = label
    actions.append(button)
  }
  row.append(actions)

  const previous = [...videoList.querySelectorAll('[data-content-row]')]
    .find(existing => existing.dataset.id === String(item.id))
  if (previous) previous.replaceWith(row)
  else videoList.prepend(row)
  filterVideoList()
}

videoSearch?.addEventListener('input', filterVideoList)
videoManager?.querySelectorAll('.video-filter-button').forEach(button => {
  button.addEventListener('click', () => {
    activeVideoFilter = button.dataset.videoFilter
    videoManager.querySelectorAll('.video-filter-button').forEach(item => {
      const active = item === button
      item.classList.toggle('active', active)
      item.setAttribute('aria-pressed', String(active))
    })
    filterVideoList()
  })
})
videoList?.addEventListener('change', event => {
  if (!event.target.matches('.video-list-checkbox')) return
  event.target.closest('[data-video-row]')?.classList.toggle('is-selected', event.target.checked)
})
filterVideoList()

const deleteConfirmModal = document.getElementById('deleteConfirmModal')
const deleteConfirmSubmit = document.getElementById('submitDeleteConfirm')
const deleteConfirmError = document.getElementById('deleteConfirmError')
let pendingDelete = null

function closeDeleteConfirmation() {
  deleteConfirmModal.hidden = true
  if (pendingDelete?.button.isConnected) pendingDelete.button.focus()
  pendingDelete = null
  deleteConfirmSubmit.disabled = false
}

function showDeleteConfirmation(button, type) {
  const row = button.closest('[data-content-row], [data-episode-row], tr')
  if (!row) return
  pendingDelete = {button, type, id: button.dataset.id}
  const title = type === 'episode'
    ? `${row.dataset.contentTitle || ''}${row.dataset.contentTitle ? ' — ' : ''}${row.dataset.title || row.textContent.trim()}`
    : row.dataset.title || row.querySelector('.video-list-info b')?.textContent || row.cells?.[0]?.textContent.trim() || row.textContent.trim()
  const kind = row.dataset.displayType || row.dataset.type || row.dataset.contentType || 'Kontent'
  const active = row.dataset.active === '0' ? 'Nofaol' : 'Faol'
  const poster = row.dataset.poster || row.querySelector('img')?.src || ''
  const image = document.getElementById('deleteConfirmPoster')
  const fallback = document.getElementById('deleteConfirmPosterFallback')

  document.getElementById('deleteConfirmName').textContent = title
  document.getElementById('deleteConfirmMeta').textContent = `${kind} · ${active}`
  document.getElementById('deleteConfirmWarning').textContent = type === 'episode'
    ? 'Bu qismni o‘chirib tashlashni tasdiqlaysizmi?'
    : 'Kontent va unga biriktirilgan qismlar o‘chiriladi. Bu amalni qaytarib bo‘lmaydi.'
  deleteConfirmError.hidden = true
  deleteConfirmError.textContent = ''
  fallback.textContent = title.trim().charAt(0).toUpperCase() || 'K'
  fallback.hidden = Boolean(poster)
  image.hidden = !poster
  image.src = poster
  deleteConfirmModal.hidden = false
  document.getElementById('cancelDeleteConfirm').focus()
}

document.getElementById('cancelDeleteConfirm')?.addEventListener('click', closeDeleteConfirmation)
deleteConfirmModal?.addEventListener('click', event => {
  if (event.target === deleteConfirmModal) closeDeleteConfirmation()
})
document.addEventListener('keydown', event => {
  if (event.key === 'Escape' && deleteConfirmModal && !deleteConfirmModal.hidden) {
    closeDeleteConfirmation()
  }
})

async function removeVideoFromAdmin(type, id) {
  const endpoint = type === 'episode' ? '/admin/episode/delete' : '/admin/content/delete'
  const response = await fetch(endpoint, {
    method: 'POST',
    headers: {'Content-Type': 'application/json'},
    body: JSON.stringify({id})
  })
  const result = await response.json()
  if (!response.ok) throw new Error(result.error || 'Videoni o‘chirib bo‘lmadi.')

  if (type === 'episode') {
    document.querySelectorAll('.episode-delete').forEach(item => {
      if (item.dataset.id === id) item.closest('[data-episode-row], tr')?.remove()
    })
  } else {
    document.querySelectorAll('.row-delete').forEach(item => {
      if (item.dataset.id === id) item.closest('[data-content-row], tr')?.remove()
    })
    document.querySelectorAll('[data-content-id]').forEach(row => {
      if (row.dataset.contentId === id) row.remove()
    })
    document.querySelectorAll('select option').forEach(option => {
      if (option.value === id) option.remove()
    })
  }
  filterVideoList()
}

document.querySelectorAll('.episode-delete').forEach(button => {
  button.addEventListener('click', () => showDeleteConfirmation(button, 'episode'))
})
deleteConfirmSubmit?.addEventListener('click', async () => {
  if (!pendingDelete) return
  deleteConfirmSubmit.disabled = true
  deleteConfirmError.hidden = true
  try {
    await removeVideoFromAdmin(pendingDelete.type, pendingDelete.id)
    closeDeleteConfirmation()
  } catch (error) {
    deleteConfirmError.textContent = error.message || 'Videoni o‘chirib bo‘lmadi.'
    deleteConfirmError.hidden = false
    deleteConfirmSubmit.disabled = false
  }
})


const episodeModal = document.getElementById('episodeModal')
const episodeForm = document.getElementById('episodeForm')
const episodeContentSelect = episodeForm.elements.content_id
let episodeContentSelectionRequest = 0

function prepareNextEpisodeUpload(nextEpisodeNumber) {
  episodeForm.elements.id.value = ''
  episodeForm.elements.title.value = `${nextEpisodeNumber}-qism`
  episodeForm.elements.episode_number.value = String(nextEpisodeNumber)
  episodeForm.elements.video_file.value = ''
  episodeForm.elements.video_url.value = ''
  episodeForm.elements.video_file.focus()
}

function applyEpisodeContentFilter(filter) {
  const panel = filter.closest('.episode-panel')
  const selectedContentId = filter.value
  let visibleGroups = 0
  panel.querySelectorAll('[data-episode-group], [data-episode-row]').forEach(row => {
    row.hidden = Boolean(selectedContentId && row.dataset.contentId !== selectedContentId)
    if (row.matches('[data-episode-group]') && !row.hidden) visibleGroups += 1
  })
  const filterEmpty = panel.querySelector('.episode-filter-empty')
  if (filterEmpty) filterEmpty.hidden = !selectedContentId || visibleGroups > 0
  const listEmpty = panel.querySelector('.episode-list-empty')
  if (listEmpty) listEmpty.hidden = Boolean(selectedContentId)
}

document.querySelectorAll('.episode-content-filter').forEach(filter => {
  filter.addEventListener('change', () => applyEpisodeContentFilter(filter))
  applyEpisodeContentFilter(filter)
})

function filterEpisodeContentOptions(type) {
  for (const option of episodeContentSelect.options) {
    const matches = !option.value || !type || option.dataset.type === type
    option.hidden = !matches
    option.disabled = !matches
  }
}

episodeContentSelect.addEventListener('change', () => {
  const option = episodeContentSelect.selectedOptions[0]
  const expectedType = episodeForm.dataset.expectedContentType || ''
  const validSelection = Boolean(
    option?.value && (!expectedType || option.dataset.type === expectedType)
  )
  const saveButton = episodeForm.querySelector('button[type="submit"]')
  episodeForm.dataset.contentId = validSelection ? option.value : ''
  episodeForm.dataset.contentType = validSelection ? option.dataset.type : ''
  episodeForm.dataset.contentTitle = validSelection ? String(option.textContent || '').trim() : ''
  saveButton.disabled = !validSelection
  updateUploadStatus(
    document.getElementById('episodeSaveStatus'),
    document.getElementById('episodeUploadProgress'),
    validSelection
      ? ''
      : expectedType === 'anime'
        ? 'Davom etish uchun animeni ro‘yxatdan tanlang.'
        : 'Davom etish uchun kontentni ro‘yxatdan tanlang.',
    validSelection ? 'idle' : 'error'
  )
})

async function fetchEpisodeContentOptions() {
  const response = await fetch('/admin/episode-content-options', {cache: 'no-store'})
  const data = await response.json()
  if (!response.ok) {
    throw new Error(data.error || 'Serial va anime ro‘yxatini yangilab bo‘lmadi.')
  }
  if (!Array.isArray(data.content)) {
    throw new Error('Serial va anime ro‘yxati noto‘g‘ri.')
  }
  return data.content
}

function replaceEpisodeContentOptions(contents, type, selectedId) {
  const placeholder = document.createElement('option')
  placeholder.value = ''
  placeholder.textContent = 'Tanlang'
  const options = contents.map(item => {
    const option = document.createElement('option')
    option.value = String(item.id)
    option.dataset.type = item.type
    option.textContent = item.title
    return option
  })
  episodeContentSelect.replaceChildren(placeholder, ...options)
  filterEpisodeContentOptions(type)

  const availableOptions = options.filter(option => !option.disabled)
  const selectedOption = options.find(option => option.value === selectedId && !option.disabled)
    || (!selectedId && (type !== 'anime' || availableOptions.length === 1)
      ? availableOptions[0]
      : null)
  episodeContentSelect.value = selectedOption?.value || ''
  episodeForm.dataset.contentId = selectedOption?.value || ''
  episodeForm.dataset.contentType = selectedOption?.dataset.type || ''
  episodeForm.dataset.contentTitle = selectedOption?.textContent?.trim() || ''
  return selectedOption || null
}

function setEpisodeContentSelectionVisible(visible) {
  const selection = document.getElementById('episodeContentSelection')
  if (selection) selection.hidden = !visible
  episodeContentSelect.required = visible
  episodeContentSelect.disabled = !visible
  if (!visible) {
    episodeContentSelect.value = episodeForm.dataset.contentId || ''
  }
}

function upsertEpisodeContentOption(item) {
  if (!item?.id || !item?.type) return
  const id = String(item.id)
  const type = String(item.type)
  let option = [...episodeContentSelect.options].find(current => String(current.value) === id)
  if (!option) {
    option = document.createElement('option')
    episodeContentSelect.appendChild(option)
  }
  option.value = id
  option.dataset.type = type
  option.textContent = String(item.title || 'Kontent')
  if (episodeForm.dataset.expectedContentType === type) {
    filterEpisodeContentOptions(type)
  }
}

async function refreshEpisodeContentSelection() {
  let selectedOption = episodeContentSelect.selectedOptions[0]
  let selected = {
    id: String(episodeForm.dataset.contentId || selectedOption?.value || '').trim(),
    type: String(episodeForm.dataset.contentType || selectedOption?.dataset.type || '').trim(),
    title: String(episodeForm.dataset.contentTitle || selectedOption?.textContent || '').trim()
  }
  if (selected.id === 'Tanlang') selected.id = ''
  if (!selected.id) throw new Error('Serial yoki anime tanlanmagan.')

  const contents = await fetchEpisodeContentOptions()
  const current = contents.find(item =>
    String(item.id) === selected.id
  )
  const matchingContent = current
  const actualType = matchingContent?.type || selected.type
  replaceEpisodeContentOptions(contents, actualType, String(matchingContent?.id || ''))

  if (!matchingContent) {
    throw new Error(selected.type === 'anime'
      ? 'Anime ro‘yxati o‘zgargan. Oynani yoping, Anime bo‘limidan kerakli animeni tanlab, qism qo‘shishni qayta bosing.'
      : 'Tanlangan kontent ro‘yxati o‘zgargan. Oynani yoping va yangilangan ro‘yxatdan qayta tanlang.')
  }
  episodeForm.dataset.contentId = String(matchingContent.id)
  episodeForm.dataset.contentType = String(matchingContent.type)
  return matchingContent
}

document.querySelectorAll('.open-episode, #openEpisode').forEach(button => {
  button.addEventListener('click', async () => {
    const selectionRequest = ++episodeContentSelectionRequest
    episodeForm.reset()
    episodeForm.dataset.contentId = ''
    episodeForm.dataset.contentType = ''
    episodeForm.dataset.contentTitle = ''
    episodeForm.dataset.expectedContentType = button.dataset.type || ''
    updateUploadStatus(
      document.getElementById('episodeSaveStatus'),
      document.getElementById('episodeUploadProgress'),
      '',
      'idle'
    )
    const type = button.dataset.type
    const contentSelect = episodeContentSelect
    const status = document.getElementById('episodeSaveStatus')
    const progress = document.getElementById('episodeUploadProgress')
    const saveButton = episodeForm.querySelector('button[type="submit"]')
    episodeContentSelect.disabled = true
    const typeLabels = {anime: 'Anime', serial: 'Serial', movie: 'Kino'}
    document.getElementById('episodeModalTitle').textContent = `${typeLabels[type] || 'Video'} qismi qo‘shish`
    document.getElementById('episodeContentSelectLabel').textContent =
      type === 'anime' ? 'Animeni tanlang' : type === 'serial' ? 'Serialni tanlang' : 'Kinoni tanlang'
    filterEpisodeContentOptions(type)

    const selectedFilter = button.closest('.panel-title')?.querySelector('.episode-content-filter')?.value || ''
    let selectedContentId = button.dataset.contentId || selectedFilter
    const contentSelection = document.getElementById('episodeContentSelection')
    if (contentSelection) contentSelection.hidden = false
    episodeContentSelect.disabled = true
    episodeContentSelect.required = true
    episodeModal.hidden = false
    saveButton.disabled = true
    updateUploadStatus(status, progress, 'Kontent ro‘yxati yangilanmoqda...', 'loading')
    let contentSelectionAvailable = false
    try {
      const contents = await fetchEpisodeContentOptions()
      if (selectionRequest !== episodeContentSelectionRequest) return
      const selectedOption = replaceEpisodeContentOptions(contents, type, String(selectedContentId || ''))
      if (selectedOption) {
        contentSelectionAvailable = true
        setEpisodeContentSelectionVisible(!selectedContentId)
        updateUploadStatus(status, progress, '', 'idle')
      } else {
        updateUploadStatus(
          status,
          progress,
          type === 'anime'
            ? 'Davom etish uchun animeni ro‘yxatdan tanlang.'
            : 'Davom etish uchun kontentni ro‘yxatdan tanlang.',
          'error'
        )
      }
    } catch (error) {
      if (selectionRequest !== episodeContentSelectionRequest) return
      updateUploadStatus(
        status,
        progress,
        `Xatolik: ${error.message || 'Anime va serial ro‘yxatini yangilab bo‘lmadi.'}`,
        'error'
      )
    } finally {
      if (selectionRequest === episodeContentSelectionRequest) {
        episodeContentSelect.disabled = false
        saveButton.disabled = !contentSelectionAvailable
      }
    }
  })
})
document.querySelectorAll('.episode-edit').forEach(button => {
  button.addEventListener('click', () => {
    const row = button.closest('[data-episode-row]')
    if (!row) return
    episodeForm.reset()
    filterEpisodeContentOptions(row.dataset.contentType)
    episodeForm.elements.id.value = row.dataset.episodeId || row.dataset.id || button.dataset.id
    episodeForm.elements.content_id.value = row.dataset.contentId
    episodeForm.dataset.contentId = row.dataset.contentId || ''
    episodeForm.dataset.contentType = row.dataset.contentType || ''
    episodeForm.dataset.expectedContentType = row.dataset.contentType || ''
    episodeContentSelect.value = row.dataset.contentId || ''
    setEpisodeContentSelectionVisible(false)
    episodeForm.elements.title.value = row.dataset.title
    episodeForm.elements.season.value = row.dataset.season || 1
    episodeForm.elements.episode_number.value = row.dataset.episodeNumber || 1
    episodeForm.elements.video_url.value = row.dataset.video || ''
    episodeForm.elements.sort_order.value = row.dataset.sort || 0
    episodeForm.querySelector('button[type="submit"]').disabled = false
    updateUploadStatus(
      document.getElementById('episodeSaveStatus'),
      document.getElementById('episodeUploadProgress'),
      '',
      'idle'
    )
    const typeLabels = {anime: 'Anime', serial: 'Serial', movie: 'Kino'}
    document.getElementById('episodeModalTitle').textContent = `${typeLabels[row.dataset.contentType] || 'Video'} qismini tahrirlash`
    document.getElementById('episodeContentSelectLabel').textContent =
      row.dataset.contentType === 'anime'
        ? 'Animeni tanlang'
        : row.dataset.contentType === 'serial'
          ? 'Serialni tanlang'
          : 'Kinoni tanlang'
    episodeModal.hidden = false
  })
})
document.getElementById('closeEpisodeModal')?.addEventListener('click', () => episodeModal.hidden = true)

function addSavedEpisodeRow(episode) {
  const panelId = {
    serial: 'serial-episodes-panel',
    movie: 'movie-episodes-panel',
    anime: 'anime-panel'
  }[episode.contentType]
  const panel = panelId ? document.getElementById(panelId) : null
  if (!panel) return

  const tbody = panel.querySelector('.episode-panel tbody')
  if (!tbody) return
  const emptyRows = tbody.querySelectorAll('.episode-list-empty, .episode-filter-empty')

  let heading = [...tbody.querySelectorAll('[data-episode-group]')]
    .find(row => row.dataset.contentId === episode.contentId)
  if (!heading) {
    heading = document.createElement('tr')
    heading.className = 'episode-group-heading'
    heading.dataset.episodeGroup = ''
    heading.dataset.contentId = episode.contentId
    const title = [...episodeContentSelect.options].find(option => option.value === episode.contentId)?.textContent || 'Kontent'
    heading.innerHTML = '<td colspan="5"><span></span><button type="button" class="episode-group-add open-episode"></button></td>'
    heading.querySelector('span').textContent = title
    const addButton = heading.querySelector('button')
    addButton.dataset.type = episode.contentType
    addButton.dataset.contentId = episode.contentId
    addButton.textContent = `＋ Shu ${episode.contentType === 'anime' ? 'animega' : episode.contentType === 'serial' ? 'serialga' : 'kinoga'} qism`
    addButton.addEventListener('click', () => {
      episodeForm.reset()
      filterEpisodeContentOptions(episode.contentType)
      episodeContentSelect.value = episode.contentId
      episodeForm.dataset.contentId = episode.contentId
      episodeForm.dataset.contentType = episode.contentType
      episodeForm.dataset.contentTitle =
        [...episodeContentSelect.options].find(option => option.value === episode.contentId)?.textContent?.trim() || ''
      episodeForm.dataset.expectedContentType = episode.contentType
      setEpisodeContentSelectionVisible(false)
      episodeForm.querySelector('button[type="submit"]').disabled = false
      document.getElementById('episodeModalTitle').textContent =
        `${episode.contentType === 'anime' ? 'Anime' : episode.contentType === 'serial' ? 'Serial' : 'Kino'} qismi qo‘shish`
      episodeModal.hidden = false
    })
    tbody.insertBefore(heading, emptyRows[0] || tbody.firstChild)
  }

  emptyRows.forEach(row => row.remove())
  const row = document.createElement('tr')
  row.dataset.episodeRow = ''
  row.dataset.episodeId = episode.id
  row.dataset.contentId = episode.contentId
  row.dataset.contentType = episode.contentType
  row.dataset.title = episode.title
  row.dataset.season = String(episode.season)
  row.dataset.episodeNumber = String(episode.episodeNumber)
  row.dataset.video = episode.videoUrl
  row.dataset.sort = String(episode.sortOrder)
  row.innerHTML = '<td></td><td></td><td></td><td></td><td><button type="button" class="episode-edit">✎</button> <button type="button" class="episode-delete">⊗</button></td>'
  row.children[1].textContent = String(episode.season)
  row.children[2].textContent = String(episode.episodeNumber)
  row.children[3].textContent = episode.title
  const editButton = row.querySelector('.episode-edit')
  const deleteButton = row.querySelector('.episode-delete')
  editButton.dataset.id = episode.id
  editButton.setAttribute('aria-label', `${episode.title} qismini tahrirlash`)
  deleteButton.dataset.id = episode.id
  deleteButton.setAttribute('aria-label', `${episode.title} qismini o‘chirish`)

  let insertionBefore = null
  let sibling = heading.nextElementSibling
  while (sibling && !sibling.hasAttribute('data-episode-group')) {
    if (sibling.hasAttribute('data-episode-row')) {
      const siblingSeason = Number(sibling.dataset.season) || 1
      const siblingEpisode = Number(sibling.dataset.episodeNumber) || 1
      if (
        siblingSeason > episode.season ||
        (siblingSeason === episode.season && siblingEpisode > episode.episodeNumber)
      ) {
        insertionBefore = sibling
        break
      }
    } else if (
      sibling.classList.contains('episode-list-empty') ||
      sibling.classList.contains('episode-filter-empty')
    ) {
      insertionBefore = sibling
      break
    }
    sibling = sibling.nextElementSibling
  }
  tbody.insertBefore(row, insertionBefore)

  const contentFilter = panel.querySelector('.episode-content-filter')
  if (contentFilter) {
    contentFilter.value = episode.contentId
    applyEpisodeContentFilter(contentFilter)
  }

  row.querySelector('.episode-delete')?.addEventListener('click', event => {
    showDeleteConfirmation(event.currentTarget, 'episode')
  })
  row.querySelector('.episode-edit')?.addEventListener('click', event => {
    const editRow = event.currentTarget.closest('[data-episode-row]')
    episodeForm.reset()
    filterEpisodeContentOptions(editRow.dataset.contentType)
    episodeForm.elements.id.value = editRow.dataset.episodeId
    episodeForm.elements.content_id.value = editRow.dataset.contentId
    episodeForm.dataset.contentId = editRow.dataset.contentId || ''
    episodeForm.dataset.contentType = editRow.dataset.contentType || ''
    episodeForm.elements.title.value = editRow.dataset.title
    episodeForm.elements.season.value = editRow.dataset.season || 1
    episodeForm.elements.episode_number.value = editRow.dataset.episodeNumber || 1
    episodeForm.elements.video_url.value = editRow.dataset.video || ''
    episodeForm.elements.sort_order.value = editRow.dataset.sort || 0
    updateUploadStatus(document.getElementById('episodeSaveStatus'), document.getElementById('episodeUploadProgress'), '', 'idle')
    episodeModal.hidden = false
  })
  filterVideoList()
}

async function saveEpisodeBatch(files) {
  const status = document.getElementById('episodeSaveStatus')
  const progress = document.getElementById('episodeUploadProgress')
  const button = episodeForm.querySelector('button[type="submit"]')
  let contentId = episodeContentSelect.value
  const videoUrl = String(episodeForm.elements.video_url.value || '').trim()
  const oversizedFile = files.find(file => file.size > 5 * 1024 ** 3)
  if (oversizedFile) {
    updateUploadStatus(status, progress, `Xatolik: ${oversizedFile.name} fayli 5 GB dan oshmasligi kerak.`, 'error')
    return
  }
  if (videoUrl) {
    updateUploadStatus(status, progress, 'Bir nechta qism qo‘shishda video URL emas, video fayllarni tanlang.', 'error')
    return
  }

  const selectionWasDisabled = episodeContentSelect.disabled
  episodeContentSelect.disabled = true
  button.disabled = true
  let entries = []
  let completed = 0
  let syncQueued = 0
  let processingPendingCount = 0
  let currentFileName = ''
  try {
    const selectedContent = await refreshEpisodeContentSelection()
    contentId = String(selectedContent.id)
    const {buildEpisodeBatch} = await import('/static/js/episode-bulk-upload.js?v=episode-bulk-1')
    const {uploadVideoWithFallback} = await import('/static/js/video-upload.js?v=bunny-failover-3')
    entries = buildEpisodeBatch(files, {
      season: Number(episodeForm.elements.season.value) || 1,
      firstEpisode: Number(episodeForm.elements.episode_number.value) || 1,
      sortOrder: Number(episodeForm.elements.sort_order.value) || 0
    })
    const contentType = episodeContentSelect.selectedOptions[0]?.dataset.type
    const uploadLabel = contentType === 'anime' ? 'Anime qismi' : 'Qism'

    for (const [index, entry] of entries.entries()) {
      currentFileName = entry.file.name
      const updateBatchProgress = (percent, message) => {
        const totalPercent = Math.min(99, Math.round(((index + percent / 100) / entries.length) * 100))
        updateUploadStatus(
          status,
          progress,
          `${uploadLabel} ${index + 1}/${entries.length}: ${message}`,
          'loading',
          totalPercent
        )
      }
      const data = new FormData()
      data.set('content_id', contentId)
      data.set('content_type', selectedContent?.type || episodeContentSelect.selectedOptions[0]?.dataset.type || '')
      data.set('content_title', selectedContent?.title || '')
      data.set('title', entry.title)
      data.set('season', entry.season)
      data.set('episode_number', entry.episodeNumber)
      data.set('sort_order', entry.sortOrder)

      let uploadResult
      let uploadFallbackError = ''
      try {
        uploadResult = await uploadVideoWithFallback(
          entry.file,
          entry.title,
          percent => updateBatchProgress(percent, `"${entry.file.name}" yuklanmoqda: ${percent}%`),
          percent => updateBatchProgress(percent, `"${entry.file.name}" yuklanmoqda: ${percent}%`),
          reason => updateBatchProgress(0, `"${entry.file.name}" Bunny’da xato. R2’ga zaxira yuklanmoqda...`),
          (percent, error) => {
            if (error) {
              updateBatchProgress(percent, `"${entry.file.name}" qayta ishlashda xato: ${error.message}`)
            }
          },
          {
            waitForProcessing: true,
            preferR2: false
          }
        )
        data.set('video_url', uploadResult.videoUrl)
        if (uploadResult.bunnyVideoId) {
          data.set('bunny_video_id', uploadResult.bunnyVideoId)
        }
      } catch (error) {
        if (error.noServerFallback) throw error
        if (error.status === 401 || error.status === 403) throw error
        uploadFallbackError = error.message || 'Video yuklanmadi.'
        updateBatchProgress(0, `"${entry.file.name}" serverga qayta yuklanmoqda...`)
        data.set('video_file', entry.file)
        data.set('video_url', '')
      }

      const xhr = await postAdminFormWithProgress('/admin/episode', data, percent => {
        updateBatchProgress(percent, `Qism ma’lumotlari saqlanmoqda: ${percent}%`)
      })
      const result = readAdminXhrJsonResponse(xhr)
      if (!result.ok) throw new Error(result.error || 'Qism ma’lumotlari saqlanmadi.')
      completed += 1
      if (result.sync) syncQueued += 1
      if (uploadResult?.processingPending) processingPendingCount += 1
      addSavedEpisodeRow({
        id: result.episode?.id || result.id,
        contentId,
        contentType,
        title: result.episode?.title || entry.title,
        season: result.episode?.season || entry.season,
        episodeNumber: result.episode?.episode_number || entry.episodeNumber,
        sortOrder: result.episode?.sort_order || entry.sortOrder,
        videoUrl: result.episode?.video_url || uploadResult?.videoUrl || ''
      })
      const providerFallback = uploadFallbackError || uploadResult?.fallbackError
      updateBatchProgress(
        100,
        providerFallback
          ? `"${entry.file.name}" Bunny ishlamagani uchun R2’ga saqlandi.`
          : uploadResult?.processingPending
            ? `"${entry.file.name}" Bunny’ga yuklandi, tayyorligi tekshirilmay qoldi; qism saqlandi.`
          : `"${entry.file.name}" saqlandi.`
      )
    }

    sessionStorage.setItem(lastCreatedContentKey, JSON.stringify({
      id: contentId,
      type: episodeContentSelect.selectedOptions[0]?.dataset.type
    }))
    updateUploadStatus(
      status,
      progress,
      `${completed} ta qism saqlandi. Keyingi qism: ${entries[entries.length - 1].episodeNumber + 1}.${syncQueued ? ` ${syncQueued} tasi Bunny’ga navbatga qo‘yildi.` : ''}${processingPendingCount ? ` ${processingPendingCount} ta video tayyorligi tekshirilmay qoldi.` : ''}`,
      'success'
    )
    prepareNextEpisodeUpload(entries[entries.length - 1].episodeNumber + 1)
    episodeModal.hidden = true
    episodeForm.reset()
    document.body.style.overflow = ''
    scheduleAdminCatalogReload(350)
    button.disabled = false
    episodeContentSelect.disabled = selectionWasDisabled
  } catch (error) {
    const reason = error.message || 'Yuklash yoki saqlashda xatolik.'
    const partialMessage = completed
      ? `${completed}/${entries.length} ta qism saqlandi. "${currentFileName}" faylida to‘xtadi; qolgan fayllar saqlanmadi. `
      : ''
    updateUploadStatus(status, progress, `Xatolik: ${partialMessage}${reason}`, 'error')
    button.disabled = false
    episodeContentSelect.disabled = selectionWasDisabled
  }
}

episodeForm?.addEventListener('submit', async event => {
  event.preventDefault()
  const videoFiles = Array.from(episodeForm.elements.video_file.files)
  if (videoFiles.length > 1) {
    await saveEpisodeBatch(videoFiles)
    return
  }
  const data = new FormData(episodeForm)
  const videoFile = episodeForm.elements.video_file.files[0]
  const isAnimeEpisode = episodeContentSelect.selectedOptions[0]?.dataset.type === 'anime'
  const uploadLabel = isAnimeEpisode ? 'Anime videosi va qism ma’lumotlari' : 'Video va qism ma’lumotlari'
  const status = document.getElementById('episodeSaveStatus')
  const progress = document.getElementById('episodeUploadProgress')
  if (videoFile && videoFile.size > 5 * 1024 ** 3) {
    updateUploadStatus(status, progress, 'Xatolik: Video fayli 5 GB dan oshmasligi kerak.', 'error')
    return
  }
  data.set('season', Number(data.get('season')))
  data.set('episode_number', Number(data.get('episode_number')))
  data.set('sort_order', Number(data.get('sort_order')))
  const button = episodeForm.querySelector('button[type="submit"]')
  const selectionWasDisabled = episodeContentSelect.disabled
  episodeContentSelect.disabled = true
  button.disabled = true
  updateUploadStatus(
    status,
    progress,
    videoFile ? `${uploadLabel} yuklanmoqda...` : 'Qism ma’lumotlari saqlanmoqda...',
    'loading'
  )
  let videoUploadResult = null
  let videoProviderFallbackError = ''
  let saveComplete = false
  try {
    const refreshedContent = await refreshEpisodeContentSelection()
    data.set('content_id', String(refreshedContent.id))
    data.set('content_type', String(refreshedContent.type || ''))
    data.set('content_title', String(refreshedContent.title || ''))
    if (videoFile) {
      const {uploadVideoWithFallback} =
        await import('/static/js/video-upload.js?v=bunny-failover-3')
      const videoTitle = String(data.get('title') || '').trim()
      updateUploadStatus(status, progress, 'Bunny’ga video yuklanmoqda: 0%', 'loading', 0)
      try {
        videoUploadResult = await uploadVideoWithFallback(
          videoFile,
          videoTitle,
          percent => updateUploadStatus(
            status,
            progress,
            `"${videoFile.name}" yuklanmoqda: ${percent}%`,
            'loading',
            percent
          ),
          percent => updateUploadStatus(
            status,
            progress,
            `"${videoFile.name}" yuklanmoqda: ${percent}%`,
            'loading',
            percent
          ),
          reason => updateUploadStatus(
            status,
            progress,
            `"${videoFile.name}" Bunny’da xato. R2’ga zaxira yuklanmoqda...`,
            'loading',
            0
          ),
          (percent, error) => {
            if (error) {
              updateUploadStatus(
                status,
                progress,
                `"${videoFile.name}" qayta ishlashda xato: ${error.message}`,
                'error'
              )
            } else if (!saveComplete) {
              updateUploadStatus(
                status,
                progress,
                saveComplete
                  ? `Qism saqlandi. "${videoFile.name}" qayta ishlanmoqda: ${percent}%.`
                  : `"${videoFile.name}" tayyorlanmoqda: ${percent}%. Qism ma’lumotlari birga saqlanmoqda...`,
                saveComplete ? 'success' : 'loading',
                percent
              )
            }
          },
          {
            waitForProcessing: true,
            preferR2: false
          }
        )
        data.set('video_url', videoUploadResult.videoUrl)
        if (videoUploadResult.bunnyVideoId) {
          data.set('bunny_video_id', videoUploadResult.bunnyVideoId)
        } else {
          data.delete('bunny_video_id')
        }
        data.delete('backup_video_token')
        data.delete('video_file')
      } catch (providerError) {
        if (providerError.noServerFallback) throw providerError
        if (providerError.status === 401 || providerError.status === 403) throw providerError
        videoProviderFallbackError = providerError.message || 'Video yuklanmadi.'
        videoUploadResult = {provider: 'Server', fallbackError: videoProviderFallbackError}
        data.delete('server_media_fallback')
        data.set('video_file', videoFile)
        data.set('video_url', '')
        data.delete('backup_video_token')
        updateUploadStatus(
          status,
          progress,
          `"${videoFile.name}" serverga qayta yuklanmoqda...`,
          'loading',
          0
        )
      }
      updateUploadStatus(
        status,
        progress,
        videoUploadResult.provider === 'Server'
          ? 'Video ilova serveriga yuborilmoqda. Qism ma’lumotlari saqlanmoqda...'
          : videoUploadResult.provider === 'Bunny'
            ? `"${videoFile.name}" Bunny’da tayyor. Qism ma’lumotlari saqlanmoqda...`
            : `"${videoFile.name}" yuklandi. Qism ma’lumotlari saqlanmoqda...`,
        'loading',
        videoUploadResult.provider === 'Server' ? 0 : 100
      )
    }
    const xhr = await postAdminFormWithProgress('/admin/episode', data, percent => {
      updateUploadStatus(
        status,
        progress,
        percent < 100
          ? `${uploadLabel} yuklanmoqda: ${percent}%`
          : 'Fayl yuborildi. Serverda saqlanmoqda...',
        'loading',
        percent
      )
    })
    const result = readAdminXhrJsonResponse(xhr)
    saveComplete = true
    const nextEpisodeNumber = Number(data.get('episode_number')) + 1
    const successMessage = result.sync
      ? `"${videoFile?.name || 'Video'}" R2’da saqlandi va Bunny’ga navbatga qo‘yildi.`
      : videoUploadResult?.fallbackError
        ? `Bunny ishlamadi; "${videoFile?.name || 'Video'}" R2’ga yuklandi va qism saqlandi.`
        : videoUploadResult?.processingPending
          ? `"${videoFile.name}" Bunny’ga yuklandi, tayyorligi tekshirilmay qoldi; qism saqlandi.`
          : videoUploadResult?.provider === 'Server'
            ? `"${videoFile?.name || 'Video'}" server orqali saqlandi.`
            : videoUploadResult?.provider === 'Bunny'
              ? `"${videoFile.name}" Bunny’da tayyor va qism saqlandi.`
              : videoFile
                ? `"${videoFile.name}" yuklandi va qism saqlandi.`
                : 'Qism muvaffaqiyatli saqlandi.'
    updateUploadStatus(
      status,
      progress,
      `${successMessage} Keyingi qism: ${nextEpisodeNumber}.`,
      'success'
    )
    const selectedContent = episodeContentSelect.selectedOptions[0]
    if (selectedContent?.value) {
      sessionStorage.setItem(lastCreatedContentKey, JSON.stringify({
        id: selectedContent.value,
        type: selectedContent.dataset.type
      }))
      addSavedEpisodeRow({
        id: result.episode?.id || result.id,
        contentId: selectedContent.value,
        contentType: selectedContent.dataset.type,
        title: result.episode?.title || String(data.get('title') || '').trim(),
        season: result.episode?.season || Number(data.get('season')) || 1,
        episodeNumber: result.episode?.episode_number || Number(data.get('episode_number')) || 1,
        sortOrder: result.episode?.sort_order || Number(data.get('sort_order')) || 0,
        videoUrl: result.episode?.video_url || videoUploadResult?.videoUrl || ''
      })
    }
    episodeModal.hidden = true
    episodeForm.reset()
    document.body.style.overflow = ''
    scheduleAdminCatalogReload(350)
    button.disabled = false
    episodeContentSelect.disabled = selectionWasDisabled
  } catch (error) {
    const saveError = error.message || 'Qism saqlanmadi.'
    updateUploadStatus(
      status,
      progress,
      videoProviderFallbackError
        ? `Bevosita yuklash xatosi: ${videoProviderFallbackError}. Server orqali saqlash ham muvaffaqiyatsiz: ${saveError}`
        : `Xatolik: ${saveError}`,
      'error'
    )
    button.disabled = false
    episodeContentSelect.disabled = selectionWasDisabled
  }
})
