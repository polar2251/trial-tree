#!/usr/bin/env python3
"""Zero-dependency CLI engine for Trial Tree research experiment tracking.

Subcommands:
  init            Scaffold docs/tree.json, TREE.svg, OVERVIEW.md, TRIALS.md (+ optional --canvas)
  render          Deterministically render TREE.svg from tree.json (0 overlaps; + optional --canvas)
  validate        Verify tree.json/TREE.svg/TREE.canvas, edges, overlaps, headings, line budgets
  archive         Archive a completed phase from TRIALS.md to docs/archive/<phase>.md
  export-mermaid  Export a clean Mermaid flowchart from tree.json
  export-svg      Render tree.json (or TREE.canvas) to a custom standalone SVG path
"""

from __future__ import annotations

import argparse
import datetime as dt
import html
import json
import re
import sys
from pathlib import Path
from typing import Any

# Academic 5-color palette (never Orange + Navy; dual-encoded with geometric glyphs)
PALETTE: dict[str, dict[str, str]] = {
    "root": {
        "hex": "#5C6773",
        "fill": "#F4F6F8",
        "text": "#1E293B",
        "muted": "#374151",
        "badge": "ROOT",
        "glyph": "◎",
        "dash": "",
    },
    "pass": {
        "hex": "#2E5E4E",
        "fill": "#ECF5F1",
        "text": "#143026",
        "muted": "#22493B",
        "badge": "PASS",
        "glyph": "◆",
        "dash": "",
    },
    "partial": {
        "hex": "#3B5B78",
        "fill": "#EFF4F8",
        "text": "#1B3147",
        "muted": "#2B4661",
        "badge": "PARTIAL",
        "glyph": "◐",
        "dash": "",
    },
    "fail": {
        "hex": "#9E474E",
        "fill": "#FBF3F4",
        "text": "#592227",
        "muted": "#6E2E34",
        "badge": "FAIL",
        "glyph": "✕",
        "dash": "6 4",
    },
    "planned": {
        "hex": "#2B6E73",
        "fill": "#F0F8F8",
        "text": "#184144",
        "muted": "#1F5155",
        "badge": "PLANNED",
        "glyph": "◇",
        "dash": "5 4",
    },
}

EDGE_COLORS: dict[str, str] = {
    "main": "#2E5E4E",
    "partial": "#3B5B78",
    "fail": "#9E474E",
    "fix": "#3B5B78",
    "planned": "#2B6E73",
}

HEX_TO_STATUS: dict[str, str] = {v["hex"].upper(): k for k, v in PALETTE.items()}

# Visual hierarchy sizing: Main spine cards are wider/prominent; side fail/planned cards recede
CARD_MAIN_W = 380
CARD_SIDE_W = 315
CARD_MIN_H = 156
COL_GAP = 165
COL_STEP = CARD_MAIN_W + COL_GAP
ROW_GAP = 76
GROUP_PAD_X = 36
GROUP_PAD_TOP = 30
GROUP_PAD_BOTTOM = 30
GROUP_GAP = 128
DASH_MIN_H = 175
DASH_GAP = 64
GROUP_BORDER_HEX = "#CBD5E1"

OBSIDIAN_CSS_SNIPPET = """/* Trial Tree — Design-Craft Obsidian Canvas Styling (Light & Dark) */
.canvas-node-content {
  padding: 14px 18px !important;
  line-height: 1.52 !important;
  font-size: 13.5px !important;
  font-variant-numeric: tabular-nums !important;
}
.canvas-node-container {
  border-radius: 12px !important;
  transition: box-shadow 140ms ease !important;
}
.theme-light .canvas-node-container {
  box-shadow: 0 2px 10px rgba(15, 23, 42, 0.05) !important;
}
.theme-dark .canvas-node-container {
  box-shadow: 0 4px 16px rgba(0, 0, 0, 0.32) !important;
}
.canvas-node.is-focused .canvas-node-container {
  box-shadow: 0 6px 20px rgba(46, 94, 78, 0.16) !important;
}
.canvas-group-label {
  font-size: 12.5px !important;
  font-weight: 700 !important;
  letter-spacing: 0.03em !important;
  padding: 4px 12px !important;
  border-radius: 8px !important;
}
.theme-light .canvas-group-label {
  background-color: #F1F5F9 !important;
  color: #334155 !important;
  border: 1px solid #CBD5E1 !important;
}
.theme-dark .canvas-group-label {
  background-color: #1E293B !important;
  color: #E2E8F0 !important;
  border: 1px solid #475569 !important;
}
.canvas-path-label {
  font-size: 11.5px !important;
  font-weight: 600 !important;
  padding: 2px 9px !important;
  border-radius: 999px !important;
  font-variant-numeric: tabular-nums !important;
}
"""


def _today() -> str:
    return dt.date.today().isoformat()


def _read_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def _write_json(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )


def _display_width(text: str) -> float:
    """Approximate visual width in Latin character units (CJK ~ 1.85)."""
    width = 0.0
    for ch in text:
        code = ord(ch)
        if (
            0x1100 <= code <= 0x11FF
            or 0x2E80 <= code <= 0x9FFF
            or 0xAC00 <= code <= 0xD7AF
            or 0xF900 <= code <= 0xFAFF
            or 0xFF00 <= code <= 0xFFEF
        ):
            width += 1.85
        else:
            width += 1.0
    return width


def _wrap_text(text: str, max_units: float, max_lines: int = 3) -> list[str]:
    """Wrap mixed Latin/CJK text to fit within max_units per line without dropping tail words."""
    words = text.split()
    if not words or max_lines <= 0:
        return []
    lines: list[str] = []
    cur = ""
    for word in words:
        candidate = f"{cur} {word}".strip()
        if len(lines) < max_lines - 1:
            if _display_width(candidate) <= max_units or not cur:
                cur = candidate
            else:
                lines.append(cur)
                cur = word
        else:
            cur = candidate
    if cur:
        lines.append(cur)
    if lines and _display_width(lines[-1]) > max_units:
        trimmed = lines[-1]
        while trimmed and _display_width(trimmed + "…") > max_units:
            trimmed = trimmed[:-1]
        lines[-1] = trimmed.rstrip() + "…"
    return lines


