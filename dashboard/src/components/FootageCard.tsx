import { useEffect, useMemo, useRef, useState } from "react"
import { Badge } from "@/components/ui/badge"
import { Card } from "@/components/ui/card"
import { useMediaQuery } from "@/hooks/useMediaQuery"
import { liveCounters, videoClock } from "@/lib/clock"
import { resolvePublicAsset } from "@/lib/format"
import type { Day } from "@/types/day"

type FootageCardProps = {
  day: Day
}

const PREVIEW_TABLES = [
  { x: 90, y: 250, w: 80, h: 80, id: "T1" },
  { x: 210, y: 250, w: 80, h: 80, id: "T2" },
  { x: 330, y: 250, w: 80, h: 80, id: "T3" },
  { x: 520, y: 190, w: 120, h: 90, id: "T4" },
  { x: 680, y: 190, w: 120, h: 90, id: "T5" },
  { x: 860, y: 300, w: 150, h: 100, id: "T6" },
  { x: 470, y: 360, w: 230, h: 90, id: "T7" },
  { x: 1080, y: 150, w: 140, h: 70, id: "T8" },
] as const

const PREVIEW_PEOPLE = [
  { x: 120, y: 190, w: 60, h: 140, id: "#12", seated: true },
  { x: 240, y: 195, w: 60, h: 135, id: "#17", seated: true },
  { x: 560, y: 130, w: 64, h: 150, id: "#23", seated: true },
  { x: 720, y: 140, w: 60, h: 140, id: "#31", seated: false },
  { x: 900, y: 240, w: 62, h: 150, id: "#40", seated: true },
  { x: 520, y: 300, w: 60, h: 140, id: "#44", seated: true },
  { x: 620, y: 305, w: 60, h: 140, id: "#45", seated: true },
  { x: 1150, y: 420, w: 70, h: 170, id: "#52", seated: false },
] as const

