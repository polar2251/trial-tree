<p align="center">
  <img src="assets/logo.svg" width="84" height="84" alt="Trial Tree logo" />
</p>

<h1 align="center">Trial Tree</h1>

<p align="center">
  <strong>Local-first, zoom-safe visual experiment tree for AI coding agents, Obsidian &amp; GitHub.</strong><br/>
  Track hypotheses, failures, revisit triggers, and queued branches without server setup or context bloat.
</p>

<p align="center">
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-2E5E4E.svg" alt="MIT License" /></a>
  <img src="https://img.shields.io/badge/python-3.9%2B%20stdlib%20only-3B5B78.svg" alt="Python 3.9+ stdlib only" />
  <img src="https://img.shields.io/badge/spec-JSON%20Canvas%201.0-5C6773.svg" alt="JSON Canvas 1.0 compliant" />
</p>

---

<p align="center">
  <img src="assets/hero-tree.svg" alt="Trial Tree rendered directly from examples/demo-ml-research/docs/TREE.canvas" width="100%" />
</p>
<p align="center">
  <em>Generated directly by <code>trial_tree.py export-svg</code> from <a href="examples/demo-ml-research/docs/TREE.canvas">examples/demo-ml-research/docs/TREE.canvas</a>.</em>
</p>

---

## Why Trial Tree?

Long-running research and ML iterations break down in two predictable ways: **failed attempts disappear** (so you repeat them weeks later, or discard an idea that only failed because of a bug), and **flat markdown logs grow to thousands of lines** (burning agent context tokens on every turn).

| Capability | Flat Markdown Log | W&B / MLflow | **Trial Tree** |
|---|---|---|---|
| Setup required | None | Server / account / SDK | **None (local files + Python stdlib)** |
| Visual branching (main spine vs. dead ends) | No | Run table only | **Obsidian JSON Canvas + SVG / Mermaid** |
| Failure Revisit Memory (`Bug` vs `Hypothesis`) | Manual | No | **Enforced per failed branch** |
| Queued candidate branches (never forgotten) | Often lost | No | **Explicit `planned` branch cards** |
| Agent token budget | Grows unbounded | External API | **`OVERVIEW.md ≤ 100L`, auto-archive `> 300L`** |

## Key Features

- **Standalone Interactive HTML Viewer (`docs/TREE.html`) + Zoom-Safe SVG (`docs/TREE.svg`)**: `trial_tree.py render` generates both a crisp `TREE.svg` embedded in `OVERVIEW.md` (zero zoom-out text loss in Obsidian, GitHub & VS Code) and a zero-dependency **`TREE.html`** interactive viewer — click any node to open its `TRIALS.md` metrics & failure triggers in a side drawer, click Track headers to collapse/expand, filter by `All / Main / Failures / Planned`, and toggle Light/Dark themes with no server or app install. Pass `--canvas` anytime for an optional Obsidian `TREE.canvas`.
- **Failure Revisit Memory**: Every `FAIL` or `KILLED` run records both a **Failure Type** (`Bug / Setup` vs. `Hypothesis / Method`) and a 1-line **Revisit Trigger** so dead ends caused by bugs or small data stay recoverable.
- **Token-Budgeted Auto-Archiving**: Agents read only `OVERVIEW.md` (≤ 100 lines) on session resume and tail-read `TRIALS.md`. When `TRIALS.md` exceeds 300 lines, `archive --phase T1` moves completed phases into `docs/archive/T1.md` and leaves a 3-line summary anchor.
- **Dual-Mode Export (Obsidian + Pure Markdown + SVG)**: Open `TREE.canvas` interactively in Obsidian, export a clean Mermaid diagram for GitHub PRs (`export-mermaid`), or render a publication-ready vector SVG (`export-svg`).
- **Multi-Language Adaptive**: Works out-of-the-box in English, Korean, Japanese, or any language your agent session uses.

---

## Install

Works with **Antigravity**, **Claude Code**, **OpenAI Codex CLI**, **Cursor**, and any agent supporting the `SKILL.md` standard.

### Antigravity / Universal CLI
```bash
git clone https://github.com/polar2251/trial-tree.git ~/.gemini/config/plugins/trial-tree
```

### Claude Code / Codex / Project-Local Skill
```bash
# Copy just the skill folder into your workspace or global skills directory
git clone --depth 1 https://github.com/polar2251/trial-tree.git /tmp/trial-tree
cp -r /tmp/trial-tree/skills/trial-tree .agents/skills/trial-tree
```

Once installed, ask your agent:
> *"Initialize a trial tree for this project and track our experiments."*

Once `docs/TRIALS.md` exists, the skill activates automatically whenever a meaningful experiment, failure, or design branch completes.

---

## CLI Reference (`skills/trial-tree/scripts/trial_tree.py`)

Zero third-party packages required (Python 3.9+ standard library only):

```bash
# 1. Scaffold docs/tree.json, TREE.svg, TREE.html, OVERVIEW.md, TRIALS.md (add --canvas for Obsidian Canvas)
python skills/trial-tree/scripts/trial_tree.py init ./docs --project "MyResearch"

# 2. Deterministically render TREE.svg + interactive TREE.html (+ TREE.canvas with --canvas)
python skills/trial-tree/scripts/trial_tree.py render ./docs

# 3. Validate tree.json edges, TREE.svg XML, overlaps, heading sync, and line budgets
python skills/trial-tree/scripts/trial_tree.py validate ./docs --strict

# 4. Archive a completed phase into docs/archive/T1.md
python skills/trial-tree/scripts/trial_tree.py archive ./docs --phase T1

# 5. Export standalone SVG or Mermaid fallback
python skills/trial-tree/scripts/trial_tree.py export-svg ./docs -o ./tree.svg
python skills/trial-tree/scripts/trial_tree.py export-mermaid ./docs -o ./TREE_MERMAID.md
```

---

## Generated Project Layout

```text
<your-project>/
├── .obsidian/app.json        # Optional fast-indexing config (ignores data/, outputs/, .venv/)
└── docs/
    ├── TREE.html             # Standalone interactive viewer (click drawer, Track collapse, filters, Light/Dark)
    ├── TREE.svg              # Zoom-safe vector tree embedded in OVERVIEW.md (auto-rendered from tree.json)
    ├── TREE.canvas           # Optional interactive Obsidian Canvas (--canvas)
    ├── tree.json             # Compact single source of truth for nodes, tracks & edges
    ├── OVERVIEW.md           # ≤ 100 lines: 3-line summary, active status, folded datasets & glossary
    ├── TRIALS.md             # ≤ 300 lines: scan-friendly metric tables + [!warning] failure triggers
    └── archive/
        └── T1.md             # Auto-archived completed tracks
```

Explore the complete working demo in [`examples/demo-ml-research/docs/`](examples/demo-ml-research/docs/).

---

## Development & Tests

```bash
python -m unittest discover -s tests -v
```

## License

[MIT](LICENSE) — © 2026 polar2251