def _assign_grid(nodes: list[dict[str, Any]]) -> dict[str, tuple[int, int]]:
    """Assign collision-free (row, col) positions to a list of nodes."""
    occupied: set[tuple[int, int]] = set()
    placed: dict[str, tuple[int, int]] = {}
    cur_row = -1
    for node in nodes:
        col = int(node.get("col", 0))
        if col < 0:
            col = 0
        if "row" in node and node["row"] is not None:
            row = int(node["row"])
        else:
            if col == 0 or cur_row < 0:
                row = cur_row + 1
            else:
                row = cur_row
        while (row, col) in occupied:
            row += 1
        occupied.add((row, col))
        placed[node["id"]] = (row, col)
        if row > cur_row:
            cur_row = row
    return placed


def _choose_edge_sides(
    src: dict[str, Any], dst: dict[str, Any]
) -> tuple[str, str]:
    sx, sy = src["x"], src["y"]
    dx, dy = dst["x"], dst["y"]
    if sy == dy:
        return ("right", "left") if dx >= sx else ("left", "right")
    if dy > sy:
        if dx == sx:
            return ("bottom", "top")
        return ("right", "top") if dx > sx else ("left", "top")
    if dx == sx:
        return ("top", "bottom")
    return ("right", "bottom") if dx > sx else ("left", "bottom")


def _card_width_for(node: dict[str, Any]) -> int:
    """Apply Squint Test hierarchy: main spine cards are prominent, fail/planned recede."""
    status = node.get("status", "partial")
    col = int(node.get("col", 0))
    if col == 0 and status in ("root", "pass", "partial"):
        return CARD_MAIN_W
    if status in ("fail", "planned"):
        return CARD_SIDE_W
    return CARD_MAIN_W


def _estimate_card_height(title: str, summary: str, card_w: int) -> int:
    """Estimate scrollbar-free Obsidian card height from wrapped Latin/CJK lines."""
    scale = card_w / float(CARD_MAIN_W)
    title_units = max(24.0, 34.0 * scale)
    sum_units = max(28.0, 40.0 * scale)
    title_lines = max(1, len(_wrap_text(title, max_units=title_units, max_lines=3)))
    summary_lines = max(1, len(_wrap_text(summary, max_units=sum_units, max_lines=5)))
    est = 36 + title_lines * 26 + 8 + summary_lines * 24 + 32 + 20
    return max(CARD_MIN_H, est)


def _estimate_banner_height(lines: list[str], banner_w: int) -> int:
    max_units = max(54.0, (banner_w - 48) / 8.2)
    total = 0
    for ln in lines:
        total += max(1, len(_wrap_text(ln, max_units=max_units, max_lines=3)))
    return max(DASH_MIN_H, 108 + total * 24)


