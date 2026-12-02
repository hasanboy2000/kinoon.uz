const authModal = document.getElementById('authModal')
const introScreen = document.getElementById('introScreen')
if (introScreen) {
  let introDismissed = false
  let introTimer
  const dismissIntro = () => {
    if (introDismissed) return
    introDismissed = true
    window.clearTimeout(introTimer)
    introScreen.classList.add('is-exiting')
    window.setTimeout(() => introScreen.remove(), 600)
  }
  const prefersReducedMotion = window.matchMedia('(prefers-reduced-motion: reduce)').matches
  introTimer = window.setTimeout(dismissIntro, prefersReducedMotion ? 500 : 2300)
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
const telegramStep = document.getElementById('telegramStep')
const idLoginStep = document.getElementById('idLoginStep')
const accountSetupStep = document.getElementById('accountSetupStep')
const accountRegisterStep = document.getElementById('accountRegisterStep')
let registrationPromptShown = false
let anonymousPlaybackStartedAt = 0
let anonymousPlaybackQualified = false

function showStep(step) {
  authChoose.hidden = step !== 'choose'
  if (telegramStep) telegramStep.hidden = step !== 'telegram'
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
})

async function finishProviderLogin() {
  const subscription = await fetch('/api/subscription').then(response => response.json())
  if (subscription.ok && !subscription.has_password) {
    document.getElementById('setupPublicId').textContent = subscription.public_id
    showStep('account-setup')
  } else {
    authModal.hidden = true
    location.reload()
  }
}

document.querySelectorAll('[data-auth]').forEach(button => {
  button.addEventListener('click', () => {
    const provider = button.dataset.auth === 'icloud' ? 'apple' : button.dataset.auth
    location.href = `/auth/${provider}`
  })
})

document.getElementById('telegramChoice').addEventListener('click', () => showStep('telegram'))
document.querySelectorAll('[data-back]').forEach(button => {
  button.addEventListener('click', () => showStep(button.dataset.back))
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
  alert(`Sizning 7 raqamli ID raqamingiz: ${data.public_id}\nUshbu ID va parolingizni saqlab qoling.`)
  authModal.hidden = true
  location.reload()
})

document.getElementById('createIdAccount')?.addEventListener('click', async () => {
  const password = document.getElementById('registerPassword').value
  const response = await fetch('/api/auth/account/register', {
    method: 'POST',
    headers: {'Content-Type': 'application/json'},
    body: JSON.stringify({password})
  })
  const data = await response.json()
  if (!response.ok) {
    alert(data.error)
    return
  }
  alert(`Hisob yaratildi. ID raqamingiz: ${data.public_id}\nID va parolingizni saqlab qo‘ying.`)
  authModal.hidden = true
  location.reload()
})

