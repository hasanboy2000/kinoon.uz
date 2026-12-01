const panelTitles = {
  dashboard: 'Boshqaruv paneli',
  movies: 'Kinolar',
  serials: 'Seriallar',
  anime: 'Anime',
  channels: 'TV kanallar',
  users: 'Foydalanuvchilar',
  contacts: 'Murojaatlar',
  payments: "To'lovlar",
  bot: 'Telegram bot',
  stats: 'Statistika',
  settings: 'Sozlamalar'
}

document.querySelectorAll('[data-panel]').forEach(button => {
  button.addEventListener('click', () => {
    document.querySelectorAll('[data-panel]').forEach(item => item.classList.remove('active'))
    document.querySelectorAll('.admin-panel').forEach(panel => panel.classList.remove('active'))
    button.classList.add('active')
    document.getElementById(`${button.dataset.panel}-panel`).classList.add('active')
    document.getElementById('panelTitle').textContent = panelTitles[button.dataset.panel]
  })
})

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
document.getElementById('setupTelegramWebhook')?.addEventListener('click', async event => {
  const button = event.currentTarget
  const status = document.getElementById('telegramWebhookStatus')
  button.disabled = true
  status.textContent = 'Webhook ulanmoqda...'
  try {
    const response = await fetch('/admin/telegram/webhook/setup', {method: 'POST'})
    const data = await response.json()
    if (!response.ok) throw new Error(data.error || 'Webhookni ulab bo‘lmadi')
    status.textContent = `Bot ishlayapti: ${data.webhook_url}`
  } catch (error) {
    status.textContent = error.message
  } finally {
    button.disabled = false
  }
})
document.getElementById('paymentCardForm')?.addEventListener('submit', event => {
  event.preventDefault()
  saveSettings(event.currentTarget, 'paymentSaveResult')
})
document.getElementById('settingsForm')?.addEventListener('submit', event => {
  event.preventDefault()
  saveSettings(event.currentTarget, 'settingsSaveResult')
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

document.querySelectorAll('.save-premium-plan').forEach(button => {
  button.addEventListener('click', async () => {
    const form = document.getElementById(button.dataset.planForm)
    const data = Object.fromEntries(new FormData(form).entries())
    data.trial_days = document.querySelector('#settingsForm [name="trial_days"]').value
    data.free_uzbek_channels = document.querySelector('#settingsForm [name="free_uzbek_channels"]').value
    const response = await fetch('/admin/settings', {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify(data)
    })
    if (response.ok) location.reload()
  })
})

const contentModal = document.getElementById('contentModal')
const contentForm = document.getElementById('contentForm')
const contentType = contentForm?.elements.type
const contentVideoUrl = contentForm?.elements.video_url

function languageFromGenre(genre) {
  const value = String(genre || '').toLowerCase()
  if (/(turk|turkish|türk|^tr$)/.test(value)) return 'tr'
  if (/(kore|korean|^ko$|한국)/.test(value)) return 'ko'
  if (/(ingliz|english|^eng$|^en$)/.test(value)) return 'en'
  if (/(rus|russian|^ru$|рус)/.test(value)) return 'ru'
  if (/(kazakh|qazaq|qozoq|^kaz$|^kk$|қазақ)/.test(value)) return 'kk'
  return 'uz'
}

function syncContentTypeFields() {
  const isChannel = contentType?.value === 'tv'
  const isMovie = contentType?.value === 'movie'
  document.getElementById('contentGenreField').hidden = isChannel
  document.getElementById('contentTvLanguageField').hidden = !isChannel
  document.getElementById('contentMovieLanguageField').hidden = !isMovie
  contentVideoUrl.required = isChannel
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
    const data = await response.json()
    if (!response.ok) throw new Error(data.error || 'Premyeralarni saqlab bo‘lmadi.')
    status.textContent = `Saqlandi: ${data.count} ta premyera.`
  } catch (error) {
    status.textContent = error.message
  }
})

