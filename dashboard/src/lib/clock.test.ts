import { readFileSync } from "node:fs"
import path from "node:path"
import { fileURLToPath } from "node:url"
import { describe, expect, it } from "vitest"
import { liveCounters, slotIndex, videoClock } from "./clock"
import type { Day } from "@/types/day"

const __dirname = path.dirname(fileURLToPath(import.meta.url))
const sampleDay: Day = JSON.parse(
  readFileSync(path.resolve(__dirname, "../../public/data/day.json"), "utf8")
)

describe("slotIndex", () => {
  it("maps a clock within the second 15-minute bin to slot 1", () => {
    expect(slotIndex("08:16", "08:00", 15)).toBe(1)
    expect(slotIndex("08:15:00", "08:00", 15)).toBe(1)
    expect(slotIndex("08:14:59", "08:00", 15)).toBe(0)
  })

  it("supports arbitrary numeric bin_minutes", () => {
    expect(slotIndex("08:25", "08:00", 10)).toBe(2)
    expect(slotIndex("09:05", "08:00", 30)).toBe(2)
  })

  it("clamps a clock before open to slot 0", () => {
    expect(slotIndex("07:30", "08:00", 15)).toBe(0)
    expect(slotIndex("07:59:59", "08:00", 15, 48)).toBe(0)
  })

  it("clamps a clock after close to the last slot", () => {
    expect(slotIndex("20:00", "08:00", 15, 48)).toBe(47)
    expect(slotIndex("21:45:00", "08:00", 15, 48)).toBe(47)
  })
})

describe("videoClock", () => {
  it("advances clock_start by currentTimeS * speed", () => {
    const fastDay: Day = {
      ...sampleDay,
      meta: {
        ...sampleDay.meta,
        video: {
          ...sampleDay.meta.video,
          clock_start: "12:30:00",
          speed: 4,
        },
      },
    }
    expect(videoClock(fastDay, 30)).toBe("12:32:00")
  })

  it("returns clock_start at t=0 and clamps negative time", () => {
    expect(videoClock(sampleDay, 0)).toBe(sampleDay.meta.video.clock_start)
    expect(videoClock(sampleDay, -5)).toBe(sampleDay.meta.video.clock_start)
  })
})

describe("liveCounters", () => {
  it("gives entriesSoFar === 0 on sample data at meta.open", () => {
    const counters = liveCounters(sampleDay, sampleDay.meta.open)
    expect(counters.entriesSoFar).toBe(0)
    expect(counters.inStore).toBe(sampleDay.occupancy.series[0].people)
    expect(counters.seated).toBe(sampleDay.occupancy.series[0].seated)
  })

  it("computes live counters matching mid-day state", () => {
    const clock = "12:31:31"
    const counters = liveCounters(sampleDay, clock)
    const expectedEntries = sampleDay.visits.filter(
      (v) => v.enter <= clock
    ).length
    expect(counters.entriesSoFar).toBe(expectedEntries)
    expect(counters.inStore).toBe(sampleDay.occupancy.series[18].people)
    expect(counters.seated).toBe(sampleDay.occupancy.series[18].seated)
    expect(counters.tablesTaken).toBe(
      sampleDay.tables.filter((t) => t.bins[18] > 0.5).length
    )
  })

  it("clamps a clock after close to the last slot", () => {
    const lastIdx = sampleDay.occupancy.series.length - 1
    const counters = liveCounters(sampleDay, "22:00:00")
    expect(counters.inStore).toBe(sampleDay.occupancy.series[lastIdx].people)
    expect(counters.seated).toBe(sampleDay.occupancy.series[lastIdx].seated)
    expect(counters.entriesSoFar).toBe(sampleDay.visits.length)
    expect(counters.tablesTaken).toBe(
      sampleDay.tables.filter((t) => t.bins[lastIdx] > 0.5).length
    )
  })

  it("handles an empty day safely", () => {
    const emptyDay: Day = {
      ...sampleDay,
      occupancy: { bin_minutes: 15, series: [] },
      tables: [],
      visits: [],
    }
    expect(liveCounters(emptyDay, "12:00:00")).toEqual({
      inStore: 0,
      seated: 0,
      entriesSoFar: 0,
      tablesTaken: 0,
    })
  })
})