def build_canvas(spec: dict[str, Any]) -> dict[str, Any]:
    """Compute a deterministic, zero-overlap Obsidian JSON Canvas from tree.json."""
    project = spec.get("project", "Research Project")
    dash = spec.get("dashboard", {})
    tracks = spec.get("tracks", [])
    raw_nodes = spec.get("nodes", [])
    raw_edges = spec.get("edges", [])

    track_order = [t["id"] for t in tracks]
    track_labels = {t["id"]: t["label"] for t in tracks}

    ungrouped = [n for n in raw_nodes if not n.get("track")]
    by_track: dict[str, list[dict[str, Any]]] = {tid: [] for tid in track_order}
    for n in raw_nodes:
        tid = n.get("track")
        if tid:
            if tid not in by_track:
                by_track[tid] = []
                track_order.append(tid)
                track_labels[tid] = tid
            by_track[tid].append(n)

    group_nodes: list[dict[str, Any]] = []
    text_nodes: list[dict[str, Any]] = []
    node_coords: dict[str, dict[str, Any]] = {}

    cursor_y = 0
    max_canvas_right = CARD_MAIN_W + GROUP_PAD_X

    def _emit_card(node: dict[str, Any], x: int, y: int, w: int, h: int) -> None:
        nonlocal max_canvas_right
        status = node.get("status", "partial")
        style = PALETTE.get(status, PALETTE["partial"])
        title = node["title"]
        summary = node.get("summary", "")
        heading = node.get("log_heading") or (
            "Planned" if status == "planned" else title
        )
        link_label = "→ planned" if status == "planned" else "→ log"
        # Dual encoding: geometric glyph + status color + border
        card_text = (
            f"**{style['glyph']} {title}**\n"
            f"{summary}\n\n"
            f"[[TRIALS#{heading}|{link_label}]]"
        )
        entry = {
            "id": node["id"],
            "type": "text",
            "x": x,
            "y": y,
            "width": w,
            "height": h,
            "color": style["hex"],
            "text": card_text,
        }
        text_nodes.append(entry)
        node_coords[node["id"]] = entry
        max_canvas_right = max(max_canvas_right, x + w + GROUP_PAD_X)

    def _layout_block(block_nodes: list[dict[str, Any]], base_y: int) -> tuple[int, int]:
        """Lay out a block of nodes with dynamic per-row heights. Returns (right_edge, total_height)."""
        grid = _assign_grid(block_nodes)
        row_heights: dict[int, int] = {}
        node_dims: dict[str, tuple[int, int]] = {}
        max_right = CARD_MAIN_W
        for node in block_nodes:
            r, c = grid[node["id"]]
            w = _card_width_for(node)
            h = _estimate_card_height(node["title"], node.get("summary", ""), w)
            node_dims[node["id"]] = (w, h)
            row_heights[r] = max(row_heights.get(r, CARD_MIN_H), h)
            max_right = max(max_right, c * COL_STEP + w)

        max_row = max(r for r, _ in grid.values())
        row_y: dict[int, int] = {}
        y_acc = base_y
        for r in range(max_row + 1):
            row_y[r] = y_acc
            y_acc += row_heights.get(r, CARD_MIN_H) + ROW_GAP

        for node in block_nodes:
            r, c = grid[node["id"]]
            w, h = node_dims[node["id"]]
            _emit_card(node, c * COL_STEP, row_y[r], w, h)

        total_h = (y_acc - ROW_GAP) - base_y
        return max_right, total_h

    # Place ungrouped (root) nodes
    if ungrouped:
        _, block_h = _layout_block(ungrouped, cursor_y)
        cursor_y += block_h + GROUP_GAP

    # Place each Track group + its cards
    for tid in track_order:
        tnodes = by_track.get(tid, [])
        if not tnodes:
            continue
        group_x = -GROUP_PAD_X
        group_y = cursor_y
        max_right, block_h = _layout_block(tnodes, group_y + GROUP_PAD_TOP)
        group_w = max_right + 2 * GROUP_PAD_X
        group_h = GROUP_PAD_TOP + block_h + GROUP_PAD_BOTTOM
        group_nodes.append(
            {
                "id": f"group_{tid}",
                "type": "group",
                "x": group_x,
                "y": group_y,
                "width": group_w,
                "height": group_h,
                "label": track_labels.get(tid, tid),
                "color": GROUP_BORDER_HEX,
            }
        )
        max_canvas_right = max(max_canvas_right, group_x + group_w)
        cursor_y = group_y + group_h + GROUP_GAP

    # Full-width Top Header Dashboard Banner (eliminates empty left-column void)
    best = dash.get("best", "TBD")
    bottleneck = dash.get("bottleneck", "None")
    next_step = dash.get("next", "TBD")
    banner_x = -GROUP_PAD_X
    banner_w = max(780, max_canvas_right - banner_x)
    banner_h = _estimate_banner_height([best, bottleneck, next_step], banner_w)
    banner_y = -(banner_h + DASH_GAP)
    dash_text = (
        f"**{project} · Trial Tree Dashboard**    "
        "[[OVERVIEW|Overview & Glossary]] · [[TRIALS|Full Trial Log]]\n\n"
        f"- **Best**: {best}\n"
        f"- **Bottleneck**: {bottleneck}\n"
        f"- **Queued**: {next_step}\n\n"
        "◆ Pass  ·  ◐ Partial  ·  ✕ Fail/Killed  ·  ◇ Planned  ·  ◎ Root"
    )
    dashboard_node = {
        "id": "dashboard",
        "type": "text",
        "x": banner_x,
        "y": banner_y,
        "width": banner_w,
        "height": banner_h,
        "color": PALETTE["pass"]["hex"],
        "text": dash_text,
    }

    # Build edges
    canvas_edges: list[dict[str, Any]] = []
    for idx, edge in enumerate(raw_edges, start=1):
        src_id = edge["from"]
        dst_id = edge["to"]
        if src_id not in node_coords or dst_id not in node_coords:
            continue
        from_side = edge.get("fromSide")
        to_side = edge.get("toSide")
        if not from_side or not to_side:
            from_side, to_side = _choose_edge_sides(
                node_coords[src_id], node_coords[dst_id]
            )
        kind = edge.get("kind", "main")
        e_obj: dict[str, Any] = {
            "id": f"e{idx:02d}",
            "fromNode": src_id,
            "fromSide": from_side,
            "toNode": dst_id,
            "toSide": to_side,
            "toEnd": "arrow",
            "color": EDGE_COLORS.get(kind, PALETTE["pass"]["hex"]),
        }
        if edge.get("label"):
            e_obj["label"] = edge["label"]
        canvas_edges.append(e_obj)

    # Groups MUST precede child text nodes so cards render on top in Obsidian
    return {"nodes": group_nodes + [dashboard_node] + text_nodes, "edges": canvas_edges}


