import { Moon, Sun, Video } from "lucide-react"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import {
  Tooltip,
  TooltipContent,
  TooltipTrigger,
} from "@/components/ui/tooltip"
import type { DayMeta } from "@/types/day"

type HeaderBarProps = {
  meta?: DayMeta
  theme: "dark" | "light"
  onToggleTheme: () => void
}

const REPO_URL = "https://github.com/richielagito/seatwise"

function GitHubIcon({ className }: { className?: string }) {
  return (
    <svg
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="2"
      strokeLinecap="round"
      strokeLinejoin="round"
      className={className}
      aria-hidden="true"
    >
      <path d="M15 22v-4a4.8 4.8 0 0 0-1-3.5c3 0 6-2 6-5.5.08-1.25-.27-2.48-1-3.5.28-1.15.28-2.35 0-3.5 0 0-1 0-3 1.5-2.64-.5-5.36-.5-8 0C6 2 5 2 5 2c-.3 1.15-.3 2.35 0 3.5A5.4 5.4 0 0 0 4 9c0 3.5 3 5.5 6 5.5-.39.49-.68 1.05-.85 1.65-.17.6-.22 1.23-.15 1.85v4" />
      <path d="M9 18c-4.51 2-5-2-7-2" />
    </svg>
  )
}

export function HeaderBar({ meta, theme, onToggleTheme }: HeaderBarProps) {
  return (
    <header className="mb-6 flex min-h-16 flex-wrap items-center gap-x-3 gap-y-2 border-b border-border py-3">
      <div className="order-1 flex items-center gap-3">
        <div
          className="grid size-7 shrink-0 place-items-center rounded-md bg-primary text-primary-foreground"
          aria-hidden="true"
        >
          <Video className="size-4" strokeWidth={2} />
        </div>
        <h1 className="text-[15px] font-semibold tracking-[-0.01em] text-foreground">
          Seatwise
        </h1>
      </div>

      <div className="order-2 ml-auto flex items-center gap-2 sm:gap-3 min-[1240px]:order-3">
        <Button
          type="button"
          variant="outline"
          size="sm"
          onClick={onToggleTheme}
          aria-label="Toggle theme"
          className="h-9 rounded-lg border-border bg-transparent px-3 text-[13px] font-medium shadow-none hover:bg-muted sm:h-8"
        >
          {theme === "dark" ? (
            <Sun className="size-3.5" aria-hidden="true" />
          ) : (
            <Moon className="size-3.5" aria-hidden="true" />
          )}
          <span>Theme</span>
        </Button>

        <Button
          variant="outline"
          size="sm"
          asChild
          className="hidden h-8 rounded-lg border-border bg-transparent px-3 text-[13px] font-medium shadow-none hover:bg-muted sm:inline-flex"
        >
          <a
            href={REPO_URL}
            target="_blank"
            rel="noopener noreferrer"
            aria-label="GitHub repository"
          >
            <GitHubIcon className="size-3.5" />
            <span>GitHub</span>
          </a>
        </Button>
      </div>

      {meta && (
        <div className="order-3 flex w-full flex-wrap items-center gap-x-2.5 gap-y-2 min-[1240px]:order-2 min-[1240px]:w-auto">
          <Badge
            variant="outline"
            className="h-auto min-h-6 max-w-full shrink rounded-full border-border px-2.5 py-0.5 font-mono text-xs font-normal whitespace-normal text-muted-foreground sm:whitespace-nowrap"
          >
            {meta.camera} · {meta.date} · {meta.open}–{meta.close}
          </Badge>

          {meta.source.license.trim() !== "" &&
            (meta.source.url.trim() !== "" ? (
              meta.source.title.trim() !== "" ? (
                <Tooltip>
                  <TooltipTrigger asChild>
                    <a
                      href={meta.source.url}
                      target="_blank"
                      rel="noopener noreferrer"
                      className="hidden h-6 items-center rounded-full border border-border px-2 text-xs text-muted-foreground transition-colors hover:bg-muted hover:text-foreground sm:inline-flex"
                    >
                      Footage: {meta.source.license}
                    </a>
                  </TooltipTrigger>
                  <TooltipContent side="bottom">
                    <p>{meta.source.title}</p>
                  </TooltipContent>
                </Tooltip>
              ) : (
                <a
                  href={meta.source.url}
                  target="_blank"
                  rel="noopener noreferrer"
                  className="hidden h-6 items-center rounded-full border border-border px-2 text-xs text-muted-foreground transition-colors hover:bg-muted hover:text-foreground sm:inline-flex"
                >
                  Footage: {meta.source.license}
                </a>
              )
            ) : (
              <Badge
                variant="outline"
                className="hidden h-6 rounded-full border-border px-2 text-xs font-normal text-muted-foreground sm:inline-flex"
              >
                Footage: {meta.source.license}
              </Badge>
            ))}

          {meta.sample_day && (
            <Badge
              variant="outline"
              className="h-auto min-h-6 gap-1.5 rounded-full border-border px-2.5 py-0.5 text-xs font-normal whitespace-normal text-muted-foreground sm:whitespace-nowrap"
            >
              <span
                className="size-1.5 shrink-0 rounded-full bg-chart-1"
                aria-hidden="true"
              />
              Sample day · charts simulated from the demo clip
            </Badge>
          )}
        </div>
      )}
    </header>
  )
}
