async function fetchWithTimeout(resource, options = {}, timeoutMs = 15_000) {
  const controller = new AbortController()
  const timeout = window.setTimeout(() => controller.abort(), timeoutMs)
  try {
    return await fetch(resource, {...options, signal: controller.signal})
  } finally {
    window.clearTimeout(timeout)
  }
}

let appVersionChanged = false
try {
  const appScript = document.querySelector('script[src*="/static/img/app.js"]')
  const appVersion = appScript ? new URL(appScript.src).searchParams.get('v') : ''
  const previousAppVersion = window.sessionStorage.getItem('kinoon-app-version') || ''
  appVersionChanged = Boolean(previousAppVersion && appVersion && previousAppVersion !== appVersion)
  if (appVersion) window.sessionStorage.setItem('kinoon-app-version', appVersion)
} catch (error) {
  console.error('Ilova versiyasini saqlab bo‘lmadi.', error)
}

let hlsLibraryPromise = null

function loadHlsLibrary() {
  if (window.Hls) return Promise.resolve(window.Hls)
  if (hlsLibraryPromise) return hlsLibraryPromise
  hlsLibraryPromise = new Promise((resolve, reject) => {
    const script = document.createElement('script')
    script.src = 'https://cdn.jsdelivr.net/npm/hls.js@1.5.20/dist/hls.min.js'
    script.async = true
    script.onload = () => {
      if (window.Hls) resolve(window.Hls)
      else {
        hlsLibraryPromise = null
        reject(new Error('HLS kutubxonasi ishga tushmadi.'))
      }
    }
    script.onerror = () => {
      hlsLibraryPromise = null
      reject(new Error('HLS kutubxonasini yuklab bo‘lmadi.'))
    }
    document.head.appendChild(script)
  })
  return hlsLibraryPromise
}

function supportsNativeHls(video) {
  return Boolean(video.canPlayType('application/vnd.apple.mpegurl'))
}

const authModal = document.getElementById('authModal')
let viewerAge = null
const desktopSidebar = document.querySelector('.desktop-sidebar')

if (desktopSidebar) {
  desktopSidebar.addEventListener('wheel', event => {
    if (window.innerWidth < 768 || event.deltaY === 0) return
    event.preventDefault()
    window.scrollBy({
      top: event.deltaY,
      left: 0,
      behavior: 'auto'
    })
  }, { passive: false })
}

try {
  const storedViewerAge = window.sessionStorage.getItem('kinoon-viewer-age')
  if (storedViewerAge !== null && /^\d+$/.test(storedViewerAge)) {
    const parsedViewerAge = Number(storedViewerAge)
    if (parsedViewerAge <= 120) viewerAge = parsedViewerAge
  }
} catch (error) {
  console.error('Yosh filtrini saqlangan qiymatdan o‘qib bo‘lmadi.', error)
}

function isContentAllowedForAge(minAge) {
  return viewerAge === null || (Number(minAge) || 0) <= viewerAge
}

function filterContentByViewerAge(items) {
  return items.filter(item => isContentAllowedForAge(item.min_age))
}

function applyContentAge(element, minAge) {
  element.dataset.minAge = String(Number(minAge) || 0)
  element.classList.toggle('age-hidden', !isContentAllowedForAge(element.dataset.minAge))
}

function applyStoredAgeFilter(root = document) {
  root.querySelectorAll('[data-min-age]').forEach(element => {
    element.classList.toggle('age-hidden', !isContentAllowedForAge(element.dataset.minAge))
  })
}

const introScreen = document.getElementById('introScreen')
if (introScreen) {
  let introDismissed = false
  let introTimer
  const dismissIntro = () => {
    if (introDismissed) return
    introDismissed = true
    window.clearTimeout(introTimer)
    introScreen.classList.add('is-exiting')
    window.setTimeout(() => introScreen.remove(), 180)
  }
  const prefersReducedMotion = window.matchMedia('(prefers-reduced-motion: reduce)').matches
  let hasSeenIntro = false
  try {
    hasSeenIntro = window.sessionStorage.getItem('kinoon-intro-seen') === '1'
  } catch (_) {}
  if (!hasSeenIntro) {
    try {
      window.sessionStorage.setItem('kinoon-intro-seen', '1')
    } catch (_) {}
  }
  introTimer = window.setTimeout(
    dismissIntro,
    hasSeenIntro ? 0 : (prefersReducedMotion ? 120 : 350)
  )
  document.getElementById('skipIntro')?.addEventListener('click', dismissIntro)
  introScreen.addEventListener('keydown', event => {
    if (event.key === 'Escape') dismissIntro()
  })
}
const authChoose = document.getElementById('authChoose')
const profileToggle = document.getElementById('profileToggle')
const isAuthenticated = profileToggle.dataset.authenticated === 'true'
const authSubtitle = document.querySelector('#authChoose .auth-subtitle')
const defaultAuthSubtitle = authSubtitle.textContent
const idLoginStep = document.getElementById('idLoginStep')
const accountSetupStep = document.getElementById('accountSetupStep')
const accountRegisterStep = document.getElementById('accountRegisterStep')
let registrationPromptShown = false
let anonymousPlaybackStartedAt = 0
let anonymousPlaybackQualified = false
const playbackResumeStorageKey = 'kinoon-playback-resume-v1'
let activePlaybackMode = ''
let activePlaybackUsesEmbed = false
let lastPlaybackResumeSavedAt = 0
const defaultPageTitle = 'KINOON — Kino va seriallar'

function setVideoPageTitle(title) {
  const normalizedTitle = String(title || '').trim()
  document.title = normalizedTitle || defaultPageTitle
  const playerTitle = document.getElementById('playerTitle')
  if (playerTitle) playerTitle.textContent = normalizedTitle || 'Film'
  const overlayTitle = document.getElementById('videoOverlayTitle')
  if (overlayTitle) overlayTitle.textContent = normalizedTitle || 'Film'
}

function resetVideoPageTitle() {
  document.title = defaultPageTitle
  const playerTitle = document.getElementById('playerTitle')
  if (playerTitle) playerTitle.textContent = 'Film'
  const overlayTitle = document.getElementById('videoOverlayTitle')
  if (overlayTitle) overlayTitle.textContent = ''
  const overlayDescription = document.getElementById('videoOverlayDescription')
  if (overlayDescription) overlayDescription.textContent = ''
}

function clearPlaybackResume() {
  activePlaybackMode = ''
  activePlaybackUsesEmbed = false
  lastPlaybackResumeSavedAt = 0
  try {
    window.localStorage.removeItem(playbackResumeStorageKey)
  } catch (error) {
    console.error('Video davom ettirish holatini o‘chirib bo‘lmadi.', error)
  }
}

function readPlaybackResume(contentId) {
  try {
    const saved = window.localStorage.getItem(playbackResumeStorageKey)
    if (!saved) return null
    const state = JSON.parse(saved)
    const savedAt = Number(state.savedAt)
    const currentTime = Number(state.currentTime)
    if (
      String(state.contentId) !== String(contentId) ||
      !['detail', 'watch'].includes(state.mode) ||
      !state.videoId ||
      !Number.isFinite(currentTime) ||
      currentTime < 0 ||
      !Number.isFinite(savedAt) ||
      savedAt > Date.now() ||
      Date.now() - savedAt > 30 * 24 * 60 * 60 * 1000
    ) return null
    return {...state, currentTime}
  } catch (error) {
    console.error('Video davom ettirish holatini o‘qib bo‘lmadi.', error)
    return null
  }
}

function savePlaybackResume(mode, video, force = false, currentTimeOverride = null) {
  if (
    activePlaybackMode !== mode ||
    (activePlaybackUsesEmbed && currentTimeOverride === null) ||
    !window.currentContentId ||
    !window.currentVideoId
  ) return
  const now = Date.now()
  if (!force && now - lastPlaybackResumeSavedAt < 5000) return
  const currentTime = currentTimeOverride === null
    ? Number(video?.currentTime) || 0
    : Number(currentTimeOverride) || 0
  try {
    window.localStorage.setItem(playbackResumeStorageKey, JSON.stringify({
      contentId: String(window.currentContentId),
      videoId: String(window.currentVideoId),
      mode,
      currentTime,
      savedAt: now
    }))
    lastPlaybackResumeSavedAt = now
  } catch (error) {
    console.error('Video davom ettirish holatini saqlab bo‘lmadi.', error)
  }
}

function restorePlaybackTime(video, currentTime) {
  const time = Number(currentTime)
  if (!Number.isFinite(time) || time <= 0) return
  video.addEventListener('loadedmetadata', () => {
    if (Number.isFinite(video.duration) && time >= video.duration) return
    try {
      video.currentTime = time
    } catch (error) {
      console.error('Video vaqtini tiklab bo‘lmadi.', error)
    }
  }, {once: true})
}

function showStep(step) {
  authChoose.hidden = step !== 'choose'
  if (idLoginStep) idLoginStep.hidden = step !== 'id-login'
  if (accountSetupStep) accountSetupStep.hidden = step !== 'account-setup'
  if (accountRegisterStep) accountRegisterStep.hidden = step !== 'account-register'
}

function openAuthModal(afterWatch = false) {
  showStep('choose')
  authSubtitle.textContent = afterWatch
    ? 'Ko‘rganlaringizni saqlash uchun bepul ro‘yxatdan o‘ting.'
    : defaultAuthSubtitle
  authModal.hidden = false
}

document.getElementById('closeAuthModal')?.addEventListener('click', () => {
  authModal.hidden = true
  document.body.style.overflow = ''
  schedulePendingPublicCatalogReloadCheck()
})
document.querySelectorAll('[data-reaction]').forEach(button => {
  button.addEventListener('click', () => toggleVideoReaction(button.dataset.reaction))
})
document.getElementById('detailGood')?.addEventListener('click', () => toggleVideoReaction('good'))
document.getElementById('detailBad')?.addEventListener('click', () => toggleVideoReaction('bad'))
document.querySelectorAll('[data-auth]').forEach(button => {
  button.addEventListener('click', () => {
    const provider = button.dataset.auth === 'icloud' ? 'apple' : button.dataset.auth
    location.href = `/auth/${provider}`
  })
})

document.querySelectorAll('[data-back]').forEach(button => {
  button.addEventListener('click', () => showStep(button.dataset.back))
})

const accountCreatedModal = document.getElementById('accountCreatedModal')
const accountCreatedId = document.getElementById('accountCreatedId')

function showAccountCreated(publicId) {
  if (!accountCreatedModal || !accountCreatedId) {
    window.alert(`Hisob yaratildi. ID raqamingiz: ${publicId}\nID va parolingizni saqlab qo‘ying.`)
    location.reload()
    return
  }
  const digits = String(publicId || '').replace(/\D/g, '').slice(0, 7).padEnd(7, '·')
  accountCreatedId.replaceChildren()
  Array.from(digits).forEach((digit, index) => {
    const box = document.createElement('span')
    box.textContent = digit
    box.style.setProperty('--digit-delay', `${0.28 + index * 0.055}s`)
    accountCreatedId.appendChild(box)
  })
  document.getElementById('createdFirstName').value = ''
  document.getElementById('createdLastName').value = ''
  document.getElementById('createdProfileStatus').textContent = ''
  accountCreatedModal.hidden = false
  requestAnimationFrame(() => accountCreatedModal.classList.add('is-open'))
  authModal.hidden = true
  document.body.style.overflow = 'hidden'
  window.setTimeout(() => document.getElementById('createdFirstName')?.focus(), 250)
}

async function copyCreatedAccountId() {
  const publicId = Array.from(accountCreatedId?.children || [])
    .map(box => box.textContent)
    .join('')
  try {
    await navigator.clipboard.writeText(publicId)
    document.getElementById('copyCreatedId').textContent = 'Nusxa olindi'
  } catch (error) {
    const input = document.createElement('textarea')
    input.value = publicId
    input.style.position = 'fixed'
    input.style.opacity = '0'
    document.body.appendChild(input)
    input.select()
    document.execCommand('copy')
    input.remove()
    document.getElementById('copyCreatedId').textContent = 'Nusxa olindi'
  }
  window.setTimeout(() => {
    const button = document.getElementById('copyCreatedId')
    if (button) button.textContent = 'Nusxa olish'
  }, 1800)
}

document.getElementById('copyCreatedId')?.addEventListener('click', copyCreatedAccountId)
document.getElementById('saveCreatedProfile')?.addEventListener('click', async event => {
  const firstName = document.getElementById('createdFirstName').value.trim()
  const lastName = document.getElementById('createdLastName').value.trim()
  const button = event.currentTarget
  const status = document.getElementById('createdProfileStatus')
  if (!firstName || !lastName) {
    status.textContent = 'Ism va familiyani kiriting.'
    return
  }
  button.disabled = true
  status.textContent = 'Saqlanmoqda...'
  try {
    const response = await fetch('/api/profile/update', {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({first_name: firstName, last_name: lastName})
    })
    const data = await response.json()
    if (!response.ok || !data.ok) {
      throw new Error(data.error || 'Ism va familiyani saqlab bo‘lmadi.')
    }
    updateAccountProfile({...currentAccountProfile, display_name: data.display_name})
    status.textContent = 'Ism va familiya saqlandi.'
    showSuccessToast('Profil saqlandi')
  } catch (error) {
    status.textContent = error.message || 'Ism va familiyani saqlab bo‘lmadi.'
  } finally {
    button.disabled = false
  }
})
document.getElementById('closeCreatedModal')?.addEventListener('click', () => {
  accountCreatedModal.classList.remove('is-open')
  window.setTimeout(() => {
    accountCreatedModal.hidden = true
    document.body.style.overflow = ''
    location.reload()
  }, 220)
})
accountCreatedModal?.addEventListener('keydown', event => {
  if (event.key === 'Escape') document.getElementById('closeCreatedModal')?.click()
})

document.getElementById('idLoginChoice')?.addEventListener('click', () => showStep('id-login'))
document.getElementById('idRegisterChoice')?.addEventListener('click', () => showStep('account-register'))
document.getElementById('registerFromWelcome')?.addEventListener('click', () => showStep('account-register'))

document.getElementById('loginWithId')?.addEventListener('click', async () => {
  const publicId = document.getElementById('accountId').value.replace(/\D/g, '').slice(0, 7)
  const password = document.getElementById('accountPassword').value
  const response = await fetch('/api/auth/account/login', {
    method: 'POST',
    headers: {'Content-Type': 'application/json'},
    body: JSON.stringify({public_id: publicId, password})
  })
  const data = await response.json()
  if (!response.ok) {
    if (response.status === 404 && data.registered === false) {
      showStep('account-register')
      return
    }
    alert(data.error)
    return
  }
  authModal.hidden = true
  location.reload()
})

document.getElementById('setupAccount')?.addEventListener('click', async () => {
  const password = document.getElementById('setupPassword').value
  const response = await fetch('/api/auth/account/setup', {
    method: 'POST',
    headers: {'Content-Type': 'application/json'},
    body: JSON.stringify({password})
  })
  const data = await response.json()
  if (!response.ok) {
    alert(data.error)
    return
  }
  showAccountCreated(data.public_id)
})

document.getElementById('createIdAccount')?.addEventListener('click', async () => {
  const password = document.getElementById('registerPassword').value
  try {
    const response = await fetch('/api/auth/account/register', {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({password})
    })
    const data = await response.json()
    if (!response.ok) {
      showErrorToast(data.error || 'Hisob yaratilmadi. Qaytadan urinib ko‘ring.')
      return
    }
    showAccountCreated(data.public_id)
  } catch (error) {
    console.error('ID orqali hisob yaratilmadi.', error)
    showErrorToast('Serverga ulanib bo‘lmadi. Internet ulanishini tekshirib qayta urinib ko‘ring.')
  }
})

const authError = authModal.dataset.authError
if (authError) {
  const messages = {
    google_not_configured: 'Google OAuth sozlanmagan. Server sozlamalarini tekshiring.',
    apple_not_configured: 'Apple Sign in sozlanmagan. Server sozlamalarini tekshiring.',
    oauth_state_invalid: 'Kirish so‘rovi eskirgan. Qaytadan urinib ko‘ring.',
    provider_cancelled: 'Tasdiqlash bekor qilindi.',
    provider_auth_failed: 'Provider hisobini tasdiqlash amalga oshmadi. Qayta urinib ko‘ring.'
  }
  alert(messages[authError] || 'Kirishda xatolik yuz berdi.')
  openAuthModal()
}

const profilePanel = document.getElementById('profilePanel')
const profileBackdrop = document.getElementById('profileBackdrop')
let profilePanelCloseTimer
let profilePreviousOverflow = ''
profilePanel.style.display = 'none'
function openProfilePanel() {
  window.clearTimeout(profilePanelCloseTimer)
  const isMobile = window.matchMedia('(max-width: 600px)').matches
  profilePreviousOverflow = document.body.style.overflow
  profilePanel.style.display = isMobile ? 'flex' : 'block'
  profileBackdrop.hidden = !isMobile
  if (isMobile) {
    document.body.style.overflow = 'hidden'
  }
  window.requestAnimationFrame(() => {
    profilePanel.classList.add('is-open')
    if (isMobile) profileBackdrop.classList.add('is-open')
  })
  profileToggle.setAttribute('aria-expanded', 'true')
}
function closeProfilePanel() {
  window.clearTimeout(profilePanelCloseTimer)
  const wasOpen = profilePanel.classList.contains('is-open')
  profilePanel.classList.remove('is-open')
  profileBackdrop.classList.remove('is-open')
  profileToggle.setAttribute('aria-expanded', 'false')
  if (wasOpen) document.body.style.overflow = profilePreviousOverflow
  const delay = window.matchMedia('(prefers-reduced-motion: reduce)').matches ? 0 : 360
  profilePanelCloseTimer = window.setTimeout(() => {
    if (profilePanel.classList.contains('is-open')) return
    profilePanel.style.display = 'none'
    profileBackdrop.hidden = true
  }, delay)
}
profileBackdrop.addEventListener('click', closeProfilePanel)
function showSuccessToast(message) {
  const old = document.getElementById('successToast')
  if (old) old.remove()
  const toast = document.createElement('div')
  toast.id = 'successToast'
  toast.className = 'success-toast'
  toast.textContent = message
  document.body.appendChild(toast)
  window.setTimeout(() => toast.remove(), 3500)
}
function showErrorToast(message) {
  const toast = document.createElement('div')
  toast.className = 'error-toast'
  toast.textContent = message
  document.body.appendChild(toast)
  window.setTimeout(() => toast.remove(), 6000)
}
const pendingWatchHistoryKey = 'kinoon-pending-watch-history'
let pendingWatchHistorySync = null
let pendingWatchHistoryRetryTimer = null
let pendingWatchHistoryRetryDelay = 30000
function readPendingWatchHistory() {
  try {
    const stored = window.localStorage.getItem(pendingWatchHistoryKey)
    if (!stored) return []
    const entries = JSON.parse(stored)
    return Array.isArray(entries) ? entries.filter(entry =>
      entry && typeof entry === 'object' &&
      typeof entry.content_id === 'string' && entry.content_id.trim()
    ).slice(0, 100) : []
  } catch (error) {
    console.warn('Qurilmadagi ko‘rishlar tarixini o‘qib bo‘lmadi.', error)
    return []
  }
}

function savePendingWatchHistory(entry) {
  try {
    const entries = readPendingWatchHistory()
    entries.unshift(entry)
    window.localStorage.setItem(pendingWatchHistoryKey, JSON.stringify(entries.slice(0, 100)))
    return true
  } catch (error) {
    console.warn('Ko‘rishlar tarixini qurilmada vaqtincha saqlab bo‘lmadi.', error)
    return false
  }
}

async function recordContentView(contentId = '') {
  const entry = {
    content_id: String(contentId || ''),
    viewed_at: new Date().toISOString()
  }
  const savedBeforeRequest = !isAuthenticated && savePendingWatchHistory(entry)
  if (!navigator.onLine) {
    if (isAuthenticated) savePendingWatchHistory(entry)
    return
  }

  try {
    const response = await fetch('/api/view', {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify(entry)
    })
    const data = await response.json()
    if (!response.ok || !data.ok) throw new Error(data.error || 'Ko‘rish tarixini saqlab bo‘lmadi.')
  } catch {
    const savedLocally = isAuthenticated
      ? savePendingWatchHistory(entry)
      : savedBeforeRequest
    if (savedLocally && isAuthenticated && navigator.onLine) {
      syncPendingWatchHistoryInBackground()
    }
  }
}

function syncPendingWatchHistory() {
  if (!isAuthenticated || !navigator.onLine) return Promise.resolve()
  if (pendingWatchHistorySync) return pendingWatchHistorySync

  pendingWatchHistorySync = (async () => {
    const history = readPendingWatchHistory()
    if (!history.length) return
    const response = await fetch('/api/profile/sync-watch-history', {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({history})
    })
    const data = await response.json()
    if (!response.ok || !data.ok) {
      throw new Error(data.error || 'Ko‘rishlar tarixini sinxronlab bo‘lmadi.')
    }
    window.localStorage.removeItem(pendingWatchHistoryKey)
  })().finally(() => {
    pendingWatchHistorySync = null
  })
  return pendingWatchHistorySync
}

function syncPendingWatchHistoryInBackground() {
  if (!isAuthenticated || !navigator.onLine) return
  syncPendingWatchHistory().then(() => {
    if (pendingWatchHistoryRetryTimer) window.clearTimeout(pendingWatchHistoryRetryTimer)
    pendingWatchHistoryRetryTimer = null
    pendingWatchHistoryRetryDelay = 30000
  }).catch(error => {
    console.debug('Ko‘rishlar tarixi keyinroq qayta sinxronlanadi.', error)
    if (pendingWatchHistoryRetryTimer) return
    pendingWatchHistoryRetryTimer = window.setTimeout(() => {
      pendingWatchHistoryRetryTimer = null
      syncPendingWatchHistoryInBackground()
    }, pendingWatchHistoryRetryDelay)
    pendingWatchHistoryRetryDelay = Math.min(pendingWatchHistoryRetryDelay * 2, 300000)
  })
}

window.addEventListener('online', syncPendingWatchHistoryInBackground)
document.addEventListener('visibilitychange', () => {
  if (document.visibilityState === 'visible') syncPendingWatchHistoryInBackground()
})
syncPendingWatchHistoryInBackground()
let currentAccountProfile = {}
let profileAvatarObjectUrl = ''
function renderAccountAvatar(target, avatarUrl, displayName) {
  if (!target) return
  target.replaceChildren()
  if (avatarUrl) {
    const image = document.createElement('img')
    image.src = avatarUrl
    image.alt = ''
    image.referrerPolicy = 'no-referrer'
    target.appendChild(image)
    return
  }
  target.textContent = String(displayName || 'H')
    .trim().split(/\s+/).slice(0, 2).map(part => part[0] || '').join('').toLocaleUpperCase()
}

function updateAccountProfile(profile) {
  currentAccountProfile = {...currentAccountProfile, ...profile}
  const displayName = currentAccountProfile.display_name ||
    currentAccountProfile.public_id ||
    'Ism va familiyani kiriting'
  const avatar = currentAccountProfile.avatar || ''
  renderAccountAvatar(profileToggle, avatar, displayName)
  renderAccountAvatar(document.getElementById('profilePanelAvatar'), avatar, displayName)
  renderAccountAvatar(document.getElementById('accountSidebarAvatar'), avatar, displayName)
  renderAccountAvatar(document.getElementById('profileAvatarPreview'), avatar, displayName)
  document.querySelectorAll('.profile-head div:last-child b').forEach(element => {
    element.textContent = displayName
  })
  const publicId = currentAccountProfile.public_id || ''
  const provider = currentAccountProfile.provider || 'ID'
  const profileAccount = document.getElementById('profileAccount')
  const settingsPublicId = document.getElementById('settingsPublicId')
  const settingsProvider = document.getElementById('settingsProvider')
  const sidebarName = document.getElementById('accountSidebarName')
  const securityProvider = document.getElementById('securityProvider')
  if (profileAccount) profileAccount.textContent = publicId ? `ID: ${publicId}` : 'ID: yaratilmagan'
  if (settingsPublicId) settingsPublicId.textContent = publicId || '—'
  if (settingsProvider) settingsProvider.textContent = provider
  if (securityProvider) securityProvider.textContent = provider
  if (sidebarName) sidebarName.textContent = displayName
  profileToggle.setAttribute('aria-label', `Profil: ${displayName}`)
}

async function refreshProfileAccount() {
  if (!isAuthenticated) return
  try {
    const data = await fetch('/api/subscription').then(response => response.json())
    if (!data.ok) return
    updateAccountProfile(data)
    if (!String(data.display_name || '').trim() && !registrationPromptShown) {
      registrationPromptShown = true
      window.setTimeout(() => {
        const modal = document.getElementById('accountModal')
        if (modal?.hidden) openAccountModal('settings')
      }, 0)
    }
  } catch (_) {}
}
refreshProfileAccount()
async function openAccountModal(tab = 'favorites') {
  const modal = document.getElementById('accountModal')
  if (!modal) return
  closeProfilePanel()
  modal.hidden = false
  document.body.style.overflow = 'hidden'
  document.querySelectorAll('[data-account-tab]').forEach(button => {
    const active = button.dataset.accountTab === tab
    button.classList.toggle('active', active)
    if (active) button.setAttribute('aria-current', 'page')
    else button.removeAttribute('aria-current')
  })
  document.querySelectorAll('.account-tab').forEach(section => section.hidden = true)
  const tabIds = {
    favorites: 'favoritesTab',
    history: 'historyTab',
    password: 'passwordTab',
    security: 'securityTab',
    settings: 'settingsTab'
  }
  const tabId = tabIds[tab] || tabIds.settings
  document.getElementById(tabId).hidden = false
  const tabTitles = {
    favorites: 'Sevimlilar',
    history: 'Ko‘rishlar tarixi',
    password: 'Parol',
    security: 'Xavfsizlik',
    settings: 'Profil sozlamalari'
  }
  document.getElementById('accountModalTitle').textContent = tabTitles[tab] || tabTitles.settings
  try {
    await syncPendingWatchHistory().catch(error => {
      console.debug('Ko‘rishlar tarixi keyinroq qayta sinxronlanadi.', error)
    })
    const response = await fetch('/api/profile')
    const data = await response.json()
    if (!response.ok || !data.ok) throw new Error(data.error || 'Profil ma’lumotlarini yuklab bo‘lmadi.')
    updateAccountProfile(data.profile)
    const nameParts = String(data.profile.display_name || '').trim().split(/\s+/).filter(Boolean)
    document.getElementById('profileFirstNameInput').value = nameParts[0] || ''
    document.getElementById('profileLastNameInput').value = nameParts.slice(1).join(' ')
    const hasPassword = Boolean(data.profile.has_password)
    document.getElementById('currentPasswordField').hidden = !hasPassword
    document.getElementById('currentAccountPassword').required = hasPassword
    document.getElementById('changeAccountPassword').textContent =
      hasPassword ? 'Parolni yangilash' : 'Parolni o‘rnatish'
    document.getElementById('securityPasswordStatus').textContent =
      hasPassword ? 'Yoniq' : 'O‘rnatilmagan'
    renderAccountItems('favoritesGrid', data.favorites)
    renderAccountHistory('historyGrid', data.history)
    if (!document.getElementById('profileAvatarInput').files.length) {
      document.getElementById('profileAvatarFileName').textContent = data.profile.avatar
        ? 'Joriy profil rasmi'
        : 'Google rasm yoki ismning birinchi harfi ko‘rsatiladi'
    }
  } catch (error) {
    showErrorToast(error.message || 'Profil ma’lumotlarini yuklab bo‘lmadi.')
  }
}

function escapeHtml(value) {
  const element = document.createElement('div')
  element.textContent = String(value ?? '')
  return element.innerHTML
}

function renderAccountItems(gridId, items) {
  const grid = document.getElementById(gridId)
  if (!grid) return
  grid.innerHTML = items?.length ? items.map(item => `
    <button class="account-grid-item" type="button" data-content-id="${escapeHtml(item.id)}">
      ${item.poster ? `<img src="${escapeHtml(item.poster)}" alt="">` : '<div class="poster-placeholder"></div>'}
      <strong>${escapeHtml(item.title)}</strong><small>${escapeHtml(item.year || item.genre || '')}</small>
    </button>
  `).join('') : '<p>Hali ma’lumot yo‘q.</p>'
}

function renderAccountHistory(gridId, items) {
  const grid = document.getElementById(gridId)
  if (!grid) return
  grid.innerHTML = items?.length ? items.map(item => `
    <button class="account-grid-item" type="button" data-content-id="${escapeHtml(item.content_id || '')}">
      ${item.poster ? `<img src="${escapeHtml(item.poster)}" alt="">` : '<div class="poster-placeholder"></div>'}
      <strong>${escapeHtml(item.title || 'Kontent')}</strong>
      <small>${escapeHtml(item.viewed_at ? item.viewed_at.slice(0, 16).replace('T', ' ') : '')}</small>
    </button>
  `).join('') : '<p>Ko‘rishlar tarixi bo‘sh.</p>'
}

document.getElementById('openFavorites')?.addEventListener('click', () => openAccountModal('favorites'))
document.getElementById('openHistory')?.addEventListener('click', () => openAccountModal('history'))
document.getElementById('openAccountSettings')?.addEventListener('click', () => openAccountModal('settings'))
document.getElementById('openCopyrightInfo')?.addEventListener('click', async () => {
  await openAccountModal('settings')
  window.setTimeout(() => {
    document.getElementById('accountCopyrightSection')?.scrollIntoView({block: 'start', behavior: 'smooth'})
  }, 50)
})
document.getElementById('openProfileEdit')?.addEventListener('click', () => openAccountModal('settings'))
document.querySelectorAll('[data-account-tab]').forEach(button => {
  button.addEventListener('click', () => openAccountModal(button.dataset.accountTab))
})
document.getElementById('closeAccountModal')?.addEventListener('click', () => {
  document.getElementById('accountModal').hidden = true
  document.body.style.overflow = ''
})
document.getElementById('accountModal')?.addEventListener('click', event => {
  if (event.target === event.currentTarget) document.getElementById('closeAccountModal').click()
})

document.getElementById('saveProfileSettings')?.addEventListener('click', async () => {
  const firstName = document.getElementById('profileFirstNameInput').value.trim()
  const lastName = document.getElementById('profileLastNameInput').value.trim()
  const button = document.getElementById('saveProfileSettings')
  const status = document.getElementById('profileSettingsStatus')
  button.disabled = true
  status.textContent = 'Saqlanmoqda...'
  try {
    const profileResponse = await fetch('/api/profile/update', {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({first_name: firstName, last_name: lastName})
    })
    const profileData = await profileResponse.json()
    if (!profileResponse.ok || !profileData.ok) {
      throw new Error(profileData.error || 'Profilni saqlab bo‘lmadi.')
    }
    let avatar = currentAccountProfile.avatar || ''
    const avatarFile = document.getElementById('profileAvatarInput').files?.[0]
    if (avatarFile) {
      const form = new FormData()
      form.append('avatar', avatarFile)
      const avatarResponse = await fetch('/api/profile/avatar', {method: 'POST', body: form})
      const avatarData = await avatarResponse.json()
      if (!avatarResponse.ok || !avatarData.ok) {
        throw new Error(avatarData.error || 'Profil rasmini saqlab bo‘lmadi.')
      }
      avatar = avatarData.avatar
    }
    updateAccountProfile({...currentAccountProfile, display_name: profileData.display_name, avatar})
    document.getElementById('profileAvatarInput').value = ''
    document.getElementById('profileAvatarFileName').textContent = avatar
      ? 'Joriy profil rasmi'
      : 'Google rasm yoki ismning birinchi harfi ko‘rsatiladi'
    if (profileAvatarObjectUrl) URL.revokeObjectURL(profileAvatarObjectUrl)
    profileAvatarObjectUrl = ''
    status.textContent = 'Profil ma’lumotlari saqlandi.'
    showSuccessToast('Profil saqlandi')
  } catch (error) {
    status.textContent = error.message || 'Profilni saqlab bo‘lmadi.'
    showErrorToast(status.textContent)
  } finally {
    button.disabled = false
  }
})

document.getElementById('profileAvatarInput')?.addEventListener('change', event => {
  const file = event.currentTarget.files?.[0]
  if (!file) return
  if (profileAvatarObjectUrl) URL.revokeObjectURL(profileAvatarObjectUrl)
  profileAvatarObjectUrl = URL.createObjectURL(file)
  renderAccountAvatar(
    document.getElementById('profileAvatarPreview'),
    profileAvatarObjectUrl,
    document.getElementById('profileFirstNameInput').value
  )
  document.getElementById('profileAvatarFileName').textContent = file.name
})
document.getElementById('changeAccountPassword')?.addEventListener('click', async () => {
  const currentPasswordInput = document.getElementById('currentAccountPassword')
  const newPasswordInput = document.getElementById('newAccountPassword')
  const response = await fetch('/api/profile/password', {
    method: 'POST',
    headers: {'Content-Type': 'application/json'},
    body: JSON.stringify({
      current_password: currentPasswordInput.value,
      new_password: newPasswordInput.value
    })
  })
  const data = await response.json()
  if (!response.ok) {
    if (response.status === 401) currentPasswordInput.value = ''
    alert(data.error)
    return
  }
  currentPasswordInput.value = ''
  newPasswordInput.value = ''
  showSuccessToast(data.message || 'Parol muvaffaqiyatli yangilandi')
})

profileToggle.addEventListener('click', () => {
  if (!isAuthenticated) {
    openAuthModal()
    return
  }
  if (profilePanel.classList.contains('is-open')) closeProfilePanel()
  else openProfilePanel()
})
document.getElementById('closeProfile').addEventListener('click', () => {
  closeProfilePanel()
})
document.getElementById('logoutButton').addEventListener('click', async () => {
  await fetch('/api/logout', { method: 'POST' })
  location.reload()
})

const playerModal = document.getElementById('playerModal')
const playerPanel = playerModal.querySelector('.player-modal')
const siteFooter = document.querySelector('.site-footer')
const siteFooterHome = document.createComment('site-footer-home')
if (siteFooter?.parentNode) siteFooter.parentNode.insertBefore(siteFooterHome, siteFooter.nextSibling)
const siteFooterPositions = []

function moveFooterTo(target) {
  if (!siteFooter || !target || siteFooter.parentNode === target) return
  siteFooterPositions.push({parent: siteFooter.parentNode, next: siteFooter.nextSibling})
  target.appendChild(siteFooter)
}