def cmd_init(args: argparse.Namespace) -> int:
    docs_dir = Path(args.docs_dir).resolve()
    docs_dir.mkdir(parents=True, exist_ok=True)
    project = args.project
    today = _today()

    spec = {
        "project": project,
        "updated": today,
        "dashboard": {
            "best": "T0 Scope locked",
            "bottleneck": "Baseline not yet executed",
            "next": "T1.1 First Baseline",
        },
        "tracks": [{"id": "G1", "label": "Track 1 · Baseline"}],
        "nodes": [
            {
                "id": "T0",
                "track": None,
                "title": "T0 Scope & Kill Criteria",
                "summary": "Lock primary metrics, baselines, and failure thresholds",
                "status": "root",
                "col": 0,
                "log_heading": "T0 Scope & Kill Criteria",
            },
            {
                "id": "T1_1",
                "track": "G1",
                "title": "T1.1 Baseline Run",
                "summary": "First reproducible benchmark against Kill Criteria",
                "status": "planned",
                "col": 0,
                "log_heading": "Planned",
            },
        ],
        "edges": [
            {"from": "T0", "to": "T1_1", "kind": "planned"}
        ],
    }

    tree_json = docs_dir / "tree.json"
    if not tree_json.exists() or args.force:
        _write_json(tree_json, spec)

    canvas = build_canvas(_read_json(tree_json))
    _write_svg(canvas, docs_dir / "TREE.svg")
    if args.canvas:
        _write_json(docs_dir / "TREE.canvas", canvas)

    overview_path = docs_dir / "OVERVIEW.md"
    if not overview_path.exists() or args.force:
        canvas_link = " | **Canvas**: [[TREE.canvas|TREE.canvas]]" if args.canvas else ""
        overview_path.write_text(
            f"""---
project: {project}
status: active
updated: {today}
tags: [research, trial-tree, overview]
---

# {project} Overview

- **Trial Log**: [[TRIALS|TRIALS.md]]{canvas_link}

## 1. Research Overview
1. **Problem**: State the core limitation of existing approaches.
2. **Approach**: State the key mechanism or hypothesis being tested.
3. **Current Result**: Update once Track 1 completes.

## 2. Current Status & Next
> [!tip] Active Frontier ({today})
> - **Best Baseline**: T0 — scope and Kill Criteria locked.
> - **Bottleneck**: Baseline not yet executed.
> - **Next Branches**: T1.1.

## 3. Experiment Trial Tree

![Trial Tree](TREE.svg)

## 4. Core Concepts
- Add 3–5 concise bullets describing the shared representation, setup, or evaluation protocol.

> [!info]- Datasets & Benchmarks
> | Dataset | Domain | Size | Key Inputs | Target |
> |---|---|---|---|---|
> | **Dataset A** | TBD | TBD | TBD | TBD |

> [!note]- Glossary of Abbreviations
> | Term (Full Name) | Meaning |
> |---|---|
> | **TBD** (To Be Defined) | Add project-specific terms here |
""",
            encoding="utf-8",
        )

    trials_path = docs_dir / "TRIALS.md"
    if not trials_path.exists() or args.force:
        trials_path.write_text(
            f"""---
project: {project}
updated: {today}
tags: [research, trial-log]
---

# {project} Trial Log

- **Overview**: [[OVERVIEW|OVERVIEW.md]] | **Canvas**: [[TREE.canvas|TREE.canvas]]
- **Quick Jump**: [[#T0. Scope & Kill Criteria|T0]] · [[#Planned|Planned]]
- **Policy**: Judge every run against pre-locked Kill Criteria; record Failure Type and Revisit Trigger for every failed or discarded branch.

---

## T0. Scope & Kill Criteria

### T0 Scope & Kill Criteria
- **Verdict**: PASS | **Files**: [[OVERVIEW|OVERVIEW.md]]
- **Change**: Locked primary evaluation metrics, baselines, and Kill Criteria before running experiments.
- **Takeaway**: Ready to execute Track 1 baseline.

---

## Planned
- **T1.1 Baseline Run**: Execute the first reproducible benchmark against Kill Criteria.
""",
            encoding="utf-8",
        )

    if args.obsidian_config:
        vault_root = docs_dir.parent
        obs_dir = vault_root / ".obsidian"
        obs_dir.mkdir(parents=True, exist_ok=True)
        app_json = obs_dir / "app.json"
        if not app_json.exists() or args.force:
            _write_json(
                app_json,
                {
                    "foldHeading": True,
                    "foldIndent": True,
                    "readableLineLength": True,
                    "newLinkFormat": "shortest",
                    "useMarkdownLinks": False,
                    "userIgnoreFilters": [
                        "data/",
                        "outputs/",
                        "**/__pycache__/",
                        "**/.venv/",
                        "**/node_modules/",
                    ],
                },
            )
        snippets_dir = obs_dir / "snippets"
        snippets_dir.mkdir(parents=True, exist_ok=True)
        (snippets_dir / "trial-tree.css").write_text(
            OBSIDIAN_CSS_SNIPPET, encoding="utf-8"
        )
        appearance_path = obs_dir / "appearance.json"
        appearance = _read_json(appearance_path) if appearance_path.exists() else {}
        enabled = list(appearance.get("enabledCssSnippets", []))
        if "trial-tree" not in enabled:
            enabled.append("trial-tree")
        appearance["enabledCssSnippets"] = enabled
        _write_json(appearance_path, appearance)

    print(f"Initialized Trial Tree in {docs_dir}")
    return 0


def cmd_render(args: argparse.Namespace) -> int:
    docs_dir = Path(args.docs_dir).resolve()
    tree_json = docs_dir / "tree.json"
    if not tree_json.exists():
        print(f"ERROR: {tree_json} not found.", file=sys.stderr)
        return 1
    spec = _read_json(tree_json)
    canvas = build_canvas(spec)
    svg_path = docs_dir / "TREE.svg"
    vb_w, vb_h = _write_svg(canvas, svg_path)
    text_count = sum(1 for n in canvas["nodes"] if n.get("type") == "text")
    msg = f"Rendered {svg_path} ({vb_w}x{vb_h}, {text_count} cards, {len(canvas['edges'])} edges)"
    if args.canvas or (docs_dir / "TREE.canvas").exists():
        canvas_path = docs_dir / "TREE.canvas"
        _write_json(canvas_path, canvas)
        msg += f" + {canvas_path.name}"
    print(msg)
    return 0


