# Project inventory

## Stylesheets

- `hrp/static/workbench/css/admin.css`
- `hrp/static/workbench/css/fonts.css`
- `hrp/static/workbench/css/tokens.css`
- `hrp/static/workbench/css/workbench.css`

## What the project already declares

- **107** custom properties declared
- **562** `var(--…)` references across the stylesheets
- **1** colours used often enough to count as part of the palette (≥ 3 uses)
- **25** distinct colours in total

## Where the design contradicts itself

- Colours reachable only as literals: **1** of 25
- Colours reachable through a token: **24** of 25

Every literal colour above is a place where the design system and the rendered page can drift apart.

## Tokens by role

- **text-muted** — `#F4F4F0` via `--hrp-admin-paper-subtle`
- **text** — `#1B1D1A` via `--hrp-admin-ink` (8 candidates: `--hrp-admin-ink`, `--hrp-admin-ink-muted`, `--palette-ink-900`, `--palette-ink-600`, `--palette-ink-400`, `--color-text`, `--color-text-muted`, `--color-text-disabled`)
- **accent** — `#1E3A5F` via `--hrp-admin-accent` (6 candidates: `--hrp-admin-accent`, `--hrp-admin-on-accent`, `--color-accent`, `--color-accent-hover`, `--color-accent-soft`, `--color-on-accent`)
- **danger** — `#9E2E24` via `--hrp-admin-danger` (3 candidates: `--hrp-admin-danger`, `--color-danger`, `--color-danger-soft`)
- **bg** — `#E9EBE6` via `--color-bg`
- **surface** — `#FDFDFB` via `--color-surface` (4 candidates: `--color-surface`, `--color-surface-subtle`, `--color-surface-hover`, `--color-surface-active`)
- **border** — `#D5D7D0` via `--color-border` (3 candidates: `--color-border`, `--color-border-strong`, `--color-border-focus`)
- **success** — `#3E6B4E` via `--color-success` (2 candidates: `--color-success`, `--color-success-soft`)

## Before changing anything

1. Read `DESIGN.md` and decide which of these values are **the brand** and which are **accidents**.
2. Freeze a baseline: `node scripts/design-audit.mjs --url <url> --out baseline` — the after-state has to be diffable against the before-state.
3. State the exact files you expect to modify. Deletions need explicit confirmation.

