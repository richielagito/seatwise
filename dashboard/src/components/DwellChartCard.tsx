import { useMemo } from "react"
import { Bar, BarChart, CartesianGrid, XAxis, YAxis } from "recharts"
import { Card } from "@/components/ui/card"
import {
  ChartContainer,
  ChartTooltip,
  ChartTooltipContent,
  type ChartConfig,
} from "@/components/ui/chart"
import { useMediaQuery } from "@/hooks/useMediaQuery"
import { formatDuration } from "@/lib/format"
import type { DwellBin } from "@/types/day"

type DwellChartCardProps = {
  bins: DwellBin[]
  medianVisitS: number
}

const dwellChartConfig = {
  seated: {
    label: "Sat at a table",
    color: "var(--chart-1)",
  },
  not_seated: {
    label: "Didn't sit",
    color: "var(--chart-2)",
  },
} satisfies ChartConfig

function computeDwellScale(maxTotal: number): { max: number; ticks: number[] } {
  const safeMax = Math.max(20, maxTotal)
  const max = Math.ceil(safeMax / 20) * 20
  const step = max / 4
  return { max, ticks: [0, step, step * 2, step * 3, max] }
}

export function DwellChartCard({ bins, medianVisitS }: DwellChartCardProps) {
  const reducedMotion = useMediaQuery("(prefers-reduced-motion: reduce)")

  const { max: yMax, ticks: yTicks } = useMemo(() => {
    const maxTotal =
      bins.length > 0
        ? Math.max(...bins.map((b) => b.seated + b.not_seated))
        : 0
    return computeDwellScale(maxTotal)
  }, [bins])

  return (
    <Card className="col-span-12 flex flex-col justify-between gap-0 p-4 sm:p-5 min-[1101px]:col-span-4">
      <div className="mb-4">
        <h2 className="text-sm font-medium text-foreground">
          How long visits last
        </h2>
        <p className="mt-0.5 text-[13px] text-muted-foreground">
          Median {formatDuration(medianVisitS)}. Short visits are mostly
          takeaway.
        </p>
      </div>

      {bins.length === 0 ? (
        <div className="grid h-[220px] place-items-center text-[13px] text-muted-foreground sm:h-[235px]">
          No dwell data recorded for this day.
        </div>
      ) : (
        <ChartContainer
          config={dwellChartConfig}
          className="aspect-auto h-[220px] w-full sm:h-[235px]"
        >
          <BarChart
            data={bins}
            margin={{ top: 10, right: 4, bottom: 0, left: -14 }}
            barCategoryGap="14%"
          >
            <CartesianGrid vertical={false} stroke="var(--border)" />
            <XAxis
              dataKey="label"
              axisLine={false}
              tickLine={false}
              tickMargin={8}
              interval={0}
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
            <ChartTooltip
              cursor={{ fill: "var(--muted)", fillOpacity: 0.45 }}
              content={
                <ChartTooltipContent
                  indicator="dot"
                  formatter={(value, name) => {
                    const isSeated = name === "seated"
                    const color = isSeated ? "var(--chart-1)" : "var(--chart-2)"
                    const label = isSeated ? "Sat at a table" : "Didn't sit"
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
                          {value} visits
                        </span>
                      </div>
                    )
                  }}
                />
              }
            />
            <Bar
              dataKey="not_seated"
              stackId="a"
              fill="var(--chart-2)"
              radius={0}
              animationDuration={350}
              isAnimationActive={!reducedMotion}
            />
            <Bar
              dataKey="seated"
              stackId="a"
              fill="var(--chart-1)"
              radius={0}
              animationDuration={350}
              isAnimationActive={!reducedMotion}
            />
          </BarChart>
        </ChartContainer>
      )}

      <div className="mt-2 flex flex-wrap items-center gap-3.5 text-xs text-muted-foreground">
        <span className="inline-flex items-center gap-1.5">
          <span
            className="inline-block size-2.5 rounded-[2px]"
            style={{ backgroundColor: "var(--chart-1)" }}
            aria-hidden="true"
          />
          Sat at a table
        </span>
        <span className="inline-flex items-center gap-1.5">
          <span
            className="inline-block size-2.5 rounded-[2px]"
            style={{ backgroundColor: "var(--chart-2)" }}
            aria-hidden="true"
          />
          Didn&apos;t sit
        </span>
      </div>
    </Card>
  )
}