export function FootageCard({ day }: FootageCardProps) {
  const videoRef = useRef<HTMLVideoElement>(null)
  const reducedMotion = useMediaQuery("(prefers-reduced-motion: reduce)")
  const [videoTimeS, setVideoTimeS] = useState(0)
  const [videoUnavailable, setVideoUnavailable] = useState(false)

  const videoSrc = resolvePublicAsset(day.meta.video.src)
  const posterSrc = resolvePublicAsset(day.meta.video.poster)
  const videoFileLabel = day.meta.video.src.split("/").pop() || "annotated.mp4"

  useEffect(() => {
    if (!videoUnavailable || reducedMotion) return
    const timer = window.setInterval(() => {
      setVideoTimeS((prev) => (prev + 7 >= 21600 ? 0 : prev + 7))
    }, 250)
    return () => window.clearInterval(timer)
  }, [videoUnavailable, reducedMotion])

  const clock = useMemo(
    () => videoClock(day, videoTimeS),
    [day, videoTimeS]
  )
  const counters = useMemo(() => liveCounters(day, clock), [day, clock])

  const handleTimeUpdate = () => {
    const el = videoRef.current
    if (!el) return
    setVideoTimeS(el.currentTime)
  }

  return (
    <Card className="col-span-12 gap-0 p-4 sm:p-5 min-[1101px]:col-span-7">
      <div className="mb-4 flex items-start justify-between gap-3">
        <div>
          <h2 className="text-sm font-medium text-foreground">
            Annotated footage
          </h2>
          <p className="mt-0.5 text-[13px] text-muted-foreground">
            Detections, track IDs and zones from the pipeline
          </p>
        </div>
        <Badge
          variant="outline"
          className="hidden h-6 rounded-full border-border px-2 font-mono text-xs font-normal text-muted-foreground sm:inline-flex"
        >
          {videoFileLabel}
        </Badge>
      </div>

      <div className="relative aspect-video overflow-hidden rounded-lg bg-[#0b0b0c]">
        {!videoUnavailable ? (
          <video
            ref={videoRef}
            src={videoSrc}
            poster={posterSrc}
            autoPlay
            muted
            loop
            playsInline
            onTimeUpdate={handleTimeUpdate}
            onError={() => setVideoUnavailable(true)}
            className="size-full object-cover"
          />
        ) : (
          <svg
            viewBox="0 0 1280 720"
            preserveAspectRatio="xMidYMid slice"
            className="absolute inset-0 size-full"
            role="img"
            aria-label="Annotated cafe floor preview showing table zones, entrance line, and tracked boxes"
          >
            <defs>
              <linearGradient id="cafe-floor" x1="0" y1="0" x2="0" y2="1">
                <stop offset="0%" stopColor="#2a2622" />
                <stop offset="100%" stopColor="#16130f" />
              </linearGradient>
            </defs>
            <rect width="1280" height="720" fill="url(#cafe-floor)" />
            <rect y="0" width="1280" height="130" fill="#3a332b" />
            <rect x="40" y="20" width="360" height="90" fill="#4c443a" />
            <line
              x1="1100"
              y1="560"
              x2="1270"
              y2="500"
              stroke="#ffffff"
              strokeWidth="3"
              strokeDasharray="10 8"
            />
            <text
              x="1110"
              y="600"
              fill="#ffffff"
              fontFamily="Geist Mono Variable, Geist Mono, ui-monospace, monospace"
              fontSize="20"
            >
              ENTRANCE
            </text>
            {PREVIEW_TABLES.map((t) => (
              <g key={t.id}>
                <rect
                  x={t.x}
                  y={t.y}
                  width={t.w}
                  height={t.h}
                  fill="rgb(255 255 255 / 4%)"
                  stroke="rgb(255 255 255 / 35%)"
                  strokeWidth="2"
                  rx="6"
                />
                <text
                  x={t.x + 8}
                  y={t.y + 22}
                  fill="rgb(255 255 255 / 65%)"
                  fontFamily="Geist Mono Variable, Geist Mono, ui-monospace, monospace"
                  fontSize="18"
                >
                  {t.id}
                </text>
              </g>
            ))}
            {PREVIEW_PEOPLE.map((p) => {
              const stroke = p.seated
                ? "oklch(0.80 0.15 72)"
                : "oklch(0.70 0.09 240)"
              return (
                <g key={p.id}>
                  <rect
                    x={p.x}
                    y={p.y}
                    width={p.w}
                    height={p.h}
                    fill="none"
                    stroke={stroke}
                    strokeWidth="3"
                  />
                  <rect
                    x={p.x}
                    y={p.y - 26}
                    width={p.seated ? 120 : 58}
                    height={26}
                    fill={stroke}
                  />
                  <text
                    x={p.x + 6}
                    y={p.y - 7}
                    fontFamily="Geist Mono Variable, Geist Mono, ui-monospace, monospace"
                    fontSize="17"
                    fontWeight="500"
                    fill="#111111"
                  >
                    {p.id}
                    {p.seated ? " · seat" : ""}
                  </text>
                </g>
              )
            })}
          </svg>
        )}

        <span
          className={`pointer-events-none absolute left-2.5 inline-flex max-w-[calc(100%-1.25rem)] items-center truncate rounded bg-black/55 px-[7px] py-[3px] font-mono text-[11px] font-medium tracking-[0.02em] text-white ${
            videoUnavailable ? "top-2.5" : "bottom-2.5"
          }`}
        >
          <span
            className="animate-rec-blink mr-1.5 inline-block size-[7px] shrink-0 rounded-full bg-rec"
            aria-hidden="true"
          />
          <span className="truncate">{day.meta.camera.toUpperCase()}</span>
        </span>

        <span className="pointer-events-none absolute top-2.5 right-2.5 rounded bg-black/55 px-[7px] py-[3px] font-mono text-[11px] font-medium tracking-[0.02em] text-white tabular-nums">
          {clock}
        </span>

        {videoUnavailable && (
          <span className="pointer-events-none absolute bottom-2.5 left-2.5 rounded bg-black/55 px-[7px] py-[3px] font-mono text-[11px] font-medium tracking-[0.02em] text-white/80">
            preview · real MP4 from pipeline
          </span>
        )}
      </div>

      <div className="mt-3 grid grid-cols-2 gap-2 tabular-nums sm:grid-cols-4">
        <div className="rounded-lg border border-border px-2.5 py-2">
          <b className="block text-lg font-semibold leading-tight text-foreground">
            {counters.inStore}
          </b>
          <span className="text-xs text-muted-foreground">In store now</span>
        </div>
        <div className="rounded-lg border border-border px-2.5 py-2">
          <b className="block text-lg font-semibold leading-tight text-foreground">
            {counters.seated}
          </b>
          <span className="text-xs text-muted-foreground">Seated now</span>
        </div>
        <div className="rounded-lg border border-border px-2.5 py-2">
          <b className="block text-lg font-semibold leading-tight text-foreground">
            {counters.entriesSoFar}
          </b>
          <span className="text-xs text-muted-foreground">Entries so far</span>
        </div>
        <div className="rounded-lg border border-border px-2.5 py-2">
          <b className="block text-lg font-semibold leading-tight text-foreground">
            {counters.tablesTaken}/{day.tables.length}
          </b>
          <span className="text-xs text-muted-foreground">Tables taken</span>
        </div>
      </div>
    </Card>
  )
}
