import { Card } from "@/components/ui/card"

export function DashboardSkeleton() {
  return (
    <div
      className="grid grid-cols-12 gap-4"
      aria-busy="true"
      aria-label="Loading dashboard data"
    >
      <Card className="col-span-12 gap-4 p-4 sm:p-5 min-[1101px]:col-span-7">
        <div className="space-y-2">
          <div className="h-4 w-32 rounded bg-muted" />
          <div className="h-3.5 w-60 rounded bg-muted/70" />
        </div>
        <div className="aspect-video w-full rounded-lg bg-muted" />
        <div className="grid grid-cols-2 gap-2 sm:grid-cols-4">
          {Array.from({ length: 4 }).map((_, i) => (
            <div key={i} className="h-14 rounded-lg border border-border bg-muted/40" />
          ))}
        </div>
      </Card>

      <div className="col-span-12 grid grid-cols-2 gap-3 sm:gap-4 min-[1101px]:col-span-5">
        {Array.from({ length: 6 }).map((_, i) => (
          <Card key={i} className="justify-between p-4 sm:p-5">
            <div className="h-3.5 w-24 rounded bg-muted/70" />
            <div className="h-8 w-20 rounded bg-muted" />
            <div className="h-3 w-32 rounded bg-muted/60" />
          </Card>
        ))}
      </div>

      <Card className="col-span-12 h-[320px] p-5 min-[1101px]:col-span-8">
        <div className="h-4 w-32 rounded bg-muted" />
      </Card>
      <Card className="col-span-12 h-[320px] p-5 min-[1101px]:col-span-4">
        <div className="h-4 w-36 rounded bg-muted" />
      </Card>
    </div>
  )
}
