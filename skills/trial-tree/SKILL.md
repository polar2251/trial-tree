---
name: trial-tree
description: >-
  Creates and maintains a local-first, token-efficient research experiment
  tracker (docs/OVERVIEW.md embedding docs/TREE.svg + docs/TRIALS.md +
  docs/tree.json with auto-archiving to docs/archive/T{N}.md and optional
  Obsidian TREE.canvas). Uses a zero-dependency Python layout engine for
  zoom-safe vector SVG trees, failure revisit triggers, queued candidate
  branches, and Mermaid/Canvas export. Use when the user asks to create/update
  a trial tree, track research experiments, or automatically whenever a project
  already contains docs/TRIALS.md and a meaningful experiment, failure, or
  design pivot finishes.
---

# Trial Tree — Research Experiment Tracker

Tracks research attempts, failures, discarded branches, and queued ideas across **local-first files** under `<project>/docs/` without visual clutter, zoom-out text loss, or agent context bloat.

- **Zero-Install Interactive + Zoom-Safe Visuals**: `trial_tree.py render` generates both `docs/TREE.svg` (embedded in `OVERVIEW.md` as `![Trial Tree](TREE.svg)` so text stays crisp at any zoom in Obsidian, GitHub & VS Code) and a standalone **`docs/TREE.html`** viewer (click any node to inspect `TRIALS.md` metrics & failure triggers in a side drawer, click Track headers to collapse/expand, filter by status, Light/Dark toggle — zero server or app install). Pass `--canvas` for an optional Obsidian `TREE.canvas`.
- **Language Adaptation**: Keep section headings in clean English; write prose, takeaways, and labels in the **user's conversation language** (e.g., Korean 개조식 if conversing in Korean, concise technical English if conversing in English).
- **Templates & Schema**: Read [references/templates.md](./references/templates.md) when initializing a new project.
- **Deterministic Engine**: Run [scripts/trial_tree.py](./scripts/trial-tree.py) (Python 3.9+ stdlib only) instead of hand-calculating diagram coordinates.

## 1. Activation & Hybrid Lifecycle
- **Initialize**: When requested (or starting a multi-stage research project), run:
  ```bash
  python <skill_dir>/scripts/trial_tree.py init <project>/docs --project "<Name>"
  ```
- **Auto-Update**: Once `<project>/docs/TRIALS.md` exists, automatically record every completed experiment, Kill-Test, failure, or pivot:
  1. Append a compact entry to `docs/TRIALS.md` (15–20 lines, 3-column mini metric table).
  2. Update `docs/tree.json` (add/promote node, branch failures to the right, keep unpicked candidates as `planned`).
  3. Regenerate & validate `docs/TREE.svg` (and optional `TREE.canvas` if present):
     ```bash
     python <skill_dir>/scripts/trial_tree.py render <project>/docs
     python <skill_dir>/scripts/trial_tree.py validate <project>/docs
     ```
  4. Refresh the 3-line status in `docs/OVERVIEW.md`.

## 2. Token-Saving Read Budget
1. **Overview First**: On session resume, read **only** `docs/OVERVIEW.md` (keep ≤ 100 lines).
2. **Partial Read on Log**: Read only the tail of `docs/TRIALS.md` when appending; jump directly to `### T{N}.{M}` or `docs/archive/T{N}.md` when revisiting a past failure.
3. **No Raw Dumps**: Never paste huge tables or raw JSON logs. Record 2–4 key numbers in a 3-column mini table plus relative file links.
4. **Auto-Archive at > 300 Lines**: Run `python <skill_dir>/scripts/trial_tree.py archive <project>/docs --phase T1` to move completed phases into `docs/archive/T1.md` and leave a 3-line summary + `[[archive/T1]]` link.

## 3. Core Tracking Rules
- **Failure Revisit Memory**: Every `FAIL` or `KILLED` path must include a `> [!warning]` callout classifying **Failure Type** (`Bug / Setup` vs `Hypothesis / Method`) and a 1-line **Revisit Trigger** (what change would make reviving this branch worthwhile).
- **Queued Candidate Branches (`planned`)**: Whenever multiple candidate next steps are proposed, never drop unpicked ones or merge them into one card — add each candidate as its own `planned` node in `tree.json` and list it under `## Planned` in `TRIALS.md`.
- **Clean Typography & Short Edge Labels**: Reserve backticks strictly for code identifiers, filenames, and CLI commands — never wrap plain numbers, model names, or metric names in backticks. Keep edge labels to 1–2 short words (`killed`, `fix`, `planned`, `폐기`, `수정`, `예정`) so labels stay crisp in Obsidian Canvas. Use Unicode (`R²`, `→`, `≤`, `Δ`) and bold at most 1–2 spots per line. No decorative emojis.
- **Non-Obsidian / Presentation Export**: Run `export-mermaid <project>/docs` for pure Markdown fallback, or `export-svg <project>/docs -o tree.svg` for publication-grade vector diagrams.