def cmd_validate(args: argparse.Namespace) -> int:
    docs_dir = Path(args.docs_dir).resolve()
    tree_json = docs_dir / "tree.json"
    svg_path = docs_dir / "TREE.svg"
    canvas_path = docs_dir / "TREE.canvas"
    trials_path = docs_dir / "TRIALS.md"
    overview_path = docs_dir / "OVERVIEW.md"

    errors: list[str] = []
    warnings: list[str] = []

    canvas: dict[str, Any] = {"nodes": [], "edges": []}
    if canvas_path.exists():
        try:
            canvas = _read_json(canvas_path)
        except json.JSONDecodeError as exc:
            errors.append(f"Invalid JSON in TREE.canvas: {exc}")
    elif tree_json.exists():
        try:
            canvas = build_canvas(_read_json(tree_json))
        except json.JSONDecodeError as exc:
            errors.append(f"Invalid JSON in tree.json: {exc}")
    else:
        errors.append(f"Missing {tree_json} and {canvas_path}")

    if not svg_path.exists() and not canvas_path.exists():
        errors.append(f"Missing {svg_path} (run `render`)")

    nodes = canvas.get("nodes", [])
    edges = canvas.get("edges", [])
    node_map = {n["id"]: n for n in nodes if "id" in n}

    # Check edges
    for e in edges:
        if e.get("fromNode") not in node_map or e.get("toNode") not in node_map:
            errors.append(
                f"Broken edge {e.get('id')}: {e.get('fromNode')} -> {e.get('toNode')}"
            )

    # Check AABB overlaps among non-group nodes
    cards = [n for n in nodes if n.get("type") != "group"]
    for i in range(len(cards)):
        a = cards[i]
        for j in range(i + 1, len(cards)):
            b = cards[j]
            if (
                a["x"] < b["x"] + b["width"]
                and a["x"] + a["width"] > b["x"]
                and a["y"] < b["y"] + b["height"]
                and a["y"] + a["height"] > b["y"]
            ):
                errors.append(f"Overlapping cards: {a['id']} <-> {b['id']}")

    # Check wikilinks against TRIALS.md headings
    headings: set[str] = set()
    if trials_path.exists():
        trial_lines = trials_path.read_text(encoding="utf-8").splitlines()
        for line in trial_lines:
            m = re.match(r"^#{2,3}\s+(.+)$", line)
            if m:
                headings.add(m.group(1).strip())
        if len(trial_lines) > args.max_trials_lines:
            warnings.append(
                f"TRIALS.md has {len(trial_lines)} lines (> {args.max_trials_lines}; consider running `archive`)."
            )
    else:
        errors.append(f"Missing {trials_path}")

    link_re = re.compile(r"\[\[TRIALS#([^|\]]+)")
    if trials_path.exists():
        for card in cards:
            for match in link_re.finditer(card.get("text", "")):
                target = match.group(1).strip()
                if target not in headings:
                    errors.append(
                        f"Broken wikilink in card '{card['id']}': [[TRIALS#{target}]] not found in TRIALS.md"
                    )

    if overview_path.exists():
        ov_lines = overview_path.read_text(encoding="utf-8").splitlines()
        if len(ov_lines) > args.max_overview_lines:
            warnings.append(
                f"OVERVIEW.md has {len(ov_lines)} lines (> {args.max_overview_lines})."
            )
    else:
        errors.append(f"Missing {overview_path}")

    for w in warnings:
        print(f"WARN: {w}")
    for err in errors:
        print(f"ERROR: {err}", file=sys.stderr)

    if errors or (args.strict and warnings):
        return 1
    print(
        f"OK: {len(nodes)} nodes ({len(cards)} cards), {len(edges)} edges, 0 overlaps, 0 broken links."
    )
    return 0


def cmd_archive(args: argparse.Namespace) -> int:
    docs_dir = Path(args.docs_dir).resolve()
    trials_path = docs_dir / "TRIALS.md"
    if not trials_path.exists():
        print(f"ERROR: {trials_path} not found.", file=sys.stderr)
        return 1

    phase = args.phase.strip()
    if not re.fullmatch(r"[A-Za-z0-9_-]+", phase):
        print(
            f"ERROR: Invalid phase '{phase}'. Use only letters, digits, '_' or '-'.",
            file=sys.stderr,
        )
        return 1

    archive_dir = docs_dir / "archive"
    archive_file = archive_dir / f"{phase}.md"
    if archive_file.exists():
        print(
            f"ERROR: Archive already exists at {archive_file}. Refusing to overwrite.",
            file=sys.stderr,
        )
        return 1

    content = trials_path.read_text(encoding="utf-8")
    pattern = re.compile(
        rf"(^##\s+{re.escape(phase)}\b[^\n]*\n.*?)(?=^##\s+|\Z)",
        flags=re.MULTILINE | re.DOTALL,
    )
    match = pattern.search(content)
    if not match:
        print(f"ERROR: Phase section '## {phase}' not found in TRIALS.md.", file=sys.stderr)
        return 1

    section = match.group(1).strip()
    first_line = section.splitlines()[0]
    if "Archived →" in first_line:
        print(
            f"ERROR: Phase '{phase}' is already archived in TRIALS.md.",
            file=sys.stderr,
        )
        return 1
    phase_title = re.sub(r"^##\s+", "", first_line).strip()

    # Extract concise summary bullets from trial headings inside the archived phase
    sub_headings = re.findall(r"^###\s+(.+)$", section, flags=re.MULTILINE)
    summary_items = ", ".join(sub_headings[:5]) if sub_headings else phase_title

    archive_dir.mkdir(parents=True, exist_ok=True)
    archive_file.write_text(
        f"""---
archived: {_today()}
phase: {phase}
tags: [research, trial-archive]
---

# Archive — {phase_title}

- **Active Log**: [[../TRIALS|TRIALS.md]] | **Overview**: [[../OVERVIEW|OVERVIEW.md]]

---

{section}
""",
        encoding="utf-8",
    )

    anchor = (
        f"## {phase_title} · Archived → [[archive/{phase}|{phase}.md]]\n"
        f"- **Archived Trials**: {summary_items}.\n"
        f"- **Details & Failure Triggers**: Open [[archive/{phase}|{phase}.md]].\n\n"
    )
    new_content = content[: match.start()] + anchor + content[match.end() :]
    trials_path.write_text(new_content.rstrip() + "\n", encoding="utf-8")
    print(f"Archived '{phase_title}' -> {archive_file}")
    return 0


