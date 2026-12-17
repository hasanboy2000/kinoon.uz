let reportingInProgress = false

function reportClientError(errorData) {
  if (reportingInProgress) return
  reportingInProgress = true
  fetch('/api/client-errors', {
    method: 'POST',
    headers: {'Content-Type': 'application/json'},
    body: JSON.stringify({
      type: errorData.type || 'ClientError',
      message: String(errorData.message || 'Noma’lum brauzer xatoligi').slice(0, 2000),
      path: window.location.pathname,
      level: errorData.level || 'error',
      details: String(errorData.details || '').slice(0, 5000)
    }),
    keepalive: true
  }).catch(() => {}).finally(() => {
    reportingInProgress = false
  })
}

window.addEventListener('error', event => {
  reportClientError({
    type: event.error?.name || event.target?.tagName || 'WindowError',
    message: event.message || 'Sahifada brauzer xatoligi yuz berdi.',
    details: [
      event.filename ? `file=${event.filename}` : '',
      Number.isFinite(event.lineno) ? `line=${event.lineno}` : '',
      Number.isFinite(event.colno) ? `column=${event.colno}` : ''
    ].filter(Boolean).join(' ')
  })
})

window.addEventListener('unhandledrejection', event => {
  const reason = event.reason
  reportClientError({
    type: reason?.name || 'UnhandledRejection',
    message: reason?.message || String(reason || 'Promise xatoligi'),
    details: String(reason?.stack || '')
  })
})