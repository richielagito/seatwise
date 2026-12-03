import { useMemo } from "react"
import {
  Bar,
  CartesianGrid,
  Cell,
  ComposedChart,
  LabelList,
  Line,
  XAxis,
  YAxis,
} from "recharts"
import { Card } from "@/components/ui/card"
import {
  ChartContainer,
  ChartTooltip,
  ChartTooltipContent,
  type ChartConfig,
} from "@/components/ui/chart"
import { useMediaQuery } from "@/hooks/useMediaQuery"
import type { HourlyStat } from "@/types/day"

type TrafficChartCardProps = {
  hourly: HourlyStat[]
}

const trafficChartConfig = {
  entries: {
    label: "Entries",
    color: "var(--chart-1)",
  },
  avg_occupancy: {
    label: "Avg in store",
    color: "var(--chart-2)",
  },
} satisfies ChartConfig

function computeRoundScale(maxVal: number): { max: number; ticks: number[] } {
  const safeMax = Math.max(10, maxVal)
  const step = safeMax <= 40 ? 10 : safeMax <= 100 ? 20 : Math.ceil(safeMax / 4 / 10) * 10
  const max = Math.ceil(safeMax / step) * step
  const ticks: number[] = []
  for (let v = 0; v <= max; v += step) {
    ticks.push(v)
  }
  return { max, ticks }
}

export function TrafficChartCard({ hourly }: TrafficChartCardProps) {
  const isPhone = useMediaQuery("(max-width: 640px)")
  const reducedMotion = useMediaQuery("(prefers-reduced-motion: reduce)")

  const peakEntries = useMemo(
    () => (hourly.length > 0 ? Math.max(...hourly.map((h) => h.entries)) : 0),
    [hourly]
  )

  const { max: yMax, ticks: yTicks } = useMemo(
    () => computeRoundScale(peakEntries),
    [peakEntries]
  )

  const occMax = useMemo(() => {
    const raw =
      hourly.length > 0
        ? Math.max(...hourly.map((h) => h.avg_occupancy))
        : 10
    return Math.max(1, raw * 1.15)
  }, [hourly])

  return (
    <Card className="col-span-12 gap-0 p-4 sm:p-5 min-[1101px]:col-span-8">
      <div className="mb-4 flex flex-wrap items-start justify-between gap-3">
        <div>
          <h2 className="text-sm font-medium text-foreground">
            Traffic by hour
          </h2>
          <p className="mt-0.5 text-[13px] text-muted-foreground">
            Entries per hour, with average people inside
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-3.5 text-xs text-muted-foreground">
          <span className="inline-flex items-center gap-1.5">
            <span
              className="inline-block size-2.5 rounded-[2px]"
              style={{ backgroundColor: "var(--chart-1)" }}
              aria-hidden="true"
            />
            Entries
          </span>
          <span className="inline-flex items-center gap-1.5">
            <span
              className="inline-block h-[2px] w-2.5 rounded-full"
              style={{ backgroundColor: "var(--chart-2)" }}
              aria-hidden="true"
            />
            Avg in store
          </span>
        </div>
      </div>

      {hourly.length === 0 ? (
        <div className="grid h-[220px] place-items-center text-[13px] text-muted-foreground sm:h-[260px]">
          No hourly traffic recorded for this day.
        </div>
      ) : (
        <ChartContainer
          config={trafficChartConfig}
          className="aspect-auto h-[220px] w-full sm:h-[260px]"
        >
          <ComposedChart
            data={hourly}
            margin={{ top: 18, right: 8, bottom: 0, left: -12 }}
            barCategoryGap="18%"
          >
            <CartesianGrid vertical={false} stroke="var(--border)" />
            <XAxis
              dataKey="hour"
              tickFormatter={(value: string) => value.slice(0, 2)}
              axisLine={false}
              tickLine={false}
              tickMargin={8}
              interval={isPhone ? 1 : 0}
              tick={{ fill: "var(--muted-foreground)", fontSize: 11 }}
            />
            <YAxis
              domain={[0, yMax]}
              ticks={yTicks}
              axisLine={false}
              tickLine={false}
              tickMargin={6}
              width={40}
              tick={{ fill: "var(--muted-foreground)", fontSize: 11 }}
            />
            <YAxis yAxisId="right" orientation="right" hide domain={[0, occMax]} />
            <ChartTooltip
              cursor={{ fill: "var(--muted)", fillOpacity: 0.45 }}
              content={
                <ChartTooltipContent
                  indicator="dot"
                  labelFormatter={(label) => `${label}–${String(Number(String(label).slice(0, 2)) + 1).padStart(2, "0")}:00`}
                  formatter={(value, name) => {
                    const isEntries = name === "entries"
                    const color = isEntries ? "var(--chart-1)" : "var(--chart-2)"
                    const label = isEntries ? "Entries" : "Avg in store"
                    const unit = isEntries ? "entries" : "people"
                    return (
                      <div className="flex w-full items-center justify-between gap-4">
                        <span className="inline-flex items-center gap-1.5 text-muted-foreground">
                          <span
                            className="inline-block size-2 rounded-[2px]"
                            style={{ backgroundColor: color }}
                          />
                          {label}
                        </span>
                        <span className="font-mono font-medium text-foreground tabular-nums">
                          {value} {unit}
                        </span>
                      </div>
                    )
                  }}
                />
              }
            />
            <Bar
              dataKey="entries"
              radius={[4, 4, 0, 0]}
              animationDuration={350}
              isAnimationActive={!reducedMotion}
            >
              {hourly.map((entry) => (
                <Cell
                  key={entry.hour}
                  fill="var(--chart-1)"
                  fillOpacity={
                    peakEntries > 0 && entry.entries === peakEntries ? 1 : 0.55
                  }
                />
              ))}
              <LabelList
                dataKey="entries"
                position="top"
                offset={6}
                content={(props) => {
                  const rawVal = Number(props.value ?? 0)
                  if (peakEntries <= 0 || rawVal !== peakEntries) return null
                  const x = Number(props.x ?? 0) + Number(props.width ?? 0) / 2
                  const y = Number(props.y ?? 0) - 6
                  return (
                    <text
                      x={x}
                      y={y}
                      textAnchor="middle"
                      fill="var(--foreground)"
                      fontSize={11}
                      fontWeight={500}
                      className="tabular-nums"
                    >
                      {rawVal}
                    </text>
                  )
                }}
              />
            </Bar>
            <Line
              yAxisId="right"
              type="monotone"
              dataKey="avg_occupancy"
              stroke="var(--chart-2)"
              strokeWidth={2}
              dot={false}
              activeDot={{ r: 4, fill: "var(--chart-2)", strokeWidth: 0 }}
              animationDuration={350}
              isAnimationActive={!reducedMotion}
            />
          </ComposedChart>
        </ChartContainer>
      )}
    </Card>
  )
}