def cmd_export_mermaid(args: argparse.Namespace) -> int:
    docs_dir = Path(args.docs_dir).resolve()
    tree_json = docs_dir / "tree.json"
    if not tree_json.exists():
        print(f"ERROR: {tree_json} not found.", file=sys.stderr)
        return 1
    spec = _read_json(tree_json)

    lines: list[str] = ["```mermaid", "flowchart TD"]
    tracks = spec.get("tracks", [])
    nodes = spec.get("nodes", [])
    edges = spec.get("edges", [])

    def _fmt_node(n: dict[str, Any], indent: str = "    ") -> str:
        title = n["title"].replace('"', "'")
        summary = n.get("summary", "").replace('"', "'")
        return f'{indent}{n["id"]}("{title}\\n{summary}")'

    for n in nodes:
        if not n.get("track"):
            lines.append(_fmt_node(n))

    for t in tracks:
        tnodes = [n for n in nodes if n.get("track") == t["id"]]
        if not tnodes:
            continue
        label = t["label"].replace('"', "'")
        lines.append(f'    subgraph {t["id"]} ["{label}"]')
        lines.append("        direction TB")
        for n in tnodes:
            lines.append(_fmt_node(n, "        "))
        lines.append("    end")

    for e in edges:
        kind = e.get("kind", "main")
        lbl = e.get("label", "")
        if kind == "main":
            arrow = f"== {lbl} ==>" if lbl else "==>"
        elif kind in ("fail", "fix", "planned"):
            arrow = f"-. {lbl} .->" if lbl else "-.->"
        else:
            arrow = f"-- {lbl} -->" if lbl else "-->"
        lines.append(f"    {e['from']} {arrow} {e['to']}")

    lines.extend(
        [
            "    classDef root fill:#F1F3F5,stroke:#5C6773,stroke-width:2px,color:#242B33",
            "    classDef pass fill:#EAF4F0,stroke:#2E5E4E,stroke-width:2px,color:#18332A",
            "    classDef partial fill:#EDF2F7,stroke:#3B5B78,stroke-width:1.5px,color:#1E3346",
            "    classDef fail fill:#F9ECEE,stroke:#7C3238,stroke-width:1.5px,stroke-dasharray:5 4,color:#4D1D21",
            "    classDef planned fill:#EBF5F6,stroke:#2B6E73,stroke-width:1.5px,stroke-dasharray:4 3,color:#183D40",
        ]
    )
    by_status: dict[str, list[str]] = {}
    for n in nodes:
        st = n.get("status", "partial")
        by_status.setdefault(st, []).append(n["id"])
    for st, ids in by_status.items():
        if st in PALETTE:
            lines.append(f"    class {','.join(ids)} {st}")
    for t in tracks:
        lines.append(
            f"    style {t['id']} fill:#FAFBFC,stroke:#DCE2E8,color:#4A5568"
        )
    lines.append("```")

    output = "\n".join(lines) + "\n"
    if args.output:
        Path(args.output).write_text(output, encoding="utf-8")
        print(f"Exported Mermaid -> {args.output}")
    else:
        print(output)
    return 0


def _anchor_point(node: dict[str, Any], side: str) -> tuple[float, float]:
    x, y, w, h = node["x"], node["y"], node["width"], node["height"]
    if side == "top":
        return (x + w / 2.0, float(y))
    if side == "bottom":
        return (x + w / 2.0, float(y + h))
    if side == "left":
        return (float(x), y + h / 2.0)
    return (float(x + w), y + h / 2.0)


def _bezier_path(
    x1: float, y1: float, s1: str, x2: float, y2: float, s2: str
) -> tuple[str, tuple[float, float]]:
    dist = max(45.0, min(110.0, ((x2 - x1) ** 2 + (y2 - y1) ** 2) ** 0.5 * 0.4))
    deltas = {
        "top": (0.0, -dist),
        "bottom": (0.0, dist),
        "left": (-dist, 0.0),
        "right": (dist, 0.0),
    }
    dx1, dy1 = deltas.get(s1, (0.0, dist))
    dx2, dy2 = deltas.get(s2, (0.0, -dist))
    cx1, cy1 = x1 + dx1, y1 + dy1
    cx2, cy2 = x2 + dx2, y2 + dy2
    path = f"M {x1:.1f} {y1:.1f} C {cx1:.1f} {cy1:.1f}, {cx2:.1f} {cy2:.1f}, {x2:.1f} {y2:.1f}"
    # Cubic Bezier midpoint at t=0.5
    mx = 0.125 * (x1 + 3 * cx1 + 3 * cx2 + x2)
    my = 0.125 * (y1 + 3 * cy1 + 3 * cy2 + y2)
    return path, (mx, my)


def _parse_card_text(text: str) -> tuple[str, list[str], str]:
    raw_lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    title = ""
    body: list[str] = []
    footer = ""
    for ln in raw_lines:
        if ln.startswith("[[") and ln.endswith("]]"):
            m = re.match(r"\[\[([^|\]]+)(?:\|([^\]]+))?\]\]", ln)
            if m:
                footer = f"↗ {m.group(1).replace('#', ' · ')}"
            continue
        if ln == "---":
            continue
        if not title and ln.startswith("#"):
            title = re.sub(r"^#+\s*", "", ln)
            continue
        cleaned = re.sub(r"\[\[([^|\]]+)\|([^\]]+)\]\]", r"\2", ln)
        cleaned = re.sub(r"\[\[([^\]]+)\]\]", r"\1", cleaned)
        cleaned = cleaned.replace("**", "")
        body.append(cleaned)
    if not title and body:
        title = body.pop(0)
    return title, body, footer


