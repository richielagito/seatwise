import { describe, expect, it } from "vitest"
import {
  formatDuration,
  formatSeatedThreshold,
  heatColor,
  resolvePublicAsset,
} from "./format"

describe("formatDuration", () => {
  it("formats zero, negative, and non-finite values as 0m", () => {
    expect(formatDuration(0)).toBe("0m")
    expect(formatDuration(-5)).toBe("0m")
    expect(formatDuration(Number.NaN)).toBe("0m")
  })

  it("formats positive sub-minute durations in seconds and carries 59.5s+ to 1m", () => {
    expect(formatDuration(0.4)).toBe("1s")
    expect(formatDuration(14.92)).toBe("15s")
    expect(formatDuration(59.4)).toBe("59s")
    expect(formatDuration(59.6)).toBe("1m")
  })

  it("formats minute and multi-hour durations cleanly without 60m rollover bugs", () => {
    expect(formatDuration(60)).toBe("1m")
    expect(formatDuration(380)).toBe("6m")
    expect(formatDuration(3580)).toBe("1h 0m")
    expect(formatDuration(3600)).toBe("1h 0m")
    expect(formatDuration(3599 + 60)).toBe("1h 1m")
    expect(formatDuration(7190)).toBe("2h 0m")
  })
})

describe("formatSeatedThreshold", () => {
  it("uses min for exact minutes and s otherwise", () => {
    expect(formatSeatedThreshold(60)).toBe("1 min")
    expect(formatSeatedThreshold(120)).toBe("2 min")
    expect(formatSeatedThreshold(2)).toBe("2 s")
    expect(formatSeatedThreshold(90)).toBe("90 s")
  })
})

describe("heatColor", () => {
  it("returns heat-0 for zero and oklab mix for positive fractions", () => {
    expect(heatColor(0)).toBe("var(--heat-0)")
    expect(heatColor(0.5)).toBe("color-mix(in oklab, var(--chart-1) 60%, var(--heat-0))")
    expect(heatColor(1)).toBe("color-mix(in oklab, var(--chart-1) 100%, var(--heat-0))")
  })
})

describe("resolvePublicAsset", () => {
  it("preserves external and root-relative URLs and prefixes relative paths", () => {
    expect(resolvePublicAsset("")).toBe("")
    expect(resolvePublicAsset("https://example.com/a.mp4")).toBe("https://example.com/a.mp4")
    expect(resolvePublicAsset("/video/a.mp4")).toBe("/video/a.mp4")
    expect(resolvePublicAsset("video/annotated.mp4")).toBe("/video/annotated.mp4")
  })
})
