import { Fragment, useMemo } from "react"
import { Card } from "@/components/ui/card"
import { ScrollArea, ScrollBar } from "@/components/ui/scroll-area"
import { formatClockSeconds, parseClockSeconds } from "@/lib/clock"
import { heatColor } from "@/lib/format"
import type { TableOccupancy } from "@/types/day"

type OccupancyHeatmapCardProps = {
  tables: TableOccupancy[]
  open: string
  binMinutes: number
  seriesCount: number
}

const LEGEND_STEPS = [0, 0.25, 0.5, 0.75, 1] as const

export function OccupancyHeatmapCard({
  tables,
  open,
  binMinutes,
  seriesCount,
}: OccupancyHeatmapCardProps) {
  const numSlots = tables[0]?.bins.length ?? seriesCount
  const openSeconds = parseClockSeconds(open)

  const ticks = useMemo(() => {
    if (numSlots <= 0 || binMinutes <= 0) return []
    const slotsPerHour = Math.max(1, Math.round(60 / binMinutes))
    const result: { label: string; span: number }[] = []
    for (let slot = 0; slot < numSlots; slot += slotsPerHour) {
      const span = Math.min(slotsPerHour, numSlots - slot)
      const label = formatClockSeconds(openSeconds + slot * binMinutes * 60).slice(
        0,
        5
      )
      result.push({ label, span })
    }
    return result
  }, [numSlots, binMinutes, openSeconds])

  const minGridWidth = Math.max(720, 168 + numSlots * 12)

  return (
    <Card className="col-span-12 gap-0 p-4 sm:p-5">
      <div className="mb-4 flex flex-wrap items-start justify-between gap-3">
        <div>
          <h2 className="text-sm font-medium text-foreground">
            Table occupancy
          </h2>
          <p className="mt-0.5 text-[13px] text-muted-foreground">
            Share of each {binMinutes}-minute slot a table was taken
          </p>
        </div>

        <div
          className="flex items-center gap-1.5 text-xs text-muted-foreground"
          aria-label="Occupancy color scale from empty to full"
        >
          <span>Empty</span>
          {LEGEND_STEPS.map((step) => (
            <span
              key={step}
              className="inline-block h-2.5 w-3.5 rounded-[2px]"
              style={{ backgroundColor: heatColor(step) }}
              aria-hidden="true"
            />
          ))}
          <span>Full</span>
        </div>
      </div>

      {tables.length === 0 || numSlots === 0 ? (
        <div className="py-8 text-center text-[13px] text-muted-foreground">
          No table occupancy data recorded for this day.
        </div>
      ) : (
        <ScrollArea className="w-full">
          <div className="pb-2">
            <div
              className="grid items-center gap-[2px] tabular-nums"
              style={{
                gridTemplateColumns: `112px repeat(${numSlots}, minmax(10px, 1fr)) 52px`,
                minWidth: `${minGridWidth}px`,
              }}
            >
              <div className="sticky left-0 z-10 bg-card" aria-hidden="true" />
              {ticks.map((tick) => (
                <div
                  key={tick.label}
                  className="pb-1 text-[11px] text-muted-foreground"
                  style={{ gridColumn: `span ${tick.span}` }}
                >
                  {tick.label}
                </div>
              ))}
              <div className="pb-1 text-right text-[11px] text-muted-foreground">
                Used
              </div>

              {tables.map((table) => (
                <Fragment key={table.id}>
                  <div className="sticky left-0 z-10 truncate bg-card pr-2 text-xs text-muted-foreground">
                    <b className="mr-1 font-mono font-medium text-foreground">
                      {table.id}
                    </b>
                    {table.label}
                  </div>
                  {table.bins.map((fraction, idx) => {
                    const slotTime = formatClockSeconds(
                      openSeconds + idx * binMinutes * 60
                    ).slice(0, 5)
                    const pct = Math.round(fraction * 100)
                    return (
                      <div
                        key={idx}
                        className="h-[22px] rounded-[2px] transition-opacity hover:opacity-85"
                        style={{ backgroundColor: heatColor(fraction) }}
                        title={`${table.id} ${table.label} · ${slotTime} · ${pct}%`}
                        aria-label={`${table.id} ${table.label} at ${slotTime}: ${pct}% occupied`}
                      />
                    )
                  })}
                  <div className="text-right text-xs text-foreground tabular-nums">
                    {Math.round(table.utilization * 100)}%
                  </div>
                </Fragment>
              ))}
            </div>
          </div>
          <ScrollBar orientation="horizontal" />
        </ScrollArea>
      )}
    </Card>
  )
}
