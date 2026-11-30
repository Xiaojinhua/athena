---
name: frontend-design
description: >-
  Create distinctive, production-grade frontend interfaces with intentional
  aesthetic direction, crisp typographic hierarchy, and zero generic AI slop.
  Use when designing or refactoring UI components, layouts, and design tokens
  for the Athena Agent Platform.
---

# Frontend Design Aesthetics & Engineering Guidelines

## 1. Design Thinking (Commit Before Coding)

Before writing any UI component or page, establish and adhere to four explicit pillars:

1. **Purpose**: What operational problem does this surface solve, and who operates it? (For Athena: AI systems engineers orchestrating multi-tenant ReAct agents, failover model routing, prompt schemas, and trace observability.)
2. **Tone**: Commit to one cohesive aesthetic direction rather than generic SaaS defaults.
   - Athena Aesthetic: **Precision Observatory (Architectural Obsidian Dark)** — warm obsidian surfaces, `1px` architectural hairlines, dot-matrix/coordinate grids, gilded amber primary accents, and phosphorescent teal/cyan telemetry signals.
3. **Constraints**: Respect technical boundaries — React 19 / Next.js 15 / Tailwind CSS v4, offline-safe system + local typography stacks (never rely on external network font fetches during build), high WCAG contrast (`#09090B` ink on `#E5A93C` gold actions), and responsive desktop/tablet ergonomics.
4. **Differentiation**: Deliver memorable craft details — numbered engineering index tags (`01 // PROMPT`), `tabular-nums` telemetry readouts, vertical timeline ReAct execution trace inspectors, and tactile range faders.

---

## 2. Anti-AI-Slop Rules (Hard Prohibitions)

- **No generic purple/indigo-on-slate clichés**: Never use `indigo-*` + `bg-slate-900` defaults, glowing purple hero blobs, or cookie-cutter centered 3-card grids.
- **No unlayered mud**: Maintain clear surface depth between canvas (`#09090b`), recessed code/chat wells (`#060608`), primary panels (`#111114`), and elevated interactive controls (`#17171c`).
- **No inconsistent typography**: Separate display titles (`.font-display` serif contrast), geometric sans UI copy, and `.font-mono-tech` (`tabular-nums`) for IDs, model names, latencies, token counts, and numeric readouts.
- **No missing interaction states**: Every interactive element must define clear hover borders, `:focus-visible` amber focus rings, disabled states, and clean scrollbars.

---

## 3. Athena Design Tokens Reference

- **Surfaces**:
  - `--bg-canvas: #09090b`
  - `--bg-well: #060608`
  - `--bg-panel: #111114`
  - `--bg-elevated: #17171c`
- **Hairlines**:
  - `--border-hairline: rgba(255, 255, 255, 0.07)`
  - `--border-strong: rgba(255, 255, 255, 0.15)`
  - `--border-gold: rgba(229, 169, 60, 0.45)`
- **Signals & Accents**:
  - Primary Action Gold: `#e5a93c` (hover `#f2ba49`, ink `#09090b`)
  - Healthy / Active / Skill: `#2dd4bf` (phosphorescent teal)
  - Knowledge / RAG: `#38bdf8` (ice sky)
  - Caution / MCP / Unsaved: `#f59e0b` / `#e5a93c`
  - Error / Destructive: `#f43f5e`
