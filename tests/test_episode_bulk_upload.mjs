import assert from 'node:assert/strict'
import {readFile} from 'node:fs/promises'
import test from 'node:test'

const source = await readFile(new URL('../static/js/episode-bulk-upload.js', import.meta.url), 'utf8')
const batch = await import(`data:text/javascript;base64,${Buffer.from(source).toString('base64')}`)

test('builds and naturally sorts a batch of at least 150 episodes', () => {
  const files = Array.from({length: 150}, (_, index) => ({
    name: `episode-${150 - index}.mp4`
  }))

  const episodes = batch.buildEpisodeBatch(files, {
    season: 2,
    firstEpisode: 1,
    sortOrder: 0
  })

  assert.equal(episodes.length, 150)
  assert.equal(episodes[0].file.name, 'episode-1.mp4')
  assert.equal(episodes[0].title, 'episode-1')
  assert.equal(episodes[0].episodeNumber, 1)
  assert.equal(episodes[149].file.name, 'episode-150.mp4')
  assert.equal(episodes[149].episodeNumber, 150)
  assert.ok(episodes.every(episode => episode.season === 2))
})

test('uses the requested starting number and a fallback title for empty names', () => {
  const episodes = batch.buildEpisodeBatch([
    {name: '.mkv'},
    {name: 'finale.webm'}
  ], {
    season: 1,
    firstEpisode: 8,
    sortOrder: 3
  })

  assert.equal(episodes[0].title, '8-qism')
  assert.equal(episodes[0].episodeNumber, 8)
  assert.equal(episodes[1].title, 'finale')
  assert.equal(episodes[1].episodeNumber, 9)
  assert.equal(episodes[0].sortOrder, 3)
})
