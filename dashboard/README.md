# Seatwise Dashboard

Static Vite + React + TypeScript + Tailwind v4 + shadcn/ui dashboard that reads `public/data/day.json` produced by the Seatwise pipeline.

## Commands

```bash
npm ci
npm run dev      # local dev server
npm test         # Vitest unit tests (src/lib/clock.test.ts)
npm run lint     # Oxlint
npm run build    # TypeScript check + static production bundle in dist/
```

## Data

Place a Seatwise export at `public/data/day.json` (and optional annotated footage at the path referenced by `meta.video.src`). If `day.json` is missing or invalid, the page renders an error card with a retry action.
