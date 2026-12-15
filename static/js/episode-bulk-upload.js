export function buildEpisodeBatch(files, {season, firstEpisode, sortOrder}) {
  return Array.from(files)
    .sort((left, right) => left.name.localeCompare(right.name, undefined, {
      numeric: true,
      sensitivity: 'base'
    }))
    .map((file, index) => {
      const episodeNumber = firstEpisode + index
      const title = file.name.replace(/\.[^.]+$/, '').trim() || `${episodeNumber}-qism`
      return {
        file,
        title,
        season,
        episodeNumber,
        sortOrder
      }
    })
}