function openContent(row, type) {
  contentForm.reset()
  contentForm.elements.id.value = row?.id || ''
  contentForm.elements.type.value = row?.type || type || 'movie'
  contentForm.elements.tv_language.value = row?.type === 'tv'
    ? (row.language || languageFromGenre(row.genre))
    : 'uz'
  contentForm.elements.movie_language.value = row?.type === 'movie'
    ? (row.language || '')
    : ''
  if (row) {
    contentForm.elements.title.value = row.title
    contentForm.elements.year.value = row.year
    contentForm.elements.genre.value = row.genre
    contentForm.elements.summary.value = row.summary || ''
    contentForm.elements.tv_group.value = row.type === 'tv' ? row.genre : ''
    contentForm.elements.poster.value = row.poster
    contentForm.elements.video_url.value = row.video
    contentForm.elements.quality.value = row.quality
    contentForm.elements.sort_order.value = row.sort
    contentForm.elements.active.value = row.active
  }
  syncContentTypeFields()
  contentModal.hidden = false
}

document.querySelectorAll('.open-content').forEach(button => {
  button.addEventListener('click', () => openContent(null, button.dataset.type))
})
contentType?.addEventListener('change', syncContentTypeFields)
document.getElementById('closeContentModal')?.addEventListener('click', () => contentModal.hidden = true)

contentForm?.addEventListener('submit', async event => {
  event.preventDefault()
  const data = Object.fromEntries(new FormData(contentForm).entries())
  data.active = Number(data.active)
  data.sort_order = Number(data.sort_order)
  try {
    const response = await fetch('/admin/content', {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify(data)
    })
    const result = await response.json()
    if (!response.ok) throw new Error(result.error || "Kontentni saqlab bo'lmadi.")
    location.reload()
  } catch (error) {
    alert(error.message || "Kontentni saqlab bo'lmadi.")
  }
})

document.querySelectorAll('.row-edit').forEach(button => {
  button.addEventListener('click', () => {
    const row = button.closest('tr')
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
      active: row.dataset.active
    })
  })
})

document.querySelectorAll('.row-delete').forEach(button => {
  button.addEventListener('click', async () => {
    if (!confirm("Kontent o'chirilsinmi?")) return
    await fetch('/admin/content/delete', {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({id: button.dataset.id})
    })
    location.reload()
  })
})

const channelCatalogLanguage = document.getElementById('channelCatalogLanguage')
const channelCatalogSearch = document.getElementById('channelCatalogSearch')
const channelCatalogStatus = document.getElementById('channelCatalogStatus')
const channelCatalogResults = document.getElementById('channelCatalogResults')
const channelCatalogMore = document.getElementById('channelCatalogMore')
let channelCatalog = []
let channelCatalogVisibleCount = 50

function renderChannelCatalog() {
  const search = channelCatalogSearch.value.trim().toLocaleLowerCase()
  const matches = channelCatalog.filter(channel =>
    `${channel.name} ${channel.group}`.toLocaleLowerCase().includes(search)
  )
  channelCatalogResults.replaceChildren()

  if (!matches.length) {
    channelCatalogResults.textContent = 'Qidiruv bo‘yicha kanal topilmadi.'
  } else {
    matches.slice(0, channelCatalogVisibleCount).forEach(channel => {
      const row = document.createElement('div')
      row.className = 'channel-catalog-row'
      const details = document.createElement('div')
      details.className = 'channel-catalog-details'
      const name = document.createElement('strong')
      name.textContent = channel.name
      const group = document.createElement('small')
      group.textContent = channel.group || channelCatalogLanguage.options[channelCatalogLanguage.selectedIndex].text
      details.append(name, group)

      const addButton = document.createElement('button')
      addButton.type = 'button'
      addButton.className = 'red-button'
      addButton.textContent = channel.added ? 'Saytda bor' : channel.existing ? 'Faollashtirish' : '＋ Qo‘shish'
      addButton.disabled = channel.added
      addButton.addEventListener('click', () => addCatalogChannel(channel, addButton))
      row.append(details, addButton)
      channelCatalogResults.appendChild(row)
    })
  }

  channelCatalogMore.hidden = matches.length <= channelCatalogVisibleCount
  channelCatalogStatus.textContent = `${channelCatalog.length} ta kanal topildi; ${matches.length} tasi ko‘rsatilmoqda.`
}

