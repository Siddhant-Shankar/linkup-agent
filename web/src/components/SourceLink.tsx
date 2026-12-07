import { host } from '../format'

export function SourceLink({ url }: { url: string | null }) {
  const name = host(url)
  return name && url ? (
    <a href={url} target="_blank" rel="noreferrer" title={url}>
      {name}
    </a>
  ) : null
}
