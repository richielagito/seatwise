export function formatDuration(seconds: number): string {
  if (seconds <= 0) return "0m"
  if (seconds >= 3600) {
    const hours = Math.floor(seconds / 3600)
    const minutes = Math.round((seconds % 3600) / 60)
    if (minutes === 60) return `${hours + 1}h 0m`
    return `${hours}h ${minutes}m`
  }
  return `${Math.round(seconds / 60)}m`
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
  return `color-mix(in oklch, var(--chart-1) ${pct}%, var(--heat-0))`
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
