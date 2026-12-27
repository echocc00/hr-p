# Extracted design system

Source: `django` · Extracted: 2026-12-27 · 4 stylesheet(s)

> This is a **description of what the project already does**, written by reading its source.
> Nothing here is a recommendation. Decide what to keep before changing anything.

## Colour

Ink `#1B1D1A` on ground `#E9EBE6` measures **14.14:1** (clears WCAG AA).

| Colour | Uses | Source |
|---|---:|---|
| `#555B53` | 4 | token (`--hrp-admin-ink-muted`) |
| `#1E3A5F` | 4 | token (`--hrp-admin-accent`) |
| `#9E2E24` | 4 | token (`--hrp-admin-danger`) |
| `#FDFDFB` | 3 | literal |
| `#F4F4F0` | 3 | token (`--hrp-admin-paper-subtle`) |
| `#1B1D1A` | 3 | token (`--hrp-admin-ink`) |
| `#D5D7D0` | 3 | token (`--hrp-admin-rule`) |
| `#E2E9F0` | 3 | token (`--palette-blue-100`) |
| `#3E6B4E` | 3 | token (`--palette-green-700`) |
| `#E9EBE6` | 2 | token (`--palette-paper-200`) |
| `#A9ADA3` | 2 | token (`--palette-paper-400`) |
| `#152B47` | 2 | token (`--palette-blue-900`) |
| `#6B7068` | 1 | token (`--palette-ink-400`) |
| `#0E100E` | 1 | token (`--palette-night-950`) |
| `#1A1D1A` | 1 | token (`--palette-night-900`) |
| `#222622` | 1 | token (`--palette-night-800`) |

### Roles implied by token names

| Role | Value | Token |
|---|---|---|
| text-muted | `#F4F4F0` | `--hrp-admin-paper-subtle` |
| text | `#1B1D1A` | `--hrp-admin-ink` (+7) |
| accent | `#1E3A5F` | `--hrp-admin-accent` (+5) |
| danger | `#9E2E24` | `--hrp-admin-danger` (+2) |
| bg | `#E9EBE6` | `--color-bg` |
| surface | `#FDFDFB` | `--color-surface` (+3) |
| border | `#D5D7D0` | `--color-border` (+2) |
| success | `#3E6B4E` | `--color-success` (+1) |

## Type

| Family | Uses |
|---|---:|
| `var(--font-display)` | 7 |
| `var(--font-mono)` | 4 |
| `var(--hrp-admin-font-text)` | 3 |
| `"Public Sans"` | 3 |
| `var(--font-text)` | 3 |
| `"Newsreader"` | 2 |
| `"IBM Plex Mono"` | 2 |
| `var(--hrp-admin-font-display)` | 1 |

Font sizes in use: 

## Shape

Radii: `var(--radius-sm)`×6, `var(--radius-none)`×5, `var(--radius-pill)`×4, `var(--radius-md)`×1

Spacing values: `-1px`×1

Shadows: `inset 0 calc(var(--rule-strong-width) * -1) 0 var(--color-accent)`×1

