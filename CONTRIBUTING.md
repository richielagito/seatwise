# Contributing to Seatwise

Contributions, bug reports, and documentation fixes are welcome.

## Prerequisites

- Python 3.11+
- [uv](https://docs.astral.sh/uv/)
- Node.js 22+ (for the `dashboard/` app)

## Local Setup

```bash
git clone https://github.com/richielagito/seatwise.git
cd seatwise
uv sync --frozen
```

To work on the interactive zone drawer (`seatwise draw-zones`), install the optional GUI extra:

```bash
uv sync --frozen --extra gui
```

To work on the dashboard:

```bash
cd dashboard
npm ci
```

## Running Checks

Before opening a pull request, make sure both Python and dashboard checks pass:

```bash
# Python lint and unit tests (no GPU or model weights required)
uv run ruff check
uv run pytest -q

# Dashboard lint, tests, and production build
cd dashboard
npm run lint
npm test
npm run build
```

## Project Guardrails

- **Permissive licenses only:** Seatwise is MIT-licensed. Do not introduce AGPL or other copyleft dependencies.
- **No facial recognition:** Customer merging uses body-appearance features only. Do not add face detection, face embeddings, or personally identifying storage.
- **Keep large binaries out of git:** Model weights (`weights/`), raw videos (`data/`), and run artifacts (`runs/`) are gitignored and fetched or generated locally.
- **Test pure logic with synthetic tracks:** Keep unit tests fast and deterministic without downloading weights in CI.
