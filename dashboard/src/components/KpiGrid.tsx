import { Card } from "@/components/ui/card"
import {
  Tooltip,
  TooltipContent,
  TooltipTrigger,
} from "@/components/ui/tooltip"
import { formatDuration } from "@/lib/format"
import type { Day } from "@/types/day"

type KpiGridProps = {
  day: Day
}

type KpiItem = {
  label: string
  value: string | number
  unit?: string
  footnote: string
  approx?: boolean
}

export function KpiGrid({ day }: KpiGridProps) {
  const { summary, hourly } = day
  const peakEntries =
    hourly.length > 0 ? Math.max(...hourly.map((h) => h.entries)) : 0

  const items: KpiItem[] = [
    {
      label: "Entries",
      value: summary.entries,
      footnote: `${summary.exits} exits counted at the door`,
    },
    {
      label: "Unique customers",
      value: summary.unique_customers,
      footnote: "Repeat visits merged by appearance",
      approx: true,
    },
    {
      label: "Median visit",
      value: Math.round(summary.median_visit_s / 60),
      unit: "min",
      footnote: `Average ${formatDuration(summary.avg_visit_s)}`,
    },
    {
      label: "Avg time seated",
      value: Math.round(summary.avg_seated_s / 60),
      unit: "min",
      footnote: `${Math.round(summary.seated_share * 100)}% of visitors sat down`,
    },
    {
      label: "Busiest hour",
      value: summary.peak_hour,
      footnote: `${peakEntries} entries`,
    },
    {
      label: "Peak in store",
      value: summary.peak_occupancy,
      unit: "people",
      footnote: `at ${summary.peak_occupancy_at}`,
    },
  ]

  return (
    <section
      aria-label="Key metrics"
      className="col-span-12 min-[1101px]:col-span-5"
    >
      <div className="grid h-full grid-cols-2 gap-3 sm:gap-4">
        {items.map((item) => (
          <Card
            key={item.label}
            className="flex flex-col justify-between gap-3 p-4 sm:p-5"
          >
            <div className="flex items-center gap-1.5 text-[13px] text-muted-foreground">
              <span>{item.label}</span>
              {item.approx && (
                <Tooltip>
                  <TooltipTrigger asChild>
                    <span
                      tabIndex={0}
                      className="inline-flex cursor-help items-center rounded border border-border px-1 text-[10px] font-medium leading-[14px] text-muted-foreground"
                      aria-label="Approximate estimate"
                    >
                      ≈
                    </span>
                  </TooltipTrigger>
                  <TooltipContent>
                    <p>
                      Approximate count merged by body appearance, no facial
                      recognition.
                    </p>
                  </TooltipContent>
                </Tooltip>
              )}
            </div>

            <div className="text-2xl leading-none font-semibold tracking-[-0.025em] text-foreground tabular-nums sm:text-[30px]">
              {item.value}
              {item.unit && (
                <span className="ml-0.5 text-[15px] font-medium tracking-normal text-muted-foreground">
                  {item.unit}
                </span>
              )}
            </div>

            <div className="text-xs text-muted-foreground">{item.footnote}</div>
          </Card>
        ))}
      </div>
    </section>
  )
}
