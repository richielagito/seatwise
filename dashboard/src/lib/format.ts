export function formatDuration(seconds: number): string {
  if (!Number.isFinite(seconds) || seconds <= 0) return "0m"
  if (seconds < 60) {
    const wholeSeconds = Math.max(1, Math.round(seconds))
    return wholeSeconds === 60 ? "1m" : `${wholeSeconds}s`
  }
  const totalMinutes = Math.round(seconds / 60)
  if (totalMinutes >= 60) {
    const hours = Math.floor(totalMinutes / 60)
    const minutes = totalMinutes % 60
    return `${hours}h ${minutes}m`
  }
  return `${totalMinutes}m`
}

export function formatSeatedThreshold(seconds: number): string {
  if (seconds > 0 && seconds % 60 === 0) {
    return `${seconds / 60} min`
  }
  return `${seconds} s`
}

export function heatColor(fraction: number): string {
  if (fraction <= 0) return "var(--heat-0)"
  const pct = Math.round(20 + Math.min(1, fraction) * 80)
  return `color-mix(in oklab, var(--chart-1) ${pct}%, var(--heat-0))`
}

export function resolvePublicAsset(assetPath: string): string {
  if (!assetPath) return ""
  if (/^(https?:)?\/\//.test(assetPath) || assetPath.startsWith("/")) {
    return assetPath
  }
  const base = import.meta.env.BASE_URL ?? "/"
  const cleanBase = base.endsWith("/") ? base : `${base}/`
  const cleanAsset = assetPath.replace(/^\.\//, "")
  return `${cleanBase}${cleanAsset}`
}