window.onTelegramAuth = async user => {
  const response = await fetch('/api/auth/telegram/verify', {
    method: 'POST',
    headers: {'Content-Type': 'application/json'},
    body: JSON.stringify(user)
  })
  if (response.ok) {
    await finishProviderLogin()
  } else {
    const data = await response.json()
    alert(data.error || 'Telegram orqali tasdiqlash amalga oshmadi')
  }
}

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
profilePanel.style.display = 'none'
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
async function refreshProfileAccount() {
  if (!isAuthenticated) return
  try {
    const data = await fetch('/api/subscription').then(response => response.json())
    if (!data.ok) return
    document.getElementById('profileAccount').textContent = data.public_id ? `ID: ${data.public_id}` : 'ID: yaratilmagan'
    const nameElement = document.querySelector('.profile-head div:last-child b')
    if (nameElement) nameElement.textContent = data.display_name || 'Husanboy'
    if (data.avatar) {
      document.querySelector('.profile-avatar').innerHTML =
        `<img src="${escapeHtml(data.avatar)}" alt="">`
    }
  } catch (_) {}
}
refreshProfileAccount()
async function openAccountModal(tab = 'favorites') {
  const modal = document.getElementById('accountModal')
  if (!modal) return
  profilePanel.style.display = 'none'
  modal.hidden = false
  document.body.style.overflow = 'hidden'
  document.querySelectorAll('[data-account-tab]').forEach(button => {
    button.classList.toggle('active', button.dataset.accountTab === tab)
  })
  document.querySelectorAll('.account-tab').forEach(section => section.hidden = true)
  const tabId = tab === 'favorites' ? 'favoritesTab'
    : tab === 'history' ? 'historyTab'
    : 'settingsTab'
  document.getElementById(tabId).hidden = false
  try {
    const data = await fetch('/api/profile').then(response => response.json())
    if (!data.ok) return
    document.getElementById('profileNameInput').value = data.profile.display_name || ''
    document.getElementById('settingsPublicId').textContent = data.profile.public_id || '—'
    document.getElementById('settingsProvider').textContent = data.profile.provider || 'ID'
    const hasPassword = Boolean(data.profile.has_password)
    document.getElementById('currentPasswordField').hidden = !hasPassword
    document.getElementById('currentAccountPassword').required = hasPassword
    document.getElementById('changeAccountPassword').textContent =
      hasPassword ? 'Parolni yangilash' : 'Parolni o‘rnatish'
    renderAccountItems('favoritesGrid', data.favorites)
    renderAccountHistory('historyGrid', data.history)
    if (data.profile.avatar) {
      document.querySelector('.profile-avatar').innerHTML =
        `<img src="${escapeHtml(data.profile.avatar)}" alt="">`
    }
  } catch (_) {}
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
      <strong>${escapeHtml(item.title || item.channel_name || 'Kontent')}</strong>
      <small>${escapeHtml(item.viewed_at ? item.viewed_at.slice(0, 16).replace('T', ' ') : '')}</small>
    </button>
  `).join('') : '<p>Ko‘rishlar tarixi bo‘sh.</p>'
}

document.getElementById('openFavorites')?.addEventListener('click', () => openAccountModal('favorites'))
document.getElementById('openHistory')?.addEventListener('click', () => openAccountModal('history'))
document.getElementById('openAccountSettings')?.addEventListener('click', () => openAccountModal('settings'))
document.getElementById('openProfileEdit')?.addEventListener('click', () => openAccountModal('settings'))
document.getElementById('linkTelegramBot')?.addEventListener('click', async event => {
  const button = event.currentTarget
  const status = document.getElementById('telegramBotLinkStatus')
  button.disabled = true
  status.textContent = 'Ulash havolasi tayyorlanmoqda...'
  try {
    const response = await fetch('/api/profile/telegram-link-code', {method: 'POST'})
    const data = await response.json()
    if (!response.ok) throw new Error(data.error || 'Telegram botni ulab bo‘lmadi')
    const link = document.createElement('a')
    link.href = data.bot_url
    link.target = '_blank'
    link.rel = 'noopener noreferrer'
    link.textContent = 'Telegram botni ochish'
    status.replaceChildren(
      document.createTextNode('Havola 10 daqiqa amal qiladi. '),
      link
    )
  } catch (error) {
    status.textContent = error.message
  } finally {
    button.disabled = false
  }
})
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
  const name = document.getElementById('profileNameInput').value.trim()
  await fetch('/api/profile/update', {
    method: 'POST',
    headers: {'Content-Type': 'application/json'},
    body: JSON.stringify({display_name: name})
  })
  const avatar = document.getElementById('profileAvatarInput').files?.[0]
  if (avatar) {
    const form = new FormData()
    form.append('avatar', avatar)
    await fetch('/api/profile/avatar', {method: 'POST', body: form})
  }
  location.reload()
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
  profilePanel.style.display = profilePanel.style.display === 'none' ? 'block' : 'none'
})
document.getElementById('closeProfile').addEventListener('click', () => {
  profilePanel.style.display = 'none'
})
document.getElementById('logoutButton').addEventListener('click', async () => {
  await fetch('/api/logout', { method: 'POST' })
  location.reload()
})

const playerModal = document.getElementById('playerModal')
let contentReturnHash = location.hash || '#home'
document.querySelectorAll('[data-player]').forEach(button => {
  button.addEventListener('click', async () => {
    openContentDetail(button)
  })
})

let detailPlayback = null

function openContentDetail(button) {
  const poster = button.querySelector('img')?.src || ''
  const contentId = button.dataset.contentId || ''
  const title = button.dataset.player || 'Film'
  if (contentId && !location.hash.startsWith('#watch/')) {
    contentReturnHash = location.hash || '#home'
    location.hash = `watch/${encodeURIComponent(contentId)}`
  }
  const posterElement = document.getElementById('detailPoster')
  const posterWrap = posterElement.closest('.detail-video-wrap')

  document.getElementById('detailTitle').textContent = title
  document.getElementById('detailTags').textContent = button.dataset.genre
    ? `${button.dataset.genre} · KINOON`
    : 'Film · KINOON'
  const summary = button.dataset.summary || [
    button.dataset.genre,
    searchLanguageNames[button.dataset.language] || button.dataset.language,
    button.dataset.year
  ].filter(Boolean).join(' · ')
  document.getElementById('detailSummary').textContent =
    summary || 'Qo‘shimcha ma’lumot hozircha kiritilmagan.'
  if (poster) {
    posterElement.src = poster
    posterWrap.classList.remove('no-poster')
  } else {
    posterElement.removeAttribute('src')
    posterWrap.classList.add('no-poster')
  }
  document.getElementById('detailPlaybackMessage').hidden = true
  document.getElementById('detailModal').hidden = false
  document.body.style.overflow = 'hidden'
  window.currentContentId = contentId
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
        favoriteButton.textContent = data.active ? '★' : '☆'
        favoriteButton.classList.toggle('active', data.active)
      }
    }
    fetch(`/api/favorites/status?content_id=${encodeURIComponent(contentId)}`)
      .then(response => response.json())
      .then(data => {
        favoriteButton.textContent = data.active ? '★' : '☆'
        favoriteButton.classList.toggle('active', data.active)
      })
  }

  detailPlayback = () => playContent(title, button.dataset.video || '', contentId, poster)
  document.getElementById('episodeList').innerHTML = '<p>Qismlar mavjud emas</p>'
  const episodeSelect = document.getElementById('episodeSelect')
  episodeSelect.innerHTML = ''
  episodeSelect.hidden = true

  if (contentId) {
    fetch(`/api/episodes?content_id=${encodeURIComponent(contentId)}`)
      .then(response => response.json())
      .then(data => {
        const episodes = (data.episodes || []).filter(episode => episode.video_url)
        if (!episodes.length) return
        if (!button.dataset.video) {
          detailPlayback = () => playContent(title, episodes[0].video_url, contentId, poster)
        }
        const list = document.getElementById('episodeList')
        list.innerHTML = ''
        episodes.forEach((episode, index) => {
          const item = document.createElement('button')
          item.className = 'episode-item'
          item.innerHTML = `${poster ? `<img src="${escapeHtml(poster)}" alt="">` : ''}<span><b>${escapeHtml(episode.title)}</b><small>${episode.season}-mavsum ${episode.episode_number}-qism</small></span>`
          item.addEventListener('click', () => playContent(title, episode.video_url, contentId, poster))
          list.appendChild(item)
          const option = document.createElement('option')
          option.value = episode.video_url
          option.textContent = `${episode.season}-mavsum ${episode.episode_number}-qism — ${episode.title}`
          episodeSelect.appendChild(option)
        })
        episodeSelect.hidden = false
        episodeSelect.onchange = () => {
          const selected = episodes[episodeSelect.selectedIndex]
          if (selected) playContent(title, selected.video_url, contentId, poster)
        }
      })
  }

  buildRelatedContent(button)
  window.scrollTo({top: 0, behavior: 'smooth'})
}

function buildRelatedContent(sourceButton) {
  const grid = document.getElementById('relatedGrid')
  grid.innerHTML = ''
  const sourceType = sourceButton.dataset.contentType || 'movie'
  document.getElementById('relatedTitle').textContent = {
    movie: 'Boshqa kinolar',
    serial: 'Boshqa seriallar',
    anime: 'Boshqa animelar'
  }[sourceType] || 'Boshqa videolar'
  const seenContentIds = new Set([sourceButton.dataset.contentId])
  const candidates = [...document.querySelectorAll('[data-player][data-content-id]')]
    .filter(button => {
      const contentId = button.dataset.contentId
      if (!contentId || seenContentIds.has(contentId) || (button.dataset.contentType || 'movie') !== sourceType) {
        return false
      }
      seenContentIds.add(contentId)
      return true
    })
    .slice(0, 12)

  candidates.forEach(button => {
    const card = button.cloneNode(true)
    card.addEventListener('click', () => openContentDetail(card))
    grid.appendChild(card)
  })
}

function contentTrigger(item) {
  const trigger = document.createElement('button')
  trigger.className = 'poster'
  trigger.dataset.player = item.title || ''
  trigger.dataset.video = item.video_url || ''
  trigger.dataset.genre = item.genre || item.type || ''
  trigger.dataset.summary = item.summary || ''
  trigger.dataset.language = item.language || ''
  trigger.dataset.year = item.year || ''
  trigger.dataset.contentId = item.id || ''
  trigger.dataset.contentType = item.type || 'movie'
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
    return `https://www.youtube-nocookie.com/embed/${videoId}?autoplay=1&controls=1&rel=0&playsinline=1`
  } catch (error) {
    return ''
  }
}