function restoreSiteFooter() {
  if (!siteFooter || !siteFooterPositions.length) return
  const position = siteFooterPositions.pop()
  if (!position.parent) return
  const next = position.next?.parentNode === position.parent ? position.next : null
  position.parent.insertBefore(siteFooter, next)
}

let contentReturnHash = location.hash || '#home'
document.querySelectorAll('[data-player]').forEach(button => {
  button.addEventListener('click', () => openSelectedVideo(button))
})

let detailPlayback = null
let detailInlineHls = null
let detailHlsRequest = 0
let activeWatchContent = null
let watchEpisodeRequest = 0
let detailEpisodeRequest = 0
let watchSimilarActivePage = 0
let watchSimilarCarouselInitialized = false

function stopWatchEpisodesRefresh() {
  watchEpisodeRequest += 1
}

function stopDetailEpisodesRefresh() {
  detailEpisodeRequest += 1
}

function ensureWatchPlayerLayout() {
  const player = document.querySelector('.player-modal')
  const sidebar = document.getElementById('watchSidebar')
  if (!player || !sidebar) return

  const closeButton = document.getElementById('closePlayer')
  if (closeButton) {
    closeButton.hidden = false
    closeButton.classList.add('player-back-button')
    closeButton.textContent = '‹ Orqaga'
    player.querySelector('.player-topbar')?.prepend(closeButton)
  }
  document.getElementById('episodeSelect')?.remove()
  if (!document.getElementById('watchTelegramBanner')) {
    const banner = document.createElement('section')
    banner.id = 'watchTelegramBanner'
    banner.className = 'watch-telegram-banner'
    banner.hidden = true
    const copy = document.createElement('div')
    copy.className = 'watch-telegram-copy'
    const icon = document.createElement('span')
    icon.setAttribute('aria-hidden', 'true')
    icon.textContent = '➤'
    const text = document.createElement('div')
    const heading = document.createElement('strong')
    heading.textContent = 'Telegram orqali yuklab olish'
    const description = document.createElement('small')
    description.textContent = 'Kontentni yuklab olish uchun havolaga o‘ting.'
    text.append(heading, description)
    copy.append(icon, text)
    const link = document.createElement('a')
    link.id = 'watchTelegramLink'
    const isDirectDownload = /^\/media\//i.test(url) || className === 'download'
    if (isDirectDownload) {
      link.target = '_self'
      link.download = ''
    } else {
      link.target = '_blank'
    }
    link.rel = 'noopener noreferrer'
    link.textContent = 'Telegramga ulash'
    banner.append(copy, link)
    player.querySelector('#playerMessage')?.after(banner)
  }

  const watchInfo = document.getElementById('watchInfo')
  let details = document.getElementById('watchContentDetails')
  if (!details) {
    details = document.createElement('section')
    details.id = 'watchContentDetails'
    details.className = 'watch-content-details'
    watchInfo?.after(details)
  }
  if (!document.getElementById('watchMetadata')) {
    const metadata = document.createElement('dl')
    metadata.id = 'watchMetadata'
    metadata.className = 'watch-metadata'
    details.appendChild(metadata)
  }
  if (!document.getElementById('watchStillsSection')) {
    const stillsSection = document.createElement('section')
    stillsSection.id = 'watchStillsSection'
    stillsSection.className = 'watch-stills-section'
    const heading = document.createElement('h3')
    heading.textContent = 'Skrinshotlar'
    const stills = document.createElement('div')
    stills.id = 'watchStills'
    stills.className = 'watch-stills'
    stillsSection.append(heading, stills)
    details.appendChild(stillsSection)
  }

  let similar = document.getElementById('watchSimilarSection')
  if (!similar) {
    similar = document.createElement('section')
    similar.id = 'watchSimilarSection'
    similar.className = 'watch-similar-section'
    const comments = player.querySelector('.player-comments')
    if (comments) player.insertBefore(similar, comments)
    else player.appendChild(similar)
  }
  const relatedTitle = document.getElementById('watchRelatedTitle')
  const recommendations = document.getElementById('watchRecommendations')
  let similarHeading = similar.querySelector('.watch-similar-heading')
  if (!similarHeading) {
    similarHeading = document.createElement('div')
    similarHeading.className = 'watch-similar-heading'
    const copy = document.createElement('div')
    copy.className = 'watch-similar-heading-copy'
    const eyebrow = document.createElement('small')
    eyebrow.textContent = 'SIZGA MOS TANLOV'
    const note = document.createElement('span')
    note.textContent = 'Janr, til va metadata asosida'
    if (relatedTitle) copy.append(eyebrow, relatedTitle)
    else {
      const heading = document.createElement('h3')
      heading.id = 'watchRelatedTitle'
      heading.textContent = 'O‘xshash kinolar'
      copy.append(eyebrow, heading)
    }
    similarHeading.append(copy, note)
    similar.prepend(similarHeading)
  }
  let carousel = similar.querySelector('.watch-similar-carousel')
  if (!carousel) {
    carousel = document.createElement('div')
    carousel.className = 'watch-similar-carousel'
    const previous = document.createElement('button')
    previous.id = 'watchSimilarPrev'
    previous.type = 'button'
    previous.className = 'watch-similar-arrow watch-similar-prev'
    previous.setAttribute('aria-label', 'Oldingi o‘xshash kinolar')
    previous.textContent = '‹'
    const next = document.createElement('button')
    next.id = 'watchSimilarNext'
    next.type = 'button'
    next.className = 'watch-similar-arrow watch-similar-next'
    next.setAttribute('aria-label', 'Keyingi o‘xshash kinolar')
    next.textContent = '›'
    carousel.append(previous)
    if (recommendations) carousel.append(recommendations)
    carousel.append(next)
    similar.append(carousel)
  }
  if (recommendations) {
    recommendations.classList.remove('watch-recommendations-rail', 'watch-recommendations-grid')
    recommendations.classList.add('watch-similar-grid')
    if (recommendations.parentElement !== carousel) carousel.appendChild(recommendations)
  }
  if (!document.getElementById('watchSimilarDots')) {
    const dots = document.createElement('nav')
    dots.id = 'watchSimilarDots'
    dots.className = 'watch-similar-dots'
    dots.setAttribute('aria-label', 'O‘xshash kinolar sahifalari')
    carousel.after(dots)
  }

  let episodeTitle = document.getElementById('watchEpisodeTitle')
  if (!episodeTitle) {
    episodeTitle = document.createElement('h3')
    episodeTitle.id = 'watchEpisodeTitle'
    episodeTitle.textContent = 'Qolgan qismlar'
    sidebar.prepend(episodeTitle)
  }
  if (!document.getElementById('watchCurrentEpisode')) {
    const currentEpisode = document.createElement('p')
    currentEpisode.id = 'watchCurrentEpisode'
    currentEpisode.className = 'watch-current-episode'
    currentEpisode.hidden = true
    episodeTitle.after(currentEpisode)
  }
  if (!document.getElementById('watchNextEpisode')) {
    const nextEpisode = document.createElement('button')
    nextEpisode.id = 'watchNextEpisode'
    nextEpisode.className = 'watch-next-episode'
    nextEpisode.type = 'button'
    nextEpisode.textContent = 'Keyingi qism →'
    nextEpisode.hidden = true
    document.getElementById('watchCurrentEpisode').after(nextEpisode)
  }
  if (!document.getElementById('watchEpisodes')) {
    const episodes = document.createElement('div')
    episodes.id = 'watchEpisodes'
    episodes.className = 'watch-episode-list'
    document.getElementById('watchNextEpisode').after(episodes)
  }
  if (!document.getElementById('watchEpisodesMessage')) {
    const message = document.createElement('p')
    message.id = 'watchEpisodesMessage'
    message.className = 'watch-episodes-message'
    message.setAttribute('role', 'status')
    document.getElementById('watchEpisodes').after(message)
  }
  if (!sidebar.contains(episodeTitle)) sidebar.appendChild(episodeTitle)
  if (!sidebar.contains(document.getElementById('watchNextEpisode'))) {
    sidebar.appendChild(document.getElementById('watchNextEpisode'))
  }

  const commentForm = document.getElementById('commentForm')
  if (commentForm && !player.querySelector('.player-comments h3')) {
    const heading = document.createElement('h3')
    heading.textContent = 'Izohlar'
    commentForm.before(heading)
  }
}

ensureWatchPlayerLayout()
setupWatchSimilarCarousel()

function getWatchSimilarCarouselMetrics() {
  const rail = document.getElementById('watchRecommendations')
  const firstCard = rail?.querySelector('.watch-recommendation')
  if (!rail || !firstCard) return {rail, cardsPerPage: 1, step: 0, pageCount: 0}
  const styles = getComputedStyle(rail)
  const gap = Number.parseFloat(styles.columnGap || styles.gap) || 0
  const step = firstCard.getBoundingClientRect().width + gap
  const cardsPerPage = Math.max(1, Math.floor((rail.clientWidth + gap) / step))
  const pageCount = Math.ceil(rail.querySelectorAll('.watch-recommendation').length / cardsPerPage)
  return {rail, cardsPerPage, step, pageCount}
}

function scrollWatchSimilarToPage(page) {
  const {rail, cardsPerPage, step, pageCount} = getWatchSimilarCarouselMetrics()
  if (!rail || !pageCount) return
  const index = Math.max(0, Math.min(page, pageCount - 1))
  rail.scrollTo({left: index * cardsPerPage * step, behavior: 'smooth'})
}

function updateWatchSimilarCarousel(forceDots = false) {
  const dots = document.getElementById('watchSimilarDots')
  const previous = document.getElementById('watchSimilarPrev')
  const next = document.getElementById('watchSimilarNext')
  if (!dots || !previous || !next) return

  const {rail, cardsPerPage, step, pageCount} = getWatchSimilarCarouselMetrics()
  if (!rail || !pageCount) {
    dots.replaceChildren()
    dots.hidden = true
    previous.hidden = true
    next.hidden = true
    watchSimilarActivePage = 0
    return
  }

  dots.hidden = pageCount <= 1
  previous.hidden = pageCount <= 1
  next.hidden = pageCount <= 1
  if (forceDots || dots.childElementCount !== pageCount) {
    dots.replaceChildren(...Array.from({length: pageCount}, (_, index) => {
      const dot = document.createElement('button')
      dot.type = 'button'
      dot.className = 'watch-similar-dot'
      dot.setAttribute('aria-label', `O‘xshash kinolar ${index + 1}-sahifasi`)
      dot.addEventListener('click', () => scrollWatchSimilarToPage(index))
      return dot
    }))
  }

  const pageStep = Math.max(1, cardsPerPage * step)
  const currentPage = Math.min(pageCount - 1, Math.round(rail.scrollLeft / pageStep))
  watchSimilarActivePage = currentPage
  dots.querySelectorAll('.watch-similar-dot').forEach((dot, index) => {
    dot.classList.toggle('active', index === currentPage)
    dot.setAttribute('aria-current', index === currentPage ? 'true' : 'false')
  })
  previous.disabled = currentPage === 0
  next.disabled = currentPage === pageCount - 1
}

function setupWatchSimilarCarousel() {
  if (watchSimilarCarouselInitialized) return
  const rail = document.getElementById('watchRecommendations')
  const previous = document.getElementById('watchSimilarPrev')
  const next = document.getElementById('watchSimilarNext')
  if (!rail || !previous || !next) return

  previous.addEventListener('click', () => scrollWatchSimilarToPage(watchSimilarActivePage - 1))
  next.addEventListener('click', () => scrollWatchSimilarToPage(watchSimilarActivePage + 1))
  rail.addEventListener('scroll', () => updateWatchSimilarCarousel(), {passive: true})
  window.addEventListener('resize', () => updateWatchSimilarCarousel())
  watchSimilarCarouselInitialized = true
}