def _write_svg(canvas: dict[str, Any], out_path: Path) -> tuple[int, int]:
    nodes = canvas.get("nodes", [])
    edges = canvas.get("edges", [])
    if not nodes:
        raise ValueError("Canvas has no nodes to render.")

    pad = 44
    min_x = min(n["x"] for n in nodes) - pad
    min_y = min(n["y"] for n in nodes) - pad
    max_x = max(n["x"] + n["width"] for n in nodes) + pad
    max_y = max(n["y"] + n["height"] for n in nodes) + pad
    vb_w = max_x - min_x
    vb_h = max_y - min_y

    node_map = {n["id"]: n for n in nodes}
    svg: list[str] = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="{min_x} {min_y} {vb_w} {vb_h}" '
        f'width="{vb_w}" height="{vb_h}" role="img" aria-label="Trial Tree Diagram">',
        "  <defs>",
        "    <style>",
        "      .font { font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Inter, Roboto, sans-serif; font-variant-numeric: tabular-nums; }",
        "      .group-label { font-size: 13px; font-weight: 700; fill: #4A5568; letter-spacing: 0.02em; }",
        "      .card-title { font-size: 14px; font-weight: 700; }",
        "      .card-body { font-size: 12.5px; }",
        "      .card-footer { font-size: 10.5px; font-weight: 600; opacity: 0.72; }",
        "      .dash-title { font-size: 15px; font-weight: 700; fill: #18332A; }",
        "      .dash-body { font-size: 12px; fill: #2D3748; }",
        "      .badge { font-size: 10px; font-weight: 700; letter-spacing: 0.04em; }",
        "      .edge-lbl { font-size: 11px; font-weight: 600; }",
        "    </style>",
    ]
    def _safe_hex(raw: Any, default: str = "#2E5E4E") -> str:
        val = str(raw or "").strip().upper()
        return val if re.fullmatch(r"#[0-9A-F]{6}", val) else default

    # Arrowhead markers per unique edge color
    marker_colors = sorted(
        {_safe_hex(e.get("color")) for e in edges}
        | {v["hex"].upper() for v in PALETTE.values()}
    )
    for col in marker_colors:
        mid = f"arr_{col.lstrip('#')}"
        svg.append(
            f'    <marker id="{mid}" viewBox="0 0 10 10" refX="8.5" refY="5" '
            f'markerWidth="7" markerHeight="7" orient="auto-start-reverse">'
            f'<path d="M 0 1.5 L 9 5 L 0 8.5 z" fill="{col}"/></marker>'
        )
    svg.append("  </defs>")
    svg.append(
        f'  <rect x="{min_x}" y="{min_y}" width="{vb_w}" height="{vb_h}" rx="18" fill="#FFFFFF"/>'
    )

    # 1. Track Groups (floating pill header above group box, matching Obsidian)
    for n in nodes:
        if n.get("type") != "group":
            continue
        lbl = html.escape(n.get("label", ""))
        pill_w = max(120, int(_display_width(n.get("label", "")) * 8.2 + 28))
        svg.append(
            f'  <rect x="{n["x"]}" y="{n["y"]}" width="{n["width"]}" height="{n["height"]}" '
            f'rx="14" fill="#F8FAFC" stroke="#CBD5E1" stroke-width="1.5"/>'
        )
        svg.append(
            f'  <rect x="{n["x"]}" y="{n["y"] - 30}" width="{pill_w}" height="24" '
            f'rx="8" fill="#F1F5F9" stroke="#CBD5E1" stroke-width="1.2"/>'
        )
        svg.append(
            f'  <text x="{n["x"] + 14}" y="{n["y"] - 13}" class="font group-label">{lbl}</text>'
        )

    # 2. Edges
    for e in edges:
        src = node_map.get(e.get("fromNode"))
        dst = node_map.get(e.get("toNode"))
        if not src or not dst:
            continue
        s1 = e.get("fromSide", "bottom")
        s2 = e.get("toSide", "top")
        x1, y1 = _anchor_point(src, s1)
        x2, y2 = _anchor_point(dst, s2)
        path_d, (mx, my) = _bezier_path(x1, y1, s1, x2, y2, s2)
        col = _safe_hex(e.get("color"))
        mid = f"arr_{col.lstrip('#')}"
        is_dashed = col in (
            PALETTE["fail"]["hex"].upper(),
            PALETTE["planned"]["hex"].upper(),
        )
        stroke_w = "2.5" if col == PALETTE["pass"]["hex"].upper() else "1.8"
        dash_attr = ' stroke-dasharray="6 4"' if is_dashed else ""
        svg.append(
            f'  <path d="{path_d}" fill="none" stroke="{col}" stroke-width="{stroke_w}"'
            f'{dash_attr} marker-end="url(#{mid})"/>'
        )
        lbl = e.get("label", "").strip()
        if lbl:
            esc_lbl = html.escape(lbl)
            pill_w = max(44, int(_display_width(lbl) * 7.5 + 16))
            svg.append(
                f'  <rect x="{mx - pill_w / 2:.1f}" y="{my - 10:.1f}" width="{pill_w}" '
                f'height="20" rx="10" fill="#FFFFFF" stroke="{col}" stroke-width="1"/>'
            )
            svg.append(
                f'  <text x="{mx:.1f}" y="{my + 4:.1f}" text-anchor="middle" '
                f'class="font edge-lbl" fill="{col}">{esc_lbl}</text>'
            )

    # 3. Cards
    for n in nodes:
        if n.get("type") == "group":
            continue
        x, y, w, h = n["x"], n["y"], n["width"], n["height"]
        col = n.get("color", "#3B5B78").upper()
        status = HEX_TO_STATUS.get(col, "partial")
        style = PALETTE[status]
        title, body_lines, footer = _parse_card_text(n.get("text", ""))

        if n["id"] == "dashboard":
            # Clean top banner without anti-pattern one-sided accent bar
            svg.append(
                f'  <rect x="{x}" y="{y}" width="{w}" height="{h}" rx="14" '
                f'fill="#F8FAF9" stroke="#2E5E4E" stroke-width="1.8"/>'
            )
            dash_head = title.split("Overview")[0].strip()
            svg.append(
                f'  <text x="{x + 22}" y="{y + 32}" class="font dash-title">{html.escape(dash_head)}</text>'
            )
            # Inline legend pills top-right of banner
            lx = x + w - 318
            ly = y + 27
            for st_key in ("pass", "partial", "fail", "planned"):
                st = PALETTE[st_key]
                pw = 68 if st_key != "planned" else 76
                svg.append(
                    f'  <rect x="{lx}" y="{ly - 13}" width="{pw}" height="20" rx="10" '
                    f'fill="{st["fill"]}" stroke="{st["hex"]}" stroke-width="1"/>'
                )
                svg.append(
                    f'  <text x="{lx + pw / 2:.1f}" y="{ly + 1}" text-anchor="middle" '
                    f'class="font badge" fill="{st["text"]}">{st["badge"]}</text>'
                )
                lx += pw + 8
            cy = y + 60
            max_u = max(60.0, (w - 48) / 7.2)
            for bl in body_lines:
                if bl.startswith("◆ Pass") or bl.startswith("Legend:"):
                    continue
                for wrapped in _wrap_text(bl, max_units=max_u, max_lines=2):
                    if cy > y + h - 14:
                        break
                    svg.append(
                        f'  <text x="{x + 22}" y="{cy}" class="font dash-body">{html.escape(wrapped)}</text>'
                    )
                    cy += 21
                cy += 4
            continue

        dash_attr = f' stroke-dasharray="{style["dash"]}"' if style["dash"] else ""
        stroke_w = "2" if status in ("pass", "root") else "1.6"
        svg.append(
            f'  <rect x="{x}" y="{y}" width="{w}" height="{h}" rx="12" '
            f'fill="{style["fill"]}" stroke="{style["hex"]}" stroke-width="{stroke_w}"{dash_attr}/>'
        )
        # Full-width title (glyph + border + tint already provide 3-way encoding; no redundant badge pill)
        title_units = max(28.0, (w - 36) / 7.8)
        title_trimmed = _wrap_text(title, max_units=title_units, max_lines=1)
        t_str = html.escape(title_trimmed[0] if title_trimmed else title)
        svg.append(
            f'  <text x="{x + 18}" y="{y + 32}" class="font card-title" fill="{style["text"]}">{t_str}</text>'
        )
        # Surface-tinted body lines (contrast >= 4.5:1)
        body_units = max(34.0, (w - 36) / 6.9)
        cy = y + 60
        for bl in body_lines[:2]:
            for wrapped in _wrap_text(bl, max_units=body_units, max_lines=3):
                if cy > y + h - 34:
                    break
                svg.append(
                    f'  <text x="{x + 18}" y="{cy}" class="font card-body" fill="{style["muted"]}">{html.escape(wrapped)}</text>'
                )
                cy += 21
        # Subtle bottom link footer so SVG card height feels balanced
        if footer:
            foot_trim = _wrap_text(footer, max_units=body_units + 6, max_lines=1)
            f_str = html.escape(foot_trim[0] if foot_trim else footer)
            svg.append(
                f'  <text x="{x + 18}" y="{y + h - 16}" class="font card-footer" fill="{style["muted"]}">{f_str}</text>'
            )

    svg.append("</svg>\n")
    out_path = out_path.resolve()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text("\n".join(svg), encoding="utf-8")
    return vb_w, vb_h


