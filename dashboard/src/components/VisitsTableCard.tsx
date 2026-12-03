import { useState } from "react"
import { ChevronLeft, ChevronRight } from "lucide-react"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Card } from "@/components/ui/card"
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table"
import { formatDuration } from "@/lib/format"
import type { Visit } from "@/types/day"

type VisitsTableCardProps = {
  visits: Visit[]
}

const PAGE_SIZE = 8

export function VisitsTableCard({ visits }: VisitsTableCardProps) {
  const [page, setPage] = useState(0)
  const totalPages = Math.max(1, Math.ceil(visits.length / PAGE_SIZE))
  const safePage = Math.min(page, totalPages - 1)
  const start = safePage * PAGE_SIZE
  const rows = visits.slice(start, start + PAGE_SIZE)

  return (
    <Card className="col-span-12 gap-0 p-4 sm:p-5">
      <div className="mb-4 flex items-start justify-between gap-3">
        <div>
          <h2 className="text-sm font-medium text-foreground">Visits</h2>
          <p className="mt-0.5 text-[13px] text-muted-foreground">
            One row per visit. Customer IDs are anonymous appearance matches,
            not identities.
          </p>
        </div>

        <Badge
          variant="outline"
          className="h-6 shrink-0 rounded-full border-border px-2 text-xs font-normal text-muted-foreground tabular-nums"
        >
          {visits.length} visits
        </Badge>
      </div>

      <Table className="text-[13px] tabular-nums">
        <TableHeader>
          <TableRow className="border-border hover:bg-transparent">
            <TableHead className="hidden h-9 px-2 text-muted-foreground sm:table-cell">
              Visit
            </TableHead>
            <TableHead className="h-9 px-2 text-muted-foreground">
              Customer
            </TableHead>
            <TableHead className="h-9 px-2 text-muted-foreground">
              Entered
            </TableHead>
            <TableHead className="hidden h-9 px-2 text-muted-foreground sm:table-cell">
              Left
            </TableHead>
            <TableHead className="h-9 px-2 text-right text-muted-foreground">
              Stayed
            </TableHead>
            <TableHead className="h-9 px-2 text-right text-muted-foreground">
              Seated
            </TableHead>
            <TableHead className="h-9 px-2 text-muted-foreground">
              Table
            </TableHead>
          </TableRow>
        </TableHeader>
        <TableBody>
          {rows.length === 0 ? (
            <TableRow className="border-0 hover:bg-transparent">
              <TableCell
                colSpan={7}
                className="py-8 text-center text-[13px] text-muted-foreground"
              >
                No visits recorded for this day.
              </TableCell>
            </TableRow>
          ) : (
            rows.map((visit) => (
              <TableRow
                key={visit.id}
                className="border-border last:border-b-0"
              >
                <TableCell className="hidden px-2 py-[9px] font-mono sm:table-cell">
                  {visit.id}
                </TableCell>
                <TableCell className="px-2 py-[9px]">
                  <span className="inline-block rounded bg-muted px-1.5 py-0.5 font-mono text-[11px] font-medium text-foreground">
                    {visit.customer}
                  </span>
                </TableCell>
                <TableCell className="px-2 py-[9px] font-mono">
                  {visit.enter}
                </TableCell>
                <TableCell className="hidden px-2 py-[9px] font-mono sm:table-cell">
                  {visit.exit}
                </TableCell>
                <TableCell className="px-2 py-[9px] text-right">
                  {formatDuration(visit.duration_s)}
                </TableCell>
                <TableCell className="px-2 py-[9px] text-right">
                  {visit.seated_s > 0 ? formatDuration(visit.seated_s) : "–"}
                </TableCell>
                <TableCell className="px-2 py-[9px] font-mono">
                  {visit.table ?? "–"}
                </TableCell>
              </TableRow>
            ))
          )}
        </TableBody>
      </Table>

      {visits.length > PAGE_SIZE && (
        <div className="mt-4 flex flex-wrap items-center justify-between gap-2 border-t border-border pt-3 text-xs text-muted-foreground">
          <span className="tabular-nums">
            Showing {start + 1}–{Math.min(start + PAGE_SIZE, visits.length)} of{" "}
            {visits.length}
          </span>
          <div className="flex items-center gap-2">
            <Button
              type="button"
              variant="outline"
              size="sm"
              disabled={safePage === 0}
              onClick={() => setPage((p) => Math.max(0, p - 1))}
              className="h-7 rounded-lg border-border bg-transparent px-2.5 text-xs shadow-none hover:bg-muted"
            >
              <ChevronLeft className="size-3.5" aria-hidden="true" />
              Previous
            </Button>
            <Button
              type="button"
              variant="outline"
              size="sm"
              disabled={safePage >= totalPages - 1}
              onClick={() => setPage((p) => Math.min(totalPages - 1, p + 1))}
              className="h-7 rounded-lg border-border bg-transparent px-2.5 text-xs shadow-none hover:bg-muted"
            >
              Next
              <ChevronRight className="size-3.5" aria-hidden="true" />
            </Button>
          </div>
        </div>
      )}
    </Card>
  )
}
