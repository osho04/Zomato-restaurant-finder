---
name: "Table Finder"
description: "A dark, warm, appetite-forward design system for an AI-powered Bangalore restaurant recommender."
---

## Overview

Table Finder is an AI restaurant recommender for Bangalore. The visual language is dark, warm, and appetising—built like a modern editorial dining guide rather than a neon dashboard or glassmorphic template. Deep charcoal surfaces keep food-related copy and ratings effortless to scan, while a single tomato-red accent anchors primary actions and the top-ranked recommendation.

The interface pairs a fixed 360px preference sidebar on desktop with a spacious recommendation feed, collapsing into a filter bar and bottom drawer on 390px mobile viewports. Every surface relies on tonal stepping and crisp 1px borders rather than heavy drop shadows.

## Colors

The palette uses deep neutral charcoal surfaces (`#0F0F12` canvas, `#17171C` card surface, `#1F1F26` raised inset, `#2A2A33` border) to prevent halation and keep long-form dining notes legible. Tomato red (`#E23744`, hover `#F04D59`) is reserved for primary calls to action, the #1 Top Pick highlight, and active filter states. Rating tiers use semantic green (`#22C55E`), amber (`#F59E0B`), and red (`#EF4444`), with neutral muted grey (`#71717A`) for unrated "New" venues.

```yaml
colors:
  canvas: "#0F0F12"
  surface: "#17171C"
  surface-raised: "#1F1F26"
  border: "#2A2A33"
  on-surface: "#F4F4F5"
  on-surface-secondary: "#A1A1AA"
  on-surface-muted: "#71717A"
  accent: "#E23744"
  accent-hover: "#F04D59"
  accent-tint: "#410007"
  on-accent: "#0D0D0D"
  on-accent-tint: "#FFDAD8"
  rating-high: "#22C55E"
  rating-high-tint: "#0E2918"
  rating-mid: "#F59E0B"
  rating-mid-tint: "#2C1E05"
  rating-low: "#EF4444"
  rating-low-tint: "#331010"
  rating-new: "#71717A"
  info: "#60A5FA"
  info-tint: "#132136"
  warning: "#F59E0B"
  warning-tint: "#2C1E05"
  error: "#EF4444"
  error-tint: "#331010"
```

## Typography

**Inter** handles all UI, editorial headlines, and dining explanations for clean legibility at 13px–40px across desktop and mobile. **JetBrains Mono** is used solely for technical setup snippets such as the data build command. Numeric values (ratings, vote counts, and ₹ prices) use tabular numerals.

```yaml
typography:
  headline-lg:
    fontFamily: "Inter"
    fontSize: 40px
    fontWeight: 700
    lineHeight: 48px
    letterSpacing: -0.5px
  headline-lg-mobile:
    fontFamily: "Inter"
    fontSize: 28px
    fontWeight: 700
    lineHeight: 34px
    letterSpacing: -0.4px
  headline-md:
    fontFamily: "Inter"
    fontSize: 24px
    fontWeight: 600
    lineHeight: 32px
    letterSpacing: -0.25px
  headline-sm:
    fontFamily: "Inter"
    fontSize: 20px
    fontWeight: 600
    lineHeight: 28px
    letterSpacing: -0.2px
  body-lg:
    fontFamily: "Inter"
    fontSize: 16px
    fontWeight: 400
    lineHeight: 24px
  body-md:
    fontFamily: "Inter"
    fontSize: 15px
    fontWeight: 400
    lineHeight: 22px
  label-lg:
    fontFamily: "Inter"
    fontSize: 15px
    fontWeight: 600
    lineHeight: 20px
  label-md:
    fontFamily: "Inter"
    fontSize: 13px
    fontWeight: 500
    lineHeight: 18px
  label-sm:
    fontFamily: "Inter"
    fontSize: 12px
    fontWeight: 500
    lineHeight: 16px
  mono-sm:
    fontFamily: "JetBrains Mono"
    fontSize: 13px
    fontWeight: 400
    lineHeight: 20px
```

## Layout & Spacing

Desktop (1440px) uses a two-column shell: a fixed `360px` left sidebar for the preferences form and a fluid right-hand main column (padded generously on an 8px grid, max content width `840px` for comfortable reading). Mobile (`390px`) stacks into a single column with a sticky top bar and a "Filters" trigger that opens a bottom drawer. All spacing follows an 8px base unit with a 4px micro-step.

```yaml
spacing:
  gutter-xs: 4px
  gutter-sm: 8px
  gutter-md: 16px
  gutter-lg: 24px
  gutter-xl: 32px
  section: 48px
  page-margin: 24px
```

## Elevation & Depth

Hierarchy relies on tonal layering (`#0F0F12` canvas → `#17171C` card → `#1F1F26` raised explanation inset) paired with subtle 1px borders (`#2A2A33`). Avoid heavy drop shadows, neon glow blobs, and glassmorphic backdrop blurs. The #1 Top Pick card is distinguished by a 1px `#E23744` border and a subtle warm top-edge highlight rather than heavy glow effects. Interactive controls show a crisp 2px `#E23744` focus ring on keyboard focus.

## Shapes

Cards use generous `12px` to `16px` rounded corners (`16px` for primary restaurant cards and summary panels, `12px` for inner explanation insets, stat tiles, and form inputs). Chips, pills, rank badges, and segmented controls use `999px` pill geometry.

```yaml
rounded:
  sm: 8px
  DEFAULT: 12px
  md: 12px
  lg: 16px
  full: 999px
```

## Motion & Micro-interaction

Interactions are crisp and restrained. Hover and focus transitions complete within `120ms`, drawer entries decelerate smoothly over `220ms`, and skeleton shimmers pulse gently without distracting from content. Respect `prefers-reduced-motion`.

```yaml
motion:
  state-change:
    duration: 120ms
    delay: 0ms
    timingFunction: ease-out
  surface-enter:
    duration: 220ms
    delay: 0ms
    timingFunction: cubic-bezier(0.2, 0, 0, 1)
  surface-exit:
    duration: 150ms
    delay: 0ms
    timingFunction: cubic-bezier(0.3, 0, 1, 1)
```

## Voice & Content Strategy

Copy is warm, direct, and grounded in Bangalore's dining scene—no marketing buzzwords or Zomato brand marks. Headings and button labels use sentence case ("Get recommendations", "Include new / unrated places"). Explanations are concise 2–3 sentence notes connecting the diner's stated preferences (neighbourhood, budget, mood, cuisine) to specific details of the restaurant. Currency uses `₹` with Indian/standard comma grouping (`₹301–600`, `₹800 for two`).

## Components

Component implementations live as individual HTML sticker sheet files in
`components/`. Each file contains the canonical, styled HTML components with
`<!-- COMPONENT: name -->` comment markers. Read each file before use.

- **Banner** → `@components/banner.html` — `banner-info`, `banner-with-action`, `banner-dismissible`
- **Button** → `@components/button.html` — `button-primary`, `button-icon`, `button-with-icon`
- **Card** → `@components/card.html` — `card-elevated`, `card-action`, `card-interactive`, `card-interactive-2`
- **Chip** → `@components/chip.html` — `chip-action`, `chip-input`, `chip-with-icon`
- **Input Field** → `@components/input-field.html` — `input-field-text`, `input-field-icon`
- **Skeleton** → `@components/skeleton.html` — `skeleton-text`, `skeleton-card`
