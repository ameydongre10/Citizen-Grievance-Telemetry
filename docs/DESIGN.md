# Design System (`DESIGN.md`)

## 1. Visual Philosophy

- **Feel**: Calm civic command centre. Flat, clear, high contrast, trustworthy, and fast to scan under stress.
- **Strictly forbidden**:
  - Gradients (background or text gradients)
  - Glassmorphism / backdrop blur effects
  - Emoji icons (use `lucide-react` SVG icons exclusively)
  - Raw hex values in component files (always use named Tailwind theme tokens)

## 2. Colour Tokens

All colours must be registered as named tokens in Tailwind CSS and referenced exclusively by token name in components.

### Core Surfaces & Text

| Token Name | Hex | Role |
|---|---|---|
| `navy` | `#0B1F33` | Headers, navigation bars, officer sidebar |
| `primary` | `#0F766E` | Primary actions, active accents |
| `primary-hover` | `#115E59` | Hover/active state for primary actions |
| `background` | `#F7F8FA` | App page canvas |
| `surface` | `#FFFFFF` | Cards, panels, tables, modals |
| `border` | `#E2E8F0` | Dividers, input borders, card outlines |
| `text` | `#0F172A` | Primary body and heading copy |
| `muted` | `#475569` | Secondary labels, captions, metadata |

### Status Colours (Status Indicators Only)

Always pair status colour with both a **text label** and a **Lucide icon** — never rely on colour alone.

| Token Name | Hex | Usage |
|---|---|---|
| `status-green` | `#15803D` | Healthy, verified closed, SLA `< 75%` |
| `status-amber` | `#B45309` | Pending verification, SLA `75%` to `< 100%` |
| `status-red` | `#B91C1C` | Breached/escalated (`>= 100%`), hotspot, error, rejected |
| `status-info` | `#1D4ED8` | Informational notices, submitted/assigned state |

## 3. Typography

- **Font stack**: `Inter`, with `Noto Sans Devanagari` fallback (and system sans-serif fallback).
- **Type scale (px)**: `14`, `16`, `20`, `24`, `32`.
- **Numeric alignment**: Use `tabular-nums` for SLA timers, percentages, ward scores, and table metrics.
- **Line wrapping**: Use `text-wrap: balance` on headings and `text-wrap: pretty` on short descriptions.

## 4. Layout, Spacing, Radius & Elevation

- **Spacing**: Strictly on a **4 px grid** (`4px`, `8px`, `12px`, `16px`, `20px`, `24px`, `32px`, `40px`, `48px`, `64px`).
- **Border radius**:
  - Standard controls (buttons, inputs, badges, tables): **`8px`**
  - Cards and modal containers: **`12px`**
- **Elevation**: At most **one soft shadow** (`0 1px 3px 0 rgb(15 23 42 / 0.08), 0 1px 2px -1px rgb(15 23 42 / 0.06)`), flat by default with `1px` `border` separation.
- **Touch targets**: Interactive controls (buttons, links, selects, icon buttons) must be **44 px or larger** in tap height/area (`min-h-[44px]`).

## 5. Responsive & Accessibility Targets

- **Citizen pages** (`/`, `/track/[token]`): Mobile-first starting from **360 px** viewport width.
- **Officer pages** (`/dashboard`, `/gov-bridge`): Desktop-first, cleanly usable on tablet (`>= 768 px`).
- **Contrast & A11y**: Meet **WCAG AA** contrast ratios across all text, borders, and focus states. Provide visible focus rings and semantic landmarks.

## 6. Component Inventory (Planned Across Phases)

- `Button`
- `Input`
- `Select`
- `Card`
- `StatusBadge`
- `SlaTimer`
- `Timeline`
- `Table`
- `Modal`
- `Toast`
- `EmptyState`
- `ErrorState`
- `Skeleton`