async function loadChannelCatalog() {
  const button = document.getElementById('loadChannelCatalog')
  button.disabled = true
  channelCatalogStatus.textContent = 'Kanal katalogi yuklanmoqda...'
  channelCatalogResults.replaceChildren()
  try {
    const response = await fetch(`/admin/channels/catalog?lang=${encodeURIComponent(channelCatalogLanguage.value)}`)
    const data = await response.json()
    if (!response.ok) throw new Error(data.error || 'Kanal katalogini yuklab bo‘lmadi.')
    channelCatalog = data.channels
    channelCatalogVisibleCount = 50
    renderChannelCatalog()
  } catch (error) {
    channelCatalog = []
    channelCatalogStatus.textContent = error.message || 'Kanal katalogini yuklab bo‘lmadi.'
  } finally {
    button.disabled = false
  }
}

async function addCatalogChannel(channel, button) {
  button.disabled = true
  try {
    const response = await fetch('/admin/channels/add', {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({
        name: channel.name,
        url: channel.url,
        logo: channel.logo,
        group: channel.group,
        language: channelCatalogLanguage.value
      })
    })
    const data = await response.json()
    if (!response.ok) throw new Error(data.error || "Kanalni qo'shib bo'lmadi.")
    channel.added = true
    channel.existing = true
    renderChannelCatalog()
    channelCatalogStatus.textContent = `${channel.name} qo‘shildi va foydalanuvchilarga ko‘rinadi.`
  } catch (error) {
    button.disabled = false
    channelCatalogStatus.textContent = error.message || "Kanalni qo'shib bo'lmadi."
  }
}

document.getElementById('loadChannelCatalog')?.addEventListener('click', loadChannelCatalog)
document.getElementById('importAllChannelCatalog')?.addEventListener('click', async event => {
  const button = event.currentTarget
  if (!confirm("Olti tildagi katalog kanallarining barchasi foydalanuvchilarga chiqariladi. Davom etasizmi?")) return
  button.disabled = true
  channelCatalogStatus.textContent = 'Barcha til kataloglari yuklanib, kanallar qo‘shilmoqda...'
  try {
    const response = await fetch('/admin/channels/import-all', {method: 'POST'})
    const data = await response.json()
    if (!response.ok) throw new Error(data.error || "Kanallarni qo'shib bo'lmadi.")
    const labels = {uz: "O'zbek", tr: 'Turk', en: 'Ingliz', ru: 'Rus', ko: 'Koreys', kk: 'Qozoq'}
    const summary = Object.entries(data.counts)
      .map(([language, count]) => `${labels[language]}: ${count}`)
      .join(' · ')
    channelCatalogStatus.textContent = `Yangi qo‘shildi: ${data.added} ta. Katalog: ${summary}. Sahifa yangilanmoqda...`
    window.setTimeout(() => location.reload(), 1200)
  } catch (error) {
    channelCatalogStatus.textContent = error.message || "Kanallarni qo'shib bo'lmadi."
    button.disabled = false
  }
})
channelCatalogSearch?.addEventListener('input', renderChannelCatalog)
channelCatalogLanguage?.addEventListener('change', () => {
  channelCatalog = []
  channelCatalogResults.replaceChildren()
  channelCatalogStatus.textContent = 'Katalogni yuklash tugmasini bosing.'
})
channelCatalogMore?.addEventListener('click', () => {
  channelCatalogVisibleCount += 50
  renderChannelCatalog()
})

const episodeModal = document.getElementById('episodeModal')
const episodeForm = document.getElementById('episodeForm')
document.getElementById('openEpisode')?.addEventListener('click', () => {
  episodeForm.reset()
  episodeModal.hidden = false
})
document.querySelectorAll('.open-episode').forEach(button => {
  button.addEventListener('click', () => {
    episodeForm.reset()
    episodeModal.hidden = false
  })
})
document.getElementById('closeEpisodeModal')?.addEventListener('click', () => episodeModal.hidden = true)
episodeForm?.addEventListener('submit', async event => {
  event.preventDefault()
  const data = Object.fromEntries(new FormData(episodeForm).entries())
  data.season = Number(data.season)
  data.episode_number = Number(data.episode_number)
  data.sort_order = Number(data.sort_order)
  const response = await fetch('/admin/episode', {
    method: 'POST',
    headers: {'Content-Type': 'application/json'},
    body: JSON.stringify(data)
  })
  if (response.ok) location.reload()
})
document.querySelectorAll('.episode-delete').forEach(button => {
  button.addEventListener('click', async () => {
    await fetch('/admin/episode/delete', {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({id: button.dataset.id})
    })
    location.reload()
  })
})

