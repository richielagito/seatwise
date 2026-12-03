import { useEffect, useState } from "react"
import { DashboardSkeleton } from "@/components/DashboardSkeleton"
import { DwellChartCard } from "@/components/DwellChartCard"
import { ErrorCard } from "@/components/ErrorCard"
import { FootageCard } from "@/components/FootageCard"
import { HeaderBar } from "@/components/HeaderBar"
import { KpiGrid } from "@/components/KpiGrid"
import { OccupancyHeatmapCard } from "@/components/OccupancyHeatmapCard"
import { TrafficChartCard } from "@/components/TrafficChartCard"
import { TooltipProvider } from "@/components/ui/tooltip"
import { VisitsTableCard } from "@/components/VisitsTableCard"
import { formatSeatedThreshold, resolvePublicAsset } from "@/lib/format"
import type { Day } from "@/types/day"

const THEME_STORAGE_KEY = "seatwise-theme"

function readInitialTheme(): "dark" | "light" {
  try {
    const saved = localStorage.getItem(THEME_STORAGE_KEY)
    if (saved === "light" || saved === "dark") return saved
  } catch {
    // Ignore storage access errors in restricted contexts.
  }
  return document.documentElement.classList.contains("dark") ? "dark" : "light"
}

function isValidDay(value: unknown): value is Day {
  if (!value || typeof value !== "object") return false
  const candidate = value as Partial<Day>
  return (
    candidate.schema_version === 1 &&
    typeof candidate.meta === "object" &&
    candidate.meta !== null &&
    typeof candidate.summary === "object" &&
    candidate.summary !== null &&
    Array.isArray(candidate.hourly) &&
    typeof candidate.occupancy === "object" &&
    candidate.occupancy !== null &&
    Array.isArray(candidate.occupancy.series) &&
    Array.isArray(candidate.tables) &&
    Array.isArray(candidate.dwell_histogram) &&
    Array.isArray(candidate.visits)
  )
}

type LoadState =
  | { status: "loading" }
  | { status: "error"; message: string }
  | { status: "ready"; day: Day }

export function App() {
  const [theme, setTheme] = useState<"dark" | "light">(readInitialTheme)
  const [reloadCount, setReloadCount] = useState(0)
  const [state, setState] = useState<LoadState>({ status: "loading" })

  useEffect(() => {
    document.documentElement.classList.toggle("dark", theme === "dark")
    try {
      localStorage.setItem(THEME_STORAGE_KEY, theme)
    } catch {
      // Ignore storage access errors in restricted contexts.
    }
  }, [theme])

  useEffect(() => {
    const controller = new AbortController()
    let active = true

    async function fetchDay() {
      try {
        const response = await fetch(resolvePublicAsset("data/day.json"), {
          signal: controller.signal,
        })
        if (!response.ok) {
          throw new Error(
            `Request for data/day.json failed with status ${response.status}.`
          )
        }
        const parsed: unknown = await response.json()
        if (!isValidDay(parsed)) {
          throw new Error(
            "data/day.json does not match the Seatwise Day v1 schema."
          )
        }
        if (active) {
          setState({ status: "ready", day: parsed })
        }
      } catch (err) {
        if (err instanceof DOMException && err.name === "AbortError") return
        if (active) {
          setState({
            status: "error",
            message:
              err instanceof Error
                ? err.message
                : "Unexpected error while loading data/day.json.",
          })
        }
      }
    }

    void fetchDay()

    return () => {
      active = false
      controller.abort()
    }
  }, [reloadCount])

  const handleRetry = () => {
    setState({ status: "loading" })
    setReloadCount((n) => n + 1)
  }

  const toggleTheme = () => {
    setTheme((prev) => (prev === "dark" ? "light" : "dark"))
  }

  const day = state.status === "ready" ? state.day : null

  useEffect(() => {
    const venue = day?.meta.venue?.trim()
    document.title = venue ? `${venue} · Seatwise` : "Seatwise"
  }, [day?.meta.venue])

  return (
    <TooltipProvider delayDuration={150}>
      <div className="mx-auto max-w-[1400px] px-4 pb-8 sm:px-6 sm:pb-12">
        <HeaderBar meta={day?.meta} theme={theme} onToggleTheme={toggleTheme} />

        <main>
          {state.status === "loading" ? (
            <DashboardSkeleton />
          ) : state.status === "error" ? (
            <ErrorCard message={state.message} onRetry={handleRetry} />
          ) : (
            <div className="grid grid-cols-12 gap-4">
              <FootageCard key={state.day.meta.video.src} day={state.day} />
              <KpiGrid day={state.day} />
              <TrafficChartCard hourly={state.day.hourly} />
              <DwellChartCard
                bins={state.day.dwell_histogram}
                medianVisitS={state.day.summary.median_visit_s}
              />
              <OccupancyHeatmapCard
                tables={state.day.tables}
                open={state.day.meta.open}
                binMinutes={state.day.occupancy.bin_minutes}
                seriesCount={state.day.occupancy.series.length}
              />
              <VisitsTableCard visits={state.day.visits} />
            </div>
          )}
        </main>

        {day && (
          <footer className="mt-6 flex flex-wrap justify-between gap-4 text-xs text-muted-foreground">
            <span>
              {day.meta.pipeline.detector} · {day.meta.pipeline.tracker} · ReID{" "}
              {day.meta.pipeline.reid} · sampled at{" "}
              {day.meta.pipeline.fps_sampled} fps · seated after{" "}
              {formatSeatedThreshold(day.meta.seated_threshold_s)} at a table ·
              v{day.meta.pipeline.version}
            </span>
            <span>
              Counts are estimates from one camera. No faces are detected or
              stored.
            </span>
          </footer>
        )}
      </div>
    </TooltipProvider>
  )
}

export default App