def cmd_export_svg(args: argparse.Namespace) -> int:
    docs_dir = Path(args.docs_dir).resolve()
    tree_json = docs_dir / "tree.json"
    canvas_path = docs_dir / "TREE.canvas"
    if tree_json.exists():
        canvas = build_canvas(_read_json(tree_json))
    elif canvas_path.exists():
        canvas = _read_json(canvas_path)
    else:
        print(f"ERROR: Neither {tree_json} nor {canvas_path} found.", file=sys.stderr)
        return 1
    out_path = Path(args.output).resolve()
    vb_w, vb_h = _write_svg(canvas, out_path)
    print(f"Exported SVG -> {out_path} ({vb_w}x{vb_h})")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="trial_tree",
        description="Local-first research experiment tracker (SVG + Markdown + optional Obsidian Canvas).",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_init = sub.add_parser("init", help="Scaffold a new Trial Tree docs directory")
    p_init.add_argument("docs_dir", help="Target docs directory (e.g. ./docs)")
    p_init.add_argument("--project", required=True, help="Project display name")
    p_init.add_argument("--canvas", action="store_true", help="Also generate optional Obsidian TREE.canvas")
    p_init.add_argument("--obsidian-config", action="store_true", help="Write fast-indexing .obsidian/app.json + CSS snippet")
    p_init.add_argument("--force", action="store_true", help="Overwrite existing files")
    p_init.set_defaults(func=cmd_init)

    p_render = sub.add_parser("render", help="Render TREE.svg (+ optional TREE.canvas) from tree.json")
    p_render.add_argument("docs_dir", help="Docs directory containing tree.json")
    p_render.add_argument("--canvas", action="store_true", help="Also write optional Obsidian TREE.canvas")
    p_render.set_defaults(func=cmd_render)

    p_val = sub.add_parser("validate", help="Validate Canvas JSON, overlaps, wikilinks, and line budgets")
    p_val.add_argument("docs_dir", help="Docs directory to validate")
    p_val.add_argument("--max-overview-lines", type=int, default=100)
    p_val.add_argument("--max-trials-lines", type=int, default=300)
    p_val.add_argument("--strict", action="store_true", help="Treat budget warnings as errors")
    p_val.set_defaults(func=cmd_validate)

    p_arch = sub.add_parser("archive", help="Archive a completed phase from TRIALS.md")
    p_arch.add_argument("docs_dir", help="Docs directory containing TRIALS.md")
    p_arch.add_argument("--phase", required=True, help="Phase prefix to archive (e.g. T1)")
    p_arch.set_defaults(func=cmd_archive)

    p_mmd = sub.add_parser("export-mermaid", help="Export a Mermaid flowchart from tree.json")
    p_mmd.add_argument("docs_dir", help="Docs directory containing tree.json")
    p_mmd.add_argument("-o", "--output", help="Optional output markdown file")
    p_mmd.set_defaults(func=cmd_export_mermaid)

    p_svg = sub.add_parser("export-svg", help="Render TREE.canvas to a standalone publication-grade SVG")
    p_svg.add_argument("docs_dir", help="Docs directory containing TREE.canvas")
    p_svg.add_argument("-o", "--output", required=True, help="Output .svg path")
    p_svg.set_defaults(func=cmd_export_svg)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
