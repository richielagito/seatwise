import type { Day, LiveCounters } from "@/types/day"

const SECONDS_PER_DAY = 86_400

export function parseClockSeconds(clock: string): number {
  const parts = clock.trim().split(":").map(Number)
  const hours = parts[0] ?? 0
  const minutes = parts[1] ?? 0
  const seconds = parts[2] ?? 0
  return hours * 3600 + minutes * 60 + seconds
}

export function formatClockSeconds(totalSeconds: number): string {
  const normalized =
    ((Math.floor(totalSeconds) % SECONDS_PER_DAY) + SECONDS_PER_DAY) %
    SECONDS_PER_DAY
  const hours = Math.floor(normalized / 3600)
  const minutes = Math.floor((normalized % 3600) / 60)
  const seconds = normalized % 60
  return [hours, minutes, seconds]
    .map((n) => String(n).padStart(2, "0"))
    .join(":")
}

export function slotIndex(
  clock: string,
  open: string,
  binMinutes: number,
  totalSlots?: number
): number {
  if (binMinutes <= 0) return 0
  const diffSeconds = parseClockSeconds(clock) - parseClockSeconds(open)
  const raw = Math.floor(diffSeconds / (binMinutes * 60))
  const clampedLow = Math.max(0, raw)
  if (totalSlots === undefined) return clampedLow
  if (totalSlots <= 0) return 0
  return Math.min(clampedLow, totalSlots - 1)
}

export function videoClock(day: Day, currentTimeS: number): string {
  const startS = parseClockSeconds(day.meta.video.clock_start)
  const elapsedS = Math.max(0, currentTimeS) * day.meta.video.speed
  return formatClockSeconds(startS + elapsedS)
}

export function liveCounters(day: Day, clock: string): LiveCounters {
  const seriesLen = day.occupancy.series.length
  const idx =
    seriesLen > 0
      ? slotIndex(clock, day.meta.open, day.occupancy.bin_minutes, seriesLen)
      : 0

  const point = day.occupancy.series[idx]
  const inStore = point?.people ?? 0
  const seated = point?.seated ?? 0
  const entriesSoFar = day.visits.filter((v) => v.enter <= clock).length
  const tablesTaken = day.tables.filter((t) => (t.bins[idx] ?? 0) > 0.5).length

  return { inStore, seated, entriesSoFar, tablesTaken }
}