function initializePremiereCarousel() {
  const dataElement = document.getElementById('premiereData')
  const slideElement = document.getElementById('premiereSlide')
  if (!dataElement || !slideElement) return
  const carouselElement = document.getElementById('premiereCarousel')
  const carouselInterval = Math.max(10, Number(carouselElement?.dataset.carouselInterval || 10)) * 1000

  let premieres = []
  try {
    premieres = JSON.parse(dataElement.textContent || '[]')
  } catch (error) {
    console.error('Premyera ma’lumotlarini o‘qib bo‘lmadi.', error)
  }
  if (!premieres.length) return

  const dots = document.getElementById('premiereDots')
  let activeIndex = 0
  let intervalId

  const render = () => {
    const item = premieres[activeIndex]
    const trigger = contentTrigger(item)
    const image = document.createElement('img')
    image.className = 'premiere-backdrop'
    image.alt = ''
    if (item.poster) image.src = item.poster
    slideElement.classList.toggle('no-poster', !item.poster)
    const overlay = document.createElement('div')
    overlay.className = 'hero-overlay'
    const content = document.createElement('div')
    content.className = 'hero-content'
    const label = document.createElement('p')
    label.textContent = `${String(item.type || 'movie').toUpperCase()} · ${item.year || 'KINOON'}`
    const title = document.createElement('h1')
    title.textContent = item.title || 'Premyera'
    const subtitle = document.createElement('h3')
    subtitle.textContent = `${item.genre || 'Yangi kontent'} · KINOON premyerasi`
    const actions = document.createElement('div')
    actions.className = 'hero-buttons'
    const play = document.createElement('button')
    play.className = 'play'
    play.textContent = '▶ Tomosha qilish'
    play.addEventListener('click', () => openContentDetail(trigger))
    const details = document.createElement('button')
    details.className = 'details'
    details.textContent = 'ⓘ Batafsil'
    details.addEventListener('click', () => openContentDetail(trigger))
    actions.append(play, details)
    content.append(label, title, subtitle, actions)
    slideElement.replaceChildren(image, overlay, content)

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
      activeIndex = index
      render()
      restartTimer()
    })
    dots.appendChild(dot)
  })

  const change = direction => {
    activeIndex = (activeIndex + direction + premieres.length) % premieres.length
    render()
    restartTimer()
  }
  const restartTimer = () => {
    window.clearInterval(intervalId)
    if (premieres.length > 1) {
      intervalId = window.setInterval(() => {
        activeIndex = (activeIndex + 1) % premieres.length
        render()
      }, carouselInterval)
    }
  }
  document.getElementById('premierePrev').addEventListener('click', () => change(-1))
  document.getElementById('premiereNext').addEventListener('click', () => change(1))
  render()
  restartTimer()
}

initializePremiereCarousel()

async function playContent(title, url, contentId, poster = '') {
  if (!url) {
    const message = document.getElementById('detailPlaybackMessage')
    message.textContent = 'Bu kontent uchun video URL kiritilmagan. Admin paneldagi kontent sozlamasidan video manbasini qo‘shing.'
    message.hidden = false
    return
  }

  anonymousPlaybackStartedAt = isAuthenticated ? 0 : Date.now()
  anonymousPlaybackQualified = false
  document.getElementById('playerTitle').textContent = title
  const video = document.getElementById('videoPlayer')
  const embedHost = document.getElementById('videoEmbedHost')
  const qualitySelect = document.getElementById('qualitySelect')
  const playerMessage = document.getElementById('playerMessage')
  const embedUrl = getYouTubeEmbedUrl(url)
  playerMessage.hidden = true
  qualitySelect.hidden = true
  video.preload = 'auto'
  if ('preservesPitch' in video) video.preservesPitch = true
  if (poster) video.poster = poster
  else video.removeAttribute('poster')
  window.currentContentId = contentId
  if (contentId) {
    fetch('/api/view', {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({content_id: contentId})
    })
    loadComments(contentId)
  }
  video.pause()
  if (hlsInstance) {
    hlsInstance.destroy()
    hlsInstance = null
  }
  embedHost.replaceChildren()
  embedHost.hidden = true
  video.hidden = false
  video.removeAttribute('src')
  video.load()
  playerModal.hidden = false
  if (embedUrl) {
    video.hidden = true
    const frame = document.createElement('iframe')
    frame.src = embedUrl
    frame.title = `${title} — rasmiy YouTube video`
    frame.allow = 'autoplay; encrypted-media; picture-in-picture; web-share'
    frame.allowFullscreen = true
    frame.referrerPolicy = 'strict-origin-when-cross-origin'
    embedHost.appendChild(frame)
    embedHost.hidden = false
  } else if (url.toLowerCase().includes('.m3u8') && window.Hls?.isSupported()) {
    hlsInstance = new Hls({
      enableWorker: true,
      lowLatencyMode: true,
      capLevelToPlayerSize: false
    })
    configureHlsQuality(hlsInstance)
    hlsInstance.loadSource(url)
    hlsInstance.attachMedia(video)
    hlsInstance.on(Hls.Events.MANIFEST_PARSED, () => {
      video.play().catch(() => {
        playerMessage.textContent = 'Videoni boshlash uchun pleerdagi ▶ tugmasini bosing.'
        playerMessage.hidden = false
      })
    })
  } else {
    video.src = url
  }
  if (embedUrl) return
  if (hlsInstance && url.toLowerCase().includes('.m3u8')) return
  video.play().catch(() => {
    const message = document.getElementById('playerMessage')
    message.textContent = 'Videoni boshlash uchun pleerdagi ▶ tugmasini bosing.'
    message.hidden = false
  })
}

