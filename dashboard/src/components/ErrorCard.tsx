import { AlertCircle, RotateCw } from "lucide-react"
import { Button } from "@/components/ui/button"
import { Card } from "@/components/ui/card"

type ErrorCardProps = {
  message: string
  onRetry: () => void
}

export function ErrorCard({ message, onRetry }: ErrorCardProps) {
  return (
    <Card
      role="alert"
      className="mx-auto my-12 max-w-lg gap-4 p-6"
    >
      <div className="flex items-start gap-3">
        <AlertCircle
          className="mt-0.5 size-5 shrink-0 text-muted-foreground"
          aria-hidden="true"
        />
        <div className="space-y-1.5">
          <h2 className="text-sm font-medium text-foreground">
            Could not load day data
          </h2>
          <p className="text-[13px] text-muted-foreground">{message}</p>
          <p className="text-xs text-muted-foreground">
            Check that{" "}
            <code className="rounded bg-muted px-1 py-0.5 font-mono text-[11px] text-foreground">
              public/data/day.json
            </code>{" "}
            exists, or run the Seatwise pipeline to export a day file.
          </p>
        </div>
      </div>

      <div>
        <Button
          type="button"
          variant="outline"
          size="sm"
          onClick={onRetry}
          className="h-8 rounded-lg border-border bg-transparent px-3 text-[13px] shadow-none hover:bg-muted"
        >
          <RotateCw className="size-3.5" aria-hidden="true" />
          Retry
        </Button>
      </div>
    </Card>
  )
}