function getEpisodeVideoUrl(episode) {
  const videoUrl = String(episode?.video_url || '').trim()
  const backupVideoUrl = String(episode?.backup_video_url || '').trim()
  if (/\.(mp4|webm)(?:[?#]|$)/i.test(backupVideoUrl)) return backupVideoUrl
  return videoUrl || backupVideoUrl
}

async function restoreSavedPlayback(item, state) {
  const detailModal = document.getElementById('detailModal')
  if (!item || detailModal.hidden) return
  const contentId = String(item.dataset.contentId || '')
  let url = String(item.dataset.video || '').trim()
  let episodeId = ''

  if (String(state.videoId) !== contentId) {
    try {
      const response = await fetchWithTimeout(
        `/api/episodes?content_id=${encodeURIComponent(contentId)}`,
        {cache: 'no-store'},
        45_000
      )
      const data = await response.json()
      if (!response.ok) throw new Error(data.error || 'Qismlarni yuklab bo‘lmadi.')
      const episode = (data.episodes || []).find(
        entry => String(entry.id) === String(state.videoId)
      )
      if (!episode) {
        clearPlaybackResume()
        return
      }
      episodeId = String(episode.id)
      url = getEpisodeVideoUrl(episode)
      if (state.mode === 'detail') showCurrentDetailEpisode(episode)
    } catch (error) {
      console.error('Saqlangan qismni yuklab bo‘lmadi.', error)
      return
    }
  }

  if (detailModal.hidden || !url) return
  const title = item.dataset.player || 'Video'
  const poster = item.dataset.poster || item.dataset.backdrop || ''
  if (state.mode === 'watch') {
    document.getElementById('closeDetail').click()
    void playContent(title, url, contentId, poster, episodeId, state.currentTime)
    return
  }
  playDetailVideo(title, url, contentId, poster, episodeId, state.currentTime)
}

function resetDetailInlinePlayer() {
  detailHlsRequest += 1
  window.clearTimeout(detailInlineControlsHideTimer)
  const video = document.getElementById('detailInlineVideo')
  if (detailInlineHls) {
    detailInlineHls.destroy()
    detailInlineHls = null
  }
  if (video) {
    video.pause()
    video.removeAttribute('src')
    video.load()
    video.hidden = true
  }
  const embedHost = document.getElementById('detailInlineEmbed')
  embedHost?.replaceChildren()
  if (embedHost) embedHost.hidden = true
  const startButton = document.getElementById('detailInlineStart')
  if (startButton) startButton.hidden = false
  const centerPlayButton = document.getElementById('detailInlineCenterPlay')
  if (centerPlayButton) centerPlayButton.hidden = true
  const fullscreenButton = document.getElementById('detailInlineFullscreen')
  if (fullscreenButton) fullscreenButton.hidden = true
  const message = document.getElementById('detailInlineMessage')
  if (message) message.hidden = true
  document.getElementById('detailInlineOverlayTitle').textContent = ''
  document.getElementById('detailInlineOverlayDescription').textContent = ''
  document.getElementById('detailInlineStage')?.classList.remove(
    'is-playing',
    'has-custom-video',
    'controls-hidden'
  )
}

async function playDetailVideo(title, url, contentId, poster = '', episodeId = '', resumeTime = 0) {
  const stage = document.getElementById('detailInlineStage')
  const video = document.getElementById('detailInlineVideo')
  const embedHost = document.getElementById('detailInlineEmbed')
  const startButton = document.getElementById('detailInlineStart')
  const message = document.getElementById('detailInlineMessage')
  if (!stage || !video || !embedHost || !startButton || !message) {
    playContent(title, url, contentId, poster, episodeId)
    return
  }
  if (!url) {
    message.textContent = 'Bu kontent uchun video URL kiritilmagan. Admin paneldagi kontent sozlamasidan video manbasini qo‘shing.'
    message.hidden = false
    return
  }

  resetDetailInlinePlayer()
  const hlsRequest = detailHlsRequest
  message.hidden = true
  startButton.hidden = true
  stage.classList.add('is-playing')
  video.poster = poster
  const episodeLabel = document.getElementById('detailEpisodeCount').textContent.trim()
  document.getElementById('detailInlineOverlayTitle').textContent =
    episodeLabel ? `${title} — ${episodeLabel}` : title
  document.getElementById('detailInlineOverlayDescription').textContent =
    document.getElementById('detailSummary').textContent.trim()
  video.playbackRate = 1
  document.getElementById('detailInlineSpeed').value = '1'
  window.currentContentId = contentId
  window.currentVideoId = episodeId || contentId
  activePlaybackMode = 'detail'
  activePlaybackUsesEmbed = false
  lastPlaybackResumeSavedAt = 0
  if (contentId) {
    loadVideoReactions(window.currentVideoId)
    recordContentView(contentId)
    loadComments(contentId, window.currentVideoId, 'detailCommentList')
  }

  const embedUrl = getYouTubeEmbedUrl(url)
  const bunnyEmbedUrl = getBunnyEmbedUrl(url)
  if (embedUrl || bunnyEmbedUrl) {
    activePlaybackUsesEmbed = true
    savePlaybackResume('detail', video, true, resumeTime)
    const frame = document.createElement('iframe')
    frame.src = embedUrl || bunnyEmbedUrl
    frame.title = embedUrl ? `${title} — rasmiy YouTube video` : `${title} — Bunny Stream`
    frame.allow = bunnyEmbedUrl
      ? 'autoplay; encrypted-media; fullscreen'
      : 'autoplay; encrypted-media; picture-in-picture; web-share'
    frame.allowFullscreen = true
    frame.referrerPolicy = 'strict-origin-when-cross-origin'
    embedHost.appendChild(frame)
    embedHost.hidden = false
    return
  }

  stage.classList.add('has-custom-video')
  video.hidden = false
  const fullscreenButton = document.getElementById('detailInlineFullscreen')
  if (fullscreenButton) fullscreenButton.hidden = false
  syncDetailInlinePlayIcon()
  if (url.toLowerCase().includes('.m3u8') && !supportsNativeHls(video)) {
    savePlaybackResume('detail', video, true, resumeTime)
    let HlsConstructor
    try {
      HlsConstructor = await loadHlsLibrary()
    } catch (error) {
      console.error('HLS kutubxonasini yuklab bo‘lmadi.', error)
    }
    if (
      hlsRequest !== detailHlsRequest ||
      document.getElementById('detailModal').hidden ||
      activePlaybackMode !== 'detail'
    ) return
    if (HlsConstructor?.isSupported()) {
      detailInlineHls = new HlsConstructor({enableWorker: true, lowLatencyMode: true})
      detailInlineHls.loadSource(url)
      detailInlineHls.attachMedia(video)
      restorePlaybackTime(video, resumeTime)
      savePlaybackResume('detail', video, true, resumeTime)
      detailInlineHls.on(HlsConstructor.Events.ERROR, (_event, data) => {
        if (!data.fatal) return
        showVideoPlaybackMessage(video, message, data)
      })
      return
    }
  }

  video.src = url
  restorePlaybackTime(video, resumeTime)
  savePlaybackResume('detail', video, true, resumeTime)
}

function showVideoPlaybackMessage(video, message, playbackError) {
  const isNetworkError = !navigator.onLine ||
    video.error?.code === 2 ||
    playbackError?.name === 'NetworkError' ||
    playbackError?.type === 'networkError'
  if (isNetworkError) {
    message.textContent = 'Video ijro bo‘lmadi. Internet ulanishida muammo bor. Ulanishni tekshirib, qayta urinib ko‘ring.'
    message.hidden = false
    return
  }

  const mediaErrorMessages = {
    1: 'Video ijrosi bekor qilindi. Qismni qayta tanlab ko‘ring.',
    2: 'Video ijro bo‘lmadi. Internet ulanishida muammo bor. Ulanishni tekshirib, qayta urinib ko‘ring.',
    3: 'Video fayli buzilgan yoki kodeki brauzerda qo‘llab-quvvatlanmaydi.',
    4: 'Video formati qo‘llab-quvvatlanmaydi yoki fayl manzili topilmadi.'
  }
  message.textContent = mediaErrorMessages[video.error?.code] ||
    'Videoni boshlash uchun pleerdagi ▶ tugmasini bosing.'
  message.hidden = false
}

let currentDetailDownloadEpisode = null

function showCurrentDetailEpisode(episode) {
  const episodeNumber = Number(episode?.episode_number) || 1
  const label = document.getElementById('detailEpisodeCount')
  if (label) label.textContent = `${episodeNumber}-qism`
  if (episode) {
    currentDetailDownloadEpisode = episode
    if (typeof activeWatchContent !== 'undefined' && activeWatchContent) {
      renderDetailDownloadLinks(activeWatchContent, window.currentDetailEpisodes || [])
    }
  }
}

function startDetailPlayback() {
  if (!detailPlayback) return
  document.getElementById('detailInlineStage')?.scrollIntoView({behavior: 'smooth', block: 'center'})
  detailPlayback()
}

function openContentDetail(button) {
  if (!isContentAllowedForAge(button.dataset.minAge)) {
    openFooterPanel('age')
    return
  }
  stopDetailEpisodesRefresh()
  const poster = safeImageUrl(button.dataset.poster) || button.querySelector('img')?.src || ''
  const backdrop = safeImageUrl(button.dataset.backdrop) || poster
  const contentId = button.dataset.contentId || ''
  const title = button.dataset.player || 'Film'
  activeWatchContent = button
  currentDetailDownloadEpisode = null
  window.currentDetailEpisodes = []
  if (contentId) {
    const watchHash = `#watch/${encodeURIComponent(contentId)}`
    if (!location.hash.startsWith('#watch/')) {
      contentReturnHash = location.hash || '#home'
      location.hash = watchHash
    } else if (location.hash !== watchHash) {
      history.replaceState(history.state, '', watchHash)
    }
  }
  const posterElement = document.getElementById('detailPoster')
  const posterWrap = posterElement.closest('.detail-video-wrap')
  resetDetailInlinePlayer()
  const heroBackdrop = document.getElementById('detailHeroBackdrop')
  const backdropElement = document.getElementById('detailBackdrop')
  document.getElementById('detailTitle').textContent = title
  setVideoPageTitle(title)
  document.getElementById('detailTags').textContent = [
    button.dataset.genre || 'Film',
    'KINOON'
  ].filter(Boolean).join(' · ')
  const summary = button.dataset.summary || [
    button.dataset.genre,
    searchLanguageNames[button.dataset.language] || button.dataset.language,
    button.dataset.year
  ].filter(Boolean).join(' · ')
  document.getElementById('detailSummary').textContent =
    summary || 'Qo‘shimcha ma’lumot hozircha kiritilmagan.'
  renderContentMetadata(button)
  renderDetailDownloadLinks(button)
  document.getElementById('detailEpisodeCount').textContent = ''
  document.getElementById('watchVideoMeta').textContent =
    [button.dataset.genre, button.dataset.year, button.dataset.language ? (searchLanguageNames[button.dataset.language] || button.dataset.language) : ''].filter(Boolean).join(' · ')
  const baseVideoMeta = document.getElementById('watchVideoMeta').textContent
  if (backdrop) {
    backdropElement.src = backdrop
    heroBackdrop.hidden = false
  } else {
    backdropElement.removeAttribute('src')
    heroBackdrop.hidden = true
  }
  const cover = poster || backdrop
  if (cover) {
    posterElement.src = cover
    posterWrap.classList.remove('no-poster')
  } else {
    posterElement.removeAttribute('src')
    posterWrap.classList.add('no-poster')
  }
  const inlinePoster = document.getElementById('detailInlinePoster')
  if (inlinePoster) {
    inlinePoster.hidden = !cover
    if (cover) inlinePoster.src = cover
    else inlinePoster.removeAttribute('src')
  }
  document.getElementById('detailPlaybackMessage').hidden = true
  const detailModal = document.getElementById('detailModal')
  detailModal.hidden = false
  detailModal.scrollTop = 0
  moveFooterTo(document.querySelector('.detail-panel'))
  document.body.style.overflow = 'hidden'
  window.currentContentId = contentId
  window.currentVideoId = contentId
  if (contentId) loadComments(contentId, contentId, 'detailCommentList')
  updateContentRating({rating_count: 0, selected: 0})
  if (contentId) {
    loadVideoReactions(contentId)
    loadContentRating(contentId)
  }
  buildWatchRecommendations(button)
  const favoriteButton = document.querySelector('.detail-like')
  if (favoriteButton && contentId) {
    favoriteButton.onclick = async () => {
      const response = await fetch('/api/favorites/toggle', {
        method: 'POST',
        headers: {'Content-Type': 'application/json'},
        body: JSON.stringify({content_id: contentId})
      })
      const data = await response.json()
      if (response.ok) {
        favoriteButton.classList.toggle('active', data.active)
        favoriteButton.setAttribute(
          'aria-label',
          data.active ? 'Sevimlilardan o‘chirish' : 'Sevimlilarga qo‘shish'
        )
      }
    }
    fetch(`/api/favorites/status?content_id=${encodeURIComponent(contentId)}`)
      .then(response => response.json())
      .then(data => {
        favoriteButton.classList.toggle('active', data.active)
        favoriteButton.setAttribute(
          'aria-label',
          data.active ? 'Sevimlilardan o‘chirish' : 'Sevimlilarga qo‘shish'
        )
      })
  }

  detailPlayback = () => {
    if (document.getElementById('detailInlineStage')) {
      playDetailVideo(title, button.dataset.video || '', contentId, poster || backdrop)
    } else {
      playContent(title, button.dataset.video || '', contentId, poster || backdrop)
    }
  }
  const episodesSection = document.querySelector('.detail-episodes-section')
  const isEpisodic = ['serial', 'anime'].includes(button.dataset.contentType)
  episodesSection.hidden = !isEpisodic
  const seasonTabs = document.getElementById('episodeSeasons')
  seasonTabs.replaceChildren()
  seasonTabs.hidden = true
  const list = document.getElementById('episodeList')
  const episodeCount = document.getElementById('detailEpisodeCount')
  list.replaceChildren()
  if (isEpisodic && contentId) {
    const loadingMessage = document.createElement('p')
    loadingMessage.textContent = 'Qismlar yuklanmoqda…'
    list.appendChild(loadingMessage)
    episodeCount.textContent = 'Qismlar yuklanmoqda…'
  } else {
    list.textContent = 'Qismlar mavjud emas'
  }

  if (contentId) {
    const requestId = detailEpisodeRequest
    let isRefreshingEpisodes = false
    let hasLoadedEpisodes = false
    let lastEpisodeSignature = null
    const refreshEpisodes = async () => {
      if (isRefreshingEpisodes) return
      isRefreshingEpisodes = true
      try {
        const response = await fetchWithTimeout(
          `/api/episodes?content_id=${encodeURIComponent(contentId)}`,
          {cache: 'no-store'},
          45_000
        )
        const data = await response.json()
        if (!response.ok) throw new Error(data.error || 'Qismlarni yuklab bo‘lmadi.')
        if (
          requestId !== detailEpisodeRequest ||
          detailModal.hidden ||
          window.currentContentId !== contentId
        ) return

        const episodes = (data.episodes || []).map(episode => ({
          ...episode,
          video_url: getEpisodeVideoUrl(episode)
        }))
        window.currentDetailEpisodes = episodes
        if (!currentDetailDownloadEpisode && episodes.length) {
          currentDetailDownloadEpisode = episodes[0]
        }
        renderDetailDownloadLinks(button, episodes)
        const episodeSignature = JSON.stringify(episodes)
        hasLoadedEpisodes = true
        if (episodeSignature === lastEpisodeSignature) return
        lastEpisodeSignature = episodeSignature

        if (!episodes.length) {
          document.getElementById('detailEpisodeCount').textContent =
            isEpisodic ? 'Qismlar mavjud emas' : ''
          document.getElementById('watchVideoMeta').textContent =
            `${baseVideoMeta}${baseVideoMeta ? ' · ' : ''}1 video`
          list.replaceChildren()
          const emptyMessage = document.createElement('p')
          emptyMessage.textContent = 'Qismlar mavjud emas'
          list.appendChild(emptyMessage)
        } else {
          episodesSection.hidden = false
          if ([
            'Qismlar mavjud emas',
            'Qismlar yuklanmoqda…',
            'Qismlarni yuklab bo‘lmadi',
            'Qismlarni yangilab bo‘lmadi'
          ].includes(episodeCount.textContent)) {
            episodeCount.textContent = ''
          }
          document.getElementById('watchVideoMeta').textContent = baseVideoMeta
          if (!button.dataset.video) {
            detailPlayback = () => {
              showCurrentDetailEpisode(episodes[0])
              playContent(title, episodes[0].video_url, contentId, poster, episodes[0].id)
            }
          }
          const seasons = [...new Set(episodes.map(episode => Number(episode.season) || 1))].sort((a, b) => a - b)
          let selectedSeason = 'all'
          seasonTabs.hidden = seasons.length < 1
          const renderEpisodes = () => {
            list.replaceChildren()
            episodes
              .filter(episode => selectedSeason === 'all' || (Number(episode.season) || 1) === selectedSeason)
              .forEach(episode => {
              const item = document.createElement('button')
              item.className = 'episode-item'
              item.disabled = !episode.video_url
              item.title = episode.video_url ? '' : 'Video hali yuklanmagan'
              item.innerHTML = `<span class="episode-index">${escapeHtml(String(episode.episode_number || 1))}</span><span class="episode-item-info"><b>${escapeHtml(episode.title)}</b><small>${Number(episode.season) || 1}-mavsum · ${episode.video_url ? `${Number(episode.episode_number) || 1}-qism` : 'Video hali yuklanmagan'}</small></span>`
              item.addEventListener('click', () => {
                if (!episode.video_url) return
                document.getElementById('detailInlineStage')?.scrollIntoView({behavior: 'smooth', block: 'center'})
                showCurrentDetailEpisode(episode)
                playDetailVideo(title, episode.video_url, contentId, poster, episode.id)
              })
              list.appendChild(item)
            })
          }
          seasonTabs.replaceChildren()
          if (seasons.length > 1) {
            const allTab = document.createElement('button')
            allTab.type = 'button'
            allTab.className = 'episode-season-tab'
            allTab.dataset.season = 'all'
            allTab.textContent = 'Barchasi'
            allTab.classList.add('active')
            allTab.addEventListener('click', () => {
              selectedSeason = 'all'
              seasonTabs.querySelectorAll('button').forEach(button => button.classList.toggle('active', button === allTab))
              renderEpisodes()
            })
            seasonTabs.appendChild(allTab)
          }
          seasons.forEach(season => {
            const tab = document.createElement('button')
            tab.type = 'button'
            tab.className = 'episode-season-tab'
            tab.dataset.season = String(season)
            tab.textContent = `${season}-mavsum`
            tab.classList.toggle('active', seasons.length === 1 && season === seasons[0])
            tab.addEventListener('click', () => {
              selectedSeason = season
              seasonTabs.querySelectorAll('button').forEach(button => button.classList.toggle('active', button === tab))
              renderEpisodes()
            })
            seasonTabs.appendChild(tab)
          })
          renderEpisodes()
        }
      } catch (error) {
        if (requestId !== detailEpisodeRequest) return
        if (!hasLoadedEpisodes) {
          document.getElementById('detailEpisodeCount').textContent =
            isEpisodic ? 'Qismlarni yuklab bo‘lmadi' : ''
          const errorMessage = document.createElement('p')
          errorMessage.className = 'episode-load-error'
          errorMessage.textContent = error.name === 'AbortError'
            ? 'Server javobi kutilganidan uzoq davom etdi.'
            : error.message || 'Qismlarni yuklab bo‘lmadi.'
          const retryButton = document.createElement('button')
          retryButton.type = 'button'
          retryButton.className = 'episode-load-retry'
          retryButton.textContent = 'Qayta urinish'
          retryButton.addEventListener('click', refreshEpisodes)
          list.replaceChildren(errorMessage, retryButton)
        }
        console.error('Qismlar yuklanmadi.', error)
      } finally {
        isRefreshingEpisodes = false
      }
    }

    refreshEpisodes()
  }

  buildRelatedContent(button)
  window.scrollTo({top: 0, behavior: 'smooth'})
}

function openSelectedVideo(button) {
  if (!isContentAllowedForAge(button.dataset.minAge)) {
    openFooterPanel('age')
    return
  }

  const collectionModal = document.getElementById('collectionModal')
  if (collectionModal && !collectionModal.hidden) closeCollectionPanel()

  if (!playerModal.hidden) stopWatchPlayer(false)
  openContentDetail(button)
}

function safeImageUrl(value) {
  const raw = String(value || '').trim()
  if (!raw) return ''
  try {
    const url = new URL(raw, location.origin)
    return ['http:', 'https:'].includes(url.protocol) ? url.href : ''
  } catch {
    return ''
  }
}

function getVideoDownloadEndpoint(url, ownerType, ownerId) {
  const mediaOriginLink = document.querySelector('link[rel="preconnect"][href]')
  if (!mediaOriginLink || !ownerId || !/\/content\/videos\//i.test(url)) return ''
  try {
    const sourceUrl = new URL(url, location.origin)
    const mediaOrigin = new URL(mediaOriginLink.href, location.origin)
    if (sourceUrl.origin !== mediaOrigin.origin) return ''
    return `/download-video/${ownerType}/${encodeURIComponent(ownerId)}`
  } catch {
    return ''
  }
}

function configureVideoDownloadLink(link, rawUrl, ownerType, ownerId) {
  const url = String(rawUrl || '').trim()
  const isLocalMedia = /^\/media\//i.test(url)
  const downloadEndpoint = getVideoDownloadEndpoint(url, ownerType, ownerId)
  link.href = isLocalMedia
    ? `/download/${encodeURI(url.replace(/^\/media\//, '')).replace(/%2F/g, '/')}`
    : downloadEndpoint || url
  link.target = '_self'
  if (isLocalMedia || downloadEndpoint) link.download = ''
}

function telegramBotStartUrl(videoId) {
  const payload = String(videoId || '').trim()
  if (!/^[A-Za-z0-9_-]{1,64}$/.test(payload)) return ''
  return `https://t.me/kinoonuz_bot?start=${encodeURIComponent(payload)}`
}

function createTelegramDownloadLink(videoId, customUrl = '') {
  const href = String(customUrl || '').trim() || telegramBotStartUrl(videoId)
  if (!/^https?:\/\//i.test(href)) return null
  const link = document.createElement('a')
  link.className = 'detail-download-link telegram tg-download'
  link.href = href
  link.target = '_blank'
  link.rel = 'noopener noreferrer'
  link.setAttribute('aria-label', 'Telegram bot orqali yuklash')
  link.innerHTML = `
    <span class="detail-download-link-icon" aria-hidden="true">✈</span>
    <span class="detail-download-link-copy">
      <b>Telegram bot orqali yuklash</b>
      <small>Botni ochib, video yuklab olishni bosing</small>
    </span>
  `
  return link
}

function renderDetailDownloadLinks(button, episodes = []) {
  const section = document.getElementById('detailDownloadSection')
  const container = document.getElementById('detailDownloadLinks')
  const downloadAction = document.getElementById('detailDownloadAction')
  const subtitle = document.getElementById('detailDownloadSubtitle')
  if (!section || !container) return
  container.replaceChildren()
  const episodeLinks = (episodes || []).filter(episode => {
    const url = String(episode.video_url || episode.backup_video_url || '').trim()
    return /^https?:\/\/|^\/media\//i.test(url)
  })
  if (episodeLinks.length) {
    const activeEpisode =
      episodeLinks.find(episode =>
        String(episode.id) === String(currentDetailDownloadEpisode?.id)
      ) || episodeLinks[0]
    currentDetailDownloadEpisode = activeEpisode
    const activeNumber = Number(activeEpisode?.episode_number) || 1
    if (subtitle) subtitle.textContent =
      `Hozir ko‘rilayotgan: ${activeEpisode.season || 1}-mavsum, ${activeNumber}-qism`
    const url = String(activeEpisode.video_url || activeEpisode.backup_video_url || '').trim()
    const episodeNumber = Number(activeEpisode.episode_number) || 1
    const seasonNumber = Number(activeEpisode.season) || 1
    const link = document.createElement('a')
    link.className = 'detail-download-link episode-download-link is-current'
    configureVideoDownloadLink(link, url, 'episode', activeEpisode.id)
    link.rel = 'noopener noreferrer'
    link.setAttribute('aria-label', `${activeEpisode.title || `${episodeNumber}-qism`} yuklab olish`)
    link.innerHTML = `
      <span class="episode-download-number" style="position:relative;z-index:2">${escapeHtml(String(episodeNumber))}</span>
      <span class="detail-download-link-copy" style="position:absolute;left:62px;right:48px;top:12px;height:48px;width:auto!important;display:flex;flex-direction:column;justify-content:center;gap:4px;overflow:visible!important">
        <b style="display:block;width:100%;overflow:visible;white-space:normal;text-overflow:clip;font-size:13px;line-height:16px">${escapeHtml(activeEpisode.title || `${episodeNumber}-qism`)}</b>
        <small style="display:block;width:100%;overflow:visible;white-space:normal;text-overflow:clip;font-size:9.5px;line-height:12px">${seasonNumber}-mavsum · Hozir ko‘rilmoqda</small>
      </span>
    `
    container.appendChild(link)
    const telegramLink = createTelegramDownloadLink(activeEpisode.id)
    if (telegramLink) container.appendChild(telegramLink)
    section.hidden = false
    if (downloadAction) downloadAction.hidden = false
  } else {
  const explicitDownloadUrl = String(button.dataset.downloadUrl || '').trim()
  const directVideoUrl = String(button.dataset.video || '').trim()
  const links = [
    ['Bevosita yuklash', button.dataset.downloadUrl, 'download', '↓'],
    ['Videoni yuklab olish', (
      explicitDownloadUrl
        ? ''
        : (/^https?:\/\/|^\/media\//i.test(directVideoUrl) ? directVideoUrl : '')
    ), 'download', '↓'],
    ['Telegram bot orqali yuklash',
      button.dataset.telegramDownloadUrl || telegramBotStartUrl(button.dataset.contentId),
      'telegram', '✈']
  ].filter(([, url]) => /^https?:\/\/|^\/media\//i.test(String(url || '').trim()))
  if (!links.length && /^https?:\/\/|^\/media\//i.test(directVideoUrl)) {
    links.push(['Videoni yuklab olish', directVideoUrl, 'download', '↓'])
  }
  links.forEach(([label, url, className, icon]) => {
    if (className === 'telegram') {
      const telegramLink = createTelegramDownloadLink(button.dataset.contentId, url)
      if (telegramLink) container.appendChild(telegramLink)
      return
    }
    const link = document.createElement('a')
    link.className = `detail-download-link ${className}`
    configureVideoDownloadLink(link, url, 'content', button.dataset.contentId)
    link.rel = 'noopener noreferrer'
    link.setAttribute('aria-label', label)
    link.innerHTML = `
      <span class="detail-download-link-icon" aria-hidden="true">
        <svg viewBox="0 0 24 24"><path d="M12 3v12m0 0 5-5m-5 5-5-5M5 21h14"/></svg>
      </span>
      <span class="detail-download-link-copy"><b>${escapeHtml(label)}</b><small>Video faylini yuklab olish</small></span>
    `
    container.appendChild(link)
  })
  section.hidden = links.length === 0
  if (downloadAction) downloadAction.hidden = links.length === 0
  if (subtitle) subtitle.textContent =
    'Videoni bevosita yoki Telegram bot orqali yuklab oling.'
  }

  const appSection = document.getElementById('detailAppSection')
  const appLinks = document.getElementById('detailAppLinks')
  if (appSection && appLinks) {
    appLinks.replaceChildren()
    const stores = [
      ['Google Play', button.dataset.googlePlayUrl, 'google', '▶'],
      ['App Store', button.dataset.appStoreUrl, 'apple', '●']
    ].filter(([, url]) => /^https?:\/\//i.test(String(url || '').trim()))
    stores.forEach(([label, url, className, icon]) => {
      const link = document.createElement('a')
      link.className = `detail-download-link ${className}`
      link.href = url
      link.target = '_blank'
      link.rel = 'noopener noreferrer'
      link.innerHTML = `<span>${icon}</span><b>${escapeHtml(label)}</b>`
      appLinks.appendChild(link)
    })
    appSection.hidden = stores.length === 0
  }
}

function renderContentMetadata(button) {
  document.getElementById('detailMetadata').replaceChildren()
  const facts = document.getElementById('detailFacts')
  const scoreRow = document.getElementById('detailScoreRow')
  if (facts) {
    facts.replaceChildren()
    const factValues = [
      searchLanguageNames[button.dataset.language] || button.dataset.language,
      button.dataset.year,
      button.dataset.genre,
      button.dataset.country,
      button.dataset.duration,
      button.dataset.minAge && Number(button.dataset.minAge) > 0
        ? `${Number(button.dataset.minAge)} yoshdan`
        : ''
    ].filter(value => value)
    factValues.forEach((value, index) => {
      const fact = document.createElement('span')
      if (index === 0) fact.className = 'detail-fact-language'
      fact.textContent = value
      facts.appendChild(fact)
    })
  }
  if (scoreRow) {
    scoreRow.replaceChildren()
    const kpRating = String(button.dataset.kpRating || '').trim()
    const imdbRating = String(button.dataset.imdbRating || '').trim()
    const scores = [
      kpRating ? ['Kinopoisk', kpRating, 'kp'] : null,
      imdbRating ? ['IMDb', imdbRating, 'imdb'] : null
    ].filter(Boolean)
    scores.forEach(([label, value, type]) => {
      const score = document.createElement('span')
      score.className = `detail-score detail-score-${type}`
      score.innerHTML = `<b>${type === 'kp' ? '★' : 'IMDb'}</b><strong>${escapeHtml(value)}</strong><small>${type === 'kp' ? 'Kinopoisk' : ''}</small>`
      scoreRow.appendChild(score)
    })
  }
  const values = [
    ['Asl nomi', button.dataset.originalTitle],
    ['Ruscha nomi', button.dataset.russianTitle],
    ['Chiqqan sana', button.dataset.releaseDate || button.dataset.year],
    ['Jahon premyerasi', button.dataset.worldPremiere],
    ['Mamlakat', button.dataset.country],
    ['Davomiyligi', button.dataset.duration],
    ['Janr', button.dataset.genre],
    ['Til', searchLanguageNames[button.dataset.language] || button.dataset.language],
    ['Kinopoisk', button.dataset.kpRating ? `${button.dataset.kpRating} / 10` : ''],
    ['IMDb', button.dataset.imdbRating ? `${button.dataset.imdbRating} / 10` : '']
  ].filter(([, value]) => value)
  const metadata = document.getElementById('detailMetadata')
  values.forEach(([label, value]) => {
    const item = document.createElement('div')
    item.className = 'detail-metadata-item'
    const term = document.createElement('dt')
    term.textContent = label
    const description = document.createElement('dd')
    description.textContent = value
    item.append(term, description)
    metadata.appendChild(item)
  })

  const people = document.getElementById('detailPeople')
  const peopleSection = document.getElementById('detailPeopleSection')
  people.replaceChildren()
  const credits = [
    ['Rejissyor', button.dataset.director],
    ['Ssenariy', button.dataset.writer],
    ['Prodyuser', button.dataset.producer],
    ['Operator', button.dataset.operator],
    ['Montajchi', button.dataset.editor],
    ...String(button.dataset.cast || '').split(/\r?\n|,/).map(name => ['Aktyor', name.trim()])
  ].filter(([, name]) => name)
  credits.forEach(([role, name]) => {
    const item = document.createElement('div')
    item.className = 'detail-person'
    const avatar = document.createElement('span')
    avatar.className = 'detail-person-avatar'
    avatar.textContent = name.trim().split(/\s+/).slice(0, 2).map(part => part[0]).join('').toLocaleUpperCase()
    const text = document.createElement('span')
    const personName = document.createElement('b')
    personName.textContent = name
    const personRole = document.createElement('small')
    personRole.textContent = role
    text.append(personName, personRole)
    item.append(avatar, text)
    people.appendChild(item)
  })
  peopleSection.hidden = credits.length === 0

  const stills = document.getElementById('detailStills')
  const stillsSection = document.getElementById('detailStillsSection')
  stills.replaceChildren()
  const imageUrls = String(button.dataset.screenshots || '').split(/\r?\n/).map(safeImageUrl).filter(Boolean)
  imageUrls.forEach((url, index) => {
    const image = document.createElement('img')
    image.src = url
    image.alt = `Film lavhasi ${index + 1}`
    image.loading = 'lazy'
    image.addEventListener('error', () => image.remove(), {once: true})
    stills.appendChild(image)
  })
  stillsSection.hidden = imageUrls.length === 0
}

const recommendationFilters = {player: 'all', detail: 'all'}
const recommendationPageSize = 6
let watchRecommendationSourceId = ''
let detailRecommendationSourceId = ''
let detailRecommendationPage = 1

function renderRecommendationPagination(containerId, itemCount, currentPage, onPageChange) {
  const container = document.getElementById(containerId)
  if (!container) return
  const pageCount = Math.ceil(itemCount / recommendationPageSize)
  container.replaceChildren()
  container.hidden = !window.matchMedia('(max-width: 600px)').matches || pageCount === 0
  if (container.hidden) return
  for (let page = 1; page <= pageCount; page += 1) {
    const button = document.createElement('button')
    button.type = 'button'
    button.textContent = String(page)
    button.setAttribute('aria-label', `Sahifa ${page}`)
    if (page === currentPage) {
      button.classList.add('active')
      button.setAttribute('aria-current', 'page')
    }
    button.addEventListener('click', () => onPageChange(page))
    container.appendChild(button)
  }
}

function renderDetailRecommendations(sourceId) {
  const rail = document.getElementById('relatedGrid')
  const moreGrid = document.getElementById('detailMoreGrid')
  detailRecommendationSourceId = sourceId
  rail.replaceChildren()
  if (moreGrid) moreGrid.replaceChildren()
  const source = recommendationItems.find(item => item.id === sourceId)
  const sourceGenres = normalizeGenres(source?.genre)
  const candidates = filterContentByViewerAge(recommendationItems).filter(item =>
    item.id !== sourceId && (!source?.type || item.type === source.type)
  )
  const matchingItems = sourceGenres.length
    ? candidates.filter(item => hasSharedGenre(sourceGenres, normalizeGenres(item.genre)))
    : candidates
  const items = matchingItems.sort((left, right) =>
      (right.views_count || 0) - (left.views_count || 0) ||
      String(left.title || '').localeCompare(String(right.title || ''))
  )
  const pageCount = Math.max(1, Math.ceil(items.length / recommendationPageSize))
  detailRecommendationPage = Math.min(detailRecommendationPage, pageCount)
  const addCard = (item, grid) => {
    const card = createSearchCard(item)
    grid.appendChild(card)
  }
  if (window.matchMedia('(max-width: 600px)').matches) {
    const start = (detailRecommendationPage - 1) * recommendationPageSize
    items.slice(start, start + recommendationPageSize).forEach(item => addCard(item, rail))
    const pagination = document.getElementById('detailRecommendationPagination')
    if (pagination) pagination.replaceChildren()
  } else {
    items.slice(0, 6).forEach(item => addCard(item, rail))
    if (moreGrid) moreGrid.replaceChildren()
  }
  const typeName = recommendationTypeName(source?.type)
  document.getElementById('relatedTitle').textContent = `O‘xshash ${typeName}`
  if (document.getElementById('detailMoreTitle')) document.getElementById('detailMoreTitle').hidden = true
  if (!items.length) {
    const empty = document.createElement('p')
    empty.className = 'detail-related-empty'
    empty.textContent = sourceGenres.length
      ? `${source.genre} janrida hozircha o‘xshash video yo‘q.`
      : 'O‘xshash video topilmadi.'
    rail.appendChild(empty)
  }
}

const relatedGenreAliases = new Map(Object.entries({
    action: ['action', 'otishma', 'jangari', 'боевик'],
    adventure: ['adventure', 'sarguzasht', 'приключения'],
    comedy: ['comedy', 'komediya', 'комедия'],
    drama: ['drama', 'dorama', 'драма'],
    horror: ['horror', 'qo‘rqinchli', "qo'rqinchli", 'ужасы'],
    romance: ['romance', 'romantik', 'melodrama', 'мелодрама'],
    crime: ['crime', 'jinoyat', 'криминал'],
    fantasy: ['fantasy', 'fantastika', 'фэнтези'],
    scienceFiction: ['science fiction', 'sci-fi', 'sci fi', 'ilmiy fantastika', 'научная фантастика'],
    thriller: ['thriller', 'triller', 'триллер'],
    animation: ['animation', 'anime', 'multfilm', 'мультфильм']
  }).flatMap(([canonical, names]) => names.map(name => [name, canonical])))

function normalizeGenres(value) {
  return String(value || '').toLocaleLowerCase()
    .split(/[,\u00b7/|]+/)
    .map(genre => genre.replace(/[()[\]]/g, '').trim())
    .filter(Boolean)
    .map(genre => relatedGenreAliases.get(genre) || genre)
}

function hasSharedGenre(sourceGenres, candidateGenres) {
  return candidateGenres.some(genre => sourceGenres.some(sourceGenre =>
    genre === sourceGenre || genre.includes(sourceGenre) || sourceGenre.includes(genre)
  ))
}

function recommendationTypeName(type) {
  return ({movie: 'kinolar', serial: 'seriallar', anime: 'animelar'})[type] || 'videolar'
}

function buildRelatedContent(sourceButton) {
  recommendationFilters.detail = sourceButton.dataset.contentType || 'all'
  detailRecommendationPage = 1
  renderDetailRecommendations(sourceButton.dataset.contentId)
}

function contentTrigger(item) {
  const trigger = document.createElement('button')
  trigger.className = 'poster video-card'
  trigger.dataset.player = item.title || ''
  trigger.dataset.video = item.video_url || ''
  trigger.dataset.poster = item.poster || ''
  trigger.dataset.genre = item.genre || item.type || ''
  trigger.dataset.summary = item.summary || ''
  trigger.dataset.language = item.language || ''
  trigger.dataset.year = item.year || ''
  trigger.dataset.contentId = item.id || ''
  trigger.dataset.contentType = item.type || 'movie'
  ;[
    ['originalTitle', 'original_title'],
    ['russianTitle', 'russian_title'],
    ['country', 'country'],
    ['releaseDate', 'release_date'],
    ['worldPremiere', 'world_premiere'],
    ['duration', 'duration'],
    ['director', 'director'],
    ['writer', 'writer'],
    ['producer', 'producer'],
    ['operator', 'operator'],
    ['editor', 'editor'],
    ['cast', 'cast'],
    ['screenshots', 'screenshots'],
    ['backdrop', 'backdrop'],
    ['downloadUrl', 'download_url'],
    ['telegramDownloadUrl', 'telegram_download_url'],
    ['googlePlayUrl', 'google_play_url'],
    ['appStoreUrl', 'app_store_url'],
    ['kpRating', 'kp_rating'],
    ['imdbRating', 'imdb_rating']
  ].forEach(([datasetKey, itemKey]) => {
    trigger.dataset[datasetKey] = item[itemKey] || ''
  })
  applyContentAge(trigger, item.min_age)
  const image = document.createElement('img')
  if (item.poster) {
    image.src = item.poster
    image.alt = item.title || ''
    trigger.appendChild(image)
  }
  return trigger
}

function getYouTubeEmbedUrl(rawUrl) {
  try {
    const url = new URL(rawUrl)
    if (url.protocol !== 'https:') return ''
    const host = url.hostname.toLowerCase()
    if (!['youtube.com', 'www.youtube.com', 'm.youtube.com', 'youtube-nocookie.com', 'www.youtube-nocookie.com', 'youtu.be', 'www.youtu.be'].includes(host)) return ''

    let videoId = ''
    if (host.includes('youtu.be')) {
      videoId = url.pathname.split('/').filter(Boolean)[0] || ''
    } else if (url.pathname === '/watch') {
      videoId = url.searchParams.get('v') || ''
    } else {
      videoId = url.pathname.match(/^\/(?:embed|shorts|live)\/([A-Za-z0-9_-]+)/)?.[1] || ''
    }
    if (!/^[A-Za-z0-9_-]{6,20}$/.test(videoId)) return ''
    return `https://www.youtube-nocookie.com/embed/${videoId}?autoplay=0&controls=1&rel=0&playsinline=1&enablejsapi=1&origin=${encodeURIComponent(location.origin)}`
  } catch (error) {
    return ''
  }
}

function getBunnyEmbedUrl(rawUrl) {
  try {
    const url = new URL(rawUrl)
    if (url.protocol !== 'https:' || url.hostname.toLowerCase() !== 'player.mediadelivery.net') return ''
    if (!/^\/embed\/[A-Za-z0-9_-]+\/[A-Za-z0-9-]+\/?$/.test(url.pathname)) return ''
    url.searchParams.set('autoplay', 'false')
    url.searchParams.set('showSpeed', 'false')
    return url.href
  } catch (error) {
    return ''
  }
}

function initializePremiereCarousel() {
  const dataElement = document.getElementById('premiereData')
  const track = document.getElementById('premiereTrack')
  if (!dataElement || !track) return
  const carouselElement = document.getElementById('premiereCarousel')
  const carouselInterval = Math.max(2, Number(carouselElement?.dataset.carouselInterval || 2)) * 1000
  const reduceMotion = window.matchMedia('(prefers-reduced-motion: reduce)').matches
  carouselElement?.style.setProperty('--premiere-interval', `${carouselInterval}ms`)

  let premieres = []
  try {
    premieres = JSON.parse(dataElement.textContent || '[]')
  } catch (error) {
    console.error('Premyera ma’lumotlarini o‘qib bo‘lmadi.', error)
  }
  premieres = premieres.filter(item => isContentAllowedForAge(item.min_age))
  if (!premieres.length) {
    if (carouselElement) carouselElement.hidden = true
    return
  }

  const dots = document.getElementById('premiereDots')
  let activeIndex = 0
  let intervalId

  const directionTo = index => {
    const forwardDistance = (index - activeIndex + premieres.length) % premieres.length
    return forwardDistance === 0 ? 0 : forwardDistance <= premieres.length / 2 ? 1 : -1
  }

  const render = (direction = 0) => {
    const makeCard = (index, position) => {
      const item = premieres[index]
      const card = document.createElement('button')
      card.type = 'button'
      card.className = `premiere-card ${position}`
      if (direction) card.classList.add(direction > 0 ? 'slide-from-next' : 'slide-from-prev')
      card.setAttribute('aria-label', `${item.title || 'Premyera'} — ${position === 'active' ? 'tomosha qilish' : 'karuselga tanlash'}`)
      if (!item.poster) card.classList.add('no-poster')

      if (item.poster) {
        const image = document.createElement('img')
        image.className = 'premiere-card-image'
        image.alt = ''
        image.loading = position === 'active' ? 'eager' : 'lazy'
        image.fetchPriority = position === 'active' && index === activeIndex ? 'high' : 'auto'
        image.src = item.poster
        card.appendChild(image)
      }

      const shade = document.createElement('span')
      shade.className = 'premiere-card-shade'
      shade.setAttribute('aria-hidden', 'true')

      const badges = document.createElement('span')
      badges.className = 'premiere-card-badges'
      if (item.rating_average) {
        const rating = document.createElement('span')
        rating.className = 'premiere-rating'
        rating.textContent = `KP ${Number(item.rating_average).toFixed(1)}`
        badges.appendChild(rating)
      }
      const type = document.createElement('span')
      type.className = 'premiere-type'
      type.textContent = ({movie: 'KINO', serial: 'SERIAL', anime: 'ANIME'})[item.type] || 'KINO'
      badges.appendChild(type)

      const info = document.createElement('span')
      info.className = 'premiere-card-info'
      const title = document.createElement('strong')
      title.textContent = item.title || 'Premyera'
      const meta = document.createElement('small')
      meta.textContent = [item.year, item.genre].filter(Boolean).join(' · ')
      info.append(title, meta)

      const play = document.createElement('span')
      play.className = 'premiere-play'
      play.textContent = '▶'
      play.setAttribute('aria-hidden', 'true')
      card.append(shade, badges, info, play)
      card.addEventListener('click', () => {
        if (index !== activeIndex) {
          const direction = directionTo(index)
          activeIndex = index
          render(direction)
          restartTimer()
          return
        }
        openSelectedVideo(contentTrigger(item))
      })
      return card
    }

    const cards = premieres.length > 1
      ? [
          makeCard((activeIndex - 1 + premieres.length) % premieres.length, 'previous'),
          makeCard(activeIndex, 'active'),
          makeCard((activeIndex + 1) % premieres.length, 'next')
        ]
      : [makeCard(activeIndex, 'active')]
    track.replaceChildren(...cards)
    dots.querySelectorAll('button').forEach((button, index) => {
      button.classList.toggle('active', index === activeIndex)
      button.setAttribute('aria-current', index === activeIndex ? 'true' : 'false')
    })
  }

  premieres.forEach((item, index) => {
    const dot = document.createElement('button')
    dot.type = 'button'
    dot.setAttribute('aria-label', `Premyera ${index + 1}`)
    dot.addEventListener('click', () => {
      const direction = directionTo(index)
      activeIndex = index
      render(direction)
      restartTimer()
    })
    dots.appendChild(dot)
  })

  const change = direction => {
    activeIndex = (activeIndex + direction + premieres.length) % premieres.length
    render(direction)
    restartTimer()
  }
  const restartTimer = () => {
    window.clearInterval(intervalId)
    if (premieres.length > 1 && !reduceMotion) {
      intervalId = window.setInterval(() => {
        activeIndex = (activeIndex + 1) % premieres.length
        render(1)
      }, carouselInterval)
    }
  }
  document.getElementById('premierePrev').addEventListener('click', () => change(-1))
  document.getElementById('premiereNext').addEventListener('click', () => change(1))
  render()
  restartTimer()
}

initializePremiereCarousel()

function renderWatchTelegramBanner(content) {
  const section = document.getElementById('watchTelegramBanner')
  const link = document.getElementById('watchTelegramLink')
  if (!section || !link) return

  const telegramUrl = String(content?.dataset.telegramDownloadUrl || '').trim()
  const url = telegramUrl || telegramBotStartUrl(content?.dataset.contentId)
  if (!/^https?:\/\//i.test(url)) {
    section.hidden = true
    link.removeAttribute('href')
    return
  }

  link.href = url
  link.textContent = 'Telegram bot orqali yuklash'
  section.hidden = false
}

function renderWatchContentDetails(content) {
  const section = document.getElementById('watchContentDetails')
  const metadata = document.getElementById('watchMetadata')
  const stillsSection = document.getElementById('watchStillsSection')
  const stills = document.getElementById('watchStills')
  if (!section || !metadata || !stillsSection || !stills) return

  metadata.replaceChildren()
  stills.replaceChildren()
  if (!content) {
    section.hidden = true
    stillsSection.hidden = true
    return
  }

  const contentTypeName = ({movie: 'Kino', serial: 'Serial', anime: 'Anime'})[content.dataset.contentType] || ''
  const genre = String(content.dataset.genre || '').trim()
  const genreName = genre.toLowerCase() === String(content.dataset.contentType || '').toLowerCase() ? '' : genre
  const values = [
    ['Kontent turi', contentTypeName],
    ['Asl nomi', content.dataset.originalTitle],
    ['Ruscha nomi', content.dataset.russianTitle],
    ['Chiqqan sana', content.dataset.releaseDate || content.dataset.year],
    ['Jahon premyerasi', content.dataset.worldPremiere],
    ['Mamlakat', content.dataset.country],
    ['Davomiyligi', content.dataset.duration],
    ['Janr', genreName],
    ['Til', searchLanguageNames[content.dataset.language] || content.dataset.language],
    ['Kinopoisk', content.dataset.kpRating ? `${content.dataset.kpRating} / 10` : ''],
    ['IMDb', content.dataset.imdbRating ? `${content.dataset.imdbRating} / 10` : ''],
    ['Rejissyor', content.dataset.director],
    ['Ssenariy', content.dataset.writer],
    ['Prodyuser', content.dataset.producer],
    ['Operator', content.dataset.operator],
    ['Montajchi', content.dataset.editor],
    ['Aktyorlar', String(content.dataset.cast || '').split(/\r?\n|,/).map(name => name.trim()).filter(Boolean).join(', ')]
  ].filter(([, value]) => value)

  values.forEach(([label, value]) => {
    const item = document.createElement('div')
    item.className = 'watch-metadata-item'
    const term = document.createElement('dt')
    term.textContent = label
    const description = document.createElement('dd')
    description.textContent = value
    item.append(term, description)
    metadata.appendChild(item)
  })

  String(content.dataset.screenshots || '').split(/\r?\n/).map(safeImageUrl).filter(Boolean).forEach((url, index) => {
    const image = document.createElement('img')
    image.src = url
    image.alt = `Video lavhasi ${index + 1}`
    image.loading = 'lazy'
    image.addEventListener('error', () => image.remove(), {once: true})
    stills.appendChild(image)
  })

  stillsSection.hidden = stills.childElementCount === 0
  section.hidden = values.length === 0 && stills.childElementCount === 0
}

async function renderWatchEpisodes(content, currentEpisodeId, currentVideoUrl) {
  const sidebar = document.getElementById('watchSidebar')
  const title = document.getElementById('watchEpisodeTitle')
  const currentLabel = document.getElementById('watchCurrentEpisode')
  const nextButton = document.getElementById('watchNextEpisode')
  const list = document.getElementById('watchEpisodes')
  const message = document.getElementById('watchEpisodesMessage')
  if (!sidebar || !title || !currentLabel || !nextButton || !list || !message) return

  stopWatchEpisodesRefresh()
  list.replaceChildren()
  currentLabel.hidden = true
  nextButton.hidden = true
  if (!content || !['serial', 'anime'].includes(content.dataset.contentType)) {
    sidebar.hidden = true
    return
  }

  const requestId = ++watchEpisodeRequest
  let isRefreshing = false
  let hasLoadedEpisodes = false
  sidebar.hidden = false
  title.textContent = 'Qismlar'
  message.textContent = 'Qismlar yuklanmoqda…'
  message.hidden = false

  const refresh = async () => {
    if (isRefreshing) return
    isRefreshing = true
    try {
      const response = await fetchWithTimeout(
        `/api/episodes?content_id=${encodeURIComponent(content.dataset.contentId)}`,
        {cache: 'no-store'},
        45_000
      )
      const data = await response.json()
      if (!response.ok) throw new Error(data.error || 'Qismlarni yuklab bo‘lmadi.')
      if (requestId !== watchEpisodeRequest || window.currentContentId !== content.dataset.contentId) return

      const episodes = (data.episodes || []).map(episode => ({
        ...episode,
        video_url: getEpisodeVideoUrl(episode)
      }))
      const currentIndex = episodes.findIndex(episode =>
        (currentEpisodeId && String(episode.id) === String(currentEpisodeId)) ||
        (!currentEpisodeId && currentVideoUrl && episode.video_url === currentVideoUrl)
      )
      const currentEpisode = currentIndex >= 0 ? episodes[currentIndex] : null
      hasLoadedEpisodes = true
      list.replaceChildren()
      currentLabel.hidden = !currentEpisode
      nextButton.hidden = true
      if (currentEpisode) {
        currentLabel.textContent = `Ijro etilmoqda · ${Number(currentEpisode.season) || 1}-mavsum · ${Number(currentEpisode.episode_number) || 1}-qism`
        showCurrentDetailEpisode(currentEpisode)
      }

      if (!episodes.length) {
        message.textContent = 'Qismlar tez kunda qo‘shiladi.'
        message.hidden = false
        return
      }

      const nextEpisode = episodes.slice(currentIndex + 1).find(episode => episode.video_url) ||
        (currentIndex < 0 ? episodes.find(episode => episode.video_url) : null)
      if (nextEpisode) {
        message.hidden = true
        nextButton.hidden = false
        nextButton.onclick = () => {
          activeWatchContent = content
          playContent(content.dataset.player || 'Video', nextEpisode.video_url, content.dataset.contentId, safeImageUrl(content.dataset.poster), nextEpisode.id)
        }
      } else {
        message.textContent = episodes.some(episode => episode.video_url)
          ? 'Keyingi qismlar tez kunda qo‘shiladi.'
          : 'Qismlar ro‘yxatga qo‘shilgan, lekin videolari hali yuklanmagan.'
        message.hidden = false
      }

      episodes.forEach(episode => {
        const item = document.createElement('button')
        item.type = 'button'
        item.className = 'watch-episode'
        item.disabled = !episode.video_url
        item.title = episode.video_url ? '' : 'Video hali yuklanmagan'
        const isCurrentEpisode = currentEpisode && String(episode.id) === String(currentEpisode.id)
        if (isCurrentEpisode) item.classList.add('active')
        item.setAttribute('aria-pressed', String(Boolean(isCurrentEpisode)))
        const copy = document.createElement('span')
        copy.className = 'watch-episode-copy'
        const episodeTitle = document.createElement('b')
        episodeTitle.textContent = `${Number(episode.episode_number) || 1}-qism`
        copy.append(episodeTitle)
        if (!episode.video_url) {
          const unavailable = document.createElement('small')
          unavailable.textContent = 'Video hali yuklanmagan'
          copy.append(unavailable)
        }
        item.appendChild(copy)
        item.addEventListener('click', () => {
          if (!episode.video_url) return
          activeWatchContent = content
          playContent(content.dataset.player || 'Video', episode.video_url, content.dataset.contentId, safeImageUrl(content.dataset.poster), episode.id)
        })
        list.appendChild(item)
      })
    } catch (error) {
      if (requestId !== watchEpisodeRequest) return
      if (!hasLoadedEpisodes) {
        message.textContent = error.name === 'AbortError'
          ? 'Server javobi kutilganidan uzoq davom etdi.'
          : error.message || 'Qismlarni yuklab bo‘lmadi.'
        message.hidden = false
        const retryButton = document.createElement('button')
        retryButton.type = 'button'
        retryButton.className = 'watch-next-episode'
        retryButton.textContent = 'Qayta urinish'
        retryButton.addEventListener('click', refresh)
        list.replaceChildren(retryButton)
      }
    } finally {
      isRefreshing = false
    }
  }

  await refresh()
}

async function playContent(title, url, contentId, poster = '', episodeId = '', resumeTime = 0) {
  if (!url) {
    const message = document.getElementById('detailPlaybackMessage')
    message.textContent = 'Bu kontent uchun video URL kiritilmagan. Admin paneldagi kontent sozlamasidan video manbasini qo‘shing.'
    message.hidden = false
    return
  }
  const hlsRequest = ++watchHlsRequest

  anonymousPlaybackStartedAt = isAuthenticated ? 0 : Date.now()
  anonymousPlaybackQualified = false
  const watchContent = activeWatchContent?.dataset.contentId === contentId
    ? activeWatchContent
    : [...document.querySelectorAll('[data-player][data-content-id]')].find(item => item.dataset.contentId === contentId) || null
  const contentTypeName = ({movie: 'Kino', serial: 'Serial', anime: 'Anime'})[watchContent?.dataset.contentType] || 'Video'
  const genre = String(watchContent?.dataset.genre || '').trim()
  const genreName = genre.toLowerCase() === String(watchContent?.dataset.contentType || '').toLowerCase()
    ? contentTypeName
    : genre
  const videoSummary = String(watchContent?.dataset.summary || '').trim()
  document.getElementById('videoOverlayDescription').textContent = videoSummary
  if (watchContent && contentId) {
    const watchHash = `#watch/${encodeURIComponent(contentId)}`
    if (location.hash !== watchHash) {
      history.replaceState(history.state, '', watchHash)
    }
  }
  document.getElementById('playerTitle').textContent = title
  document.getElementById('watchVideoTitle').textContent = title
  setVideoPageTitle(title)
  document.getElementById('watchVideoSummary').textContent = videoSummary ||
    (watchContent ? `${contentTypeName} haqida qo‘shimcha ma’lumot kiritilmagan.` : '')
  document.getElementById('watchVideoMeta').textContent = watchContent
    ? [
        genreName || contentTypeName,
        watchContent.dataset.year,
        searchLanguageNames[watchContent.dataset.language] || watchContent.dataset.language
      ].filter(Boolean).join(' · ')
    : ''
  document.getElementById('watchInfo').hidden = !watchContent
  document.getElementById('watchSimilarSection').hidden = !watchContent
  document.querySelector('.player-comments').hidden = !watchContent
  renderWatchTelegramBanner(watchContent)
  renderWatchContentDetails(watchContent)
  renderWatchEpisodes(watchContent, episodeId, url)
  if (watchContent) buildWatchRecommendations(watchContent)
  const video = document.getElementById('videoPlayer')
  const embedHost = document.getElementById('videoEmbedHost')
  const playerMessage = document.getElementById('playerMessage')
  const youtubeEmbedUrl = getYouTubeEmbedUrl(url)
  const bunnyEmbedUrl = getBunnyEmbedUrl(url)
  const embedUrl = youtubeEmbedUrl || bunnyEmbedUrl
  playerMessage.hidden = true
  video.preload = 'metadata'
  if ('preservesPitch' in video) video.preservesPitch = true
  if (poster) video.poster = poster
  else video.removeAttribute('poster')
  window.currentContentId = contentId
  window.currentVideoId = episodeId || contentId
  activePlaybackMode = 'watch'
  activePlaybackUsesEmbed = false
  lastPlaybackResumeSavedAt = 0
  if (contentId) {
    loadVideoReactions(window.currentVideoId)
    recordContentView(contentId)
    loadComments(contentId, window.currentVideoId)
  }
  video.pause()
  video.playbackRate = 1
  document.getElementById('videoSpeed').value = '1'
  if (hlsInstance) {
    hlsInstance.destroy()
    hlsInstance = null
  }
  embedHost.replaceChildren()
  youtubeEmbedFrame = null
  youtubePlayerPaused = false
  embedHost.hidden = true
  video.hidden = false
  video.removeAttribute('src')
  video.load()
  playerPanel.scrollTop = 0
  playerModal.hidden = false
  syncPlayerLandscape()
  requestAnimationFrame(() => updateWatchSimilarCarousel())
  document.getElementById('videoTapZone').hidden = false
  document.getElementById('videoTouchControls').hidden = false
  document.getElementById('videoPictureInPicture').hidden = !document.pictureInPictureEnabled
  document.getElementById('videoSkipBack').hidden = false
  document.getElementById('videoSkipForward').hidden = false
  document.getElementById('videoSpeed').hidden = false
  syncTouchPlayIcon()
  syncTouchMuteIcon()
  if (embedUrl) {
    activePlaybackUsesEmbed = true
    savePlaybackResume('watch', video, true, resumeTime)
    const isBunnyEmbed = Boolean(bunnyEmbedUrl)
    video.hidden = true
    const frame = document.createElement('iframe')
    frame.src = embedUrl
    frame.title = isBunnyEmbed ? `${title} — Bunny Stream` : `${title} — rasmiy YouTube video`
    frame.allow = isBunnyEmbed
      ? 'autoplay; encrypted-media; fullscreen'
      : 'autoplay; encrypted-media; picture-in-picture; web-share'
    frame.allowFullscreen = true
    frame.referrerPolicy = 'strict-origin-when-cross-origin'
    embedHost.appendChild(frame)
    if (youtubeEmbedUrl) {
      youtubeEmbedFrame = frame
      youtubePlayerPaused = true
      youtubePlayerMuted = false
      youtubePlayerVolume = lastUnmutedPlayerVolume
      document.getElementById('videoSkipBack').hidden = true
      document.getElementById('videoSkipForward').hidden = true
      document.getElementById('videoSpeed').hidden = true
      document.getElementById('videoPictureInPicture').hidden = true
      syncPlayerVolumeControls()
    } else {
      document.getElementById('videoTapZone').hidden = true
      document.getElementById('videoTouchControls').hidden = true
    }
    embedHost.hidden = false
  } else if (
    url.toLowerCase().includes('.m3u8') &&
    !supportsNativeHls(video)
  ) {
    savePlaybackResume('watch', video, true, resumeTime)
    let HlsConstructor
    try {
      HlsConstructor = await loadHlsLibrary()
    } catch (error) {
      console.error('HLS kutubxonasini yuklab bo‘lmadi.', error)
    }
    if (
      hlsRequest !== watchHlsRequest ||
      playerModal.hidden ||
      activePlaybackMode !== 'watch'
    ) return
    if (HlsConstructor?.isSupported()) {
      hlsInstance = new HlsConstructor({
        enableWorker: true,
        lowLatencyMode: true,
        capLevelToPlayerSize: false
      })
      hlsInstance.loadSource(url)
      hlsInstance.attachMedia(video)
      restorePlaybackTime(video, resumeTime)
      savePlaybackResume('watch', video, true, resumeTime)
      hlsInstance.on(HlsConstructor.Events.ERROR, (_event, data) => {
        if (!data.fatal) return
        showVideoPlaybackMessage(video, playerMessage, data)
      })
    } else {
      video.src = url
      restorePlaybackTime(video, resumeTime)
      savePlaybackResume('watch', video, true, resumeTime)
    }
  } else {
    video.src = url
    restorePlaybackTime(video, resumeTime)
    savePlaybackResume('watch', video, true, resumeTime)
  }
  requestAnimationFrame(() => {
    playerPanel.scrollTop = 0
  })
  if (embedUrl) return
  if (hlsInstance && url.toLowerCase().includes('.m3u8')) return
}

document.getElementById('detailPlay').addEventListener('click', startDetailPlayback)
document.getElementById('detailInlineStart')?.addEventListener('click', startDetailPlayback)
document.getElementById('detailDownloadAction')?.addEventListener('click', () => {
  document.getElementById('detailDownloadSection').scrollIntoView({behavior: 'smooth', block: 'center'})
})
document.getElementById('detailInlineVideo')?.addEventListener('error', () => {
  const video = document.getElementById('detailInlineVideo')
  if (!video.currentSrc) return
  const message = document.getElementById('detailInlineMessage')
  showVideoPlaybackMessage(video, message)
})
document.getElementById('detailInlineVideo')?.addEventListener('canplay', () => {
  document.getElementById('detailInlineMessage').hidden = true
})

document.getElementById('videoPlayer').addEventListener('error', () => {
  const video = document.getElementById('videoPlayer')
  if (!video.currentSrc) return
  const message = document.getElementById('playerMessage')
  showVideoPlaybackMessage(video, message)
})

document.getElementById('videoPlayer').addEventListener('canplay', () => {
  document.getElementById('playerMessage').hidden = true
})

document.getElementById('videoPlayer').addEventListener('timeupdate', event => {
  if (!isAuthenticated && event.currentTarget.currentTime >= 30) {
    anonymousPlaybackQualified = true
  }
  if (!playerModal.hidden) savePlaybackResume('watch', event.currentTarget)
})
document.getElementById('videoPlayer').addEventListener('ended', () => {
  if (!isAuthenticated && anonymousPlaybackStartedAt) anonymousPlaybackQualified = true
  if (activePlaybackMode === 'watch') clearPlaybackResume()
})
document.getElementById('detailInlineVideo')?.addEventListener('timeupdate', event => {
  if (!document.getElementById('detailModal').hidden) {
    savePlaybackResume('detail', event.currentTarget)
  }
})
document.getElementById('detailInlineVideo')?.addEventListener('ended', () => {
  if (activePlaybackMode === 'detail') clearPlaybackResume()
})
window.addEventListener('pagehide', () => {
  const video = activePlaybackMode === 'watch'
    ? document.getElementById('videoPlayer')
    : document.getElementById('detailInlineVideo')
  const modal = activePlaybackMode === 'watch'
    ? playerModal
    : document.getElementById('detailModal')
  if (video && modal && !modal.hidden) {
    savePlaybackResume(activePlaybackMode, video, true)
  }
})

document.addEventListener('error', event => {
  const image = event.target
  if (!(image instanceof HTMLImageElement)) return
  if (image.id === 'detailPoster') {
    image.closest('.detail-video-wrap')?.classList.add('no-poster')
    return
  }
  if (image.classList.contains('premiere-card-image')) {
    image.remove()
    image.closest('.premiere-card')?.classList.add('no-poster')
    return
  }
  const card = image.closest('.poster')
  if (!card) return
  const title = image.alt || card.dataset.player || 'Video'
  const placeholder = document.createElement('div')
  placeholder.className = 'poster-placeholder'
  placeholder.textContent = title.trim().charAt(0).toUpperCase() || 'V'
  image.replaceWith(placeholder)
}, true)

document.getElementById('closeDetail').addEventListener('click', () => {
  stopDetailEpisodesRefresh()
  resetDetailInlinePlayer()
  resetVideoPageTitle()
  document.getElementById('detailModal').hidden = true
  if (activePlaybackMode === 'detail') clearPlaybackResume()
  if (siteFooter?.parentNode === document.querySelector('.detail-panel')) restoreSiteFooter()
  document.body.style.overflow = ''
  if (location.hash.startsWith('#watch/')) location.hash = contentReturnHash
  schedulePendingPublicCatalogReloadCheck()
})

document.getElementById('detailModal').addEventListener('click', event => {
  if (event.target === event.currentTarget) document.getElementById('closeDetail').click()
})
document.querySelectorAll('.brand-home').forEach(logo => {
  logo.addEventListener('click', event => {
    event.preventDefault()
    anonymousPlaybackStartedAt = 0
    anonymousPlaybackQualified = false
    if (!playerModal.hidden) document.getElementById('closePlayer').click()
    stopDetailEpisodesRefresh()
    if (activePlaybackMode === 'detail') {
      clearPlaybackResume()
      resetDetailInlinePlayer()
    }
    document.getElementById('detailModal').hidden = true
    while (siteFooter?.parentNode !== siteFooterHome.parentNode && siteFooterPositions.length) {
      restoreSiteFooter()
    }
    document.getElementById('authModal').hidden = true
    document.getElementById('profilePanel').hidden = true
    document.body.style.overflow = ''
    if (location.hash !== '#home') location.hash = 'home'
    else {
      showPublicView('home')
      window.scrollTo({top: 0, behavior: 'smooth'})
    }
  })
})
function stopWatchPlayer(allowRegistrationPrompt = true) {
  stopWatchEpisodesRefresh()
  resetVideoPageTitle()
  watchHlsRequest += 1
  const promptForRegistration = allowRegistrationPrompt
    && !isAuthenticated
    && anonymousPlaybackStartedAt
    && !registrationPromptShown
    && (anonymousPlaybackQualified || Date.now() - anonymousPlaybackStartedAt >= 30000)
  const video = document.getElementById('videoPlayer')
  video.pause()
  video.currentTime = 0
  clearPlaybackResume()
  if (hlsInstance) {
    hlsInstance.destroy()
    hlsInstance = null
  }
  video.removeAttribute('src')
  video.removeAttribute('poster')
  video.load()
  video.hidden = false
  document.getElementById('videoEmbedHost').replaceChildren()
  document.getElementById('videoEmbedHost').hidden = true
  document.getElementById('playerMessage').hidden = true
  playerModal.hidden = true
  restoreSiteFooter()
  document.getElementById('videoTapZone').hidden = true
  document.getElementById('videoTouchControls').hidden = true
  youtubeEmbedFrame = null
  anonymousPlaybackStartedAt = 0
  anonymousPlaybackQualified = false
  if (location.hash.startsWith('#watch/')) {
    const returnHash = contentReturnHash.startsWith('#watch/') ? '#home' : contentReturnHash
    history.replaceState(history.state, '', returnHash)
    lastSectionHash = returnHash
  }
  if (promptForRegistration) {
    registrationPromptShown = true
    openAuthModal(true)
  }
  schedulePendingPublicCatalogReloadCheck()
}

document.getElementById('closePlayer').addEventListener('click', () => stopWatchPlayer())

let playerControlsHideTimer = 0

function isPlayerFullscreen() {
  const player = document.querySelector('.player-modal')
  return document.fullscreenElement === player || Boolean(player?.classList.contains('is-mobile-fullscreen'))
}

function schedulePlayerControlsHide() {
  const player = document.querySelector('.player-modal')
  window.clearTimeout(playerControlsHideTimer)
  if (!player || !isPlayerFullscreen()) return
  player.classList.remove('controls-hidden')
  playerControlsHideTimer = window.setTimeout(() => {
    if (isPlayerFullscreen()) player.classList.add('controls-hidden')
  }, 2000)
}

function togglePlayerControlsVisibility() {
  const player = document.querySelector('.player-modal')
  if (!player || !isPlayerFullscreen()) return
  if (player.classList.contains('controls-hidden')) {
    schedulePlayerControlsHide()
  } else {
    window.clearTimeout(playerControlsHideTimer)
    player.classList.add('controls-hidden')
  }
}

function syncPlayerLandscape() {
  const player = document.querySelector('.player-modal')
  const isMobileLandscape = !playerModal.hidden &&
    window.matchMedia('(max-width: 1024px) and (orientation: landscape)').matches
  player?.classList.toggle('is-mobile-landscape', isMobileLandscape)
  playerModal.classList.toggle('is-mobile-landscape', isMobileLandscape)
}

async function togglePlayerFullscreen() {
  const player = document.querySelector('.player-modal')
  const video = document.getElementById('videoPlayer')
  try {
    if (document.fullscreenElement) {
      await document.exitFullscreen()
      screen.orientation?.unlock?.()
      window.clearTimeout(playerControlsHideTimer)
      player.classList.remove('is-mobile-fullscreen', 'is-mobile-landscape')
      player.classList.remove('controls-hidden')
      playerModal.classList.remove('is-mobile-landscape')
    } else if (player.requestFullscreen) {
      await player.requestFullscreen()
      player.classList.add('is-mobile-fullscreen')
      player.classList.toggle('is-mobile-landscape', window.matchMedia('(orientation:landscape)').matches)
      playerModal.classList.toggle('is-mobile-landscape', window.matchMedia('(orientation:landscape)').matches)
      if (window.matchMedia('(max-width: 1024px)').matches) {
        try {
          await screen.orientation?.lock?.('landscape')
        } catch (error) {
          console.info('Qurilma ekran yo‘nalishini avtomatik o‘zgartira olmaydi.', error)
        }
      }
      schedulePlayerControlsHide()
    } else if (player.webkitRequestFullscreen) {
      player.webkitRequestFullscreen()
      player.classList.add('is-mobile-fullscreen')
      player.classList.toggle('is-mobile-landscape', window.matchMedia('(orientation:landscape)').matches)
      playerModal.classList.toggle('is-mobile-landscape', window.matchMedia('(orientation:landscape)').matches)
      schedulePlayerControlsHide()
    } else if (typeof video.webkitEnterFullscreen === 'function') {
      video.webkitEnterFullscreen()
      player.classList.add('is-mobile-fullscreen')
      player.classList.toggle('is-mobile-landscape', window.matchMedia('(orientation:landscape)').matches)
      playerModal.classList.toggle('is-mobile-landscape', window.matchMedia('(orientation:landscape)').matches)
      schedulePlayerControlsHide()
    }
  } catch (error) {
    const message = document.getElementById('playerMessage')
    message.textContent = 'To‘liq ekran rejimini ochib bo‘lmadi.'
    message.hidden = false
    console.error('Video fullscreen request failed.', error)
  }
}

document.getElementById('expandPlayer').addEventListener('click', togglePlayerFullscreen)
document.addEventListener('fullscreenchange', () => {
  const player = document.querySelector('.player-modal')
  if (!player) return
  if (document.fullscreenElement === player) {
    player.classList.add('is-mobile-fullscreen')
    player.classList.toggle('is-mobile-landscape', window.matchMedia('(orientation:landscape)').matches)
    playerModal.classList.toggle('is-mobile-landscape', window.matchMedia('(orientation:landscape)').matches)
    schedulePlayerControlsHide()
  } else if (!document.fullscreenElement) {
    screen.orientation?.unlock?.()
    window.clearTimeout(playerControlsHideTimer)
    player.classList.remove('is-mobile-fullscreen', 'is-mobile-landscape')
    player.classList.remove('controls-hidden')
    playerModal.classList.remove('is-mobile-landscape')
  }
})
document.addEventListener('fullscreenchange', () => {
  const stage = document.getElementById('detailInlineStage')
  if (!stage) return
  if (document.fullscreenElement === stage || document.webkitFullscreenElement === stage) {
    scheduleDetailInlineControlsHide()
  } else if (!document.fullscreenElement && !document.webkitFullscreenElement) {
    window.clearTimeout(detailInlineControlsHideTimer)
    stage.classList.remove('controls-hidden')
  }
})
window.addEventListener('orientationchange', syncPlayerLandscape)
window.addEventListener('resize', syncPlayerLandscape)
const playerVideo = document.getElementById('videoPlayer')
const detailInlineVideoForControls = document.getElementById('detailInlineVideo')
const detailInlineVolumeSlider = document.getElementById('detailInlineVolume')
const detailInlineMuteButton = document.getElementById('detailInlineMute')
const detailInlineOverlayVolumeSlider = document.getElementById('detailInlineOverlayVolume')
const detailInlineOverlayMuteButton = document.getElementById('detailInlineOverlayMute')
let youtubePlayerPaused = false
let youtubePlayerMuted = false
let youtubePlayerVolume = 0.7
let lastUnmutedPlayerVolume = 0.7
let lastUnmutedDetailVolume = 0.7
let youtubeEmbedFrame = null

function sendYouTubeCommand(func, args = '') {
  if (!youtubeEmbedFrame?.contentWindow) return
  youtubeEmbedFrame.contentWindow.postMessage(JSON.stringify({
    event: 'command',
    func,
    args
  }), '*')
}

function syncTouchPlayIcon() {
  const isPaused = youtubeEmbedFrame
    ? youtubePlayerPaused
    : playerVideo.paused
  const icon = isPaused ? '▶' : 'Ⅱ'
  const button = document.getElementById('videoTouchPlay')
  const tapIcon = document.getElementById('videoTapIcon')
  const tapZone = document.getElementById('videoTapZone')
  if (button) button.textContent = icon
  if (button) button.setAttribute('aria-label', isPaused ? 'Videoni davom ettirish' : 'Videoni to‘xtatish')
  if (tapIcon) tapIcon.textContent = icon
  tapZone?.classList.toggle('is-paused', isPaused)
}

function toggleActiveVideo() {
  if (youtubeEmbedFrame) {
    const message = document.getElementById('playerMessage')
    if (!navigator.onLine) {
      showVideoPlaybackMessage(playerVideo, message, {name: 'NetworkError'})
      return
    }
    message.hidden = true
    youtubePlayerPaused = !youtubePlayerPaused
    sendYouTubeCommand(youtubePlayerPaused ? 'pauseVideo' : 'playVideo')
  } else if (playerVideo.paused) {
    const message = document.getElementById('playerMessage')
    message.hidden = true
    playerVideo.play().catch(error => showVideoPlaybackMessage(playerVideo, message, error))
  } else {
    playerVideo.pause()
  }
  syncTouchPlayIcon()
  const tapZone = document.getElementById('videoTapZone')
  if (tapZone) {
    tapZone.classList.add('show-icon')
    window.clearTimeout(tapZone.hideTimer)
    tapZone.hideTimer = window.setTimeout(() => tapZone.classList.remove('show-icon'), 700)
  }
}

function toggleActiveMute() {
  if (youtubeEmbedFrame) {
    youtubePlayerMuted = !youtubePlayerMuted
    if (youtubePlayerMuted) {
      sendYouTubeCommand('mute')
    } else {
      sendYouTubeCommand('unMute')
      sendYouTubeCommand('setVolume', Math.round(youtubePlayerVolume * 100))
    }
  } else {
    if (playerVideo.muted || playerVideo.volume === 0) {
      playerVideo.muted = false
      if (playerVideo.volume === 0) playerVideo.volume = lastUnmutedPlayerVolume
    } else {
      lastUnmutedPlayerVolume = playerVideo.volume
      playerVideo.muted = true
    }
  }
  syncTouchMuteIcon()
  syncPlayerVolumeControls()
}

function syncTouchMuteIcon() {
  const muted = youtubeEmbedFrame
    ? youtubePlayerMuted
    : playerVideo.muted || playerVideo.volume === 0
  const icon = muted ? '🔇' : '🔊'
  const muteButton = document.getElementById('videoTouchMute')
  muteButton?.replaceChildren(document.createTextNode(icon))
  if (muteButton) muteButton.setAttribute('aria-label', muted ? 'Ovozni yoqish' : 'Ovozni o‘chirish')
}

function syncPlayerVolumeControls() {
  const muted = youtubeEmbedFrame
    ? youtubePlayerMuted
    : playerVideo.muted || playerVideo.volume === 0
  const volume = youtubeEmbedFrame ? youtubePlayerVolume : playerVideo.volume
  const volumeSlider = document.getElementById('videoVolume')
  if (volumeSlider) {
    volumeSlider.value = muted ? '0' : String(volume)
    volumeSlider.setAttribute('aria-valuetext', `${Math.round((muted ? 0 : volume) * 100)}%`)
  }
  syncTouchMuteIcon()
}

function syncDetailInlineVolumeControls() {
  const muted = detailInlineVideoForControls.muted || detailInlineVideoForControls.volume === 0
  const volume = detailInlineVideoForControls.volume
  const volumeValue = muted ? '0' : String(volume)
  const volumeLabel = `${Math.round((muted ? 0 : volume) * 100)}%`
  const sliders = [detailInlineVolumeSlider, detailInlineOverlayVolumeSlider]
  sliders.forEach(slider => {
    if (!slider) return
    slider.value = volumeValue
    slider.setAttribute('aria-valuetext', volumeLabel)
  })
  const muteButtons = [detailInlineMuteButton, detailInlineOverlayMuteButton]
  muteButtons.forEach(button => {
    if (!button) return
    button.textContent = muted ? '🔇' : '🔊'
    button.setAttribute('aria-label', muted ? 'Ovozni yoqish' : 'Ovozni o‘chirish')
  })
}

function formatPlayerTime(value) {
  const totalSeconds = Number.isFinite(value) && value > 0 ? Math.floor(value) : 0
  const hours = Math.floor(totalSeconds / 3600)
  const minutes = Math.floor((totalSeconds % 3600) / 60)
  const seconds = String(totalSeconds % 60).padStart(2, '0')
  return hours
    ? `${hours}:${String(minutes).padStart(2, '0')}:${seconds}`
    : `${minutes}:${seconds}`
}

function bindPlayerProgress(video, range, currentLabel, durationLabel) {
  const sync = () => {
    const duration = Number.isFinite(video.duration) ? video.duration : 0
    const currentTime = Number.isFinite(video.currentTime) ? video.currentTime : 0
    const max = Number(range.max) || 1000
    range.disabled = duration <= 0
    range.value = duration > 0
      ? String(Math.round((currentTime / duration) * max))
      : '0'
    range.setAttribute(
      'aria-valuetext',
      `${formatPlayerTime(currentTime)} / ${formatPlayerTime(duration)}`
    )
    currentLabel.textContent = formatPlayerTime(currentTime)
    durationLabel.textContent = formatPlayerTime(duration)
  }
  const seek = () => {
    if (!Number.isFinite(video.duration) || video.duration <= 0) return
    video.currentTime = (Number(range.value) / (Number(range.max) || 1000)) * video.duration
  }

  range.addEventListener('input', seek)
  video.addEventListener('timeupdate', sync)
  video.addEventListener('durationchange', sync)
  video.addEventListener('loadedmetadata', sync)
  sync()
  return sync
}

function syncDetailInlinePlayIcon() {
  const isPaused = detailInlineVideoForControls.paused
  const centerButton = document.getElementById('detailInlineCenterPlay')
  const overlayPlayButton = document.getElementById('detailInlineOverlayPlay')
  const stage = document.getElementById('detailInlineStage')
  const label = isPaused ? 'Videoni davom ettirish' : 'Videoni to‘xtatish'
  if (centerButton) {
    centerButton.textContent = isPaused ? '▶' : 'Ⅱ'
    centerButton.setAttribute('aria-label', label)
    centerButton.hidden = !isPaused || !stage?.classList.contains('has-custom-video')
  }
  if (overlayPlayButton) {
    overlayPlayButton.textContent = isPaused ? '▶' : 'Ⅱ'
    overlayPlayButton.setAttribute('aria-label', label)
  }
}

function toggleDetailInlinePlayback() {
  if (detailInlineVideoForControls.paused) {
    const message = document.getElementById('detailInlineMessage')
    message.hidden = true
    detailInlineVideoForControls.play().catch(error => {
      showVideoPlaybackMessage(detailInlineVideoForControls, message, error)
    })
  } else {
    detailInlineVideoForControls.pause()
  }
}

let detailInlineControlsHideTimer = 0

function isDetailInlineFullscreen() {
  const stage = document.getElementById('detailInlineStage')
  return document.fullscreenElement === stage || document.webkitFullscreenElement === stage
}

function scheduleDetailInlineControlsHide() {
  const stage = document.getElementById('detailInlineStage')
  window.clearTimeout(detailInlineControlsHideTimer)
  if (!stage || !isDetailInlineFullscreen()) return
  stage.classList.remove('controls-hidden')
  detailInlineControlsHideTimer = window.setTimeout(() => {
    if (isDetailInlineFullscreen()) stage.classList.add('controls-hidden')
  }, 2000)
}

function toggleDetailInlineControlsVisibility() {
  const stage = document.getElementById('detailInlineStage')
  if (!stage || !isDetailInlineFullscreen()) return
  if (stage.classList.contains('controls-hidden')) {
    scheduleDetailInlineControlsHide()
  } else {
    window.clearTimeout(detailInlineControlsHideTimer)
    stage.classList.add('controls-hidden')
  }
}

async function toggleDetailInlineFullscreen() {
  const stage = document.getElementById('detailInlineStage')
  const video = detailInlineVideoForControls
  try {
    if (document.fullscreenElement === stage) {
      await document.exitFullscreen()
      window.clearTimeout(detailInlineControlsHideTimer)
      stage.classList.remove('controls-hidden')
    } else {
      const requestFullscreen = stage.requestFullscreen || stage.webkitRequestFullscreen
      if (requestFullscreen) {
        await requestFullscreen.call(stage)
        if (window.matchMedia('(max-width: 1024px)').matches) {
          try {
            await screen.orientation?.lock?.('landscape')
          } catch (orientationError) {
            console.info('Qurilma ekran yo‘nalishini avtomatik o‘zgartira olmaydi.', orientationError)
          }
        }
        scheduleDetailInlineControlsHide()
      } else if (
        window.matchMedia('(max-width: 700px)').matches &&
        typeof video.webkitEnterFullscreen === 'function'
      ) {
        video.webkitEnterFullscreen()
      } else {
        throw new Error('Fullscreen API is not supported')
      }
    }
  } catch (error) {
    const message = document.getElementById('detailInlineMessage')
    message.textContent = 'To‘liq ekran rejimini ochib bo‘lmadi.'
    message.hidden = false
    console.error('Inline video fullscreen request failed.', error)
  }
}

playerVideo.setAttribute('controlslist', 'nodownload noplaybackrate noremoteplayback')
playerVideo.controls = false
detailInlineVideoForControls.setAttribute('controlslist', 'nodownload noplaybackrate noremoteplayback')
detailInlineVideoForControls.disablePictureInPicture = true
detailInlineVideoForControls.controls = false
bindPlayerProgress(
  playerVideo,
  document.getElementById('videoSeek'),
  document.getElementById('videoCurrentTime'),
  document.getElementById('videoDuration')
)
bindPlayerProgress(
  detailInlineVideoForControls,
  document.getElementById('detailInlineSeek'),
  document.getElementById('detailInlineCurrentTime'),
  document.getElementById('detailInlineDuration')
)
bindPlayerProgress(
  detailInlineVideoForControls,
  document.getElementById('detailInlineOverlaySeek'),
  document.getElementById('detailInlineOverlayCurrentTime'),
  document.getElementById('detailInlineOverlayDuration')
)
detailInlineVideoForControls.addEventListener('volumechange', () => {
  if (!detailInlineVideoForControls.muted && detailInlineVideoForControls.volume > 0) {
    lastUnmutedDetailVolume = detailInlineVideoForControls.volume
  }
  syncDetailInlineVolumeControls()
})
detailInlineVideoForControls.addEventListener('play', () => {
  syncDetailInlinePlayIcon()
  scheduleDetailInlineControlsHide()
})
detailInlineVideoForControls.addEventListener('pause', () => {
  syncDetailInlinePlayIcon()
  scheduleDetailInlineControlsHide()
})
document.getElementById('detailInlineCenterPlay')?.addEventListener('click', toggleDetailInlinePlayback)
document.getElementById('detailInlineOverlayPlay')?.addEventListener('click', toggleDetailInlinePlayback)
document.getElementById('detailInlineFullscreen')?.addEventListener('click', toggleDetailInlineFullscreen)
document.getElementById('detailInlineExitFullscreen')?.addEventListener('click', toggleDetailInlineFullscreen)
document.getElementById('detailInlineSkipBack')?.addEventListener('click', () => {
  if (Number.isFinite(detailInlineVideoForControls.duration)) {
    detailInlineVideoForControls.currentTime = Math.max(0, detailInlineVideoForControls.currentTime - 10)
  }
})
document.getElementById('detailInlineSkipForward')?.addEventListener('click', () => {
  if (Number.isFinite(detailInlineVideoForControls.duration)) {
    detailInlineVideoForControls.currentTime = Math.min(
      detailInlineVideoForControls.duration,
      detailInlineVideoForControls.currentTime + 10
    )
  }
})
document.getElementById('detailInlineSpeed')?.addEventListener('change', event => {
  detailInlineVideoForControls.playbackRate = Number(event.currentTarget.value)
})
detailInlineVideoForControls.addEventListener('click', event => {
  if (isDetailInlineFullscreen()) {
    event.stopPropagation()
    toggleDetailInlineControlsVisibility()
  } else {
    toggleDetailInlinePlayback()
  }
})
document.getElementById('detailInlineStage')?.addEventListener('click', event => {
  if (!isDetailInlineFullscreen()) return
  if (event.target.closest?.('button,input,select,.detail-inline-overlay-controls')) {
    scheduleDetailInlineControlsHide()
    return
  }
  toggleDetailInlineControlsVisibility()
})
document.getElementById('detailInlineOverlayControls')?.addEventListener('pointermove', scheduleDetailInlineControlsHide)
syncDetailInlinePlayIcon()
detailInlineVolumeSlider?.addEventListener('input', event => {
  const volume = Number(event.currentTarget.value)
  if (volume > 0) lastUnmutedDetailVolume = volume
  detailInlineVideoForControls.volume = volume
  detailInlineVideoForControls.muted = volume === 0
  syncDetailInlineVolumeControls()
})
detailInlineOverlayVolumeSlider?.addEventListener('input', event => {
  const volume = Number(event.currentTarget.value)
  if (volume > 0) lastUnmutedDetailVolume = volume
  detailInlineVideoForControls.volume = volume
  detailInlineVideoForControls.muted = volume === 0
  syncDetailInlineVolumeControls()
})
function toggleDetailInlineMute() {
  if (detailInlineVideoForControls.muted || detailInlineVideoForControls.volume === 0) {
    detailInlineVideoForControls.muted = false
    if (detailInlineVideoForControls.volume === 0) {
      detailInlineVideoForControls.volume = lastUnmutedDetailVolume
    }
  } else {
    lastUnmutedDetailVolume = detailInlineVideoForControls.volume
    detailInlineVideoForControls.muted = true
  }
  syncDetailInlineVolumeControls()
}
detailInlineMuteButton?.addEventListener('click', toggleDetailInlineMute)
detailInlineOverlayMuteButton?.addEventListener('click', toggleDetailInlineMute)
syncDetailInlineVolumeControls()
playerVideo.addEventListener('volumechange', () => {
  if (!playerVideo.muted && playerVideo.volume > 0) lastUnmutedPlayerVolume = playerVideo.volume
  syncPlayerVolumeControls()
})
playerVideo.addEventListener('play', syncTouchPlayIcon)
playerVideo.addEventListener('pause', syncTouchPlayIcon)
syncPlayerVolumeControls()
document.getElementById('videoVolume')?.addEventListener('input', event => {
  const volume = Number(event.currentTarget.value)
  if (youtubeEmbedFrame) {
    youtubePlayerVolume = volume
    youtubePlayerMuted = volume === 0
    sendYouTubeCommand(volume === 0 ? 'mute' : 'unMute')
    if (volume > 0) sendYouTubeCommand('setVolume', Math.round(volume * 100))
  } else {
    if (volume > 0) lastUnmutedPlayerVolume = volume
    playerVideo.volume = volume
    playerVideo.muted = volume === 0
  }
  syncPlayerVolumeControls()
})
document.getElementById('videoTapZone')?.addEventListener('click', () => {
  if (isPlayerFullscreen()) {
    togglePlayerControlsVisibility()
  } else {
    toggleActiveVideo()
  }
})
document.getElementById('videoTouchPlay')?.addEventListener('click', toggleActiveVideo)
document.getElementById('videoTouchMute')?.addEventListener('click', toggleActiveMute)
document.getElementById('videoTouchControls')?.addEventListener('click', schedulePlayerControlsHide)
document.getElementById('videoTouchControls')?.addEventListener('pointermove', schedulePlayerControlsHide)
document.getElementById('videoSkipBack')?.addEventListener('click', () => {
  if (Number.isFinite(playerVideo.duration)) {
    playerVideo.currentTime = Math.max(0, playerVideo.currentTime - 10)
  }
})
document.getElementById('videoSkipForward')?.addEventListener('click', () => {
  if (Number.isFinite(playerVideo.duration)) {
    playerVideo.currentTime = Math.min(playerVideo.duration, playerVideo.currentTime + 10)
  }
})
document.getElementById('videoSpeed')?.addEventListener('change', event => {
  playerVideo.playbackRate = Number(event.currentTarget.value)
})
document.getElementById('videoPictureInPicture')?.addEventListener('click', async () => {
  try {
    if (document.pictureInPictureElement === playerVideo) {
      await document.exitPictureInPicture()
    } else {
      await playerVideo.requestPictureInPicture()
    }
  } catch (error) {
    const message = document.getElementById('playerMessage')
    message.textContent = 'Kichik oynada ko‘rish rejimi mavjud emas.'
    message.hidden = false
    console.error('Picture-in-picture request failed.', error)
  }
})
document.getElementById('videoTouchFullscreen')?.addEventListener('click', togglePlayerFullscreen)

document.querySelector('.player-backdrop').addEventListener('click', event => {
  if (event.target === event.currentTarget) document.getElementById('closePlayer').click()
})

document.addEventListener('keydown', event => {
  if (event.key === 'Escape' && document.getElementById('kinoonAiModal') && !document.getElementById('kinoonAiModal').hidden) {
    closeKinoonAi()
  } else if (event.key === 'Escape' && mobileMenu && !mobileMenu.hidden) {
    closeMobileMenu()
  } else if (event.key === 'Escape' && footerPanelElement && !footerPanelElement.hidden) {
    closeFooterPanel()
  } else if (event.key === 'Escape' && !playerModal.hidden && !document.fullscreenElement) {
    document.getElementById('closePlayer').click()
  } else if (event.key === 'Escape' && !authModal.hidden) {
    document.getElementById('closeAuthModal').click()
  } else if (event.key === 'Escape' && document.getElementById('detailModal') && !document.getElementById('detailModal').hidden) {
    document.getElementById('closeDetail').click()
  }
})

let hlsInstance = null
let watchHlsRequest = 0
document.querySelectorAll('[data-section]').forEach(button => {
  button.addEventListener('click', () => {
    closeMobileMenu()
    const section = button.dataset.section
    const language = button.dataset.language
    const languageFilteredSections = ['catalog', 'serials', 'anime']
    if (languageFilteredSections.includes(section)) {
      catalogGenreFilter = 'all'
      catalogYearFilter = 'all'
      catalogLanguageFilter = language || 'all'
    }
    const route = language ? `#${section}/${language}` : `#${section}`
    searchInput.value = ''
    clearSearchButton.hidden = true
    searchGrid.replaceChildren()
    searchCount.textContent = ''
    searchEmpty.hidden = true
    lastSectionHash = route
    if (location.hash !== route) location.hash = route
    showPublicView(section)
  })
})

let lastPublicSection = 'home'
let lastSectionHash = '#home'
let mobileSearchPanelOpen = false
let mobileSearchReturnSection = 'home'
let mobileSearchReturnScroll = 0
let mobileSearchPreviousOverflow = ''
let mobileSearchCloseTimer

function closeMobileSearchPanel() {
  if (!mobileSearchPanelOpen) return
  const searchView = document.getElementById('searchResults')
  window.clearTimeout(mobileSearchCloseTimer)
  searchView.classList.remove('is-open')
  searchView.classList.add('is-closing')
  searchInput.blur()
  document.body.style.overflow = mobileSearchPreviousOverflow
  const delay = window.matchMedia('(prefers-reduced-motion: reduce)').matches ? 0 : 340
  mobileSearchCloseTimer = window.setTimeout(() => {
    searchView.classList.remove('active', 'mobile-search-panel', 'is-closing')
    searchView.removeAttribute('role')
    searchView.removeAttribute('aria-modal')
    restoreSearchForm()
    mobileSearchPanelOpen = false
    showPublicView(mobileSearchReturnSection, true)
    window.scrollTo(0, mobileSearchReturnScroll)
    const route = lastSectionHash || `#${mobileSearchReturnSection}`
    if (location.hash !== route) history.replaceState(null, '', route)
  }, delay)
}

function showPublicView(section, preserveScroll = false) {
  if (mobileSearchPanelOpen && section !== 'search') {
    window.clearTimeout(mobileSearchCloseTimer)
    document.getElementById('searchResults').classList.remove(
      'active', 'mobile-search-panel', 'is-open', 'is-closing'
    )
    mobileSearchPanelOpen = false
    document.getElementById('searchResults').removeAttribute('role')
    document.getElementById('searchResults').removeAttribute('aria-modal')
    restoreSearchForm()
    document.body.style.overflow = mobileSearchPreviousOverflow
  }
  if (section === 'search' && window.matchMedia('(max-width: 600px)').matches) {
    const searchView = document.getElementById('searchResults')
    if (!mobileSearchPanelOpen) {
      mobileSearchReturnSection = lastPublicSection
      mobileSearchReturnScroll = window.scrollY
      mobileSearchPreviousOverflow = document.body.style.overflow
    }
    window.clearTimeout(mobileSearchCloseTimer)
    mobileSearchPanelOpen = true
    document.body.style.overflow = 'hidden'
    moveSearchFormToMobilePanel()
    searchView.setAttribute('role', 'dialog')
    searchView.setAttribute('aria-modal', 'true')
    searchView.classList.remove('is-closing')
    searchView.classList.add('active', 'mobile-search-panel')
    window.requestAnimationFrame(() => searchView.classList.add('is-open'))
    document.querySelectorAll('.bottom-nav button').forEach(item => item.classList.remove('active'))
    document.querySelector('.bottom-nav [data-bottom-action="search"]')?.classList.add('active')
    return
  }
  const activeView = document.querySelector('.public-view.active')
  const isEnteringSection = !activeView || activeView.dataset.view !== section
  document.querySelectorAll('.public-view').forEach(view => {
    view.classList.toggle('active', view.dataset.view === section)
  })
  if (section !== 'search') lastPublicSection = section
  document.querySelectorAll('header nav [data-section], .desktop-sidebar [data-section]').forEach(item => {
    const sidebarLanguageMatches = !item.closest('.desktop-sidebar-options') ||
      !['catalog', 'serials'].includes(section) ||
      (item.dataset.language || 'all') === catalogLanguageFilter
    item.classList.toggle('active', item.dataset.section === section && sidebarLanguageMatches)
  })
  document.querySelectorAll('.bottom-nav button').forEach(item => item.classList.remove('active'))
  document.querySelector(`.bottom-nav [data-section="${section}"]`)?.classList.add('active')
  document.querySelector('.bottom-nav [data-bottom-action="search"]')?.classList.toggle('active', section === 'search')
  if (['catalog', 'serials', 'anime'].includes(section)) renderCatalogView(section)
  if (section === 'actors') loadActorDirectory()
  if (!preserveScroll && (section !== 'search' || isEnteringSection)) {
    window.scrollTo({top: 0, behavior: 'smooth'})
  }
}

const actorsGrid = document.getElementById('actorsGrid')
const actorsSearch = document.getElementById('actorsSearch')
const actorsRegions = document.getElementById('actorsRegions')
const actorsStatus = document.getElementById('actorsStatus')
const actorDetailsModal = document.getElementById('actorDetailsModal')
let actorDirectory = []
let actorDirectoryPromise = null
let actorRegionFilter = 'all'
let actorPortraitObserver = null
let activeActorDetailsName = ''
let actorModalPreviousOverflow = ''
let actorModalReturnFocus = null
const actorPortraitCache = new Map()
const actorPortraitRequests = new Map()
const actorSummaryCache = new Map()
const actorSummaryRequests = new Map()

function actorInitials(name) {
  return name.split(/\s+/).slice(0, 2).map(part => part[0] || '').join('').toUpperCase()
}

function loadActorDirectory() {
  if (actorDirectory.length) {
    renderActorCards()
    return Promise.resolve()
  }
  if (!actorDirectoryPromise) {
    actorsStatus.textContent = 'Aktyorlar ro‘yxati yuklanmoqda…'
    actorDirectoryPromise = fetch('/static/actors.json')
      .then(response => {
        if (!response.ok) throw new Error(`Ro‘yxatni yuklashda HTTP ${response.status}`)
        return response.json()
      })
      .then(groups => {
        if (!Array.isArray(groups) || groups.some(group =>
          typeof group.region !== 'string' || !Array.isArray(group.names)
        )) throw new Error('Aktyorlar ro‘yxati noto‘g‘ri formatda')
        const seenNames = new Set()
        actorDirectory = groups.flatMap(group => group.names
          .filter(name => typeof name === 'string' && name.trim())
          .map(name => ({name: name.trim(), region: group.region}))
          .filter(actor => {
            const key = actor.name.toLocaleLowerCase()
            if (seenNames.has(key)) return false
            seenNames.add(key)
            return true
          }))
          .map((actor, index) => ({...actor, rank: index + 1}))
        renderActorRegionFilters(groups.map(group => group.region))
        renderActorCards()
        actorsStatus.textContent = ''
      })
      .catch(error => {
        actorDirectoryPromise = null
        actorsStatus.textContent = 'Aktyorlar ro‘yxatini yuklab bo‘lmadi. Sahifani yangilab qayta urinib ko‘ring.'
        console.error('Aktyorlar ro‘yxati yuklanmadi.', error)
      })
  }
  return actorDirectoryPromise
}

function renderActorRegionFilters(regions) {
  const filters = [['all', 'Barchasi'], ...regions.map(region => [region, region])]
  actorsRegions.replaceChildren(...filters.map(([value, label]) => {
    const button = document.createElement('button')
    button.type = 'button'
    button.dataset.actorRegion = value
    button.textContent = label
    button.classList.toggle('active', value === actorRegionFilter)
    return button
  }))
}

function normalizeActorSearch(value) {
  return value.toLocaleLowerCase().normalize('NFD').replace(/[\u0300-\u036f]/g, '')
}

function renderActorCards() {
  const query = normalizeActorSearch(actorsSearch.value.trim())
  const visibleActors = actorDirectory.filter(actor =>
    (actorRegionFilter === 'all' || actor.region === actorRegionFilter) &&
    (!query || normalizeActorSearch(`${actor.name} ${actor.region}`).includes(query))
  )
  document.getElementById('actorsTotal').textContent = `Ro‘yxatda ${actorDirectory.length} ta aktyor`
  document.getElementById('actorsResultCount').textContent = `${visibleActors.length} ta aktyor`
  if (actorPortraitObserver) actorPortraitObserver.disconnect()
  actorsGrid.replaceChildren()
  if (!visibleActors.length) {
    const empty = document.createElement('p')
    empty.className = 'actors-empty'
    empty.textContent = 'Bu qidiruv bo‘yicha aktyor topilmadi.'
    actorsGrid.appendChild(empty)
    return
  }
  const cards = visibleActors.map(actor => {
    const card = document.createElement('button')
    card.type = 'button'
    card.className = 'actor-card'
    card.dataset.actorName = actor.name
    card.setAttribute('aria-label', `${actor.name} — ${actor.region}`)

    const imageWrap = document.createElement('span')
    imageWrap.className = 'actor-card-image'
    const placeholder = document.createElement('span')
    placeholder.className = 'actor-image-placeholder'
    placeholder.textContent = actorInitials(actor.name)
    placeholder.setAttribute('aria-hidden', 'true')
    const image = document.createElement('img')
    image.alt = `${actor.name} portreti`
    image.loading = 'lazy'
    image.hidden = true
    const rank = document.createElement('span')
    rank.className = 'actor-rank'
    rank.textContent = String(actor.rank)
    imageWrap.append(placeholder, image, rank)

    const info = document.createElement('span')
    info.className = 'actor-card-info'
    const name = document.createElement('strong')
    name.textContent = actor.name
    const region = document.createElement('small')
    region.textContent = actor.region
    info.append(name, region)
    card.append(imageWrap, info)
    return card
  })
  actorsGrid.replaceChildren(...cards)
  if (typeof IntersectionObserver === 'function') {
    actorPortraitObserver = new IntersectionObserver(entries => {
      entries.forEach(entry => {
        if (!entry.isIntersecting) return
        actorPortraitObserver.unobserve(entry.target)
        loadActorCardPortrait(entry.target)
      })
    }, {rootMargin: '220px'})
    cards.forEach(card => actorPortraitObserver.observe(card))
  } else {
    cards.slice(0, 12).forEach(loadActorCardPortrait)
  }
}

function loadActorCardPortrait(card) {
  const actor = actorDirectory.find(item => item.name === card.dataset.actorName)
  if (!actor) return
  const image = card.querySelector('img')
  const placeholder = card.querySelector('.actor-image-placeholder')
  getActorPortrait(actor).then(photo => {
    if (!card.isConnected) return
    if (!photo) {
      placeholder.textContent = `${actorInitials(actor.name)} · Rasm yo‘q`
      return
    }
    setActorPortrait(image, placeholder, photo, actor.name)
  }).catch(error => {
    if (card.isConnected) placeholder.textContent = `${actorInitials(actor.name)} · Rasm yuklanmadi`
    console.error(`"${actor.name}" portreti yuklanmadi.`, error)
  })
}

function safeExternalUrl(value, allowedHosts) {
  if (!value) return ''
  try {
    const url = new URL(value)
    return url.protocol === 'https:' && allowedHosts.includes(url.hostname) ? url.href : ''
  } catch (error) {
    return ''
  }
}

function metadataText(value) {
  if (!value) return ''
  return new DOMParser().parseFromString(value, 'text/html').body.textContent.trim()
}

function getActorPortrait(actor) {
  if (actorPortraitCache.has(actor.name)) return Promise.resolve(actorPortraitCache.get(actor.name))
  if (actorPortraitRequests.has(actor.name)) return actorPortraitRequests.get(actor.name)
  const params = new URLSearchParams({
    action: 'query',
    generator: 'search',
    gsrsearch: `"${actor.name}" portrait`,
    gsrnamespace: '6',
    gsrlimit: '8',
    prop: 'imageinfo',
    iiprop: 'url|extmetadata',
    iiurlwidth: '600',
    format: 'json',
    origin: '*'
  })
  const request = fetch(`https://commons.wikimedia.org/w/api.php?${params}`)
    .then(response => {
      if (!response.ok) throw new Error(`Wikimedia Commons HTTP ${response.status}`)
      return response.json()
    })
    .then(data => {
      const pages = Object.values(data.query?.pages || {})
        .sort((left, right) => (left.index || 0) - (right.index || 0))
      const skippedImageTerms = /poster|drawing|painting|caricature|signature|logo|stamp/i
      const page = pages.find(candidate => {
        const info = candidate.imageinfo?.[0]
        return info?.thumburl &&
          info.extmetadata?.LicenseShortName?.value &&
          !skippedImageTerms.test(candidate.title || '')
      })
      if (!page) {
        actorPortraitCache.set(actor.name, null)
        return null
      }
      const info = page.imageinfo[0]
      const metadata = info.extmetadata || {}
      const photo = {
        url: safeExternalUrl(info.thumburl, ['thumb.wikimedia.org', 'upload.wikimedia.org']),
        pageUrl: safeExternalUrl(info.descriptionurl, ['commons.wikimedia.org']),
        license: metadataText(metadata.LicenseShortName?.value) || 'Litsenziya',
        licenseUrl: safeExternalUrl(metadata.LicenseUrl?.value, ['creativecommons.org', 'www.gnu.org']),
        artist: metadataText(metadata.Artist?.value)
      }
      actorPortraitCache.set(actor.name, photo.url ? photo : null)
      return photo.url ? photo : null
    })
    .finally(() => actorPortraitRequests.delete(actor.name))
  actorPortraitRequests.set(actor.name, request)
  return request
}

function setActorPortrait(image, placeholder, photo, name) {
  image.dataset.actorName = name
  image.alt = `${name} portreti`
  image.onload = () => {
    if (image.dataset.actorName !== name) return
    image.hidden = false
    placeholder.hidden = true
  }
  image.onerror = () => {
    if (image.dataset.actorName !== name) return
    image.hidden = true
    placeholder.hidden = false
    placeholder.textContent = `${actorInitials(name)} · Rasm yuklanmadi`
  }
  image.src = photo.url
}

function getActorSummary(actor) {
  if (actorSummaryCache.has(actor.name)) return Promise.resolve(actorSummaryCache.get(actor.name))
  if (actorSummaryRequests.has(actor.name)) return actorSummaryRequests.get(actor.name)
  const request = (async () => {
    for (const language of ['uz', 'en']) {
      const title = encodeURIComponent(actor.name.replace(/\s+/g, '_'))
      const response = await fetch(`https://${language}.wikipedia.org/api/rest_v1/page/summary/${title}`)
      if (response.status === 404) continue
      if (!response.ok) throw new Error(`Wikipedia (${language}) HTTP ${response.status}`)
      const data = await response.json()
      if (data.extract && data.content_urls?.desktop?.page) {
        const summary = {
          extract: data.extract,
          language,
          pageUrl: safeExternalUrl(data.content_urls.desktop.page, [`${language}.wikipedia.org`])
        }
        actorSummaryCache.set(actor.name, summary)
        return summary
      }
    }
    actorSummaryCache.set(actor.name, null)
    return null
  })().finally(() => actorSummaryRequests.delete(actor.name))
  actorSummaryRequests.set(actor.name, request)
  return request
}

function addActorAttribution(container, label, href, linkText) {
  container.replaceChildren(document.createTextNode(`${label} `))
  if (!href) {
    container.append(document.createTextNode(linkText))
    return
  }
  const link = document.createElement('a')
  link.href = href
  link.target = '_blank'
  link.rel = 'noopener noreferrer'
  link.textContent = linkText
  container.append(link)
}

function closeActorDetails() {
  if (actorDetailsModal.hidden) return
  actorDetailsModal.hidden = true
  activeActorDetailsName = ''
  document.body.style.overflow = actorModalPreviousOverflow
  if (actorModalReturnFocus?.isConnected) actorModalReturnFocus.focus()
  actorModalReturnFocus = null
}

function openActorDetails(actor) {
  actorModalReturnFocus = document.activeElement
  activeActorDetailsName = actor.name
  actorModalPreviousOverflow = document.body.style.overflow
  actorDetailsModal.hidden = false
  document.body.style.overflow = 'hidden'
  document.getElementById('closeActorDetails').focus()
  document.getElementById('actorDetailsName').textContent = actor.name
  document.getElementById('actorDetailsRegion').textContent = actor.region
  const biography = document.getElementById('actorBiography')
  const bioStatus = document.getElementById('actorBioStatus')
  const bioAttribution = document.getElementById('actorBioAttribution')
  const photoCredit = document.getElementById('actorPhotoCredit')
  const detailsImage = document.getElementById('actorDetailsImage')
  const detailsPlaceholder = document.getElementById('actorDetailsPlaceholder')
  detailsImage.dataset.actorName = actor.name
  detailsImage.hidden = true
  detailsPlaceholder.hidden = false
  detailsPlaceholder.textContent = actorInitials(actor.name)
  biography.textContent = ''
  bioAttribution.replaceChildren()
  photoCredit.replaceChildren()
  bioStatus.textContent = 'Tarjimai hol yuklanmoqda…'

  getActorSummary(actor).then(summary => {
    if (activeActorDetailsName !== actor.name) return
    if (!summary) {
      bioStatus.textContent = 'Wikipedia’da tarjimai hol topilmadi.'
      return
    }
    biography.textContent = summary.extract
    bioStatus.textContent = ''
    addActorAttribution(
      bioAttribution,
      'Matn manbasi:',
      summary.pageUrl,
      `Wikipedia (${summary.language.toUpperCase()})`
    )
    const license = document.createElement('a')
    license.href = 'https://creativecommons.org/licenses/by-sa/4.0/'
    license.target = '_blank'
    license.rel = 'noopener noreferrer'
    license.textContent = 'CC BY-SA'
    bioAttribution.append(document.createTextNode(' · '), license)
  }).catch(error => {
    if (activeActorDetailsName === actor.name) bioStatus.textContent = 'Tarjimai holni hozircha yuklab bo‘lmadi.'
    console.error(`"${actor.name}" tarjimai holi yuklanmadi.`, error)
  })

  getActorPortrait(actor).then(photo => {
    if (activeActorDetailsName !== actor.name) return
    if (!photo) {
      photoCredit.textContent = 'Wikimedia Commons’da erkin litsenziyali portret topilmadi.'
      return
    }
    setActorPortrait(detailsImage, detailsPlaceholder, photo, actor.name)
    addActorAttribution(photoCredit, 'Rasm manbasi:', photo.pageUrl, 'Wikimedia Commons')
    if (photo.artist) photoCredit.append(document.createTextNode(` · Muallif: ${photo.artist}`))
    photoCredit.append(document.createTextNode(' · Litsenziya: '))
    if (photo.licenseUrl) {
      const licenseLink = document.createElement('a')
      licenseLink.href = photo.licenseUrl
      licenseLink.target = '_blank'
      licenseLink.rel = 'noopener noreferrer'
      licenseLink.textContent = photo.license
      photoCredit.append(licenseLink)
    } else {
      photoCredit.append(document.createTextNode(photo.license))
    }
  }).catch(error => {
    if (activeActorDetailsName === actor.name) {
      photoCredit.textContent = 'Portretni hozircha yuklab bo‘lmadi.'
    }
    console.error(`"${actor.name}" portreti yuklanmadi.`, error)
  })
}

actorsSearch.addEventListener('input', renderActorCards)
actorsRegions.addEventListener('click', event => {
  const button = event.target.closest('[data-actor-region]')
  if (!button) return
  actorRegionFilter = button.dataset.actorRegion
  actorsRegions.querySelectorAll('[data-actor-region]').forEach(item => {
    item.classList.toggle('active', item === button)
  })
  renderActorCards()
})
actorsGrid.addEventListener('click', event => {
  const card = event.target.closest('[data-actor-name]')
  if (!card) return
  const actor = actorDirectory.find(item => item.name === card.dataset.actorName)
  if (actor) openActorDetails(actor)
})
document.getElementById('closeActorDetails').addEventListener('click', closeActorDetails)
actorDetailsModal.addEventListener('click', event => {
  if (event.target === actorDetailsModal) closeActorDetails()
})
window.addEventListener('keydown', event => {
  if (event.key === 'Escape') closeActorDetails()
})

const searchInput = document.getElementById('catalogSearch')
const searchForm = document.getElementById('searchForm')
const searchPanelFormHost = document.getElementById('searchPanelFormHost')
const searchFormHome = searchForm.parentElement
const searchFormHomeNextSibling = searchForm.nextSibling
const clearSearchButton = document.getElementById('clearSearch')
const searchGrid = document.getElementById('searchGrid')
const searchCount = document.getElementById('searchCount')
const searchResultsHeading = document.getElementById('searchResultsHeading')
const searchEmpty = document.getElementById('searchEmpty')
const searchItems = JSON.parse(document.getElementById('searchData').textContent || '[]')
const compareText = (left, right) => {
  const first = String(left || '')
  const second = String(right || '')
  return first < second ? -1 : first > second ? 1 : 0
}
const recommendationItems = [...searchItems].sort((a, b) =>
  Number(b.views_count || 0) - Number(a.views_count || 0) ||
  compareText(a.title, b.title)
)

function moveSearchFormToMobilePanel() {
  if (searchForm.parentElement !== searchPanelFormHost) {
    searchPanelFormHost.append(searchForm)
  }
}

function restoreSearchForm() {
  if (searchForm.parentElement === searchFormHome) return
  if (searchFormHomeNextSibling?.parentNode === searchFormHome) {
    searchFormHome.insertBefore(searchForm, searchFormHomeNextSibling)
  } else {
    searchFormHome.append(searchForm)
  }
}
const exploreItems = searchItems.filter(item => ['movie', 'serial'].includes(item.type))
const mostLikedItems = [...exploreItems].sort((a, b) =>
  Number(b.good_likes_count || 0) - Number(a.good_likes_count || 0) ||
  Number(b.views_count || 0) - Number(a.views_count || 0) ||
  compareText(a.title, b.title)
)
const newestItems = searchItems
  .filter(item => item.created_at)
  .sort((a, b) =>
    compareText(b.created_at, a.created_at) ||
    compareText(b.title, a.title)
  )
const rankingItems = searchItems
const searchLanguageNames = {
  uz: 'O‘zbekcha',
  ru: 'Ruscha',
  en: 'Inglizcha',
  kk: 'Qozoqcha',
  tr: 'Turkcha'
}
const exploreModeNames = {
  random: 'Tasodifiy',
  new: 'Yangi',
  liked: 'Ko‘p layk olganlar'
}

function renderExplore(mode = 'random') {
  const rail = document.getElementById('exploreRail')
  if (!rail) return
  let items = mode === 'liked'
    ? [...mostLikedItems]
    : mode === 'new'
      ? [...newestItems.filter(item => item.type !== 'anime')]
      : [...exploreItems]
  items = items.filter(item => isContentAllowedForAge(item.min_age))
  if (mode === 'random') {
    for (let index = items.length - 1; index > 0; index -= 1) {
      const swapIndex = Math.floor(Math.random() * (index + 1))
      ;[items[index], items[swapIndex]] = [items[swapIndex], items[index]]
    }
  }
  document.querySelectorAll('[data-explore-mode]').forEach(button => {
    const active = button.dataset.exploreMode === mode
    button.classList.toggle('active', active)
    button.setAttribute('aria-pressed', String(active))
  })
  const cards = items.slice(0, 20).map(item => createSearchCard(item))
  if (!cards.length) {
    const empty = document.createElement('p')
    empty.className = 'explore-empty'
    empty.textContent = mode === 'new'
      ? 'Bugun yangi kino yoki serial yuklanmagan.'
      : 'Hozircha kino va seriallar qo‘shilmagan.'
    cards.push(empty)
  }
  rail.replaceChildren(...cards)
  rail.dataset.mode = mode
  rail.setAttribute('aria-label', `${exploreModeNames[mode]} kino va seriallar`)
  renderPosterRowPagination(rail, true)
}

document.querySelectorAll('[data-explore-mode]').forEach(button => {
  button.addEventListener('click', () => renderExplore(button.dataset.exploreMode))
})

function renderRandomMovieCarousel() {
  const slide = document.getElementById('randomMovieSlide')
  const dots = document.getElementById('randomMovieDots')
  const counter = document.getElementById('randomMovieCounter')
  if (!slide || !dots || !counter) return
  const movies = searchItems.filter(item =>
    item.type === 'movie' && isContentAllowedForAge(item.min_age)
  )
  for (let index = movies.length - 1; index > 0; index -= 1) {
    const swapIndex = Math.floor(Math.random() * (index + 1))
    ;[movies[index], movies[swapIndex]] = [movies[swapIndex], movies[index]]
  }
  const selections = movies.slice(0, 10)
  if (!selections.length) {
    slide.textContent = 'Yosh toifasiga mos tasodifiy kino topilmadi.'
    dots.replaceChildren()
    counter.textContent = ''
    return
  }
  let activeIndex = 0
  const render = () => {
    const item = selections[activeIndex]
    const card = document.createElement('button')
    card.type = 'button'
    card.className = 'random-movie-card video-card'
    applyContentAge(card, item.min_age)
    const art = document.createElement('span')
    art.className = 'random-movie-art'
    if (item.poster) {
      const image = document.createElement('img')
      image.src = item.poster
      image.alt = item.title || ''
      image.loading = 'lazy'
      art.appendChild(image)
    } else {
      art.textContent = (item.title || 'K')[0].toUpperCase()
      art.classList.add('poster-placeholder')
    }
    if (Number(item.min_age) > 0) {
      const age = document.createElement('span')
      age.className = 'age-rating'
      age.textContent = `${item.min_age}+`
      art.appendChild(age)
    }
    const title = document.createElement('strong')
    title.className = 'random-movie-title'
    title.textContent = item.title || 'Nomsiz kino'
    const meta = document.createElement('span')
    meta.className = 'random-movie-meta'
    meta.textContent = [item.year, item.genre, item.language ? searchLanguageNames[item.language] || item.language : '']
      .filter(Boolean).join(' · ')
    card.append(art, title, meta)
    card.addEventListener('click', () => openSelectedVideo(contentTrigger(item)))
    slide.replaceChildren(card)
    counter.textContent = `${activeIndex + 1} / ${selections.length}`
    dots.querySelectorAll('button').forEach((button, index) => {
      button.classList.toggle('active', index === activeIndex)
      button.setAttribute('aria-current', index === activeIndex ? 'true' : 'false')
    })
  }
  dots.replaceChildren(...selections.map((item, index) => {
    const button = document.createElement('button')
    button.type = 'button'
    button.setAttribute('aria-label', `${item.title || 'Kino'} — ${index + 1}`)
    button.addEventListener('click', () => {
      activeIndex = index
      render()
    })
    return button
  }))
  render()
  if (selections.length > 1 && !window.matchMedia('(prefers-reduced-motion: reduce)').matches) {
    window.setInterval(() => {
      activeIndex = (activeIndex + 1) % selections.length
      render()
    }, 9000)
  }
}

renderRandomMovieCarousel()

const mobileMenu = document.getElementById('mobileMenu')
const mobileMenuToggle = document.getElementById('mobileMenuToggle')
let mobileMenuPreviousOverflow = ''
let mobileMenuCloseTimer

function closeMobileMenu() {
  if (!mobileMenu || !mobileMenuToggle || mobileMenu.hidden) return
  window.clearTimeout(mobileMenuCloseTimer)
  mobileMenu.classList.remove('is-open')
  mobileMenu.classList.add('is-closing')
  mobileMenuToggle.setAttribute('aria-expanded', 'false')
  document.body.style.overflow = mobileMenuPreviousOverflow
  mobileMenuCloseTimer = window.setTimeout(() => {
    if (mobileMenu.classList.contains('is-open')) return
    mobileMenu.hidden = true
    mobileMenu.classList.remove('is-closing')
    if (!document.querySelector(
      '#kinoonAiModal:not([hidden]), #collectionModal:not([hidden]), ' +
      '#accountModal:not([hidden]), #authModal:not([hidden])'
    )) mobileMenuToggle.focus()
  }, 360)
}

function openMobileMenu() {
  if (!mobileMenu || !mobileMenuToggle) return
  window.clearTimeout(mobileMenuCloseTimer)
  mobileMenu.hidden = false
  mobileMenu.classList.remove('is-closing')
  mobileMenuPreviousOverflow = document.body.style.overflow
  document.body.style.overflow = 'hidden'
  mobileMenuToggle.setAttribute('aria-expanded', 'true')
  window.requestAnimationFrame(() => mobileMenu.classList.add('is-open'))
  document.getElementById('closeMobileMenu')?.focus()
}

mobileMenuToggle?.addEventListener('click', () => {
  if (mobileMenu.hidden || mobileMenu.classList.contains('is-closing')) openMobileMenu()
  else closeMobileMenu()
})
document.getElementById('closeMobileMenu')?.addEventListener('click', closeMobileMenu)
mobileMenu?.addEventListener('click', event => {
  if (event.target === mobileMenu) closeMobileMenu()
  const sectionButton = event.target.closest('[data-mobile-menu-section]')
  if (sectionButton) {
    const section = sectionButton.dataset.mobileMenuSection
    closeMobileMenu()
    if (['catalog', 'serials', 'anime'].includes(section)) {
      catalogGenreFilter = 'all'
      catalogYearFilter = 'all'
      catalogLanguageFilter = 'all'
    }
    searchInput.value = ''
    clearSearchButton.hidden = true
    searchGrid.replaceChildren()
    searchCount.textContent = ''
    searchEmpty.hidden = true
    lastSectionHash = `#${section}`
    if (location.hash !== lastSectionHash) location.hash = lastSectionHash
    showPublicView(section)
    return
  }
  const filterButton = event.target.closest('[data-menu-filter]')
  if (filterButton) {
    const filter = filterButton.dataset.menuFilter
    const value = filterButton.dataset.menuValue
    showCatalogFromMenu(filter, value)
    return
  }
  if (event.target.closest('[data-mobile-menu-newest]')) {
    showCatalogFromMenu('sort', 'newest')
    return
  }
  if (event.target.closest('[data-mobile-menu-featured]')) {
    closeMobileMenu()
    showPublicView('home')
    document.getElementById('topTenSection')?.scrollIntoView({behavior: 'smooth', block: 'start'})
    return
  }
  if (event.target.closest('[data-mobile-menu-premieres]')) {
    closeMobileMenu()
    showPublicView('home')
    document.getElementById('premiereCarousel')?.scrollIntoView({behavior: 'smooth', block: 'start'})
    return
  }
  const accountButton = event.target.closest('[data-mobile-menu-account]')
  if (accountButton) {
    closeMobileMenu()
    if (isAuthenticated) openAccountModal(accountButton.dataset.mobileMenuAccount)
    else openAuthModal()
  }
})

document.querySelectorAll('[data-sidebar-account]').forEach(button => {
  button.addEventListener('click', () => {
    if (isAuthenticated) openAccountModal(button.dataset.sidebarAccount)
    else openAuthModal()
  })
})
document.querySelectorAll('.desktop-sidebar [data-mobile-menu-premieres]').forEach(button => {
  button.addEventListener('click', () => {
    closeMobileMenu()
    showPublicView('home')
    document.getElementById('premiereCarousel')?.scrollIntoView({behavior: 'smooth', block: 'start'})
  })
})
document.querySelectorAll('[data-sidebar-action]').forEach(button => {
  button.addEventListener('click', () => {
    if (button.dataset.sidebarAction === 'shorts') {
      openShorts()
    }
  })
})
document.getElementById('desktopThemeToggle')?.addEventListener('click', event => {
  const isLight = document.body.classList.toggle('light-theme')
  event.currentTarget.setAttribute('aria-pressed', String(isLight))
  event.currentTarget.lastChild.textContent = isLight ? 'Kechki ko‘rinish' : 'Kunduzgi ko‘rinish'
})

function populateMobileMenuFilters() {
  const createOptions = (containerId, entries, filterName) => {
    const container = document.getElementById(containerId)
    if (!container) return
    container.replaceChildren(...entries.map(([value, label, entryFilter]) => {
      const button = document.createElement('button')
      button.type = 'button'
      button.dataset.menuFilter = entryFilter || filterName
      button.dataset.menuValue = value
      button.textContent = label
      return button
    }))
  }
  const catalogItems = filterContentByViewerAge(searchItems)
    .filter(item => ['movie', 'serial', 'anime'].includes(item.type))
  const languageItems = catalogItems.filter(item => ['movie', 'serial'].includes(item.type))
  const genres = [...new Set(catalogItems.flatMap(item =>
    String(item.genre || '').split(/[,/|]/).map(genre => genre.trim()).filter(Boolean)
  ))].sort((left, right) => left.localeCompare(right, 'uz'))
  const years = [...new Set(catalogItems.map(item => String(item.year || '').trim()).filter(Boolean))]
    .sort((left, right) => Number(right) - Number(left) || right.localeCompare(left))
  const languages = Object.entries(searchLanguageNames)
    .filter(([code]) => languageItems.some(item => item.language === code))
    .map(([code, label]) => [code, ({
      uz: 'O‘zbekiston · o‘zbekcha',
      ru: 'Rus tili',
      en: 'Ingliz tili',
      kk: 'Qozog‘iston · qozoqcha',
      tr: 'Turkiya · turkcha'
    })[code] || label])
  createOptions('mobileMenuMovieOptions', [
    ['all', 'Barcha kino, serial va anime'],
    ['trending', 'Hozirgi trenddagi kontent']
  ], 'type')
  createOptions('mobileMenuGenreOptions', [
    ['all', 'Barcha janrlar'],
    ...genres.map(genre => [genre, genre])
  ], 'genre')
  createOptions('mobileMenuYearOptions', [
    ['all', 'Barcha yillar'],
    ...years.map(year => [year, year])
  ], 'year')
  createOptions('mobileMenuCountryOptions', [
    ['all', 'Barcha mamlakatlar / tillar'],
    ...languages,
    ['translated', 'Tarjima kinolar', 'translation']
  ], 'language')
}

populateMobileMenuFilters()

function showCatalogFromMenu(filter, value) {
  closeMobileMenu()
  searchInput.value = ''
  clearSearchButton.hidden = true
  searchGrid.replaceChildren()
  searchCount.textContent = ''
  searchEmpty.hidden = true
  let nextSortMode = 'views'
  if (filter === 'genre') {
    catalogContentTypeFilter = 'all'
    catalogGenreFilter = value
    catalogYearFilter = 'all'
    catalogLanguageFilter = 'all'
  } else if (filter === 'year') {
    catalogContentTypeFilter = 'all'
    catalogGenreFilter = 'all'
    catalogYearFilter = value
    catalogLanguageFilter = 'all'
  } else if (filter === 'language') {
    catalogContentTypeFilter = 'movie-serial'
    catalogGenreFilter = 'all'
    catalogYearFilter = 'all'
    catalogLanguageFilter = value
  } else if (filter === 'translation') {
    catalogContentTypeFilter = 'translated'
    catalogGenreFilter = 'all'
    catalogYearFilter = 'all'
    catalogLanguageFilter = 'all'
  } else if (filter === 'type') {
    catalogContentTypeFilter = 'all'
    catalogGenreFilter = 'all'
    catalogYearFilter = 'all'
    catalogLanguageFilter = 'all'
    if (value === 'trending') nextSortMode = 'trending'
  } else if (filter === 'sort') {
    catalogContentTypeFilter = 'all'
    catalogGenreFilter = 'all'
    catalogYearFilter = 'all'
    catalogLanguageFilter = 'all'
    nextSortMode = value
  } else {
    catalogContentTypeFilter = 'movie'
    catalogGenreFilter = 'all'
    catalogYearFilter = 'all'
    catalogLanguageFilter = 'all'
  }
  const sortGroup = document.querySelector('.catalog-sort-buttons[data-catalog-section="catalog"]')
  if (sortGroup) setCatalogSortMode(sortGroup, nextSortMode)
  else renderCatalogSortControls()
  lastSectionHash = '#catalog'
  if (location.hash !== lastSectionHash) location.hash = lastSectionHash
  showPublicView('catalog')
  renderCatalogView('catalog')
}

let kinoonAiPreviousOverflow = ''
function openKinoonAi() {
  closeMobileMenu()
  closeProfilePanel()
  kinoonAiPreviousOverflow = document.body.style.overflow
  document.getElementById('kinoonAiModal').hidden = false
  document.body.style.overflow = 'hidden'
  renderKinoonAiResults('')
  document.getElementById('kinoonAiQuery').focus()
}

function closeKinoonAi() {
  document.getElementById('kinoonAiModal').hidden = true
  document.body.style.overflow = kinoonAiPreviousOverflow
}

function kinoonAiMatches(query) {
  const normalized = query.trim().toLocaleLowerCase()
  if (!normalized) {
    const eligibleRecommendations = filterContentByViewerAge(recommendationItems)
    const suggestionsSource = eligibleRecommendations.length
      ? eligibleRecommendations
      : filterContentByViewerAge(searchItems)
    const suggestions = [...suggestionsSource].sort((left, right) =>
      (right.good_likes_count || 0) - (left.good_likes_count || 0) ||
      (right.views_count || 0) - (left.views_count || 0)
    )
    return {items: suggestions, message: 'KINOON katalogidan siz uchun tavsiyalar:'}
  }
  const availableItems = filterContentByViewerAge(recommendationItems)
  const exact = availableItems.filter(item =>
    (item.title || '').toLocaleLowerCase().includes(normalized)
  )
  if (exact.length) return {items: exact, message: 'Nom bo‘yicha mos videolar:'}

  const typeHint = normalized.includes('anime')
    ? 'anime'
    : normalized.includes('serial')
      ? 'serial'
      : ['kino', 'film', 'movie'].some(word => normalized.includes(word))
        ? 'movie'
        : ''
  const tokens = normalized.split(/[^\p{L}\p{N}]+/u).filter(token => token.length > 2)
  const hints = availableItems.filter(item => {
    if (typeHint && item.type !== typeHint) return false
    const searchable = [
      item.title,
      item.genre,
      item.summary,
      searchLanguageNames[item.language],
      item.language,
      item.type
    ].filter(Boolean).join(' ').toLocaleLowerCase()
    return tokens.some(token => searchable.includes(token))
  })
  if (hints.length) {
    return {items: hints, message: 'So‘rovingizga yaqin tavsiyalar:'}
  }
  const suggestions = [...availableItems].sort((left, right) =>
    (right.good_likes_count || 0) - (left.good_likes_count || 0) ||
    (right.views_count || 0) - (left.views_count || 0)
  )
  return {
    items: suggestions,
    message: 'Aniq moslik topilmadi. Eng ko‘p yoqqan va ko‘rilgan videolarni sinab ko‘ring:'
  }
}

function renderKinoonAiResults(query) {
  const {items, message} = kinoonAiMatches(query)
  const results = items.slice(0, 6).map(item => {
    const card = createSearchCard(item, false)
    card.addEventListener('click', () => {
      closeKinoonAi()
      openSelectedVideo(card)
    })
    return card
  })
  document.getElementById('kinoonAiMessage').textContent = message
  document.getElementById('kinoonAiResults').replaceChildren(...results)
}

document.querySelectorAll('[data-open-ai]').forEach(button => {
  button.addEventListener('click', openKinoonAi)
})
document.getElementById('closeKinoonAi').addEventListener('click', closeKinoonAi)
document.getElementById('kinoonAiModal').addEventListener('click', event => {
  if (event.target === event.currentTarget) closeKinoonAi()
})
document.getElementById('kinoonAiForm').addEventListener('submit', event => {
  event.preventDefault()
  const query = document.getElementById('kinoonAiQuery').value.trim()
  if (query) renderKinoonAiResults(query)
})

document.querySelectorAll('[data-bottom-action]').forEach(button => {
  button.addEventListener('click', () => {
    document.querySelectorAll('.bottom-nav button').forEach(item => item.classList.remove('active'))
    button.classList.add('active')
    const action = button.dataset.bottomAction
    if (action === 'search') {
      searchInput.value = ''
      searchCount.textContent = ''
      searchEmpty.hidden = true
      clearSearchButton.hidden = true
      searchGrid.replaceChildren()
      renderPosterRowPagination(searchGrid, true)
      showPublicView('search')
      renderSearchSuggestions()
      renderAllSearchItems()
      searchInput.focus()
    } else if (action === 'shorts') {
      openShorts()
    } else if (action === 'profile') {
      profileToggle.click()
    }
  })
})

const collectionText = item => [item.title, item.genre, item.summary].filter(Boolean).join(' ')
const collectionThemes = {
  adventure: /adventur|sarguzasht|sayohat|quest|explor|journey|приключ|macera/i,
  space: /space|cosmo|cosmic|galaxy|star wars|star trek|kosmos|koinot|galakt|uzay|космос|космич|звезд.*войн/i,
  magic: /fantasy|fantastika|magic|magical|wizard|witch|sorcer|spell|dragon|fairy|elf|merlin|hobbit|narnia|harry potter|lord of the rings|sehr|afsona|волшеб|ведьм|фэнтез|магия|колдун|büyü|cadı/i,
  mafia: /mafia|mafiya|gangster|mobster|cartel|organized crime|criminal underworld|crime boss|bandit|jinoiy guruh|uyushgan jinoyatchilik|to['’ʻ]?da|мафия|гангстер|бандит|криминальный мир|преступная групп|жиноятчи гуруҳ/i,
  marvel: /\bmarvel\b|\bmcu\b|spider[\s-]?man|iron[\s-]?man|captain america|\bthor\b|black panther|doctor strange|guardians of the galaxy|ant[\s-]?man|deadpool|x[\s-]?men|fantastic four|\bvenom\b|\bhulk\b|black widow|shang[\s-]?chi|eternals|captain marvel|(?:^|[^a-z])the avengers(?:$|[^a-z])|avengers.*(?:endgame|infinity war)|(?:endgame|infinity war).*avengers|человек[-\s]?паук|железный человек|капитан америка|чёрная пантера|черная пантера|доктор стрэндж|стражи галактики|дэдпул|веном|мстител.*(?:финал|бесконечн)|(?:финал|бесконечн).*мстител|örümcek\s+adam|o['’`]?rgimchak odam/i,
  superhero: /super[\s-]?hero(?:es)?|super[\s-]?qahramon|comic[\s-]?book|batman|superman|wonder woman|justice league|aquaman|green lantern|shazam|the flash|супергеро|бэтмен|супермен/i
}
const matchesCollectionTheme = (item, theme) => theme.test(collectionText(item))

const curatedCollections = [
  {
    id: 'all',
    title: 'Barchasi',
    description: 'Katalogdagi barcha kino, serial va animelar.',
    matches: () => true
  },
  {
    id: 'popular',
    title: 'Eng sara videolar',
    description: 'Tomoshabinlar eng ko‘p ko‘rayotgan kino, serial va animelar.',
    matches: () => true
  },
  {
    id: 'anime-serials',
    title: 'Anime va seriallar',
    description: 'Davomini ko‘rishga arziydigan anime va seriallar.',
    matches: item => ['anime', 'serial'].includes(item.type)
  },
  {
    id: 'uzbek',
    title: 'O‘zbek tilida',
    description: 'O‘zbek tilidagi kino, serial va animelar.',
    matches: item => item.language === 'uz'
  },
  {
    id: 'turkish',
    title: 'Turk tilida',
    description: 'Turk tilidagi mashhur hikoyalar va filmlar.',
    matches: item => item.language === 'tr'
  },
  {
    id: 'russian',
    title: 'Rus tilida',
    description: 'Rus tilidagi filmlar, seriallar va animelar.',
    matches: item => item.language === 'ru'
  },
  {
    id: 'kazakh',
    title: 'Qozoq tilida',
    description: 'Qozoq tilidagi filmlar va boshqa videolar.',
    matches: item => item.language === 'kk'
  },
  {
    id: 'english',
    title: 'Ingliz tilida',
    description: 'Ingliz tilidagi kino, serial va animelar.',
    matches: item => item.language === 'en'
  },
  {
    id: 'anime',
    title: 'Anime olami',
    description: 'Katalogdagi barcha animelar.',
    matches: item => item.type === 'anime'
  },
  {
    id: 'magic-worlds',
    title: 'Sehrgarlar va sehrli olam',
    description: 'Sehr, afsona va mo‘jizaviy olamlar haqidagi asarlar.',
    matches: item => matchesCollectionTheme(item, collectionThemes.magic)
  },
  {
    id: 'anime-adventures',
    title: 'Sarguzasht animelar',
    description: 'Faqat sarguzasht mavzusidagi animelar.',
    matches: item => item.type === 'anime' && matchesCollectionTheme(item, collectionThemes.adventure)
  },
  {
    id: 'space-adventures',
    title: 'Kosmosdagi sarguzashtlar',
    description: 'Kosmos va galaktikalardagi sarguzashtlar haqidagi asarlar.',
    matches: item => matchesCollectionTheme(item, collectionThemes.space) &&
      matchesCollectionTheme(item, collectionThemes.adventure)
  },
  {
    id: 'mafia-gangsters',
    title: 'Mafiya va gangsterlar',
    description: 'Mafiya va jinoiy guruhlar haqidagi filmlar va seriallar.',
    matches: item => matchesCollectionTheme(item, collectionThemes.mafia)
  },
  {
    id: 'superheroes',
    title: 'Superqahramonlar olami',
    description: 'Superqahramonlar va komiks olami haqidagi kino va seriallar.',
    matches: item => matchesCollectionTheme(item, collectionThemes.superhero) ||
      matchesCollectionTheme(item, collectionThemes.marvel)
  },
  {
    id: 'marvel-movies',
    title: 'Marvel kinolari',
    description: 'Faqat Marvel olamiga mansub filmlar.',
    matches: item => item.type === 'movie' && matchesCollectionTheme(item, collectionThemes.marvel)
  },
  {
    id: 'mixed',
    title: 'Aralash tillar',
    description: 'Turli tillardagi kino va seriallardan tanlov.',
    matches: item => Array.isArray(item.languages) && new Set(item.languages).size > 1
  }
]

const genreCollectionNames = {
  action: 'Jangari',
  adventure: 'Sarguzasht',
  comedy: 'Komediya',
  drama: 'Drama',
  horror: 'Dahshat',
  romance: 'Romantik',
  crime: 'Jinoyat',
  fantasy: 'Fentezi',
  sciencefiction: 'Ilmiy fantastika',
  thriller: 'Triller',
  animation: 'Animatsion'
}

const inferredTitleGenres = [
  {genre: 'action', matches: /\b(?:action|jangari|боевик|tomiris|myn bala|qunanbai|the elusive avengers|drive|point of entry|sotqin)\b/i},
  {genre: 'adventure', matches: /sarguzasht|приключ|\b(?:adventure|unbelievable adventures|the elusive avengers|myn bala|prospect)\b/i},
  {genre: 'comedy', matches: /\b(?:comedy|komediya|komedi|комедия|deliha|a christmas karen|gentlemen of fortune|kill me darling|afonya|carnival night|cici babam|hukumet kadin|mimino|turkish dance school|vizontele|the most charming and attractive|puling bo['’]?lsa|sister in law)\b/i},
  {genre: 'drama', matches: /\b(?:drama|dorama|драма|ayol qismati|bitter sweet sour|moscow does not believe in tears|railway station for two|novda|tubanlik|jasur|uyga qaytish|afv|the long walk home|vizontele)\b/i},
  {genre: 'horror', matches: /\b(?:horror|qo['’]?rqinchli|ужасы|mortuary)\b/i},
  {genre: 'romance', matches: /\b(?:romance|romantik|melodrama|мелодрама|office romance|bitter sweet sour|moscow does not believe in tears|railway station for two|the most charming and attractive|sister in law)\b/i},
  {genre: 'crime', matches: /\b(?:crime|jinoyat|криминал|point of entry|drive|sotqin|escape from terror|locksmith'?s debt)\b/i},
  {genre: 'fantasy', matches: /\b(?:fantasy|fantastika|фэнтези|wizard|witch|dragon|sehrgar|the grimm backward|aru[a]?q)\b/i},
  {genre: 'sciencefiction', matches: /\b(?:science fiction|sci[\s-]?fi|ilmiy fantastika|existenz|prospect)\b/i},
  {genre: 'thriller', matches: /\b(?:thriller|triller|триллер|point of entry|escape from terror|pandemiya|mortuary)\b/i}
]

function getContentGenres(item) {
  const savedGenres = normalizeGenres(item.genre)
  if (savedGenres.length) return savedGenres
  return inferredTitleGenres
    .filter(rule => rule.matches.test(item.title || ''))
    .map(rule => rule.genre)
}

function getGenreCollections(contentType = '') {
  const groupedGenres = new Map()
  filterContentByViewerAge(recommendationItems).forEach(item => {
    if (contentType && item.type !== contentType) return
    new Set(getContentGenres(item)).forEach(genre => {
      const key = `${item.type}:${genre}`
      const group = groupedGenres.get(key) || {type: item.type, genre, count: 0}
      group.count += 1
      groupedGenres.set(key, group)
    })
  })

  return [...groupedGenres.values()]
    .map(({type, genre, count}) => {
      const genreName = genreCollectionNames[genre] ||
        `${genre.charAt(0).toLocaleUpperCase()}${genre.slice(1)}`
      const typeName = recommendationTypeName(type)
      return {
        id: `genre-${type}-${genre}`,
        title: `${genreName} ${typeName}`,
        description: `${genreName} janridagi ${typeName}.`,
        count,
        matches: item => item.type === type && getContentGenres(item).includes(genre)
      }
    })
    .sort((left, right) => right.count - left.count || left.title.localeCompare(right.title))
}

function renderGenreCollectionPills(containerId, collections) {
  const container = document.getElementById(containerId)
  if (!container) return
  const buttons = collections.map(collection => {
    const button = document.createElement('button')
    button.type = 'button'
    button.className = 'genre-collection-pill'
    button.append(document.createTextNode(collection.title))
    const count = document.createElement('span')
    count.textContent = String(collection.count)
    button.appendChild(count)
    button.addEventListener('click', () => openCollectionPanel(collection))
    return button
  })
  container.replaceChildren(...buttons)
}

function renderWatchGenreCollections(sourceButton) {
  const section = document.getElementById('watchGenreCollectionSection')
  const source = recommendationItems.find(item =>
    item.id === sourceButton?.dataset.contentId
  )
  const collections = source
    ? getGenreCollections(source.type).filter(collection => collection.matches(source))
    : []
  renderGenreCollectionPills('watchGenreCollections', collections)
  if (section) {
    section.hidden = collections.length === 0
    const heading = section.querySelector('h3')
    if (heading && source) {
      const icon = heading.querySelector('span')
      const typeName = ({movie: 'kino', serial: 'serial', anime: 'anime'})[source.type] || 'kino'
      heading.replaceChildren(icon, document.createTextNode(`Shu ${typeName} kolleksiyalarda`))
    }
  }
}

let collectionPreviousOverflow = ''
let activeCollectionItems = []
let collectionPage = 1
const collectionPageSize = 25

function getCollectionItems(collection) {
  return filterContentByViewerAge(recommendationItems).filter(collection.matches)
}

function renderCollections(containerId) {
  const container = document.getElementById(containerId)
  if (!container) return
  const cards = curatedCollections.map(collection => {
    const items = getCollectionItems(collection)
    if (!items.length) return null
    const card = document.createElement('button')
    card.type = 'button'
    card.className = 'collection-card'
    card.dataset.collectionId = collection.id
    const collage = document.createElement('span')
    collage.className = 'collection-collage'
    items.slice(0, 4).forEach(item => {
      const tile = document.createElement('span')
      if (item.poster) {
        const poster = document.createElement('img')
        poster.src = item.poster
        poster.alt = ''
        poster.loading = 'lazy'
        tile.appendChild(poster)
      } else {
        tile.className = 'collection-collage-placeholder'
        tile.textContent = (item.title || 'K')[0].toUpperCase()
      }
      collage.appendChild(tile)
    })
    const details = document.createElement('span')
    details.className = 'collection-card-details'
    const title = document.createElement('strong')
    title.textContent = collection.title
    const count = document.createElement('small')
    count.textContent = `${items.length} ta video`
    const action = document.createElement('span')
    action.className = 'collection-card-action'
    action.textContent = 'Barchasini ko‘rish →'
    details.append(title, count, action)
    card.append(collage, details)
    card.addEventListener('click', () => openCollectionPanel(collection))
    return card
  }).filter(Boolean)
  container.replaceChildren(...cards)
}

function openCollectionPanel(collection) {
  const modal = document.getElementById('collectionModal')
  activeCollectionItems = getCollectionItems(collection)
  collectionPage = 1
  document.getElementById('collectionPanelTitle').textContent = collection.title
  document.getElementById('collectionBreadcrumbTitle').textContent = collection.title
  document.getElementById('collectionPanelDescription').textContent = collection.description
  document.getElementById('collectionPanelCount').textContent = `${activeCollectionItems.length} ta video`
  collectionPreviousOverflow = document.body.style.overflow
  document.body.style.overflow = 'hidden'
  modal.hidden = false
  renderCollectionPage()
}

function renderCollectionPage() {
  const modal = document.getElementById('collectionModal')
  const grid = document.getElementById('collectionPanelGrid')
  const start = (collectionPage - 1) * collectionPageSize
  const pageItems = activeCollectionItems.slice(start, start + collectionPageSize)
  const cards = pageItems.map(item => {
    const card = createSearchCard(item, false)
    card.addEventListener('click', () => {
      closeCollectionPanel()
      openSelectedVideo(card)
    })
    return card
  })
  grid.replaceChildren(...cards)
  const pagination = document.getElementById('collectionPanelPagination')
  const pageCount = Math.ceil(activeCollectionItems.length / collectionPageSize)
  pagination.replaceChildren()
  pagination.hidden = pageCount <= 1
  if (pagination.hidden) return
  for (let page = 1; page <= pageCount; page += 1) {
    const button = document.createElement('button')
    button.type = 'button'
    button.textContent = String(page)
    button.setAttribute('aria-label', `Kolleksiya sahifasi ${page}`)
    if (page === collectionPage) {
      button.classList.add('active')
      button.setAttribute('aria-current', 'page')
    }
    button.addEventListener('click', () => {
      collectionPage = page
      renderCollectionPage()
      document.getElementById('collectionModal').scrollTo({top: 0, behavior: 'smooth'})
    })
    pagination.appendChild(button)
  }
}

function closeCollectionPanel() {
  document.getElementById('collectionModal').hidden = true
  document.body.style.overflow = collectionPreviousOverflow
}

document.querySelectorAll('[data-open-all-collection]').forEach(button => {
  button.addEventListener('click', () => {
    closeMobileMenu()
    const allCollection = curatedCollections.find(collection => collection.id === 'all')
    if (allCollection) openCollectionPanel(allCollection)
  })
})

document.getElementById('closeCollectionPanel').addEventListener('click', closeCollectionPanel)
document.getElementById('dismissCollectionPanel').addEventListener('click', closeCollectionPanel)
document.getElementById('collectionModal').addEventListener('click', event => {
  if (event.target === event.currentTarget) closeCollectionPanel()
})
document.querySelectorAll('[data-collection-nav]').forEach(button => {
  button.addEventListener('click', () => {
    const target = button.dataset.collectionNav
    closeCollectionPanel()
    showPublicView('home')
    if (target === 'collections') {
      document.querySelector('.home-collections')?.scrollIntoView({behavior: 'smooth', block: 'start'})
    }
  })
})
document.addEventListener('keydown', event => {
  if (event.key === 'Escape' && !document.getElementById('collectionModal').hidden) {
    closeCollectionPanel()
  }
})

renderCollections('homeCollections')
const homeGenreCollections = getGenreCollections('movie')
renderGenreCollectionPills('homeGenreCollections', homeGenreCollections)
document.getElementById('homeGenreCollectionSection').hidden = homeGenreCollections.length === 0

let shortsItems = []
let shortsIndex = 0
let shortsGeneration = 0
let shortsPreviousOverflow = ''
let shortsTimerInterval = 0
let shortsHlsInstance = null
let shortsYouTubePlayer = null
let shortsYouTubeApiPromise = null
const shortsVideoElement = document.getElementById('shortsVideo')
let shortsFrameElement = document.getElementById('shortsFrame')

function setShortsMessage(message = '') {
  const element = document.getElementById('shortsMessage')
  element.textContent = message
  element.hidden = !message
}

function updateShortsTimer(currentTime, startTime, endTime) {
  const remaining = Math.max(0, Math.ceil(endTime - currentTime))
  const progress = Math.max(0, Math.min(100, ((currentTime - startTime) / (endTime - startTime)) * 100))
  document.getElementById('shortsTimer').textContent =
    `${String(Math.floor(remaining / 60)).padStart(2, '0')}:${String(remaining % 60).padStart(2, '0')}`
  document.getElementById('shortsProgress').style.width = `${progress}%`
}

function stopShortPlayback() {
  shortsGeneration += 1
  window.clearInterval(shortsTimerInterval)
  shortsTimerInterval = 0
  if (shortsHlsInstance) {
    shortsHlsInstance.destroy()
    shortsHlsInstance = null
  }
  if (shortsYouTubePlayer) {
    shortsYouTubePlayer.destroy()
    shortsYouTubePlayer = null
    const replacement = document.createElement('iframe')
    replacement.id = 'shortsFrame'
    replacement.title = 'Shorts video'
    replacement.allow = 'autoplay; encrypted-media; picture-in-picture'
    replacement.allowFullscreen = true
    replacement.hidden = true
    if (shortsFrameElement.parentNode) shortsFrameElement.replaceWith(replacement)
    else document.querySelector('.shorts-stage')?.appendChild(replacement)
    shortsFrameElement = replacement
  }
  shortsVideoElement.pause()
  shortsVideoElement.removeAttribute('src')
  shortsVideoElement.load()
  shortsVideoElement.hidden = true
  shortsVideoElement.onloadedmetadata = null
  shortsVideoElement.ontimeupdate = null
  shortsVideoElement.onended = null
  shortsVideoElement.onerror = null
  shortsFrameElement.removeAttribute('src')
  shortsFrameElement.hidden = true
}

function loadShortsYouTubeApi() {
  if (window.YT?.Player) return Promise.resolve(window.YT)
  if (shortsYouTubeApiPromise) return shortsYouTubeApiPromise
  shortsYouTubeApiPromise = new Promise((resolve, reject) => {
    const script = document.createElement('script')
    script.src = 'https://www.youtube.com/iframe_api'
    script.async = true
    script.onload = () => {
      if (window.YT?.Player) resolve(window.YT)
    }
    script.onerror = () => reject(new Error('YouTube video boshqaruvi yuklanmadi.'))
    window.onYouTubeIframeAPIReady = () => {
      if (window.YT?.Player) resolve(window.YT)
      else reject(new Error('YouTube video boshqaruvi ishga tushmadi.'))
    }
    document.head.appendChild(script)
    window.setTimeout(() => {
      if (!window.YT?.Player) reject(new Error('YouTube bilan ulanish vaqti tugadi.'))
    }, 12000)
  })
  return shortsYouTubeApiPromise
}

async function setShortsItem(index) {
  if (!shortsItems.length) return
  stopShortPlayback()
  const generation = shortsGeneration
  shortsIndex = (index + shortsItems.length) % shortsItems.length
  const item = shortsItems[shortsIndex]
  const start = Number(item.start_seconds)
  const end = Number(item.end_seconds)
  document.getElementById('shortsTitle').textContent = item.title || 'KINOON Shorts'
  document.getElementById('shortsType').textContent =
    `${item.type === 'serial' ? 'SERIAL' : item.type === 'anime' ? 'ANIME' : 'KINO'} · SHORTS`
  document.getElementById('shortsSummary').textContent = item.summary || item.genre || ''
  document.getElementById('shortsOpenVideo').onclick = () => {
    closeShorts()
    openSelectedVideo(contentTrigger(item))
  }
  updateShortsTimer(start, start, end)
  setShortsMessage('')

  const embedUrl = getYouTubeEmbedUrl(item.video_url || '')
  if (embedUrl) {
    const url = new URL(embedUrl)
    url.searchParams.set('start', String(start))
    url.searchParams.set('end', String(end))
    url.searchParams.set('autoplay', '0')
    shortsFrameElement.hidden = false
    shortsFrameElement.src = url.toString()
    loadShortsYouTubeApi().then(YT => {
      if (generation !== shortsGeneration || shortsFrameElement.hidden) return
      shortsYouTubePlayer = new YT.Player(shortsFrameElement, {
        events: {
          onReady(event) {
            if (generation !== shortsGeneration) return
            event.target.seekTo(start, true)
            const tick = () => {
              if (generation !== shortsGeneration || !shortsYouTubePlayer) return
              const current = shortsYouTubePlayer.getCurrentTime()
              updateShortsTimer(current, start, end)
              if (current >= end) {
                window.clearInterval(shortsTimerInterval)
                setShortsItem(shortsIndex + 1)
              }
            }
            shortsTimerInterval = window.setInterval(tick, 250)
          },
          onStateChange(event) {
            if (generation !== shortsGeneration) return
            if (event.data === YT.PlayerState.PAUSED || event.data === YT.PlayerState.ENDED) {
              window.clearInterval(shortsTimerInterval)
              shortsTimerInterval = 0
              if (event.data === YT.PlayerState.ENDED) setShortsItem(shortsIndex + 1)
            }
          },
          onError() {
            if (generation === shortsGeneration) setShortsMessage('Bu YouTube videosini ijro qilib bo‘lmadi.')
          }
        }
      })
    }).catch(error => {
      if (generation === shortsGeneration) setShortsMessage(error.message)
    })
    return
  }

  shortsVideoElement.hidden = false
  const onTimeUpdate = () => {
    const current = shortsVideoElement.currentTime
    updateShortsTimer(current, start, end)
    if (current >= end) setShortsItem(shortsIndex + 1)
  }
  shortsVideoElement.onloadedmetadata = () => {
    if (generation !== shortsGeneration) return
    shortsVideoElement.currentTime = start
  }
  shortsVideoElement.ontimeupdate = onTimeUpdate
  shortsVideoElement.onended = () => setShortsItem(shortsIndex + 1)
  shortsVideoElement.onerror = () => setShortsMessage('Video manbasini ochib bo‘lmadi.')
  const source = item.video_url || ''
  if (source.toLowerCase().includes('.m3u8') && !supportsNativeHls(shortsVideoElement)) {
    let HlsConstructor
    try {
      HlsConstructor = await loadHlsLibrary()
    } catch (error) {
      console.error('HLS kutubxonasini yuklab bo‘lmadi.', error)
    }
    if (generation !== shortsGeneration) return
    if (HlsConstructor?.isSupported()) {
      shortsHlsInstance = new HlsConstructor()
      shortsHlsInstance.loadSource(source)
      shortsHlsInstance.attachMedia(shortsVideoElement)
      shortsHlsInstance.on(HlsConstructor.Events.MANIFEST_PARSED, () => {
        if (generation === shortsGeneration) {
          shortsVideoElement.currentTime = start
        }
      })
    } else {
      shortsVideoElement.src = source
    }
  } else {
    shortsVideoElement.src = source
  }
  shortsTimerInterval = window.setInterval(() => {
    if (generation !== shortsGeneration || shortsVideoElement.paused) return
    onTimeUpdate()
  }, 1000)
  if (end <= start) setShortsItem(shortsIndex + 1)
}

async function openShorts() {
  const modal = document.getElementById('shortsModal')
  stopShortPlayback()
  const requestGeneration = shortsGeneration
  shortsPreviousOverflow = document.body.style.overflow
  document.body.style.overflow = 'hidden'
  modal.hidden = false
  document.getElementById('shortsEmpty').hidden = true
  setShortsMessage('')
  try {
    const response = await fetch('/api/shorts')
    const data = await response.json()
    if (!response.ok) throw new Error(data.error || 'Shorts ro‘yxatini yuklab bo‘lmadi.')
    if (requestGeneration !== shortsGeneration || modal.hidden) return
    shortsItems = data.shorts || []
    if (!shortsItems.length) {
      document.getElementById('shortsEmpty').hidden = false
      return
    }
    setShortsItem(0)
  } catch (error) {
    if (requestGeneration === shortsGeneration && !modal.hidden) {
      setShortsMessage(error.message || 'Shorts ro‘yxatini yuklab bo‘lmadi.')
    }
  }
}

function closeShorts() {
  document.getElementById('shortsModal').hidden = true
  stopShortPlayback()
  document.body.style.overflow = shortsPreviousOverflow
}

document.getElementById('closeShorts').addEventListener('click', closeShorts)
document.getElementById('shortsNext').addEventListener('click', () => setShortsItem(shortsIndex + 1))
document.getElementById('shortsModal').addEventListener('click', event => {
  if (event.target === event.currentTarget) closeShorts()
})
document.addEventListener('keydown', event => {
  if (event.key === 'Escape' && !document.getElementById('shortsModal').hidden) closeShorts()
})
let shortsTouchStartY = 0
document.querySelector('.shorts-stage')?.addEventListener('touchstart', event => {
  shortsTouchStartY = event.changedTouches[0].clientY
}, {passive: true})
document.querySelector('.shorts-stage')?.addEventListener('touchend', event => {
  const delta = event.changedTouches[0].clientY - shortsTouchStartY
  if (Math.abs(delta) < 70) return
  setShortsItem(shortsIndex + (delta < 0 ? 1 : -1))
}, {passive: true})

function createSearchCard(item, attachClick = true, prioritizeImage = false) {
  const card = contentTrigger(item)
  card.replaceChildren()
  card.dataset.languageTags = `${item.language || ''} ${item.genre || ''}`
  card.dataset.summary = item.summary || ''
  card.dataset.language = item.language || ''
  card.dataset.year = item.year || ''
  const image = document.createElement('div')
  image.className = 'poster-image'
  if (item.poster) {
    const poster = document.createElement('img')
    poster.alt = item.title || ''
    poster.loading = prioritizeImage ? 'eager' : 'lazy'
    poster.fetchPriority = prioritizeImage ? 'high' : 'auto'
    poster.src = item.poster
    image.appendChild(poster)
  } else {
    const placeholder = document.createElement('div')
    placeholder.className = 'poster-placeholder'
    placeholder.textContent = (item.title || 'K')[0].toUpperCase()
    image.appendChild(placeholder)
  }
  const shade = document.createElement('div')
  shade.className = 'poster-shade'
  image.appendChild(shade)
  if (item.quality) {
    const quality = document.createElement('span')
    quality.className = 'quality'
    quality.textContent = item.quality
    image.appendChild(quality)
  }
  if (Number(item.min_age) > 0) {
    const age = document.createElement('span')
    age.className = 'age-rating'
    age.textContent = `${item.min_age}+`
    image.appendChild(age)
  }
  const meta = document.createElement('div')
  meta.className = 'poster-meta'
  const title = document.createElement('strong')
  title.textContent = item.title || 'Nomsiz kontent'
  const subtitle = document.createElement('small')
  subtitle.textContent = [
    ({movie: 'Kino', serial: 'Serial', anime: 'Anime'})[item.type] || '',
    searchLanguageNames[item.language] || item.language || '',
    item.year || '',
    item.genre || '',
    item.rating_count ? `★ ${item.rating_average} (${item.rating_count})` : '☆ Hali baholanmagan',
    `👍 ${item.good_likes_count || 0}`,
    `Ko‘rish ${item.views_count || 0}`
  ].filter(Boolean).join(' · ')
  meta.append(title, subtitle)
  const summary = document.createElement('p')
  summary.className = 'poster-description'
  summary.textContent = item.summary || [
    item.genre,
    searchLanguageNames[item.language] || item.language
  ].filter(Boolean).join(' · ')
  meta.append(summary)
  if (item.type === 'anime' && Number(item.episode_count) > 0) {
    const episodePreview = document.createElement('div')
    episodePreview.className = 'poster-episode-preview'
    const episodeHeading = document.createElement('strong')
    episodeHeading.textContent = `Qismlar (${item.episode_count})`
    const episodeList = document.createElement('div')
    episodeList.className = 'poster-episode-list'
    const episodes = Array.isArray(item.episodes_preview) ? item.episodes_preview : []
    episodes.forEach(episode => {
      const chip = document.createElement('span')
      chip.className = `poster-episode-chip${episode.has_video ? '' : ' is-unavailable'}`
      chip.textContent = `${Number(episode.season) || 1}-mavsum · ${Number(episode.episode_number) || 1}-qism: ${episode.title || 'Nomsiz qism'}${episode.has_video ? '' : ' · Video yuklanmagan'}`
      episodeList.appendChild(chip)
    })
    if (Number(item.episode_count) > episodes.length) {
      const more = document.createElement('span')
      more.className = 'poster-episode-more'
      more.textContent = `Yana ${Number(item.episode_count) - episodes.length} ta qism`
      episodeList.appendChild(more)
    }
    episodePreview.append(episodeHeading, episodeList)
    meta.appendChild(episodePreview)
  }
  card.append(image, meta)
  if (attachClick) card.addEventListener('click', () => {
    if (mobileSearchPanelOpen) closeMobileSearchPanel()
    openSelectedVideo(card)
  })
  return card
}

const posterRowPaginationStates = new WeakMap()

function renderPosterRowPagination(row, resetPage = false) {
  let state = posterRowPaginationStates.get(row)
  if (!state) {
    const pagination = document.createElement('nav')
    pagination.className = 'recommendation-pagination poster-row-pagination'
    pagination.setAttribute('aria-label', 'Video sahifalari')
    row.after(pagination)
    state = {page: 1, pagination}
    posterRowPaginationStates.set(row, state)
  }
  if (resetPage) state.page = 1
  const cards = Array.from(row.children).filter(child => child.classList.contains('poster'))
  const pageCount = Math.ceil(cards.length / recommendationPageSize)
  state.page = Math.min(state.page, Math.max(pageCount, 1))
  const mobile = window.matchMedia('(max-width: 600px)').matches
  cards.forEach((card, index) => {
    card.hidden = mobile && (
      index < (state.page - 1) * recommendationPageSize ||
      index >= state.page * recommendationPageSize
    )
  })
  state.pagination.replaceChildren()
  state.pagination.hidden = !mobile || pageCount === 0
  if (state.pagination.hidden) return
  for (let page = 1; page <= pageCount; page += 1) {
    const button = document.createElement('button')
    button.type = 'button'
    button.textContent = String(page)
    button.setAttribute('aria-label', `Sahifa ${page}`)
    if (page === state.page) {
      button.classList.add('active')
      button.setAttribute('aria-current', 'page')
    }
    button.addEventListener('click', () => {
      state.page = page
      renderPosterRowPagination(row)
      row.scrollIntoView({behavior: 'smooth', block: 'start'})
    })
    state.pagination.appendChild(button)
  }
}

let catalogLanguageFilter = 'all'
let catalogGenreFilter = 'all'
let catalogYearFilter = 'all'
let catalogContentTypeFilter = 'movie'

const catalogSortOptions = [
  {
    value: 'today',
    label: 'Sana ↓',
    activeLabel: 'Sana ↓',
    icon: '<svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="10.5" cy="12" r="7.5"/><path d="M10.5 8v4l2.5 1.5M17 17v4m-2-2 2 2 2-2"/></svg>'
  },
  {
    value: 'newest',
    label: 'Eng yangi',
    activeLabel: 'Eng yangi ↓',
    icon: '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4 6h16M4 12h11M4 18h6"/><path d="m17 14 3 3-3 3"/></svg>'
  },
  {
    value: 'rating',
    label: 'Reyting ⌄',
    activeLabel: 'Reyting ↓',
    icon: '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="m12 3 2.8 5.7 6.2.9-4.5 4.4 1.1 6.2-5.6-3-5.6 3 1.1-6.2L3 9.6l6.2-.9L12 3Z"/></svg>'
  },
  {
    value: 'trending',
    label: 'Trend',
    activeLabel: 'Trend ↓',
    icon: '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="m3 17 6-6 4 4 8-9"/><path d="M15 6h6v6"/></svg>'
  },
  {
    value: 'views',
    label: 'Ko‘rishlar',
    activeLabel: 'Ko‘rishlar ↓',
    icon: '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M2.5 12s3.2-6 9.5-6 9.5 6 9.5 6-3.2 6-9.5 6-9.5-6-9.5-6Z"/><circle cx="12" cy="12" r="2.5"/></svg>'
  },
  {
    value: 'comments',
    label: 'Fikrlar',
    activeLabel: 'Fikrlar ↓',
    icon: '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M20 11.5a7.5 7.5 0 0 1-7.5 7.5H6l-3 2v-5.2a7.5 7.5 0 1 1 17-4.3Z"/><path d="M8 11.5h8"/></svg>'
  },
  {
    value: 'title',
    label: 'Alifbo',
    activeLabel: 'Alifbo ↑',
    icon: '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4 19V5m0 0L2 7m2-2 2 2m4 12 3-14 3 14m-5-5h4m3-8h5l-5 5h5m-5 6h5"/></svg>'
  }
]

function setCatalogSortMode(group, sortMode) {
  group.dataset.sortMode = sortMode
  group.querySelectorAll('.catalog-sort-button').forEach(button => {
    const isActive = button.dataset.sort === sortMode
    button.classList.toggle('active', isActive)
    button.setAttribute('aria-pressed', String(isActive))
  })
  const activeOption = catalogSortOptions.find(option => option.value === sortMode)
  const activeLabel = group.closest('.catalog-sort-panel')
    ?.querySelector('[data-active-sort-label]')
  if (activeLabel && activeOption) activeLabel.textContent = activeOption.activeLabel
  renderCatalogView(group.dataset.catalogSection)
}

function renderCatalogSortControls() {
  document.querySelectorAll('.catalog-sort-buttons').forEach(group => {
    const activeSort = group.dataset.sortMode || 'views'
    group.replaceChildren(...catalogSortOptions.map(option => {
      const button = document.createElement('button')
      button.type = 'button'
      button.className = 'catalog-sort-button'
      button.dataset.sort = option.value
      button.setAttribute('aria-pressed', String(option.value === activeSort))
      button.innerHTML = `${option.icon}<span>${option.label}</span>`
      button.classList.toggle('active', option.value === activeSort)
      button.addEventListener('click', () => {
        setCatalogSortMode(group, option.value)
      })
      return button
    }))
    const activeOption = catalogSortOptions.find(option => option.value === activeSort)
    const activeLabel = group.closest('.catalog-sort-panel')
      ?.querySelector('[data-active-sort-label]')
    if (activeLabel && activeOption) activeLabel.textContent = activeOption.activeLabel
  })
}

function renderCatalogView(section) {
  const sectionTypes = {catalog: 'movie', serials: 'serial', anime: 'anime'}
  const contentType = sectionTypes[section]
  if (!contentType) return
  const grid = document.getElementById({
    catalog: 'catalogBrowseGrid',
    serials: 'serialBrowseGrid',
    anime: 'animeBrowseGrid'
  }[section])
  if (!grid) return
  const sortGroup = document.querySelector(
    `.catalog-sort-buttons[data-catalog-section="${section}"]`
  )
  const sortMode = sortGroup?.dataset.sortMode || 'views'
  const today = new Date().toISOString().slice(0, 10)
  const catalogTypeFilters = {
    all: ['movie', 'serial', 'anime'],
    'movie-serial': ['movie', 'serial'],
    movie: ['movie'],
    translated: ['movie']
  }
  const contentTypes = section === 'catalog'
    ? (catalogTypeFilters[catalogContentTypeFilter] || [catalogContentTypeFilter])
    : [contentType]
  let items = filterContentByViewerAge(searchItems).filter(item =>
    contentTypes.includes(item.type) &&
    (catalogLanguageFilter === 'all' || item.language === catalogLanguageFilter) &&
    (section !== 'catalog' ||
      ((catalogGenreFilter === 'all' || String(item.genre || '').split(/[,/|]/).map(value => value.trim()).includes(catalogGenreFilter)) &&
       (catalogYearFilter === 'all' || String(item.year || '') === catalogYearFilter))
    )
  )
  if (sortMode === 'today') {
    items = items.filter(item => item.created_at && item.created_at.slice(0, 10) === today)
  }
  const sorters = {
    views: (left, right) => (right.views_count || 0) - (left.views_count || 0),
    trending: (left, right) => (right.views_month || 0) - (left.views_month || 0) ||
      (right.views_week || 0) - (left.views_week || 0) ||
      (right.views_count || 0) - (left.views_count || 0),
    rating: (left, right) => (right.rating_count || 0) - (left.rating_count || 0) ||
      (right.rating_average || 0) - (left.rating_average || 0),
    comments: (left, right) => (right.comments_count || 0) - (left.comments_count || 0),
    title: (left, right) => (left.title || '').localeCompare(right.title || '', 'uz'),
    today: (left, right) => (right.created_at || '').localeCompare(left.created_at || ''),
    newest: (left, right) => (right.created_at || '').localeCompare(left.created_at || '')
  }
  items.sort(sorters[sortMode] || sorters.views)
  const languageNames = {uz: 'O‘zbek', en: 'Ingliz', tr: 'Turk', kk: 'Qozoq', ru: 'Rus'}
  const catalogTitle = catalogContentTypeFilter === 'all'
    ? 'Barcha kino, serial va anime'
    : catalogContentTypeFilter === 'movie-serial'
      ? catalogLanguageFilter === 'all'
        ? 'Barcha kinolar va seriallar'
        : `${languageNames[catalogLanguageFilter] || ''} kino va seriallari`
      : catalogContentTypeFilter === 'translated'
        ? 'Tarjima kinolar'
        : catalogLanguageFilter === 'all'
          ? 'Barcha kinolar'
          : `${languageNames[catalogLanguageFilter] || ''} kinolari`
  const sectionTitles = {
    catalog: catalogTitle,
    serials: catalogLanguageFilter === 'all'
      ? 'Seriallar'
      : `${languageNames[catalogLanguageFilter] || ''} seriallari`,
    anime: 'Animelar'
  }
  const heading = document.querySelector(`[data-catalog-title="${section}"]`)
  const count = document.querySelector(`[data-catalog-count="${section}"]`)
  if (heading) heading.textContent = sectionTitles[section]
  if (count) count.textContent = `${items.length} ta`
  const cards = items.map(item => createSearchCard(item))
  if (!cards.length) {
    const empty = document.createElement('p')
    empty.className = 'empty-home'
    empty.textContent = sortMode === 'today'
      ? 'Bugun yangi video yuklanmagan.'
      : 'Bu bo‘limda hozircha video yo‘q.'
    cards.push(empty)
  }
  grid.replaceChildren(...cards)
  renderPosterRowPagination(grid, true)
}

function renderTopTen(period = 'month', type = 'all') {
  const container = document.getElementById('topTenList')
  if (!container) return
  const countField = `views_${period}`
  const items = filterContentByViewerAge(rankingItems)
    .filter(item => type === 'all' || item.type === type)
    .map(item => ({...item, periodViews: Number(item[countField]) || 0}))
    .filter(item => item.periodViews > 0)
    .sort((left, right) =>
      right.periodViews - left.periodViews ||
      (right.rating_average || 0) - (left.rating_average || 0) ||
      (left.title || '').localeCompare(right.title || '', 'uz')
    )
    .slice(0, 10)
  if (!items.length) {
    const empty = document.createElement('p')
    empty.className = 'empty-home'
    empty.textContent = 'Tanlangan davrda ko‘rishlar hali qayd etilmagan.'
    container.replaceChildren(empty)
    return
  }
  const cards = items.map((item, index) => {
    const card = document.createElement('button')
    card.type = 'button'
    card.className = 'top-ten-card'
    const rank = document.createElement('span')
    rank.className = 'top-ten-rank'
    rank.textContent = String(index + 1)
    const cassette = document.createElement('span')
    cassette.className = 'top-ten-cassette'
    if (item.poster) {
      const image = document.createElement('img')
      image.src = item.poster
      image.alt = ''
      image.loading = 'lazy'
      cassette.appendChild(image)
    } else {
      cassette.textContent = (item.title || 'K')[0].toUpperCase()
    }
    const details = document.createElement('span')
    details.className = 'top-ten-details'
    const title = document.createElement('strong')
    title.textContent = item.title || 'Nomsiz kontent'
    const meta = document.createElement('small')
    meta.textContent = `${item.type === 'serial' ? 'Serial' : item.type === 'anime' ? 'Anime' : 'Kino'} · ${item.periodViews} ko‘rish`
    const rating = document.createElement('small')
    rating.textContent = item.rating_count
      ? `★ ${item.rating_average} · ${item.rating_count} baho`
      : '☆ Hali baholanmagan'
    details.append(title, meta, rating)
    card.append(rank, cassette, details)
    card.addEventListener('click', () => openSelectedVideo(contentTrigger(item)))
    return card
  })
  container.replaceChildren(...cards)
}

let activeRankingPeriod = 'month'
let activeRankingType = 'all'
document.querySelectorAll('[data-ranking-period]').forEach(button => {
  button.addEventListener('click', () => {
    activeRankingPeriod = button.dataset.rankingPeriod
    document.querySelectorAll('[data-ranking-period]').forEach(item => {
      const active = item === button
      item.classList.toggle('active', active)
      item.setAttribute('aria-pressed', String(active))
    })
    renderTopTen(activeRankingPeriod, activeRankingType)
  })
})
document.querySelectorAll('[data-ranking-type]').forEach(button => {
  button.addEventListener('click', () => {
    activeRankingType = button.dataset.rankingType
    document.querySelectorAll('[data-ranking-type]').forEach(item => {
      const active = item === button
      item.classList.toggle('active', active)
      item.setAttribute('aria-pressed', String(active))
    })
    renderTopTen(activeRankingPeriod, activeRankingType)
  })
})

function renderKinoonNews() {
  const container = document.getElementById('kinoonNews')
  if (!container) return
  const items = filterContentByViewerAge(newestItems).slice(0, 5)
  if (!items.length) {
    const empty = document.createElement('p')
    empty.className = 'empty-home'
    empty.textContent = 'Yangi yuklangan videolar paydo bo‘lganda shu yerda ko‘rsatiladi.'
    container.replaceChildren(empty)
    return
  }
  container.replaceChildren(...items.map((item, index) => createSearchCard(item, true, index === 0)))
}

function renderSearchSuggestions() {
  const popular = document.getElementById('popularSearches')
  if (!popular) return

  const terms = new Map()
  filterContentByViewerAge(searchItems).forEach(item => {
    if (searchLanguageNames[item.language]) {
      const label = searchLanguageNames[item.language]
      terms.set(label, (terms.get(label) || 0) + 1)
    }
    String(item.genre || '').split(/[,/|]/).map(value => value.trim()).filter(Boolean).forEach(label => {
      terms.set(label, (terms.get(label) || 0) + 1)
    })
  })
  const chips = [...terms.entries()]
    .sort((left, right) => right[1] - left[1] || left[0].localeCompare(right[0], 'uz'))
    .slice(0, 8)
    .map(([term]) => {
      const button = document.createElement('button')
      button.type = 'button'
      button.textContent = term
      button.addEventListener('click', () => {
        searchInput.value = term
        renderSearch(term, true)
      })
      return button
    })
  popular.replaceChildren(...chips)
}

function renderTopicFilters() {
  const container = document.getElementById('topicFilters')
  if (!container) return
  const topics = [...new Set(filterContentByViewerAge(searchItems).flatMap(item =>
    String(item.genre || '').split(/[,/|]/).map(topic => topic.trim()).filter(Boolean)
  ))].sort((left, right) => left.localeCompare(right, 'uz'))
  container.replaceChildren(...topics.map(topic => {
    const button = document.createElement('button')
    button.type = 'button'
    button.textContent = topic
    button.addEventListener('click', () => {
      searchInput.value = topic
      renderSearch(topic, true)
    })
    return button
  }))
}

renderCatalogSortControls()
renderCatalogView('catalog')
renderCatalogView('serials')
renderCatalogView('anime')
renderTopTen()
renderKinoonNews()
renderExplore()
renderSearchSuggestions()
renderTopicFilters()
applyStoredAgeFilter()

document.querySelectorAll('.poster-row').forEach(row => renderPosterRowPagination(row, true))

function renderSearch(query, updateUrl) {
  searchInput.value = query
  const normalizedQuery = query.trim().toLocaleLowerCase()
  if (!normalizedQuery) {
    clearSearch()
    return
  }
  const results = filterContentByViewerAge(searchItems).filter(item => [
    item.title,
    item.original_title,
    item.russian_title,
    item.genre,
    item.language,
    searchLanguageNames[item.language],
    item.year,
    item.type
  ].filter(Boolean).join(' ').toLocaleLowerCase().includes(normalizedQuery))
  searchGrid.replaceChildren(...results.map(createSearchCard))
  renderPosterRowPagination(searchGrid, true)
  searchResultsHeading.textContent = 'Qidiruv natijalari'
  searchCount.textContent = `${results.length} ta natija`
  searchEmpty.textContent = 'Bu nom bo‘yicha kino, serial yoki anime topilmadi.'
  searchEmpty.hidden = results.length > 0
  clearSearchButton.hidden = false
  showPublicView('search')
  if (updateUrl) history.replaceState(null, '', `#search/${encodeURIComponent(query.trim())}`)
}

function renderAllSearchItems() {
  const results = filterContentByViewerAge(searchItems)
  searchGrid.replaceChildren(...results.map(createSearchCard))
  renderPosterRowPagination(searchGrid, true)
  searchResultsHeading.textContent = 'Barcha kino, serial va animelar'
  searchCount.textContent = `${results.length} ta video`
  searchEmpty.textContent = 'Katalogda hozircha kino, serial yoki anime yo‘q.'
  searchEmpty.hidden = results.length > 0
}

function clearSearch() {
  searchInput.value = ''
  clearSearchButton.hidden = true
  if (mobileSearchPanelOpen) {
    renderAllSearchItems()
    renderSearchSuggestions()
    return
  }
  searchGrid.replaceChildren()
  renderPosterRowPagination(searchGrid, true)
  searchCount.textContent = ''
  searchEmpty.hidden = true
  showPublicView(lastPublicSection)
  const route = lastSectionHash || `#${lastPublicSection}`
  if (location.hash !== route) history.replaceState(null, '', route)
}

searchForm.addEventListener('submit', event => {
  event.preventDefault()
  renderSearch(searchInput.value, true)
})
searchInput.addEventListener('focus', () => {
  if (window.matchMedia('(max-width: 600px)').matches || lastPublicSection !== 'search') {
    showPublicView('search')
    renderSearchSuggestions()
    if (!searchInput.value.trim() && !searchGrid.querySelector('.poster')) {
      renderAllSearchItems()
    }
  }
})
searchInput.addEventListener('input', () => {
  renderSearch(searchInput.value, true)
})
clearSearchButton.addEventListener('click', clearSearch)
document.getElementById('closeSearchPanel').addEventListener('click', closeMobileSearchPanel)
document.addEventListener('keydown', event => {
  if (event.key === 'Escape' && mobileSearchPanelOpen) closeMobileSearchPanel()
})
document.querySelectorAll('[data-recommendation-filters]').forEach(group => {
  group.addEventListener('click', event => {
    const button = event.target.closest('[data-recommend-filter]')
    if (!button) return
    const groupName = group.dataset.recommendationFilters
    const filter = button.dataset.recommendFilter
    if (!['all', 'movie', 'serial', 'anime'].includes(filter)) return
    recommendationFilters[groupName] = filter
    if (groupName === 'detail') detailRecommendationPage = 1
    group.querySelectorAll('[data-recommend-filter]').forEach(item => {
      item.classList.toggle('active', item === button)
    })
    if (groupName === 'player') renderWatchRecommendations()
    if (groupName === 'detail') renderDetailRecommendations(window.currentContentId || '')
  })
})
document.getElementById('playerSearchForm')?.addEventListener('submit', event => {
  event.preventDefault()
  const query = document.getElementById('playerCatalogSearch').value.trim()
  if (!query) return
  anonymousPlaybackStartedAt = 0
  anonymousPlaybackQualified = false
  document.getElementById('closePlayer').click()
  searchInput.value = query
  renderSearch(query, true)
})

function routeFromHash() {
  const isInitialRoute = !initialHashRouteProcessed
  initialHashRouteProcessed = true
  const route = location.hash.slice(1)
  if (route.startsWith('watch/')) {
    let contentId
    try {
      contentId = decodeURIComponent(route.slice(6))
    } catch {
      contentReturnHash = '#home'
      lastSectionHash = '#home'
      history.replaceState(history.state, '', '#home')
      showPublicView('home')
      showErrorToast('Video havolasi noto‘g‘ri.')
      return
    }

    let item = [...document.querySelectorAll('[data-player][data-content-id]')]
      .find(button => button.dataset.contentId === contentId)
    if (!item) {
      const catalogItem = searchItems.find(entry => String(entry.id) === contentId)
      if (catalogItem) item = contentTrigger(catalogItem)
    }

    if (isInitialRoute && suppressInitialWatchRoute) {
      const section = item
        ? ({movie: 'catalog', serial: 'serials', anime: 'anime'})[item.dataset.contentType] || 'catalog'
        : 'home'
      contentReturnHash = `#${section}`
      lastSectionHash = contentReturnHash
      history.replaceState(history.state, '', contentReturnHash)
      showPublicView(section)
      return
    }

    if (item) {
      if (!isContentAllowedForAge(item.dataset.minAge)) {
        openFooterPanel('age')
        return
      }
      const section = ({movie: 'catalog', serial: 'serials', anime: 'anime'})[item.dataset.contentType] || 'catalog'
      contentReturnHash = `#${section}`
      lastSectionHash = contentReturnHash
      showPublicView(section)
      const shouldOpenContent = playerModal.hidden ||
        activeWatchContent?.dataset.contentId !== contentId
      if (shouldOpenContent) {
        openSelectedVideo(item)
        const savedPlayback = readPlaybackResume(contentId)
        if (savedPlayback) void restoreSavedPlayback(item, savedPlayback)
      }
      return
    }

    contentReturnHash = '#home'
    lastSectionHash = '#home'
    history.replaceState(history.state, '', '#home')
    showPublicView('home')
    showErrorToast('Bu video topilmadi yoki katalogda faol emas.')
    return
  }
  if (route.startsWith('search/')) {
    const query = decodeURIComponent(route.slice(7))
    searchInput.value = query
    renderSearch(query, false)
    return
  }
  const [sectionCandidate, language] = route.split('/')
  const sections = ['home', 'catalog', 'serials', 'anime', 'actors']
  const section = sections.includes(sectionCandidate) ? sectionCandidate : 'home'
  if (sectionCandidate === 'tv') {
    history.replaceState(null, '', '#home')
  }
  const languageFilteredSections = ['catalog', 'serials', 'anime']
  const supportsLanguageFilter = languageFilteredSections.includes(section)
  lastSectionHash = language && supportsLanguageFilter
    ? `#${section}/${language}`
    : `#${section}`
  if (supportsLanguageFilter) {
    catalogGenreFilter = 'all'
    catalogYearFilter = 'all'
    catalogLanguageFilter = language || 'all'
  }
  showPublicView(section)
}

window.addEventListener('hashchange', routeFromHash)
let initialHashRouteProcessed = false
const navigationAtStartup = performance.getEntriesByType('navigation')[0]
const suppressInitialWatchRoute = appVersionChanged || navigationAtStartup?.type === 'reload'

const footerPanelElement = document.getElementById('footerPanel')
const footerPanelContent = document.getElementById('footerPanelContent')
const footerPanelDefinitions = {
  movies: {
    title: 'Kinolar',
    text: 'KINOON katalogidagi mavjud kinolarni til va janr bo‘yicha ko‘rib chiqing.',
    actions: [{label: 'Kino katalogini ochish', section: 'catalog'}]
  },
  serials: {
    title: 'Seriallar',
    text: 'Mavjud seriallar va ularning qismlarini shu bo‘limdan topishingiz mumkin.',
    actions: [{label: 'Seriallar bo‘limini ochish', section: 'serials'}]
  },
  anime: {
    title: 'Anime',
    text: 'Katalogdagi animelarni ko‘rish uchun anime bo‘limini oching.',
    actions: [{label: 'Anime bo‘limini ochish', section: 'anime'}]
  },
  premieres: {
    title: 'Premyeralar',
    text: 'Bosh sahifadagi tanlangan kino va anime karuselini ko‘ring.',
    actions: [{label: 'Bosh sahifaga o‘tish', section: 'home'}]
  },
  about: {
    title: 'KINOON haqida',
    text: 'KINOON — turli tillardagi kino, serial va anime kontentlarini bir joyda ko‘rish va boshqarish uchun yaratilgan onlayn platforma. KINOON platformaning interfeysi, logotipi, original matnlari va dizayn elementlari mualliflik huquqi bilan himoyalangan. Videolar, seriallar va animeralarning huquqlari tegishli ishlab chiqaruvchilar, prodyuserlar, telekanallar va huquq egalariga tegishli.'
  },
  help: {
    title: 'Yordam markazi',
    text: 'Ko‘rish, katalog yoki hisob bo‘yicha tez-tez beriladigan savollardan birini tanlang.',
    actions: [
      {label: 'Video ochilmayapti', panel: 'faq-playback'},
      {label: 'Kontent yoki til haqida', panel: 'faq-catalog'},
      {label: 'Bizga yozish', panel: 'contact'}
    ]
  },
  'faq-playback': {
    title: 'Video ochilmayapti',
    text: 'Internet aloqasini tekshiring va videoni qayta oching. Muammo davom etsa, kontent nomi va qurilmangizni murojaatda yozing.',
    actions: [{label: 'Muammo haqida yozish', panel: 'contact'}]
  },
  'faq-catalog': {
    title: 'Kontent va tillar',
    text: 'Katalogdagi mavjud tillarni qidiruv va bo‘limlar orqali ko‘ring. Kontent yoki til bo‘yicha taklif yuborishda nomi va kerakli tilni yozing.',
    actions: [{label: 'Taklif yuborish', panel: 'contact'}]
  },
  account: {
    title: 'Hisob',
    text: 'Kirish orqali profilingiz, sevimlilar va ko‘rishlar tarixidan foydalanishingiz mumkin.',
    actions: [{label: isAuthenticated ? 'Profilni ochish' : 'Kirish yoki ro‘yxatdan o‘tish', account: 'settings'}]
  },
  favorites: {
    title: 'Sevimlilar',
    text: 'Saqlangan kinolarni ko‘rish uchun hisobingizga kiring.',
    actions: [{label: 'Sevimlilarni ochish', account: 'favorites'}]
  },
  history: {
    title: 'Ko‘rishlar tarixi',
    text: 'Ko‘rishlar tarixini profilingizdan ochishingiz mumkin.',
    actions: [{label: 'Tarixni ochish', account: 'history'}]
  },
  terms: {
    title: 'Sayt qoidalari',
    text: 'KINOON’dan qonuniy va hurmat bilan foydalaning. Mualliflik huquqini buzuvchi materialni joylash yoki tarqatish mumkin emas. Izohlarda haqorat, spam va noqonuniy havolalarga yo‘l qo‘yilmaydi. Tashqi video va kanal manbalarining mavjudligi hamda hududiy cheklovlari tegishli provayderlarga bog‘liq. Huquq yoki qoidabuzarlik haqida xabar berish uchun qayta aloqa bo‘limidan foydalaning.',
    actions: [{label: 'Murojaat yuborish', panel: 'contact'}]
  },
  dmca: {
    title: 'DMCA va mualliflik huquqi',
    text: 'KINOON mualliflik huquqlarini hurmat qiladi va noqonuniy nashr qilingan kontentni ko‘rib chiqish hamda zarur hollarda olib tashlashga majburdir. Murojaatda asar nomi, huquq egasi ekaningizni tasdiqlovchi ma’lumot, sizning to‘liq ismingiz yoki tashkilot nomingiz, aloqa ma’lumoti va platformadagi aniq kontent havolasini ko‘rsating. Buzilgan huquq haqida murojaat noto‘g‘ri yoki yolg‘on bo‘lsa, mas’uliyat murojaat yuborgan shaxsga tegishli bo‘lishi mumkin.',
    actions: [{label: 'DMCA murojaatini yuborish', panel: 'contact'}]
  },
  privacy: {
    title: 'Maxfiylik siyosati',
    text: 'Kontakt formasidagi ism, email yoki telefon murojaatingizga javob berish uchun saqlanadi va admin panelda ko‘rinadi. Email xabari faqat serverda SMTP sozlangan bo‘lsa yuboriladi. Ma’lumotni o‘chirishni so‘rash uchun kontakt formasidan foydalaning; admin murojaatlarni paneldan o‘chira oladi.',
    actions: [{label: 'Maxfiylik bo‘yicha yozish', panel: 'contact'}]
  },
  cookies: {
    title: 'Cookie sozlamalari',
    text: 'Sayt kirish sessiyasi kabi zarur funksiyalar uchun cookie ishlatishi mumkin. Hozircha ixtiyoriy reklama cookie sozlamalari yoqilmagan. Cookie’larni brauzeringiz sozlamalaridan boshqarishingiz mumkin.'
  },
  ads: {
    title: 'Reklama va hamkorlik',
    text: 'KINOON’da reklama, homiylik yoki hamkorlik bo‘yicha taklif yuborish uchun rasmiy Telegram sahifamiz orqali bog‘laning. Taklifda reklama turi, havola va aloqa ma’lumotini ko‘rsating.',
    actions: [{label: 'Telegram orqali bog‘lanish', telegram: true}]
  }
}

const footerLegalSettings = document.querySelector('.site-footer')?.dataset || {}
if (footerLegalSettings.copyrightAbout) {
  footerPanelDefinitions.about.text = footerLegalSettings.copyrightAbout
}
if (footerLegalSettings.copyrightPolicy || footerLegalSettings.copyrightDisclaimer) {
  footerPanelDefinitions.terms.text = [
    footerLegalSettings.copyrightPolicy,
    footerLegalSettings.copyrightDisclaimer
  ].filter(Boolean).join(' ')
}
if (footerLegalSettings.copyrightDmca) {
  footerPanelDefinitions.dmca.text = footerLegalSettings.copyrightDmca
}

function closeFooterPanel() {
  footerPanelElement.hidden = true
  const accountModal = document.getElementById('accountModal')
  document.body.style.overflow = accountModal && !accountModal.hidden ? 'hidden' : ''
}

function openFooterPanel(panelName) {
  if (panelName === 'age') {
    const template = document.getElementById('footerAgeTemplate')
    footerPanelContent.replaceChildren(template.content.cloneNode(true))
    const form = document.getElementById('footerAgeForm')
    const input = document.getElementById('viewerAgeInput')
    const status = document.getElementById('footerAgeStatus')
    if (viewerAge !== null) input.value = String(viewerAge)
    status.textContent = viewerAge === null
      ? 'Yosh tanlanmagan — barcha kontent ko‘rinadi.'
      : `Joriy yosh: ${viewerAge}. Kontent shu yoshga moslab ko‘rsatiladi.`
    form.addEventListener('submit', event => {
      event.preventDefault()
      const age = Number(input.value)
      if (!Number.isInteger(age) || age < 0 || age > 120) {
        status.textContent = 'Yoshingizni 0 dan 120 gacha kiriting.'
        return
      }
      try {
        window.sessionStorage.setItem('kinoon-viewer-age', String(age))
      } catch (error) {
        console.error('Yosh filtrini saqlab bo‘lmadi.', error)
        status.textContent = 'Yosh filtrini saqlab bo‘lmadi. Brauzer saqlashga ruxsat bermadi.'
        return
      }
      status.textContent = 'Yosh filtri saqlandi. Kontent yangilanmoqda...'
      window.location.reload()
    })
    document.getElementById('clearViewerAge').addEventListener('click', () => {
      try {
        window.sessionStorage.removeItem('kinoon-viewer-age')
      } catch (error) {
        console.error('Yosh filtrini o‘chirib bo‘lmadi.', error)
        status.textContent = 'Yosh filtrini o‘chirib bo‘lmadi. Brauzer saqlashga ruxsat bermadi.'
        return
      }
      window.location.reload()
    })
  } else if (panelName === 'contact') {
    const template = document.getElementById('footerContactTemplate')
    footerPanelContent.replaceChildren(template.content.cloneNode(true))
    attachFooterContactForm()
  } else {
    const definition = footerPanelDefinitions[panelName]
    if (!definition) return
    const heading = document.createElement('div')
    heading.className = 'footer-panel-heading'
    const eyebrow = document.createElement('span')
    eyebrow.textContent = 'KINOON'
    const title = document.createElement('h2')
    title.id = 'footerPanelTitle'
    title.textContent = definition.title
    const description = document.createElement('p')
    description.textContent = definition.text
    heading.append(eyebrow, title, description)
    const body = document.createElement('div')
    body.className = 'footer-panel-body'
    for (const action of definition.actions || []) {
      if (action.telegram) {
        const telegramUrl = document.querySelector('.site-footer')?.dataset.telegramUrl
        if (telegramUrl) {
          const link = document.createElement('a')
          link.className = 'footer-panel-action'
          link.href = telegramUrl
          link.target = '_blank'
          link.rel = 'noopener noreferrer'
          link.textContent = action.label
          body.append(link)
        } else {
          const note = document.createElement('p')
          note.className = 'footer-panel-note'
          note.textContent = 'Telegram havolasini admin paneldagi umumiy sozlamalarga kiriting.'
          body.append(note)
        }
        continue
      }
      const button = document.createElement('button')
      button.type = 'button'
      button.className = 'footer-panel-action'
      button.textContent = action.label
      if (action.panel) button.dataset.footerPanel = action.panel
      if (action.section) button.dataset.footerSection = action.section
      if (action.account) button.dataset.footerAccount = action.account
      body.append(button)
    }
    footerPanelContent.replaceChildren(heading, body)
  }
  footerPanelElement.hidden = false
  document.body.style.overflow = 'hidden'
  document.getElementById('closeFooterPanel').focus()
}

function attachFooterContactForm() {
  const form = document.getElementById('footerContactForm')
  const status = document.getElementById('footerContactStatus')
  const button = form.querySelector('button[type="submit"]')
  form.addEventListener('submit', async event => {
    event.preventDefault()
    const data = Object.fromEntries(new FormData(form).entries())
    button.disabled = true
    status.textContent = 'Murojaat yuborilmoqda...'
    try {
      const response = await fetch('/api/contact', {
        method: 'POST',
        headers: {'Content-Type': 'application/json'},
        body: JSON.stringify(data)
      })
      const result = await response.json()
      if (!response.ok) throw new Error(result.error || 'Murojaatni yuborib bo‘lmadi.')
      form.reset()
      status.textContent = result.email_sent
        ? 'Murojaatingiz saqlandi va email xabari yuborildi.'
        : `Murojaatingiz admin panelda saqlandi. ${result.notification}`
    } catch (error) {
      status.textContent = error.message || 'Murojaatni yuborib bo‘lmadi.'
    } finally {
      button.disabled = false
    }
  })
}

document.querySelectorAll('[data-footer-panel]').forEach(button => {
  button.addEventListener('click', () => openFooterPanel(button.dataset.footerPanel))
})
footerPanelContent.addEventListener('click', event => {
  const panelButton = event.target.closest('[data-footer-panel]')
  if (panelButton) {
    openFooterPanel(panelButton.dataset.footerPanel)
    return
  }
  const sectionButton = event.target.closest('[data-footer-section]')
  if (sectionButton) {
    const section = sectionButton.dataset.footerSection
    closeFooterPanel()
    lastSectionHash = `#${section}`
    if (location.hash !== lastSectionHash) location.hash = lastSectionHash
    showPublicView(section)
    if (section === 'home') {
      window.setTimeout(() => document.getElementById('premiereCarousel')?.scrollIntoView({behavior: 'smooth'}), 0)
    }
    return
  }
  const accountButton = event.target.closest('[data-footer-account]')
  if (accountButton) {
    const tab = accountButton.dataset.footerAccount
    closeFooterPanel()
    if (isAuthenticated) openAccountModal(tab)
    else openAuthModal()
  }
})
document.getElementById('closeFooterPanel').addEventListener('click', closeFooterPanel)
footerPanelElement.addEventListener('click', event => {
  if (event.target === footerPanelElement) closeFooterPanel()
})
const currentYear = String(new Date().getFullYear())
document.getElementById('footerYear').textContent = currentYear
//document.getElementById('accountCopyrightYear').textContent = currentYear
//document.getElementById('catalogHeaderYear').textContent = currentYear

document.getElementById('shareContent').addEventListener('click', async () => {
  const url = window.location.href
  try {
    if (navigator.share) {
      await navigator.share({title: document.getElementById('detailTitle').textContent, url})
    } else if (navigator.clipboard?.writeText) {
      await navigator.clipboard.writeText(url)
      showSuccessToast('Kino havolasi nusxalandi')
    } else {
      throw new Error('Bu qurilmada havolani ulashish qo‘llab-quvvatlanmaydi')
    }
  } catch (error) {
    if (error.name !== 'AbortError') showErrorToast(error.message || 'Havolani ulashib bo‘lmadi')
  }
})

showPublicView('home')

document.querySelectorAll('.category-tabs button').forEach(button => {
  button.addEventListener('click', () => {
    document.querySelectorAll('.category-tabs button').forEach(item => item.classList.remove('active'))
    button.classList.add('active')
    const section = button.closest('.categories')
    const language = button.dataset.languageFilter
    if (language) {
      section.querySelectorAll('.poster[data-content-type="movie"]').forEach(poster => {
        if (language === 'all') {
          poster.hidden = false
          return
        }
        const tags = (poster.dataset.languageTags || poster.dataset.genre || '').toLowerCase()
        const aliases = {
          uzbek: ['uzbek', 'uzbekistan', 'o‘zbek', "o'zbek", 'узбек'],
          russian: ['russian', 'rus', 'russia', 'рус'],
          english: ['english', 'ingliz'],
          korean: ['korean', 'koreys', 'корей'],
          turkish: ['turkish', 'turk', 'турк'],
          kazakh: ['kazakh', 'kazak', 'qozoq', 'қазақ']
        }
        poster.hidden = !aliases[language].some(alias => tags.includes(alias))
      })
    } else {
      const genre = button.textContent.trim()
      section.querySelectorAll('.poster[data-genre]').forEach(poster => {
        poster.hidden = genre !== 'Barchasi' && !poster.dataset.genre.toLowerCase().includes(genre.toLowerCase())
      })
    }
  })
})

let videoReactionRequestId = 0

routeFromHash()

async function loadVideoReactions(videoId) {
  if (!videoId) return
  const requestId = ++videoReactionRequestId
  const response = await fetch(`/api/reactions?video_id=${encodeURIComponent(videoId)}`)
  const data = await response.json()
  if (
    !response.ok ||
    requestId !== videoReactionRequestId ||
    videoId !== (window.currentVideoId || window.currentContentId)
  ) return
  renderVideoReactions(data)
}

function renderVideoReactions(data) {
  ;['watchGood', 'watchBad', 'detailGood', 'detailBad'].forEach(id => {
    const button = document.getElementById(id)
    if (!button) return
    button.classList.toggle('active',
      (id.includes('Good') && data.selected === 'good') ||
      (id.includes('Bad') && data.selected === 'bad'))
  })
  const goodSpan = document.querySelector('#watchGood span')
  const badSpan = document.querySelector('#watchBad span')
  if (goodSpan) goodSpan.textContent = data.good
  if (badSpan) badSpan.textContent = data.bad
  const detailGood = document.querySelector('#detailGood span')
  const detailBad = document.querySelector('#detailBad span')
  if (detailGood) {
    const count = Number(data.good) || 0
    detailGood.textContent = count >= 1_000_000
      ? `${(count / 1_000_000).toFixed(count >= 10_000_000 ? 0 : 1).replace('.0', '')} mln`
      : count >= 1_000
        ? `${(count / 1_000).toFixed(count >= 100_000 ? 0 : 1).replace('.0', '')} ming`
        : String(count)
  }
  if (detailBad) detailBad.textContent = data.bad
}

let isTogglingVideoReaction = false

async function toggleVideoReaction(reaction) {
  const videoId = window.currentVideoId || window.currentContentId
  if (!videoId || isTogglingVideoReaction) return
  const buttons = ['watchGood', 'watchBad', 'detailGood', 'detailBad']
    .map(id => document.getElementById(id))
    .filter(Boolean)
  isTogglingVideoReaction = true
  buttons.forEach(button => { button.disabled = true })
  try {
    const response = await fetch('/api/reactions/toggle', {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({video_id: videoId, reaction})
    })
    const data = await response.json()
    if (response.ok) {
      if (videoId === (window.currentVideoId || window.currentContentId)) {
        videoReactionRequestId += 1
        renderVideoReactions(data)
      }
    } else {
      alert(data.error || 'Baholash amalga oshmadi')
    }
  } finally {
    isTogglingVideoReaction = false
    buttons.forEach(button => { button.disabled = false })
  }
}

function updateContentRating(data) {
  const selected = Number(data.selected) || 0
  document.querySelectorAll('[data-star-rating]').forEach(button => {
    const value = Number(button.dataset.starRating)
    button.classList.toggle('active', value <= selected)
    button.setAttribute('aria-pressed', String(value === selected))
  })
  const summary = document.getElementById('detailRatingSummary')
  if (!summary) return
  summary.textContent = data.rating_count
    ? `★ ${Number(data.rating_average).toFixed(1)} / 5 · ${data.rating_count} baho${selected ? ` · Siz ${selected}★` : ''}`
    : 'Hali baholanmagan'
}

async function loadContentRating(contentId) {
  const response = await fetch(`/api/ratings?content_id=${encodeURIComponent(contentId)}`)
  const data = await response.json()
  if (response.ok && window.currentContentId === contentId) updateContentRating(data)
}

document.querySelectorAll('[data-star-rating]').forEach(button => {
  button.addEventListener('click', async () => {
    const contentId = window.currentContentId
    if (!contentId) return
    button.disabled = true
    try {
      const response = await fetch('/api/ratings', {
        method: 'POST',
        headers: {'Content-Type': 'application/json'},
        body: JSON.stringify({
          content_id: contentId,
          rating: Number(button.dataset.starRating)
        })
      })
      const data = await response.json()
      if (!response.ok) throw new Error(data.error || 'Yulduzli bahoni saqlab bo‘lmadi.')
      updateContentRating(data)
    } catch (error) {
      showErrorToast(error.message || 'Yulduzli bahoni saqlab bo‘lmadi.')
    } finally {
      button.disabled = false
    }
  })
})

function buildWatchRecommendations(sourceButton) {
  const rail = document.getElementById('watchRecommendations')
  if (!rail) return
  watchRecommendationSourceId = sourceButton?.dataset.contentId || ''
  watchSimilarActivePage = 0
  renderWatchGenreCollections(sourceButton)
  renderWatchRecommendations()
}

function renderWatchRecommendations() {
  const rail = document.getElementById('watchRecommendations')
  if (!rail) return
  rail.replaceChildren()
  const source = recommendationItems.find(item => item.id === watchRecommendationSourceId)
  const sourceGenres = normalizeGenres(source?.genre)
  const candidates = filterContentByViewerAge(recommendationItems).filter(item =>
    item.id !== watchRecommendationSourceId &&
    (!source?.type || item.type === source.type)
  )
  const matchingItems = sourceGenres.length
    ? candidates.filter(item => hasSharedGenre(sourceGenres, normalizeGenres(item.genre)))
    : candidates
  const candidatesSorted = matchingItems.sort((left, right) =>
    (right.views_count || 0) - (left.views_count || 0) ||
    String(left.title || '').localeCompare(String(right.title || ''))
  )
  const addRecommendation = button => {
    const item = document.createElement('button')
    item.type = 'button'
    item.className = 'watch-recommendation watch-similar-card'
    item.setAttribute('aria-label', `Tomosha qilish: ${button.title || 'Video'}`)
    const poster = document.createElement('span')
    poster.className = 'watch-similar-poster'
    const posterUrl = safeImageUrl(button.poster)
    if (posterUrl) {
      const image = document.createElement('img')
      image.src = posterUrl
      image.alt = ''
      image.loading = 'lazy'
      image.addEventListener('error', () => {
        image.remove()
        poster.classList.add('no-poster')
      }, {once: true})
      poster.appendChild(image)
    } else {
      poster.classList.add('no-poster')
      const placeholder = document.createElement('span')
      placeholder.className = 'watch-similar-poster-placeholder'
      placeholder.textContent = (button.title || 'V').trim().charAt(0).toUpperCase()
      poster.appendChild(placeholder)
    }
    const shade = document.createElement('span')
    shade.className = 'watch-similar-poster-shade'
    poster.appendChild(shade)
    const copy = document.createElement('span')
    copy.className = 'watch-similar-copy'
    const title = document.createElement('b')
    title.textContent = button.title || 'Video'
    const meta = document.createElement('small')
    meta.textContent = [button.year, button.genre].filter(Boolean).join(' · ') || recommendationTypeName(button.type)
    copy.append(title, meta)
    item.append(poster, copy)
    item.addEventListener('click', () => openSelectedVideo(contentTrigger(button)))
    rail.appendChild(item)
  }
  candidatesSorted.slice(0, 16).forEach(addRecommendation)
  const title = document.getElementById('watchRelatedTitle')
  if (title) title.textContent = 'O‘xshash kinolar'
  if (!candidatesSorted.length) {
    const empty = document.createElement('p')
    empty.className = 'watch-similar-empty'
    empty.textContent = 'O‘xshash video topilmadi'
    rail.appendChild(empty)
  }
  rail.style.scrollBehavior = 'auto'
  rail.scrollLeft = 0
  rail.style.scrollBehavior = ''
  updateWatchSimilarCarousel(true)
  requestAnimationFrame(() => updateWatchSimilarCarousel())
}

const recommendationLayoutQuery = window.matchMedia('(max-width: 600px)')
const rerenderRecommendationsForLayout = () => {
  document.querySelectorAll('.poster-row').forEach(row => renderPosterRowPagination(row))
  renderDetailRecommendations(detailRecommendationSourceId)
  renderWatchRecommendations()
}
if (recommendationLayoutQuery.addEventListener) {
  recommendationLayoutQuery.addEventListener('change', rerenderRecommendationsForLayout)
} else {
  recommendationLayoutQuery.addListener(rerenderRecommendationsForLayout)
}

async function loadComments(contentId, videoId = '', listId = 'commentList') {
  if (!contentId) return
  const params = new URLSearchParams({content_id: contentId})
  if (videoId) params.set('video_id', videoId)
  const list = document.getElementById(listId)
  if (!list) return
  try {
    const response = await fetch(`/api/comments?${params.toString()}`, {cache: 'no-store'})
    if (!response.ok) throw new Error('Izohlarni yuklab bo‘lmadi.')
    const data = await response.json()
    list.innerHTML = ''
    const comments = data.comments || []
    const commentById = new Map(comments.map(comment => [comment.id, comment]))
    const repliesByParent = new Map()
    const roots = []
    for (const comment of comments) {
      const parent = comment.parent_id && commentById.get(comment.parent_id)
      if (parent && !parent.parent_id) {
        const replies = repliesByParent.get(parent.id) || []
        replies.push(comment)
        repliesByParent.set(parent.id, replies)
      } else {
        roots.push(comment)
      }
    }

    roots.forEach(comment => {
      const thread = document.createElement('div')
      thread.className = 'comment-thread'
      thread.appendChild(createCommentElement(comment, false, {contentId, videoId, listId}))
      const replies = repliesByParent.get(comment.id)
      if (replies?.length) {
        const replyList = document.createElement('div')
        replyList.className = 'comment-replies'
        replies.forEach(reply => replyList.appendChild(
          createCommentElement(reply, true, {contentId, videoId, listId})
        ))
        thread.appendChild(replyList)
      }
      list.appendChild(thread)
    })
  } catch {
    list.textContent = 'Izohlarni yuklab bo‘lmadi. Qayta urinib ko‘ring.'
  }
}

function createCommentElement(comment, isReply, context) {
  const row = document.createElement('article')
  row.className = `comment-item${isReply ? ' comment-reply' : ''}`
  row.dataset.commentId = comment.id
  const displayName = String(comment.display_name || 'Mehmon')
  const avatar = document.createElement('div')
  avatar.className = 'comment-avatar'
  const fallback = document.createElement('span')
  fallback.className = 'comment-avatar-fallback'
  fallback.setAttribute('aria-hidden', 'true')
  fallback.textContent = displayName
    .trim()
    .split(/\s+/)
    .slice(0, 2)
    .map(part => part.charAt(0))
    .join('')
    .toLocaleUpperCase() || 'K'
  const avatarUrl = safeImageUrl(comment.avatar)
  if (avatarUrl) {
    const image = document.createElement('img')
    image.src = avatarUrl
    image.alt = `${displayName} profil rasmi`
    image.loading = 'lazy'
    image.referrerPolicy = 'no-referrer'
    image.addEventListener('error', () => avatar.replaceChildren(fallback), {once: true})
    avatar.appendChild(image)
  } else {
    avatar.appendChild(fallback)
  }

  const content = document.createElement('div')
  content.className = 'comment-content'
  const header = document.createElement('div')
  header.className = 'comment-header'
  const identity = document.createElement('div')
  identity.className = 'comment-identity'
  const name = document.createElement('strong')
  name.className = 'comment-author'
  name.textContent = displayName
  identity.appendChild(name)
  if (comment.public_id) {
    const handle = document.createElement('span')
    handle.className = 'comment-handle'
    handle.textContent = `@${comment.public_id}`
    identity.appendChild(handle)
  }
  const age = document.createElement('time')
  age.className = 'comment-age'
  age.dateTime = comment.created_at || ''
  age.textContent = commentAgeLabel(comment.created_at)
  if (comment.created_at) age.title = comment.created_at
  header.append(identity, age)

  const menuWrap = document.createElement('div')
  menuWrap.className = 'comment-menu-wrap'
  const menuToggle = document.createElement('button')
  menuToggle.type = 'button'
  menuToggle.className = 'comment-menu-toggle'
  menuToggle.textContent = '⋮'
  menuToggle.setAttribute('aria-label', 'Izoh amallari')
  menuToggle.setAttribute('aria-expanded', 'false')
  const menu = document.createElement('div')
  menu.className = 'comment-menu'
  menu.hidden = true
  if (comment.is_mine) {
    const deleteButton = document.createElement('button')
    deleteButton.type = 'button'
    deleteButton.className = 'comment-menu-delete'
    deleteButton.textContent = 'Izohni o‘chirish'
    deleteButton.addEventListener('click', () => {
      deleteComment(comment.id, context.contentId, context.videoId, context.listId, deleteButton)
    })
    menu.appendChild(deleteButton)
  } else {
    const note = document.createElement('span')
    note.className = 'comment-menu-note'
    note.textContent = 'Faqat o‘z izohingizni o‘chira olasiz'
    menu.appendChild(note)
  }
  menuWrap.append(menuToggle, menu)
  header.appendChild(menuWrap)

  const text = document.createElement('p')
  text.className = 'comment-text'
  text.textContent = comment.text
  const actions = document.createElement('div')
  actions.className = 'comment-actions'
  const reactionButton = (reaction, label, icon, count) => {
    const button = document.createElement('button')
    button.type = 'button'
    button.className = `comment-action comment-vote${comment.viewer_reaction === reaction ? ' active' : ''}`
    button.dataset.commentReaction = reaction
    button.setAttribute('aria-label', `${label}: ${count}`)
    button.setAttribute('aria-pressed', String(comment.viewer_reaction === reaction))
    button.innerHTML = icon
    const amount = document.createElement('span')
    amount.className = 'comment-reaction-count'
    amount.textContent = String(count)
    button.appendChild(amount)
    button.addEventListener('click', () => toggleCommentReaction(comment.id, reaction, button))
    return button
  }
  actions.append(
    reactionButton('good', 'Yaxshi', '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M7 10v11H4a2 2 0 0 1-2-2v-7a2 2 0 0 1 2-2h3Zm0 0 5-8a3 3 0 0 1 2 3v4h4a3 3 0 0 1 3 3l-1 6a3 3 0 0 1-3 3H7"/></svg>', Number(comment.good_count || 0)),
    reactionButton('bad', 'Yomon', '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M7 14V3H4a2 2 0 0 0-2 2v7a2 2 0 0 0 2 2h3Zm0 0 5 8a3 3 0 0 0 2-3v-4h4a3 3 0 0 0 3-3l-1-6a3 3 0 0 0-3-3H7"/></svg>', Number(comment.bad_count || 0))
  )

  let replyForm
  if (!isReply) {
    const replyButton = document.createElement('button')
    replyButton.type = 'button'
    replyButton.className = 'comment-action comment-reply-toggle'
    replyButton.innerHTML = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M9 10 4 15l5 5v-4c7 0 9 2 11 5-1-7-4-11-11-11v-4Z"/></svg><span>Javob berish</span>'
    actions.appendChild(replyButton)

    replyForm = document.createElement('form')
    replyForm.className = 'comment-reply-form'
    replyForm.hidden = true
    const replyInput = document.createElement('input')
    replyInput.type = 'text'
    replyInput.maxLength = 500
    replyInput.required = true
    replyInput.placeholder = `${displayName} ga javob yozing`
    replyInput.setAttribute('aria-label', `${displayName} izohiga javob`)
    const submit = document.createElement('button')
    submit.type = 'submit'
    submit.textContent = 'Yuborish'
    const cancel = document.createElement('button')
    cancel.type = 'button'
    cancel.className = 'comment-reply-cancel'
    cancel.textContent = 'Bekor qilish'
    replyForm.append(replyInput, submit, cancel)
    replyButton.addEventListener('click', () => {
      replyForm.hidden = !replyForm.hidden
      if (!replyForm.hidden) replyInput.focus()
    })
    cancel.addEventListener('click', () => {
      replyForm.reset()
      replyForm.hidden = true
    })
    replyForm.addEventListener('submit', event => {
      event.preventDefault()
      submitCommentReply(
        comment.id, context.contentId, context.videoId, context.listId,
        replyInput, submit
      )
    })
  }

  content.append(header, text, actions)
  if (replyForm) content.appendChild(replyForm)
  row.append(avatar, content)
  return row
}

async function toggleCommentReaction(commentId, reaction, button) {
  const comment = button.closest('.comment-item')
  const buttons = comment.querySelectorAll('[data-comment-reaction]')
  buttons.forEach(item => { item.disabled = true })
  try {
    const response = await fetch(`/api/comments/${encodeURIComponent(commentId)}/reaction`, {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({reaction})
    })
    const data = await response.json()
    if (!response.ok || !data.ok) throw new Error(data.error || 'Reaksiya saqlanmadi.')
    for (const item of buttons) {
      const selected = item.dataset.commentReaction === data.selected
      item.classList.toggle('active', selected)
      item.setAttribute('aria-pressed', String(selected))
      const count = item.querySelector('.comment-reaction-count')
      count.textContent = String(item.dataset.commentReaction === 'good' ? data.good : data.bad)
      item.setAttribute('aria-label', `${item.dataset.commentReaction === 'good' ? 'Yaxshi' : 'Yomon'}: ${count.textContent}`)
    }
  } catch (error) {
    window.alert(error.message || 'Reaksiya saqlanmadi.')
  } finally {
    buttons.forEach(item => { item.disabled = false })
  }
}

async function submitCommentReply(commentId, contentId, videoId, listId, input, button) {
  const text = input.value.trim()
  if (!text) return
  button.disabled = true
  try {
    const response = await fetch('/api/comments', {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({content_id: contentId, video_id: videoId || contentId, parent_id: commentId, text})
    })
    const data = await response.json()
    if (!response.ok || !data.ok) throw new Error(data.error || 'Javob yuborilmadi.')
    await loadComments(contentId, videoId, listId)
  } catch (error) {
    window.alert(error.message || 'Javob yuborilmadi.')
  } finally {
    button.disabled = false
  }
}

function closeCommentMenus() {
  document.querySelectorAll('.comment-menu').forEach(menu => {
    menu.hidden = true
    menu.parentElement?.querySelector('.comment-menu-toggle')?.setAttribute('aria-expanded', 'false')
  })
}

document.addEventListener('click', event => {
  const toggle = event.target.closest('.comment-menu-toggle')
  if (toggle) {
    const menu = toggle.parentElement.querySelector('.comment-menu')
    const shouldOpen = menu.hidden
    closeCommentMenus()
    menu.hidden = !shouldOpen
    toggle.setAttribute('aria-expanded', String(shouldOpen))
    return
  }
  if (!event.target.closest('.comment-menu-wrap')) closeCommentMenus()
})

document.addEventListener('keydown', event => {
  if (event.key === 'Escape') closeCommentMenus()
})

async function deleteComment(commentId, contentId, videoId, listId, button) {
  if (!commentId) return
  closeCommentMenus()
  if (!(await kinoonConfirm())) return
  button.disabled = true
  try {
    const response = await fetch(`/api/comments/${encodeURIComponent(commentId)}`, {
      method: 'DELETE'
    })
    const data = await response.json()
    if (!response.ok || !data.ok) throw new Error(data.error || 'Izoh o‘chirilmadi.')
    await loadComments(contentId, videoId, listId)
  } catch (error) {
    window.alert(error.message || 'Izoh o‘chirilmadi. Qayta urinib ko‘ring.')
    button.disabled = false
  }
}

function kinoonConfirm() {
  return new Promise(resolve => {
    const dialog = document.createElement('dialog')
    dialog.className = 'comment-delete-dialog'
    dialog.setAttribute('aria-labelledby', 'commentDeleteTitle')
    dialog.innerHTML = `<canvas aria-hidden="true"></canvas>
      <div class="box">
        <div class="icon" aria-hidden="true">🗑️</div>
        <h2 id="commentDeleteTitle">Izohni o‘chirasizmi?</h2>
        <p>O‘chirilgan izohni qaytarib bo‘lmaydi.</p>
        <div class="row">
          <button type="button" class="no" autofocus>Bekor qilish</button>
          <button type="button" class="yes">O‘chirish</button>
        </div>
      </div>`
    document.body.append(dialog)
    dialog.showModal()

    const canvas = dialog.querySelector('canvas')
    const context = canvas.getContext('2d')
    const resizeCanvas = () => {
      canvas.width = window.innerWidth
      canvas.height = window.innerHeight
    }
    resizeCanvas()
    const still = window.matchMedia('(prefers-reduced-motion: reduce)').matches
    const drops = Array.from({length: still ? 0 : 90}, (_, index) => ({
      side: index % 2,
      off: Math.random() ** 1.5 * 0.22,
      y: Math.random() * canvas.height,
      speed: 2 + Math.random() * 5,
      color: index % 3 === 1 ? '#f0625a' : '#22c7d9'
    }))
    let frame
    if (context && drops.length) {
      const draw = () => {
        context.clearRect(0, 0, canvas.width, canvas.height)
        context.globalAlpha = 0.75
        for (const drop of drops) {
          drop.y = (drop.y + drop.speed) % canvas.height
          context.fillStyle = drop.color
          context.fillRect(canvas.width * (drop.side ? 1 - drop.off : drop.off), drop.y, 2, drop.speed * 6)
        }
        frame = requestAnimationFrame(draw)
      }
      frame = requestAnimationFrame(draw)
    }

    let done = false
    const close = result => {
      if (done) return
      done = true
      dialog.querySelector('.box').classList.add('bye')
      window.setTimeout(() => {
        cancelAnimationFrame(frame)
        dialog.close()
        dialog.remove()
        resolve(result)
      }, still ? 0 : 350)
    }
    dialog.querySelector('.yes').addEventListener('click', () => close(true))
    dialog.querySelector('.no').addEventListener('click', () => close(false))
    dialog.addEventListener('cancel', event => {
      event.preventDefault()
      close(false)
    })
    dialog.addEventListener('click', event => {
      if (event.target === dialog) close(false)
    })
    window.addEventListener('resize', resizeCanvas)
    dialog.addEventListener('close', () => window.removeEventListener('resize', resizeCanvas), {once: true})
  })
}

function commentAgeLabel(value) {
  const raw = String(value || '').trim()
  if (!raw) return ''
  const timestamp = new Date(
    /(?:Z|[+-]\d{2}:\d{2})$/i.test(raw) ? raw : `${raw}Z`
  ).getTime()
  if (!Number.isFinite(timestamp)) return ''
  const elapsedSeconds = Math.max(0, Math.floor((Date.now() - timestamp) / 1000))
  const units = [
    ['year', 31536000],
    ['month', 2592000],
    ['week', 604800],
    ['day', 86400],
    ['hour', 3600],
    ['minute', 60]
  ]
  const unit = units.find(([, seconds]) => elapsedSeconds >= seconds) || ['minute', 60]
  const amount = Math.max(1, Math.floor(elapsedSeconds / unit[1]))
  return new Intl.RelativeTimeFormat('uz', {numeric: 'auto'}).format(-amount, unit[0])
}

document.getElementById('commentForm')?.addEventListener('submit', async event => {
  event.preventDefault()
  const input = document.getElementById('commentText')
  const text = input.value.trim()
  const contentId = window.currentContentId
  const videoId = window.currentVideoId || contentId
  if (!text || !contentId) return
  const button = event.currentTarget.querySelector('button[type="submit"], button:not([type])')
  if (button) button.disabled = true
  try {
    const response = await fetch('/api/comments', {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({content_id: contentId, video_id: videoId, text})
    })
    const data = await response.json()
    if (!response.ok || !data.ok) throw new Error(data.error || 'Izoh yuborilmadi.')
    input.value = ''
    await loadComments(contentId, videoId)
  } catch (error) {
    alert(error.message || 'Izoh yuborilmadi. Qayta urinib ko‘ring.')
  } finally {
    if (button) button.disabled = false
  }
})

document.getElementById('detailCommentForm')?.addEventListener('submit', async event => {
  event.preventDefault()
  const input = document.getElementById('detailCommentText')
  const text = input.value.trim()
  const contentId = window.currentContentId
  if (!text || !contentId) return
  const button = event.currentTarget.querySelector('button[type="submit"], button:not([type])')
  if (button) button.disabled = true
  try {
    const response = await fetch('/api/comments', {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({content_id: contentId, video_id: contentId, text})
    })
    const data = await response.json()
    if (!response.ok || !data.ok) throw new Error(data.error || 'Izoh yuborilmadi.')
    input.value = ''
    await loadComments(contentId, contentId, 'detailCommentList')
  } catch (error) {
    alert(error.message || 'Izoh yuborilmadi. Qayta urinib ko‘ring.')
  } finally {
    if (button) button.disabled = false
  }
})

let publicCatalogRevision = null
let publicCatalogStatus = null
let publicCatalogReloadTimer = null
let lastPublicCatalogReloadAt = 0
let publicReloadingRevision = null
let publicCatalogPollingTimer = null
let pendingPublicCatalogReload = false

function isPublicSurfaceOpen() {
  return [
    playerModal,
    document.getElementById('detailModal'),
    authModal,
    document.getElementById('accountCreatedModal')
  ].some(surface => surface && !surface.hidden)
}

function reloadPublicCatalogWhenSafe() {
  if (isPublicSurfaceOpen()) {
    pendingPublicCatalogReload = true
    return
  }
  pendingPublicCatalogReload = false
  window.location.reload()
}

function schedulePendingPublicCatalogReloadCheck() {
  if (!pendingPublicCatalogReload) return
  window.setTimeout(() => {
    if (pendingPublicCatalogReload) reloadPublicCatalogWhenSafe()
  }, 0)
}

function startPublicCatalogPolling() {
  if (publicCatalogPollingTimer !== null) return
  publicCatalogPollingTimer = window.setInterval(checkPublicCatalogRevision, 30_000)
}

function stopPublicCatalogPolling() {
  if (publicCatalogPollingTimer === null) return
  window.clearInterval(publicCatalogPollingTimer)
  publicCatalogPollingTimer = null
}

async function initializePublicCatalogRevision() {
  try {
    const response = await fetchWithTimeout('/api/catalog-status', {cache: 'no-store'}, 10_000)
    if (!response.ok) return
    const data = await response.json()
    publicCatalogRevision = Number(data.revision)
    publicCatalogStatus = `${data.revision}:${data.content_count}:${data.episode_count}`
    const hasCatalogCards = Boolean(
      document.querySelector('[data-video], .premiere-card, [data-content-id]')
    )
    if (Number(data.content_count) > 0 && !hasCatalogCards) {
      try {
        if (!sessionStorage.getItem('kinoon-content-reload-once')) {
          sessionStorage.setItem('kinoon-content-reload-once', '1')
          window.setTimeout(() => window.location.reload(), 300)
        }
      } catch (_) {}
    } else if (Number(data.content_count) === 0) {
      try {
        sessionStorage.removeItem('kinoon-content-reload-once')
      } catch (_) {}
    }
  } catch (error) {
    console.error('Katalog versiyasini yuklab bo‘lmadi.', error)
  }
}

async function checkPublicCatalogRevision() {
  try {
    const response = await fetchWithTimeout('/api/catalog-status', {cache: 'no-store'}, 10_000)
    if (!response.ok) return
    const data = await response.json()
    const nextRevision = Number(data.revision)
    const nextStatus = `${data.revision}:${data.content_count}:${data.episode_count}`
    if (publicCatalogRevision !== null && nextStatus !== publicCatalogStatus) {
      publicCatalogRevision = nextRevision
      publicCatalogStatus = nextStatus
      schedulePublicCatalogReload(300, nextStatus)
    } else if (publicCatalogRevision === null) {
      publicCatalogRevision = nextRevision
      publicCatalogStatus = nextStatus
    }
  } catch (error) {
    console.error('Katalog versiyasini tekshirib bo‘lmadi.', error)
  }
}

function schedulePublicCatalogReload(delayMs = 700, revision = null) {
  if (publicCatalogReloadTimer) window.clearTimeout(publicCatalogReloadTimer)
  const targetStatus = String(revision || '')
  if (targetStatus) {
    if (publicReloadingRevision === targetStatus) return
    publicReloadingRevision = targetStatus
  }
  publicCatalogReloadTimer = window.setTimeout(() => {
    publicCatalogReloadTimer = null
    const now = Date.now()
    if (now - lastPublicCatalogReloadAt < 1000) return
    lastPublicCatalogReloadAt = now
    if (targetStatus) {
      try {
        sessionStorage.setItem('kinoon-pending-catalog-status', targetStatus)
        sessionStorage.setItem('kinoon-catalog-retry-count', '0')
      } catch (_) {}
    }
    if (document.hidden) {
      window.addEventListener('visibilitychange', () => {
        if (!document.hidden) reloadPublicCatalogWhenSafe()
      }, {once: true})
    } else {
      reloadPublicCatalogWhenSafe()
    }
  }, delayMs)
}

async function verifyPublicCatalogReload() {
  let targetStatus = ''
  let retryCount = 0
  try {
    targetStatus = sessionStorage.getItem('kinoon-pending-catalog-status') || ''
    retryCount = Number(sessionStorage.getItem('kinoon-catalog-retry-count') || 0)
  } catch (_) {}
  if (!targetStatus) return

  try {
    const response = await fetchWithTimeout('/api/catalog-status', {cache: 'no-store'}, 10_000)
    if (!response.ok) throw new Error('catalog status unavailable')
    const data = await response.json()
    const currentStatus = `${data.revision}:${data.content_count}:${data.episode_count}`
    if (currentStatus === targetStatus || String(data.revision) === targetStatus) {
      sessionStorage.removeItem('kinoon-pending-catalog-status')
      sessionStorage.removeItem('kinoon-catalog-retry-count')
      return
    }
    if (retryCount < 3) {
      sessionStorage.setItem('kinoon-catalog-retry-count', String(retryCount + 1))
      window.setTimeout(() => window.location.reload(), 750)
    } else {
      sessionStorage.removeItem('kinoon-pending-catalog-status')
      sessionStorage.removeItem('kinoon-catalog-retry-count')
    }
  } catch (_) {
    if (retryCount < 3) {
      sessionStorage.setItem('kinoon-catalog-retry-count', String(retryCount + 1))
      window.setTimeout(() => window.location.reload(), 750)
    }
  }
}

initializePublicCatalogRevision()
verifyPublicCatalogReload()

if (typeof EventSource === 'function') {
  const publicCatalogEvents = new EventSource('/api/catalog-events')
  publicCatalogEvents.onopen = stopPublicCatalogPolling
  publicCatalogEvents.onerror = () => {
    publicCatalogEvents.close()
    startPublicCatalogPolling()
  }
  publicCatalogEvents.addEventListener('catalog-changed', event => {
    try {
      const data = JSON.parse(event.data)
      const nextRevision = Number(data.revision)
      if (publicCatalogRevision !== null && nextRevision !== publicCatalogRevision) {
        publicCatalogRevision = nextRevision
        schedulePublicCatalogReload(300, nextRevision)
      } else if (publicCatalogRevision === null) {
        publicCatalogRevision = nextRevision
      }
    } catch (error) {
      console.error('Katalog yangilanishini qabul qilib bo‘lmadi.', error)
    }
  })
} else {
  startPublicCatalogPolling()
}