document.getElementById('detailPlay').addEventListener('click', () => {
  if (detailPlayback) detailPlayback()
})

document.getElementById('videoPlayer').addEventListener('error', () => {
  const video = document.getElementById('videoPlayer')
  if (!video.currentSrc) return
  const message = document.getElementById('playerMessage')
  message.textContent = 'Video ochilmadi. Video havolasi yoki manba formati noto‘g‘ri bo‘lishi mumkin.'
  message.hidden = false
})

document.getElementById('videoPlayer').addEventListener('canplay', () => {
  document.getElementById('playerMessage').hidden = true
})

document.getElementById('videoPlayer').addEventListener('timeupdate', event => {
  if (!isAuthenticated && event.currentTarget.currentTime >= 30) {
    anonymousPlaybackQualified = true
  }
})
document.getElementById('videoPlayer').addEventListener('ended', () => {
  if (!isAuthenticated && anonymousPlaybackStartedAt) anonymousPlaybackQualified = true
})

document.addEventListener('error', event => {
  const image = event.target
  if (!(image instanceof HTMLImageElement)) return
  if (image.id === 'detailPoster') {
    image.closest('.detail-video-wrap')?.classList.add('no-poster')
    return
  }
  if (image.classList.contains('premiere-backdrop')) {
    image.remove()
    document.getElementById('premiereSlide')?.classList.add('no-poster')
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
  document.getElementById('detailModal').hidden = true
  document.body.style.overflow = ''
  if (location.hash.startsWith('#watch/')) location.hash = contentReturnHash
})

document.getElementById('detailModal').addEventListener('click', event => {
  if (event.target === event.currentTarget) document.getElementById('closeDetail').click()
})
document.getElementById('closePlayer').addEventListener('click', () => {
  const promptForRegistration = !isAuthenticated
    && anonymousPlaybackStartedAt
    && !registrationPromptShown
    && (anonymousPlaybackQualified || Date.now() - anonymousPlaybackStartedAt >= 30000)
  const video = document.getElementById('videoPlayer')
  video.pause()
  video.currentTime = 0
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
  anonymousPlaybackStartedAt = 0
  anonymousPlaybackQualified = false
  if (promptForRegistration) {
    registrationPromptShown = true
    openAuthModal(true)
  }
})

async function togglePlayerFullscreen() {
  const player = document.querySelector('.player-modal')
  const video = document.getElementById('videoPlayer')
  try {
    if (document.fullscreenElement) {
      await document.exitFullscreen()
    } else if (player.requestFullscreen) {
      await player.requestFullscreen()
    } else if (player.webkitRequestFullscreen) {
      player.webkitRequestFullscreen()
    } else if (typeof video.webkitEnterFullscreen === 'function') {
      video.webkitEnterFullscreen()
    }
  } catch (_) {}
}

document.getElementById('expandPlayer').addEventListener('click', togglePlayerFullscreen)
document.getElementById('mobileExpandPlayer')?.addEventListener('click', togglePlayerFullscreen)

const playerVideo = document.getElementById('videoPlayer')
const mobilePlayerControls = document.getElementById('mobilePlayerControls')
const playerVolume = document.getElementById('playerVolume')
const playerMute = document.getElementById('playerMute')
const mobilePlayerMedia = window.matchMedia('(max-width: 600px)')

function updateMobilePlayerControls() {
  if (!mobilePlayerControls) return
  const isMobile = mobilePlayerMedia.matches
  playerVideo.controls = !isMobile
  mobilePlayerControls.hidden = !isMobile
}

function syncPlayerVolumeControls() {
  if (!playerVolume || !playerMute) return
  playerVolume.value = playerVideo.muted ? '0' : String(playerVideo.volume)
  const isMuted = playerVideo.muted || playerVideo.volume === 0
  playerMute.textContent = isMuted ? '🔇' : '🔊'
  playerMute.setAttribute('aria-label', isMuted ? 'Ovozni yoqish' : 'Ovozni o‘chirish')
}

updateMobilePlayerControls()
if (mobilePlayerControls && mobilePlayerMedia.addEventListener) {
  mobilePlayerMedia.addEventListener('change', updateMobilePlayerControls)
} else if (mobilePlayerControls) {
  mobilePlayerMedia.addListener(updateMobilePlayerControls)
}
playerVolume?.addEventListener('input', () => {
  playerVideo.volume = Number(playerVolume.value)
  playerVideo.muted = playerVideo.volume === 0
})
playerMute?.addEventListener('click', () => {
  if (playerVideo.muted || playerVideo.volume === 0) {
    playerVideo.muted = false
    if (playerVideo.volume === 0) playerVideo.volume = 0.7
  } else {
    playerVideo.muted = true
  }
})
playerVideo.addEventListener('volumechange', syncPlayerVolumeControls)
syncPlayerVolumeControls()

document.querySelector('.player-backdrop').addEventListener('click', event => {
  if (event.target === event.currentTarget) document.getElementById('closePlayer').click()
})

document.addEventListener('keydown', event => {
  if (event.key === 'Escape' && footerPanelElement && !footerPanelElement.hidden) {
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
const qualitySelect = document.getElementById('qualitySelect')

function configureHlsQuality(hls) {
  let qualitySignature = ''
  const updateQualityOptions = () => {
    const levels = hls.levels || []
    const signature = levels.map(level => `${level.height}:${level.bitrate}`).join(',')
    if (signature === qualitySignature) return
    qualitySignature = signature
    const previousValue = qualitySelect.value
    qualitySelect.replaceChildren()

    const autoOption = document.createElement('option')
    autoOption.value = '-1'
    autoOption.textContent = 'Avto sifat'
    qualitySelect.appendChild(autoOption)
    levels.forEach((level, index) => {
      const option = document.createElement('option')
      option.value = String(index)
      option.textContent = level.height
        ? `${level.height}p`
        : `${Math.round(level.bitrate / 1000)} kb/s`
      qualitySelect.appendChild(option)
    })
    qualitySelect.hidden = levels.length < 2
    qualitySelect.value = [...qualitySelect.options].some(option => option.value === previousValue)
      ? previousValue
      : '-1'
  }

  hls.on(Hls.Events.LEVELS_UPDATED, updateQualityOptions)
  hls.on(Hls.Events.MANIFEST_PARSED, updateQualityOptions)
  updateQualityOptions()
  qualitySelect.onchange = () => {
    if (hlsInstance === hls) hls.currentLevel = Number(qualitySelect.value)
  }
}

document.querySelectorAll('[data-section]').forEach(button => {
  button.addEventListener('click', () => {
    const section = button.dataset.section
    const language = button.dataset.language
    const route = language ? `#catalog/${language}` : `#${section}`
    searchInput.value = ''
    clearSearchButton.hidden = true
    searchGrid.replaceChildren()
    searchCount.textContent = ''
    searchEmpty.hidden = true
    lastSectionHash = route
    if (location.hash !== route) location.hash = route
    showPublicView(section)
    if (language) {
      document.getElementById(`movies-${language}`)?.scrollIntoView({behavior: 'smooth'})
    }
  })
})

let lastPublicSection = 'home'
let lastSectionHash = '#home'

function showPublicView(section) {
  document.querySelectorAll('.public-view').forEach(view => view.classList.remove('active'))
  document.querySelectorAll(`.public-view[data-view="${section}"]`).forEach(view => view.classList.add('active'))
  if (section !== 'search') lastPublicSection = section
  document.querySelectorAll('header nav [data-section]').forEach(item => {
    item.classList.toggle('active', item.dataset.section === section)
  })
  document.querySelectorAll('.bottom-nav button').forEach(item => item.classList.remove('active'))
  document.querySelector(`.bottom-nav [data-section="${section}"]`)?.classList.add('active')
  if (section === 'tv') loadChannels('uz')
  window.scrollTo({top: 0, behavior: 'smooth'})
}

const searchInput = document.getElementById('catalogSearch')
const searchForm = document.getElementById('searchForm')
const clearSearchButton = document.getElementById('clearSearch')
const searchGrid = document.getElementById('searchGrid')
const searchCount = document.getElementById('searchCount')
const searchEmpty = document.getElementById('searchEmpty')
const searchItems = JSON.parse(document.getElementById('searchData').textContent || '[]')
const searchLanguageNames = {
  uz: 'O‘zbekcha',
  ru: 'Ruscha',
  en: 'Inglizcha',
  kk: 'Qozoqcha',
  tr: 'Turkcha'
}

function createSearchCard(item) {
  const card = contentTrigger(item)
  card.dataset.languageTags = `${item.language || ''} ${item.genre || ''}`
  card.dataset.summary = item.summary || ''
  card.dataset.language = item.language || ''
  card.dataset.year = item.year || ''
  const image = document.createElement('div')
  image.className = 'poster-image'
  if (item.poster) {
    const poster = document.createElement('img')
    poster.src = item.poster
    poster.alt = item.title || ''
    poster.loading = 'lazy'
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
  const meta = document.createElement('div')
  meta.className = 'poster-meta'
  const title = document.createElement('strong')
  title.textContent = item.title || 'Nomsiz kontent'
  const subtitle = document.createElement('small')
  subtitle.textContent = [
    ({movie: 'Kino', serial: 'Serial', anime: 'Anime'})[item.type] || '',
    searchLanguageNames[item.language] || item.language || '',
    item.year || '',
    item.genre || ''
  ].filter(Boolean).join(' · ')
  meta.append(title, subtitle)
  const summary = document.createElement('p')
  summary.className = 'poster-description'
  summary.textContent = item.summary || [
    item.genre,
    searchLanguageNames[item.language] || item.language
  ].filter(Boolean).join(' · ')
  meta.append(summary)
  card.append(image, meta)
  card.addEventListener('click', () => openContentDetail(card))
  return card
}

function renderSearch(query, updateUrl) {
  const normalizedQuery = query.trim().toLocaleLowerCase()
  if (!normalizedQuery) {
    clearSearch()
    return
  }
  const results = searchItems.filter(item => [
    item.title,
    item.genre,
    item.language,
    searchLanguageNames[item.language],
    item.year,
    item.type
  ].filter(Boolean).join(' ').toLocaleLowerCase().includes(normalizedQuery))
  searchGrid.replaceChildren(...results.map(createSearchCard))
  searchCount.textContent = `${results.length} ta natija`
  searchEmpty.hidden = results.length > 0
  clearSearchButton.hidden = false
  showPublicView('search')
  if (updateUrl) history.replaceState(null, '', `#search/${encodeURIComponent(query.trim())}`)
}

function clearSearch() {
  searchInput.value = ''
  clearSearchButton.hidden = true
  searchGrid.replaceChildren()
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
searchInput.addEventListener('input', () => renderSearch(searchInput.value, true))
clearSearchButton.addEventListener('click', clearSearch)

function routeFromHash() {
  const route = location.hash.slice(1)
  if (route.startsWith('watch/')) {
    const contentId = decodeURIComponent(route.slice(6))
    const item = [...document.querySelectorAll('[data-player][data-content-id]')]
      .find(button => button.dataset.contentId === contentId)
    if (item) {
      const section = ({movie: 'catalog', serial: 'serials', anime: 'anime'})[item.dataset.contentType] || 'catalog'
      contentReturnHash = `#${section}`
      lastSectionHash = contentReturnHash
      showPublicView(section)
      if (document.getElementById('detailModal').hidden) openContentDetail(item)
      return
    }
  }
  if (route.startsWith('search/')) {
    const query = decodeURIComponent(route.slice(7))
    searchInput.value = query
    renderSearch(query, false)
    return
  }
  const [sectionCandidate, language] = route.split('/')
  const sections = ['home', 'catalog', 'serials', 'anime', 'tv']
  const section = sections.includes(sectionCandidate) ? sectionCandidate : 'home'
  lastSectionHash = language && section === 'catalog'
    ? `#catalog/${language}`
    : `#${section}`
  showPublicView(section)
  if (language && section === 'catalog') {
    document.getElementById(`movies-${language}`)?.scrollIntoView({behavior: 'smooth'})
  }
}

window.addEventListener('hashchange', routeFromHash)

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
  tv: {
    title: 'Jonli TV',
    text: 'Mavjud kanallarni til bo‘yicha tanlang. Ayrim oqimlar tashqi kanal manbasiga bog‘liq.',
    actions: [{label: 'TV kanallarini ochish', section: 'tv'}]
  },
  premieres: {
    title: 'Premyeralar',
    text: 'Bosh sahifadagi tanlangan kino va anime karuselini ko‘ring.',
    actions: [{label: 'Bosh sahifaga o‘tish', section: 'home'}]
  },
  about: {
    title: 'KINOON haqida',
    text: 'KINOON — kino, serial, anime va jonli TV katalogi. Katalogdagi tashqi video manbalari tegishli provayderlar tomonidan boshqariladi.'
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
    text: 'Internet aloqasini tekshiring va videoni qayta oching. Jonli TV oqimlari tashqi manbaga, hududiy cheklovlarga va provayder mavjudligiga bog‘liq. Muammo davom etsa, kanal nomi va qurilmangizni murojaatda yozing.',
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
    title: 'Foydalanish shartlari',
    text: 'KINOON’dan qonuniy foydalaning. Tashqi video va kanal manbalarining mavjudligi, hududiy cheklovlari va foydalanish shartlari tegishli provayderlarga bog‘liq. Huquq bilan bog‘liq murojaatni kontakt formasi orqali yuboring.',
    actions: [{label: 'Murojaat yuborish', panel: 'contact'}]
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
    title: 'Reklama afzalliklari',
    text: 'KINOON hozircha reklama afzalliklari uchun alohida profil sozlamasini taklif qilmaydi. Bu bo‘limdagi takliflarni bizga yuborishingiz mumkin.',
    actions: [{label: 'Taklif yuborish', panel: 'contact'}]
  }
}

function closeFooterPanel() {
  footerPanelElement.hidden = true
  document.body.style.overflow = ''
}

function openFooterPanel(panelName) {
  if (panelName === 'contact') {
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
    if (section === 'tv') loadChannels(currentChannelLanguage)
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
document.getElementById('footerYear').textContent = String(new Date().getFullYear())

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

const channelGrid = document.getElementById('channelGrid')
const homeChannelGrid = document.getElementById('homeChannelGrid')
let currentChannelLanguage = 'uz'
let currentChannels = []
let visibleChannelCount = 48

async function loadChannels(language = 'uz') {
  currentChannelLanguage = language
  visibleChannelCount = 48
  ;[channelGrid, homeChannelGrid].filter(Boolean).forEach(grid => {
    grid.innerHTML = '<p class="loading-channels">Kanallar yuklanmoqda...</p>'
  })
  try {
    const response = await fetch(`/api/channels?lang=${encodeURIComponent(language)}`)
    const data = await response.json()
    if (!response.ok) throw new Error(data.error || 'Kanallarni yuklab bo‘lmadi.')

    currentChannels = data.channels
    if (data.channels.length) {
      if (channelGrid) renderChannelCards(channelGrid, data.channels)
      if (homeChannelGrid) renderChannelCards(homeChannelGrid, data.channels.slice(0, 6))
    } else {
      ;[channelGrid, homeChannelGrid].filter(Boolean).forEach(grid => {
        grid.innerHTML = '<p class="loading-channels">Bu tilda hozircha kanal qo‘shilmagan.</p>'
      })
    }
  } catch (error) {
    ;[channelGrid, homeChannelGrid].filter(Boolean).forEach(grid => {
      grid.innerHTML = `<p class="loading-channels">${navigator.onLine
        ? 'Kanallarni yuklab bo‘lmadi. Internet aloqasini tekshiring.'
        : 'Internet aloqasida muammo bor. Ulanishni tekshiring.'}</p>`
    })
  }
}

function renderChannelCards(grid, channels) {
  grid.innerHTML = ''
  const isFullChannelGrid = grid === channelGrid
  channels.slice(0, isFullChannelGrid ? visibleChannelCount : 6).forEach(channel => {
    const card = document.createElement('button')
    card.className = 'channel-card'
    card.innerHTML = `
      <div class="channel-logo">${channelLogoMarkup(channel)}</div>
      <strong>${escapeHtml(channel.name)}</strong>
      <small>${escapeHtml(channel.group || channel.language)}</small>
      <b>● Jonli</b>
    `
    configureChannelLogo(card.querySelector('.channel-logo'))
    card.addEventListener('click', () => openChannel(channel))
    grid.appendChild(card)
  })
  if (isFullChannelGrid && channels.length > visibleChannelCount) {
    const moreButton = document.createElement('button')
    moreButton.className = 'channel-more-button'
    moreButton.type = 'button'
    moreButton.textContent = `Yana ${Math.min(48, channels.length - visibleChannelCount)} ta kanal`
    moreButton.addEventListener('click', () => {
      visibleChannelCount += 48
      renderChannelCards(channelGrid, currentChannels)
    })
    grid.appendChild(moreButton)
  }
}

function escapeHtml(value) {
  const element = document.createElement('div')
  element.textContent = String(value)
  return element.innerHTML
}

function channelLogoMarkup(channel) {
  const name = String(channel.name || 'TV')
  const lowerName = name.toLowerCase()

  if (lowerName.includes('zor tv') || lowerName.includes('zor-tv')) {
    return `<img src="/static/img/zor-tv.svg" alt="${escapeHtml(name)}">`
  }
  if (channel.logo) {
    return `<img src="${escapeHtml(channel.logo)}" alt="${escapeHtml(name)}" loading="lazy" decoding="async" referrerpolicy="no-referrer">`
  }

  const words = name.replace(/[^A-Za-zА-Яа-яЎўҚқҒғҲҳ0-9\s]/g, ' ').trim().split(/\s+/).filter(Boolean)
  const initials = words.slice(0, 2).map(word => word[0]).join('').toUpperCase() || 'TV'
  return `<span class="channel-fallback">${escapeHtml(initials)}</span>`
}

function configureChannelLogo(element) {
  const image = element.querySelector('img')
  if (!image) return
  const fallback = document.createElement('span')
  fallback.className = 'channel-fallback'
  fallback.setAttribute('aria-hidden', 'true')
  const words = (image.alt || 'TV')
    .replace(/[^A-Za-zА-Яа-яЎўҚқҒғҲҳ0-9\s]/g, ' ')
    .trim()
    .split(/\s+/)
    .filter(Boolean)
  fallback.textContent = words.slice(0, 2).map(word => word[0]).join('').toUpperCase() || 'TV'
  element.prepend(fallback)

  const showFallback = () => image.remove()
  const useLogo = () => fallback.remove()
  image.addEventListener('error', showFallback, {once: true})
  image.addEventListener('load', useLogo, {once: true})
  if (image.complete) {
    if (image.naturalWidth) useLogo()
    else showFallback()
  }
}

function openChannel(channel) {
  openChannelDetail(channel)
}

function openChannelDetail(channel) {
  document.getElementById('detailTitle').textContent = channel.name
  document.getElementById('detailTags').textContent = `${channel.group || channel.language} · Jonli TV`
  document.getElementById('detailSummary').textContent =
    channel.group || channel.language || 'Jonli efir'
  const channelPoster = document.getElementById('detailPoster')
  const channelPosterWrap = channelPoster.closest('.detail-video-wrap')
  if (channel.logo) {
    channelPoster.src = channel.logo
    channelPosterWrap.classList.remove('no-poster')
  } else {
    channelPoster.removeAttribute('src')
    channelPosterWrap.classList.add('no-poster')
  }
  document.getElementById('episodeList').innerHTML = '<p>Jonli kanal — epizodlar mavjud emas</p>'
  document.getElementById('detailPlaybackMessage').hidden = true
  document.getElementById('detailModal').hidden = false
  document.body.style.overflow = 'hidden'

  detailPlayback = () => openChannelPlayer(channel)

  const grid = document.getElementById('relatedGrid')
  grid.innerHTML = ''
  document.getElementById('relatedTitle').textContent = 'Boshqa TV kanallar'
  currentChannels
    .filter(item => item.name !== channel.name)
    .slice(0, 12)
    .forEach(item => {
      const card = document.createElement('button')
      card.className = 'poster'
      const relatedLogo = channelLogoMarkup(item)
      card.innerHTML = `
        <div class="poster-image">
          ${relatedLogo.startsWith('<span')
            ? `<div class="channel-detail-fallback"><span>${escapeHtml(item.name.split(/\s+/).slice(0, 2).map(word => word[0]).join('').toUpperCase() || 'TV')}</span></div>`
            : relatedLogo}
          <div class="poster-shade"></div><span class="quality">LIVE</span>
        </div>
        <div class="poster-meta"><strong>${escapeHtml(item.name)}</strong><small>${escapeHtml(item.group || item.language)}</small></div>
      `
      configureChannelLogo(card.querySelector('.poster-image'))
      card.addEventListener('click', () => openChannelDetail(item))
      grid.appendChild(card)
    })
}

function openChannelPlayer(channel) {
  document.getElementById('playerTitle').textContent = channel.name
  fetch('/api/view', {
    method:'POST',
    headers:{'Content-Type':'application/json'},
    body:JSON.stringify({channel_name:channel.name})
  })
  const video = document.getElementById('videoPlayer')
  const embedHost = document.getElementById('videoEmbedHost')
  qualitySelect.hidden = true
  document.getElementById('playerMessage').hidden = true
  embedHost.replaceChildren()
  embedHost.hidden = true
  video.hidden = false
  video.pause()
  video.currentTime = 0
  video.preload = 'auto'
  if (channel.logo) video.poster = channel.logo
  else video.removeAttribute('poster')
  video.removeAttribute('src')
  video.load()
  video.onerror = () => {
    const message = document.getElementById('playerMessage')
    message.textContent = navigator.onLine
      ? 'Kanal oqimiga ulanib bo‘lmadi. Internet aloqasini yoki kanal manbasini tekshiring.'
      : 'Internet aloqasida muammo bor. Ulanishni tekshirib qayta urinib ko‘ring.'
    message.hidden = false
  }
  playerModal.hidden = false

  if (hlsInstance) {
    hlsInstance.destroy()
    hlsInstance = null
  }

  const proxiedUrl = `/api/channel_proxy?url=${encodeURIComponent(channel.url)}`
  const isHls = /\.m3u8(?:$|[?])/i.test(channel.url)

  if (isHls && window.Hls?.isSupported()) {
    let networkRecoveryAttempts = 0
    let mediaRecoveryAttempts = 0
    hlsInstance = new Hls({
      enableWorker: true,
      lowLatencyMode: true,
      liveSyncDuration: 3,
      liveMaxLatencyDuration: 8,
      backBufferLength: 10,
      maxBufferLength: 20,
      capLevelToPlayerSize: false
    })
    const channelHls = hlsInstance
    let playbackStarted = false
    configureHlsQuality(channelHls)
    channelHls.on(Hls.Events.LEVEL_LOADED, (event, data) => {
      if (hlsInstance !== channelHls) return
      if (!data.details.live) {
        channelHls.destroy()
        hlsInstance = null
        video.pause()
        video.removeAttribute('src')
        video.load()
        const message = document.getElementById('playerMessage')
        message.textContent = 'Bu manba jonli efir emas — qisqa reklama yoki yozib olingan video. Rasmiy jonli efir manbasi kerak.'
        message.hidden = false
        return
      }
      if (playbackStarted) return
      playbackStarted = true
      video.play().catch(() => {
        const message = document.getElementById('playerMessage')
        message.textContent = 'Kanalni boshlash uchun pleerdagi ▶ tugmasini bosing.'
        message.hidden = false
      })
    })
    channelHls.on(Hls.Events.ERROR, (event, data) => {
      if (!data.fatal) return
      const message = document.getElementById('playerMessage')
      if (hlsInstance !== channelHls) return
      if (data.type === Hls.ErrorTypes.NETWORK_ERROR && networkRecoveryAttempts < 1 && navigator.onLine) {
        networkRecoveryAttempts += 1
        window.setTimeout(() => {
          if (hlsInstance === channelHls) channelHls.startLoad(-1)
        }, 300)
        return
      }
      if (data.type === Hls.ErrorTypes.MEDIA_ERROR && mediaRecoveryAttempts < 1) {
        mediaRecoveryAttempts += 1
        channelHls.recoverMediaError()
        return
      }
      let sourceStatus = 0
      let sourceError = ''
      try {
        const responseData = JSON.parse(data.response?.text || '{}')
        sourceStatus = Number(responseData.source_status)
        sourceError = responseData.error_code || ''
      } catch (error) {
        sourceStatus = 0
      }
      message.textContent = sourceStatus === 403
        ? 'Kanal manbasi ulanishni rad etdi (HTTP 403). Ishlaydigan, ruxsatli kanal URL manbasi kerak.'
        : sourceStatus === 404
          ? 'Kanal manbasida bu oqim topilmadi (HTTP 404). URLni yangilang.'
          : sourceError === 'timeout'
            ? 'Kanal manbasiga ulanish vaqti tugadi. Admin panelda boshqa ishlaydigan manbani tanlang.'
          : navigator.onLine
            ? 'Kanal manbasiga ulanib bo‘lmadi. Internet aloqasini yoki kanal manbasini tekshiring.'
            : 'Internet aloqasida muammo bor. Ulanishni tekshirib qayta urinib ko‘ring.'
      message.hidden = false
    })
    channelHls.loadSource(proxiedUrl)
    channelHls.attachMedia(video)
  } else if (isHls && video.canPlayType('application/vnd.apple.mpegurl')) {
    video.src = proxiedUrl
    video.play().catch(() => {
      const message = document.getElementById('playerMessage')
      message.textContent = 'Kanalni boshlash uchun pleerdagi ▶ tugmasini bosing.'
      message.hidden = false
    })
  } else {
    video.src = proxiedUrl
    video.play().catch(() => {
      const message = document.getElementById('playerMessage')
      message.textContent = 'Kanalni boshlash uchun pleerdagi ▶ tugmasini bosing.'
      message.hidden = false
    })
  }
}

document.querySelectorAll('.channel-tabs button').forEach(button => {
  button.addEventListener('click', () => {
    document.querySelectorAll('.channel-tabs button').forEach(item => item.classList.remove('active'))
    button.classList.add('active')
    loadChannels(button.dataset.language)
  })
})

document.getElementById('reloadChannels').addEventListener('click', () => loadChannels(currentChannelLanguage))
routeFromHash()
if (!location.hash.startsWith('#tv')) loadChannels('uz')

async function loadComments(contentId) {
  if (!contentId) return
  const response = await fetch(`/api/comments?content_id=${encodeURIComponent(contentId)}`)
  const data = await response.json()
  const list = document.getElementById('commentList')
  if (!list) return
  list.innerHTML = ''
  ;(data.comments || []).forEach(comment => {
    const row = document.createElement('div')
    row.className = 'comment-item'
    row.innerHTML = `<p>${escapeHtml(comment.text)}</p><small>${escapeHtml(comment.created_at.slice(0, 10))}</small>`
    list.appendChild(row)
  })
}

document.getElementById('commentForm')?.addEventListener('submit', async event => {
  event.preventDefault()
  const input = document.getElementById('commentText')
  const text = input.value.trim()
  if (!text || !window.currentContentId) return
  const response = await fetch('/api/comments', {
    method: 'POST',
    headers: {'Content-Type': 'application/json'},
    body: JSON.stringify({content_id: window.currentContentId, text})
  })
  if (response.ok) {
    input.value = ''
    loadComments(window.currentContentId)
  } else {
    const data = await response.json()
    alert(data.error)
  }
})
