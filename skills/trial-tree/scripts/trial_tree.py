#!/usr/bin/env python3
"""Zero-dependency CLI engine for Trial Tree research experiment tracking.

Subcommands:
  init            Scaffold docs/tree.json, TREE.svg, TREE.html, OVERVIEW.md, TRIALS.md
  render          Deterministically render TREE.svg + interactive TREE.html (+ optional --canvas)
  validate        Verify tree.json/TREE.svg/TREE.canvas, edges, overlaps, headings, line budgets
  archive         Archive a completed phase from TRIALS.md to docs/archive/<phase>.md
  export-mermaid  Export a clean Mermaid flowchart from tree.json
  export-svg      Render tree.json (or TREE.canvas) to a custom standalone SVG path
  export-html     Render a standalone interactive TREE.html viewer
"""

from __future__ import annotations

import argparse
import datetime as dt
import html
import json
import re
import sys
import xml.etree.ElementTree as ET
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

# Compact, high-legibility sizing (large font-to-box ratio so SVG stays sharp at 100% width)
CARD_MAIN_W = 320
CARD_SIDE_W = 285
CARD_MIN_H_CANVAS = 148
CARD_MIN_H_SVG = 104
COL_GAP = 132
COL_STEP = CARD_MAIN_W + COL_GAP
ROW_GAP = 50
GROUP_PAD_X = 24
GROUP_PAD_TOP = 22
GROUP_PAD_BOTTOM = 20
GROUP_GAP = 96
DASH_MIN_H = 128
DASH_GAP = 32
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
        # Non-adjacent columns on the same row (e.g. col 0 -> col 2): route via U-channel below cards
        if abs(dx - sx) > COL_STEP + 10:
            return ("bottom", "bottom")
        return ("right", "left") if dx >= sx else ("left", "right")
    if dy > sy:
        if dx == sx:
            return ("bottom", "top")
        # Right-side failed card returning to lower-left main spine: route bottom->right to avoid crossing horizontal labels
        return ("right", "top") if dx > sx else ("bottom", "right")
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


def _estimate_card_height(
    title: str, summary: str, card_w: int, compact: bool = False
) -> int:
    """Estimate compact, scrollbar-free card height from wrapped Latin/CJK lines."""
    scale = card_w / float(CARD_MAIN_W)
    title_units = max(21.0, 28.0 * scale)
    sum_units = max(24.0, 32.0 * scale)
    title_lines = max(1, len(_wrap_text(title, max_units=title_units, max_lines=2)))
    summary_lines = max(1, len(_wrap_text(summary, max_units=sum_units, max_lines=4)))
    if compact:
        # Tight SVG/HTML height without Obsidian's bottom [[TRIALS]] link padding
        est = 22 + title_lines * 24 + 8 + summary_lines * 23 + 16
        return max(CARD_MIN_H_SVG, est)
    est = 28 + title_lines * 25 + 6 + summary_lines * 22 + 28 + 14
    return max(CARD_MIN_H_CANVAS, est)


def _estimate_banner_height(lines: list[str], banner_w: int) -> int:
    max_units = max(52.0, (banner_w - 40) / 8.8)
    total = 0
    for ln in lines:
        total += max(1, len(_wrap_text(ln, max_units=max_units, max_lines=2)))
    return max(DASH_MIN_H, 60 + total * 22)


def build_canvas(spec: dict[str, Any], compact: bool = False) -> dict[str, Any]:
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

    min_h = CARD_MIN_H_SVG if compact else CARD_MIN_H_CANVAS

    def _layout_block(block_nodes: list[dict[str, Any]], base_y: int) -> tuple[int, int]:
        """Lay out a block of nodes with dynamic per-row heights. Returns (right_edge, total_height)."""
        grid = _assign_grid(block_nodes)
        row_heights: dict[int, int] = {}
        node_dims: dict[str, tuple[int, int]] = {}
        max_right = CARD_MAIN_W
        for node in block_nodes:
            r, c = grid[node["id"]]
            w = _card_width_for(node)
            h = _estimate_card_height(
                node["title"], node.get("summary", ""), w, compact=compact
            )
            node_dims[node["id"]] = (w, h)
            row_heights[r] = max(row_heights.get(r, min_h), h)
            max_right = max(max_right, c * COL_STEP + w)

        max_row = max(r for r, _ in grid.values())
        row_y: dict[int, int] = {}
        y_acc = base_y
        for r in range(max_row + 1):
            row_y[r] = y_acc
            y_acc += row_heights.get(r, min_h) + ROW_GAP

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

    spec_loaded = _read_json(tree_json)
    svg_canvas = build_canvas(spec_loaded, compact=True)
    _write_svg(svg_canvas, docs_dir / "TREE.svg", project_title=project)
    if args.canvas:
        _write_json(docs_dir / "TREE.canvas", build_canvas(spec_loaded, compact=False))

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

- **Interactive Viewer**: [TREE.html](TREE.html) | **Trial Log**: [[TRIALS|TRIALS.md]]{canvas_link}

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
        trials_canvas_link = " | **Canvas**: [[TREE.canvas|TREE.canvas]]" if args.canvas else ""
        trials_path.write_text(
            f"""---
project: {project}
updated: {today}
tags: [research, trial-log]
---

# {project} Trial Log

- **Overview**: [[OVERVIEW|OVERVIEW.md]] | **Interactive Tree**: [TREE.html](TREE.html){trials_canvas_link}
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

    _write_html(spec_loaded, trials_path, docs_dir / "TREE.html")
    print(f"Initialized Trial Tree in {docs_dir}")
    return 0


def cmd_render(args: argparse.Namespace) -> int:
    docs_dir = Path(args.docs_dir).resolve()
    tree_json = docs_dir / "tree.json"
    if not tree_json.exists():
        print(f"ERROR: {tree_json} not found.", file=sys.stderr)
        return 1
    spec = _read_json(tree_json)
    svg_canvas = build_canvas(spec, compact=True)
    svg_path = docs_dir / "TREE.svg"
    vb_w, vb_h = _write_svg(svg_canvas, svg_path, project_title=spec.get("project", ""))
    html_path = docs_dir / "TREE.html"
    _write_html(spec, docs_dir / "TRIALS.md", html_path)
    text_count = sum(1 for n in svg_canvas["nodes"] if n.get("type") == "text")
    msg = (
        f"Rendered {svg_path.name} ({vb_w}x{vb_h}, {text_count} cards, {len(svg_canvas['edges'])} edges)"
        f" + {html_path.name}"
    )
    if args.canvas or (docs_dir / "TREE.canvas").exists():
        canvas_path = docs_dir / "TREE.canvas"
        _write_json(canvas_path, build_canvas(spec, compact=False))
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

    # 1. Validate raw tree.json edges before build_canvas filters anything
    raw_spec: dict[str, Any] | None = None
    if tree_json.exists():
        try:
            raw_spec = _read_json(tree_json)
            raw_ids = {n["id"] for n in raw_spec.get("nodes", []) if "id" in n}
            for idx, e in enumerate(raw_spec.get("edges", []), start=1):
                if e.get("from") not in raw_ids or e.get("to") not in raw_ids:
                    errors.append(
                        f"Broken edge #{idx} in tree.json: {e.get('from')} -> {e.get('to')}"
                    )
        except json.JSONDecodeError as exc:
            errors.append(f"Invalid JSON in tree.json: {exc}")

    # 2. Validate TREE.svg XML if present
    if svg_path.exists():
        try:
            root = ET.fromstring(svg_path.read_text(encoding="utf-8"))
            if not root.tag.endswith("svg"):
                errors.append(f"{svg_path.name} root element is not <svg>")
        except ET.ParseError as exc:
            errors.append(f"Invalid XML in TREE.svg: {exc}")
    elif not canvas_path.exists():
        errors.append(f"Missing {svg_path} (run `render`)")

    canvas: dict[str, Any] = {"nodes": [], "edges": []}
    if canvas_path.exists():
        try:
            canvas = _read_json(canvas_path)
        except json.JSONDecodeError as exc:
            errors.append(f"Invalid JSON in TREE.canvas: {exc}")
    elif raw_spec is not None:
        canvas = build_canvas(raw_spec, compact=True)
    else:
        errors.append(f"Missing {tree_json} and {canvas_path}")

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
    tmp_path = trials_path.with_suffix(".md.tmp")
    tmp_path.write_text(new_content.rstrip() + "\n", encoding="utf-8")
    tmp_path.replace(trials_path)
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
    """Build a crisp straight-segment + rounded-corner orthogonal connector path."""
    dx = x2 - x1
    dy = y2 - y1
    sx = 1.0 if dx >= 0 else -1.0
    sy = 1.0 if dy >= 0 else -1.0

    # 0. Same-side U-channel (e.g. bottom -> bottom skipping an intermediate column)
    if s1 == s2 and s1 in ("bottom", "top"):
        drop = 26.0 if s1 == "bottom" else -26.0
        by = (max(y1, y2) if s1 == "bottom" else min(y1, y2)) + drop
        r = min(14.0, abs(dx) / 2.0, abs(drop) - 2.0)
        vdir = 1.0 if drop > 0 else -1.0
        path = (
            f"M {x1:.1f} {y1:.1f} "
            f"L {x1:.1f} {by - vdir * r:.1f} "
            f"Q {x1:.1f} {by:.1f} {x1 + sx * r:.1f} {by:.1f} "
            f"L {x2 - sx * r:.1f} {by:.1f} "
            f"Q {x2:.1f} {by:.1f} {x2:.1f} {by - vdir * r:.1f} "
            f"L {x2:.1f} {y2:.1f}"
        )
        return path, ((x1 + x2) / 2.0, by)

    # 1. Pure straight line when aligned
    if abs(dx) < 1.0 or abs(dy) < 1.0:
        return f"M {x1:.1f} {y1:.1f} L {x2:.1f} {y2:.1f}", ((x1 + x2) / 2.0, (y1 + y2) / 2.0)

    # 2. Vertical -> Vertical (Z-route with two rounded 90-deg corners)
    if s1 in ("top", "bottom") and s2 in ("top", "bottom"):
        my = (y1 + y2) / 2.0
        r = min(16.0, abs(dx) / 2.0, abs(dy) / 2.0)
        path = (
            f"M {x1:.1f} {y1:.1f} "
            f"L {x1:.1f} {my - sy * r:.1f} "
            f"Q {x1:.1f} {my:.1f} {x1 + sx * r:.1f} {my:.1f} "
            f"L {x2 - sx * r:.1f} {my:.1f} "
            f"Q {x2:.1f} {my:.1f} {x2:.1f} {my + sy * r:.1f} "
            f"L {x2:.1f} {y2:.1f}"
        )
        return path, ((x1 + x2) / 2.0, my)

    # 3. Horizontal -> Horizontal (Z-route with two rounded 90-deg corners)
    if s1 in ("left", "right") and s2 in ("left", "right"):
        mx = (x1 + x2) / 2.0
        r = min(16.0, abs(dx) / 2.0, abs(dy) / 2.0)
        path = (
            f"M {x1:.1f} {y1:.1f} "
            f"L {mx - sx * r:.1f} {y1:.1f} "
            f"Q {mx:.1f} {y1:.1f} {mx:.1f} {y1 + sy * r:.1f} "
            f"L {mx:.1f} {y2 - sy * r:.1f} "
            f"Q {mx:.1f} {y2:.1f} {mx + sx * r:.1f} {y2:.1f} "
            f"L {x2:.1f} {y2:.1f}"
        )
        return path, (mx, (y1 + y2) / 2.0)

    # 4. Perpendicular L-route with one rounded 90-deg corner
    r = min(16.0, abs(dx), abs(dy))
    if s1 in ("left", "right") and s2 in ("top", "bottom"):
        # Horizontal arm then vertical drop (corner at x2, y1); place label on vertical drop
        path = (
            f"M {x1:.1f} {y1:.1f} "
            f"L {x2 - sx * r:.1f} {y1:.1f} "
            f"Q {x2:.1f} {y1:.1f} {x2:.1f} {y1 + sy * r:.1f} "
            f"L {x2:.1f} {y2:.1f}"
        )
        return path, (x2, (y1 + y2) / 2.0)

    # Vertical stem then horizontal entry (corner at x1, y2)
    path = (
        f"M {x1:.1f} {y1:.1f} "
        f"L {x1:.1f} {y2 - sy * r:.1f} "
        f"Q {x1:.1f} {y2:.1f} {x1 + sx * r:.1f} {y2:.1f} "
        f"L {x2:.1f} {y2:.1f}"
    )
    return path, ((x1 + x2) / 2.0, y2)


def _parse_card_text(text: str) -> tuple[str, list[str]]:
    raw_lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    title = ""
    body: list[str] = []
    for ln in raw_lines:
        if ln.startswith("[[") and ln.endswith("]]"):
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
    return title, body


def _write_svg(
    canvas: dict[str, Any], out_path: Path, project_title: str = ""
) -> tuple[int, int]:
    nodes = canvas.get("nodes", [])
    edges = canvas.get("edges", [])
    if not nodes:
        raise ValueError("Canvas has no nodes to render.")

    pad = 28
    min_x = min(n["x"] for n in nodes) - pad
    # Account for floating group pill header (drawn 30px above group.y)
    min_y = min(
        (n["y"] - 34 if n.get("type") == "group" else n["y"]) for n in nodes
    ) - pad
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
        "      .group-label { font-size: 14.5px; font-weight: 700; fill: #334155; letter-spacing: 0.01em; }",
        "      .card-title { font-size: 16.5px; font-weight: 700; }",
        "      .card-body { font-size: 14px; }",
        "      .dash-title { font-size: 17.5px; font-weight: 700; fill: #143026; }",
        "      .dash-body { font-size: 13.5px; fill: #1E293B; }",
        "      .badge { font-size: 11px; font-weight: 700; letter-spacing: 0.04em; }",
        "      .edge-lbl { font-size: 12.5px; font-weight: 600; }",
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

    # 1. Track Group Backgrounds (behind edges & cards) + collect obstacle rects for label placement
    group_pills_svg: list[str] = []
    obstacles: list[tuple[float, float, float, float]] = []
    for n in nodes:
        if n.get("type") != "group":
            obstacles.append((n["x"] - 6, n["y"] - 6, n["width"] + 12, n["height"] + 12))
            continue
        lbl = html.escape(n.get("label", ""))
        pill_w = max(120, int(_display_width(n.get("label", "")) * 8.6 + 32))
        svg.append(
            f'  <rect x="{n["x"]}" y="{n["y"]}" width="{n["width"]}" height="{n["height"]}" '
            f'rx="14" fill="#F8FAFC" stroke="#CBD5E1" stroke-width="1.5"/>'
        )
        group_pills_svg.append(
            f'  <rect x="{n["x"]}" y="{n["y"] - 32}" width="{pill_w}" height="26" '
            f'rx="8" fill="#F1F5F9" stroke="#CBD5E1" stroke-width="1.2"/>'
        )
        group_pills_svg.append(
            f'  <text x="{n["x"] + 14}" y="{n["y"] - 14}" class="font group-label">{lbl}</text>'
        )
        obstacles.append((n["x"] - 6, n["y"] - 38, pill_w + 12, 38))

    def _resolve_label(mx: float, my: float, pw: float, ph: float, vertical: bool) -> tuple[float, float]:
        def _free(cx: float, cy: float) -> bool:
            lx, ty = cx - pw / 2.0, cy - ph / 2.0
            for ox, oy, ow, oh in obstacles:
                if lx < ox + ow and lx + pw > ox and ty < oy + oh and ty + ph > oy:
                    return False
            return True

        offsets = [0, -28, 28, -56, 56, -84, 84]
        for off in offsets:
            cx, cy = (mx, my + off) if vertical else (mx + off, my)
            if _free(cx, cy):
                obstacles.append((cx - pw / 2.0 - 4, cy - ph / 2.0 - 4, pw + 8, ph + 8))
                return cx, cy
        # Fallback: try perpendicular nudge
        for off in (-32, 32, -64, 64):
            cx, cy = (mx + off, my) if vertical else (mx, my + off)
            if _free(cx, cy):
                obstacles.append((cx - pw / 2.0 - 4, cy - ph / 2.0 - 4, pw + 8, ph + 8))
                return cx, cy
        obstacles.append((mx - pw / 2.0 - 4, my - ph / 2.0 - 4, pw + 8, ph + 8))
        return mx, my

    # 2. Edges (all paths first; collect edge label pills to paint above all paths)
    edge_pills_svg: list[str] = []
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
            pill_w = max(52, int(_display_width(lbl) * 8.4 + 22))
            is_vert = (s2 in ("top", "bottom") and s1 != s2)
            mx, my = _resolve_label(mx, my, pill_w, 24, is_vert)
            edge_pills_svg.append(
                f'  <rect x="{mx - pill_w / 2:.1f}" y="{my - 12:.1f}" width="{pill_w}" '
                f'height="24" rx="12" fill="#FFFFFF" stroke="{col}" stroke-width="1.2"/>'
            )
            edge_pills_svg.append(
                f'  <text x="{mx:.1f}" y="{my + 4.5:.1f}" text-anchor="middle" '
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
        title, body_lines = _parse_card_text(n.get("text", ""))

        if n["id"] == "dashboard":
            # Clean top banner without anti-pattern one-sided accent bar
            svg.append(
                f'  <rect x="{x}" y="{y}" width="{w}" height="{h}" rx="14" '
                f'fill="#F8FAF9" stroke="#2E5E4E" stroke-width="1.8"/>'
            )
            raw_head = f"{project_title} · Trial Tree Dashboard" if project_title else title.split("Overview")[0].strip()
            head_units = max(18.0, (w - 365) / 9.5)
            head_trim = _wrap_text(raw_head, max_units=head_units, max_lines=1)
            dash_head = head_trim[0] if head_trim else raw_head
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
        # Full-width large title (glyph + border + tint provide 3-way encoding)
        title_units = max(21.0, (w - 32) / 9.2)
        title_trimmed = _wrap_text(title, max_units=title_units, max_lines=1)
        t_str = html.escape(title_trimmed[0] if title_trimmed else title)
        svg.append(
            f'  <text x="{x + 16}" y="{y + 34}" class="font card-title" fill="{style["text"]}">{t_str}</text>'
        )
        # Large, surface-tinted body lines filling the compact card cleanly
        body_units = max(24.0, (w - 32) / 7.9)
        cy = y + 64
        for bl in body_lines[:2]:
            for wrapped in _wrap_text(bl, max_units=body_units, max_lines=3):
                if cy > y + h - 14:
                    break
                svg.append(
                    f'  <text x="{x + 16}" y="{cy}" class="font card-body" fill="{style["muted"]}">{html.escape(wrapped)}</text>'
                )
                cy += 23

    # 4. Edge Label Pills & Track Group Header Pills (painted last so no arrow cuts through text)
    svg.extend(edge_pills_svg)
    svg.extend(group_pills_svg)
    svg.append("</svg>\n")
    out_path = out_path.resolve()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text("\n".join(svg), encoding="utf-8")
    return vb_w, vb_h


def _parse_trials_sections(trials_path: Path) -> dict[str, str]:
    """Extract heading -> markdown body map from TRIALS.md for the interactive HTML drawer."""
    if not trials_path.exists():
        return {}
    text = trials_path.read_text(encoding="utf-8")
    sections: dict[str, str] = {}
    cur_key: str | None = None
    buf: list[str] = []
    for line in text.splitlines():
        m = re.match(r"^(#{2,3})\s+(.+)$", line)
        if m:
            if cur_key is not None:
                sections[cur_key] = "\n".join(buf).strip()
            cur_key = m.group(2).strip()
            buf = []
        elif cur_key is not None:
            buf.append(line)
    if cur_key is not None:
        sections[cur_key] = "\n".join(buf).strip()
    return sections


def _write_html(
    spec: dict[str, Any], trials_path: Path, out_path: Path
) -> None:
    """Write a standalone, zero-dependency interactive HTML viewer (TREE.html)."""
    canvas = build_canvas(spec, compact=True)
    sections = _parse_trials_sections(trials_path)
    spec_nodes = {n["id"]: n for n in spec.get("nodes", [])}

    payload_nodes: list[dict[str, Any]] = []
    for n in canvas["nodes"]:
        if n["id"] == "dashboard":
            continue
        item = dict(n)
        if n.get("type") == "text":
            raw = spec_nodes.get(n["id"], {})
            status = raw.get("status", "partial")
            heading = raw.get("log_heading") or (
                "Planned" if status == "planned" else raw.get("title", "")
            )
            item["status"] = status
            item["track"] = raw.get("track")
            item["title"] = raw.get("title", n["id"])
            item["summary"] = raw.get("summary", "")
            item["glyph"] = PALETTE.get(status, PALETTE["partial"])["glyph"]
            item["badge"] = PALETTE.get(status, PALETTE["partial"])["badge"]
            item["log_heading"] = heading
            item["log_md"] = sections.get(heading, "")
        payload_nodes.append(item)

    data = {
        "project": spec.get("project", "Trial Tree"),
        "updated": spec.get("updated", _today()),
        "dashboard": spec.get("dashboard", {}),
        "palette": PALETTE,
        "nodes": payload_nodes,
        "edges": canvas["edges"],
    }
    safe_json = json.dumps(data, ensure_ascii=False).replace("</", "<\\/")
    title_esc = html.escape(f"{data['project']} · Trial Tree")

    html_doc = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width, initial-scale=1" />
<title>{title_esc}</title>
<style>
  :root {{
    color-scheme: light dark;
    --bg: #F8FAFC; --surface: #FFFFFF; --surface-2: #F1F5F9;
    --border: #CBD5E1; --text: #0F172A; --muted: #475569;
    --accent: #2E5E4E; --accent-soft: #ECF5F1;
    --warn-bg: #FBF3F4; --warn-border: #9E474E; --warn-text: #592227;
    --shadow: 0 2px 10px rgba(15,23,42,0.06);
  }}
  [data-theme="dark"] {{
    --bg: #0F172A; --surface: #1E293B; --surface-2: #0B1220;
    --border: #334155; --text: #F1F5F9; --muted: #94A3B8;
    --accent: #4CA385; --accent-soft: #132A22;
    --warn-bg: #2B171A; --warn-border: #C46B72; --warn-text: #F6D5D8;
    --shadow: 0 6px 20px rgba(0,0,0,0.4);
  }}
  * {{ box-sizing: border-box; }}
  html, body {{ margin: 0; height: 100%; font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Inter, Roboto, sans-serif; background: var(--bg); color: var(--text); font-variant-numeric: tabular-nums; overflow: hidden; }}
  .app {{ display: grid; grid-template-rows: 54px 1fr; height: 100vh; }}
  .topbar {{ display: flex; align-items: center; justify-content: space-between; gap: 12px; padding: 0 16px; background: var(--surface); border-bottom: 1px solid var(--border); z-index: 10; }}
  .brand {{ display: flex; align-items: center; gap: 10px; min-width: 0; }}
  .brand h1 {{ font-size: 15px; font-weight: 700; margin: 0; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }}
  .brand span {{ font-size: 12px; color: var(--muted); }}
  .controls {{ display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }}
  .seg {{ display: inline-flex; background: var(--surface-2); padding: 3px; border-radius: 9px; border: 1px solid var(--border); }}
  button {{ font: inherit; font-size: 12.5px; font-weight: 600; color: var(--text); background: transparent; border: 1px solid transparent; border-radius: 7px; padding: 5px 10px; cursor: pointer; touch-action: manipulation; }}
  button:hover {{ background: var(--surface); }}
  button:focus-visible {{ outline: 2px solid var(--accent); outline-offset: 2px; }}
  .seg button[aria-pressed="true"] {{ background: var(--surface); border-color: var(--border); box-shadow: var(--shadow); color: var(--accent); }}
  .btn-outline {{ background: var(--surface); border-color: var(--border); }}
  .workspace {{ display: grid; grid-template-columns: 1fr 390px; height: calc(100vh - 54px); min-height: 0; }}
  @media (max-width: 920px) {{ .workspace {{ grid-template-columns: 1fr; }} .drawer {{ position: fixed; right: 0; top: 54px; bottom: 0; width: min(390px, 92vw); z-index: 20; box-shadow: var(--shadow); }} }}
  .stage {{ position: relative; overflow: hidden; cursor: grab; background: radial-gradient(circle at 1px 1px, var(--border) 1px, transparent 0); background-size: 24px 24px; }}
  .stage:active {{ cursor: grabbing; }}
  .stage svg {{ width: 100%; height: 100%; display: block; }}
  .drawer {{ background: var(--surface); border-left: 1px solid var(--border); overflow-y: auto; overscroll-behavior: contain; padding: 18px 20px; }}
  .drawer h2 {{ font-size: 16px; margin: 0 0 8px; line-height: 1.35; }}
  .drawer h3 {{ font-size: 13px; text-transform: uppercase; letter-spacing: 0.04em; color: var(--muted); margin: 18px 0 8px; }}
  .drawer p, .drawer li {{ font-size: 13.5px; line-height: 1.55; color: var(--text); }}
  .drawer ul {{ padding-left: 18px; margin: 6px 0; }}
  .pill {{ display: inline-flex; align-items: center; gap: 5px; font-size: 11.5px; font-weight: 700; padding: 3px 10px; border-radius: 999px; border: 1px solid; margin-bottom: 10px; }}
  .kpi {{ background: var(--surface-2); border: 1px solid var(--border); border-radius: 10px; padding: 11px 13px; margin-bottom: 10px; }}
  .kpi b {{ display: block; font-size: 11px; text-transform: uppercase; letter-spacing: 0.04em; color: var(--muted); margin-bottom: 3px; }}
  .kpi span {{ font-size: 13px; line-height: 1.45; }}
  .warn {{ background: var(--warn-bg); border: 1px solid var(--warn-border); color: var(--warn-text); border-radius: 10px; padding: 11px 13px; margin: 12px 0; font-size: 13px; line-height: 1.5; }}
  table {{ width: 100%; border-collapse: collapse; margin: 10px 0; font-size: 12.5px; }}
  th, td {{ text-align: left; padding: 6px 8px; border-bottom: 1px solid var(--border); }}
  th {{ font-weight: 700; color: var(--muted); background: var(--surface-2); }}
  code {{ font-family: ui-monospace, SFMono-Regular, Menlo, monospace; font-size: 12px; background: var(--surface-2); padding: 1px 5px; border-radius: 4px; }}
  .hint {{ position: absolute; left: 14px; bottom: 12px; font-size: 12px; color: var(--muted); background: var(--surface); border: 1px solid var(--border); padding: 5px 10px; border-radius: 8px; pointer-events: none; }}
  .node-g {{ cursor: pointer; }}
  .node-g:focus-visible rect.card-bg {{ stroke-width: 3.5px; }}
  .grp-toggle {{ cursor: pointer; transform-box: fill-box; transform-origin: 0% 100%; transition: transform 140ms ease; }}
  svg.zoom-overview .grp-toggle {{ transform: scale(1.42); }}
  svg.zoom-overview .edge-pill {{ display: none; }}
  .card-wrap {{ display: flex; flex-direction: column; justify-content: flex-start; height: 100%; font-family: inherit; line-height: 1.45; overflow: hidden; }}
  .card-t {{ font-size: 15.5px; font-weight: 700; margin-bottom: 5px; word-break: keep-all; overflow-wrap: break-word; text-wrap: balance; }}
  .card-d {{ font-size: 13.5px; word-break: keep-all; overflow-wrap: break-word; }}
  svg.zoom-overview .card-wrap {{ justify-content: center; }}
  svg.zoom-overview .card-t {{ font-size: 20px; font-weight: 800; line-height: 1.28; margin-bottom: 0; }}
  svg.zoom-overview .card-d {{ display: none; }}
</style>
</head>
<body>
<div class="app">
  <header class="topbar">
    <div class="brand">
      <h1 id="projTitle"></h1>
      <span id="projUpdated"></span>
    </div>
    <div class="controls">
      <div class="seg" role="group" aria-label="Filter trials">
        <button data-filter="all" aria-pressed="true">All</button>
        <button data-filter="main" aria-pressed="false">Main</button>
        <button data-filter="fail" aria-pressed="false">Failures</button>
        <button data-filter="planned" aria-pressed="false">Planned</button>
      </div>
      <div class="seg" role="group" aria-label="Zoom controls">
        <button id="zoomOut" aria-label="Zoom out">−</button>
        <button id="zoomFit" aria-label="Fit to view">Fit</button>
        <button id="zoomIn" aria-label="Zoom in">+</button>
      </div>
      <button id="themeBtn" class="btn-outline" aria-label="Toggle theme">Theme</button>
    </div>
  </header>
  <main class="workspace">
    <section class="stage" id="stage" aria-label="Interactive Trial Tree Canvas">
      <svg id="svg" xmlns="http://www.w3.org/2000/svg"></svg>
      <div class="hint">Scroll to zoom · Drag to pan · Click card for details · Click Track header to collapse</div>
    </section>
    <aside class="drawer" id="drawer" aria-live="polite"></aside>
  </main>
</div>
<script>
const DATA = {safe_json};
const state = {{ filter: 'all', selected: null, collapsed: new Set(), zoom: 1, tx: 0, ty: 0 }};
const svg = document.getElementById('svg');
const stage = document.getElementById('stage');
const drawer = document.getElementById('drawer');
document.getElementById('projTitle').textContent = DATA.project + ' · Trial Tree';
document.getElementById('projUpdated').textContent = DATA.updated || '';

function esc(s) {{
  return String(s || '').replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;').replace(/"/g,'&quot;');
}}

function renderMd(md) {{
  if (!md) return '<p style="color:var(--muted)">No detailed log entry found for this node.</p>';
  const lines = md.split(/\\r?\\n/);
  let out = [], inList = false, inTable = false, inWarn = false, warnBuf = [];
  const flushList = () => {{ if (inList) {{ out.push('</ul>'); inList = false; }} }};
  const flushTable = () => {{ if (inTable) {{ out.push('</tbody></table>'); inTable = false; }} }};
  const flushWarn = () => {{ if (inWarn) {{ out.push('<div class="warn">' + warnBuf.join('<br>') + '</div>'); warnBuf = []; inWarn = false; }} }};
  const inline = (s) => esc(s)
    .replace(/\\*\\*(.+?)\\*\\*/g, '<strong>$1</strong>')
    .replace(/`([^`]+)`/g, '<code>$1</code>')
    .replace(/\\[\\[([^|\\]]+)\\|([^\\]]+)\\]\\]/g, '$2')
    .replace(/\\[\\[([^\\]]+)\\]\\]/g, '$1')
    .replace(/\\[([^\\]]+)\\]\\(([^)]+)\\)/g, '<code>$1</code>');

  for (let i = 0; i < lines.length; i++) {{
    const ln = lines[i].trim();
    if (!ln || ln === '---') {{ flushList(); flushTable(); flushWarn(); continue; }}
    if (ln.startsWith('>')) {{
      flushList(); flushTable();
      const inner = ln.replace(/^>\\s*/, '');
      if (inner.startsWith('[!')) {{ inWarn = true; warnBuf.push('<strong>' + esc(inner.replace(/^\\[![^\\]]+\\]\\s*/, '')) + '</strong>'); }}
      else {{ inWarn = true; warnBuf.push(inline(inner.replace(/^-\\s*/, '• '))); }}
      continue;
    }}
    flushWarn();
    if (ln.startsWith('|')) {{
      flushList();
      if (/^\\|[\\s:|-]+\\|$/.test(ln)) continue;
      const cells = ln.slice(1, -1).split('|').map(c => c.trim());
      if (!inTable) {{
        inTable = true;
        out.push('<table><thead><tr>' + cells.map(c => '<th>' + inline(c) + '</th>').join('') + '</tr></thead><tbody>');
      }} else {{
        out.push('<tr>' + cells.map(c => '<td>' + inline(c) + '</td>').join('') + '</tr>');
      }}
      continue;
    }}
    flushTable();
    if (ln.startsWith('- ')) {{
      if (!inList) {{ out.push('<ul>'); inList = true; }}
      out.push('<li>' + inline(ln.slice(2)) + '</li>');
    }} else {{
      flushList();
      out.push('<p>' + inline(ln) + '</p>');
    }}
  }}
  flushList(); flushTable(); flushWarn();
  return out.join('');
}}

function renderDrawer() {{
  const d = DATA.dashboard || {{}};
  if (!state.selected) {{
    drawer.innerHTML = `
      <h2>${{esc(DATA.project)}} Dashboard</h2>
      <div class="kpi"><b>Best Baseline</b><span>${{esc(d.best || 'TBD')}}</span></div>
      <div class="kpi"><b>Current Bottleneck</b><span>${{esc(d.bottleneck || 'None')}}</span></div>
      <div class="kpi"><b>Queued Branches</b><span>${{esc(d.next || 'None')}}</span></div>
      <h3>Legend (Dual Encoded)</h3>
      <p>◆ Pass · ◐ Partial · ✕ Fail/Killed · ◇ Planned · ◎ Root</p>
      <p style="color:var(--muted);font-size:12.5px">Select any node on the canvas to inspect its metrics, failure type, and revisit trigger.</p>
    `;
    return;
  }}
  const n = DATA.nodes.find(x => x.id === state.selected);
  if (!n) {{ state.selected = null; renderDrawer(); return; }}
  const pal = DATA.palette[n.status] || DATA.palette.partial;
  drawer.innerHTML = `
    <button id="backDash" class="btn-outline" style="margin-bottom:12px">← Dashboard</button>
    <div><span class="pill" style="background:${{pal.fill}};color:${{pal.text}};border-color:${{pal.hex}}">${{pal.glyph}} ${{pal.badge}}</span></div>
    <h2>${{esc(n.title)}}</h2>
    <p style="color:var(--muted);margin-top:0">${{esc(n.summary)}}</p>
    <h3>Trial Log</h3>
    ${{renderMd(n.log_md)}}
  `;
  document.getElementById('backDash').onclick = () => {{ state.selected = null; renderTree(); renderDrawer(); }};
}}

function anchor(n, side) {{
  if (side === 'top') return [n.x + n.width/2, n.y];
  if (side === 'bottom') return [n.x + n.width/2, n.y + n.height];
  if (side === 'left') return [n.x, n.y + n.height/2];
  return [n.x + n.width, n.y + n.height/2];
}}

function matchesFilter(n) {{
  if (state.filter === 'all') return true;
  if (state.filter === 'main') return n.status === 'root' || n.status === 'pass' || n.status === 'partial';
  if (state.filter === 'fail') return n.status === 'fail';
  if (state.filter === 'planned') return n.status === 'planned';
  return true;
}}

let bounds = {{ minX: 0, minY: 0, w: 1000, h: 1000 }};
function renderTree() {{
  const isDark = document.documentElement.getAttribute('data-theme') === 'dark';
  const groups = DATA.nodes.filter(n => n.type === 'group');
  const cards = DATA.nodes.filter(n => n.type === 'text');
  const map = Object.fromEntries(cards.map(c => [c.id, c]));

  const minX = Math.min(...DATA.nodes.map(n => n.x)) - 40;
  const minY = Math.min(...DATA.nodes.map(n => n.type === 'group' ? n.y - 36 : n.y)) - 40;
  const maxX = Math.max(...DATA.nodes.map(n => n.x + n.width)) + 40;
  const maxY = Math.max(...DATA.nodes.map(n => n.y + n.height)) + 40;
  bounds = {{ minX, minY, w: maxX - minX, h: maxY - minY }};

  const colors = [...new Set(DATA.edges.map(e => (e.color || '#2E5E4E').toUpperCase()))];
  let defs = '<defs>' + colors.map(c => `<marker id="m_${{c.slice(1)}}" viewBox="0 0 10 10" refX="8.5" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path d="M 0 1.5 L 9 5 L 0 8.5 z" fill="${{c}}"/></marker>`).join('') + '</defs>';

  let body = `<g id="vp" transform="translate(${{state.tx}},${{state.ty}}) scale(${{state.zoom}})">`;
  let groupPills = '';
  const obstacles = [];
  for (const c of cards) {{
    if (!c.track || !state.collapsed.has(c.track)) obstacles.push([c.x - 6, c.y - 6, c.width + 12, c.height + 12]);
  }}
  for (const g of groups) {{
    const tid = g.id.replace(/^group_/, '');
    const isCol = state.collapsed.has(tid);
    const gh = isCol ? 42 : g.height;
    const gFill = isDark ? '#162032' : '#F8FAFC';
    const gStroke = isDark ? '#334155' : '#CBD5E1';
    const pFill = isDark ? '#1E293B' : '#F1F5F9';
    const pText = isDark ? '#E2E8F0' : '#334155';
    body += `<rect x="${{g.x}}" y="${{g.y}}" width="${{g.width}}" height="${{gh}}" rx="14" fill="${{gFill}}" stroke="${{gStroke}}" stroke-width="1.5"/>`;
    let cjkW = 0;
    for (const ch of g.label) cjkW += ch.charCodeAt(0) > 255 ? 15 : 8.5;
    const pw = Math.max(180, Math.ceil(cjkW + 46));
    obstacles.push([g.x - 6, g.y - 38, pw + 12, 38]);
    groupPills += `<g class="grp-toggle" data-tid="${{tid}}" tabindex="0" role="button" aria-expanded="${{!isCol}}">`;
    groupPills += `<rect x="${{g.x}}" y="${{g.y - 32}}" width="${{pw}}" height="28" rx="8" fill="${{pFill}}" stroke="${{gStroke}}" stroke-width="1.3"/>`;
    groupPills += `<text x="${{g.x + 12}}" y="${{g.y - 13}}" font-size="14" font-weight="700" fill="${{pText}}">${{isCol ? '▸' : '▾'}} ${{esc(g.label)}}</text></g>`;
    if (isCol) {{
      const cnt = cards.filter(c => c.track === tid).length;
      body += `<text x="${{g.x + 18}}" y="${{g.y + 26}}" font-size="12.5" fill="${{isDark ? '#94A3B8' : '#64748B'}}">${{cnt}} trials collapsed — click Track header to expand</text>`;
    }}
  }}

  function resolveLabel(mx, my, pw, ph, vert) {{
    const free = (cx, cy) => {{
      const lx = cx - pw / 2, ty = cy - ph / 2;
      for (const [ox, oy, ow, oh] of obstacles) {{
        if (lx < ox + ow && lx + pw > ox && ty < oy + oh && ty + ph > oy) return false;
      }}
      return true;
    }};
    for (const off of [0, -30, 30, -60, 60, -90, 90]) {{
      const cx = vert ? mx : mx + off, cy = vert ? my + off : my;
      if (free(cx, cy)) {{ obstacles.push([cx - pw/2 - 4, cy - ph/2 - 4, pw + 8, ph + 8]); return [cx, cy]; }}
    }}
    for (const off of [-34, 34, -68, 68]) {{
      const cx = vert ? mx + off : mx, cy = vert ? my : my + off;
      if (free(cx, cy)) {{ obstacles.push([cx - pw/2 - 4, cy - ph/2 - 4, pw + 8, ph + 8]); return [cx, cy]; }}
    }}
    obstacles.push([mx - pw/2 - 4, my - ph/2 - 4, pw + 8, ph + 8]);
    return [mx, my];
  }}

  function orthoPath(x1, y1, s1, x2, y2, s2) {{
    const dx = x2 - x1, dy = y2 - y1;
    const sx = dx >= 0 ? 1 : -1, sy = dy >= 0 ? 1 : -1;
    if (s1 === s2 && (s1 === 'bottom' || s1 === 'top')) {{
      const drop = s1 === 'bottom' ? 26 : -26;
      const by = (s1 === 'bottom' ? Math.max(y1, y2) : Math.min(y1, y2)) + drop;
      const r = Math.min(14, Math.abs(dx) / 2, Math.abs(drop) - 2);
      const vd = drop > 0 ? 1 : -1;
      return [`M ${{x1}} ${{y1}} L ${{x1}} ${{by - vd*r}} Q ${{x1}} ${{by}} ${{x1 + sx*r}} ${{by}} L ${{x2 - sx*r}} ${{by}} Q ${{x2}} ${{by}} ${{x2}} ${{by - vd*r}} L ${{x2}} ${{y2}}`, (x1 + x2) / 2, by];
    }}
    if (Math.abs(dx) < 1 || Math.abs(dy) < 1) {{
      return [`M ${{x1}} ${{y1}} L ${{x2}} ${{y2}}`, (x1 + x2) / 2, (y1 + y2) / 2];
    }}
    const v1 = s1 === 'top' || s1 === 'bottom', v2 = s2 === 'top' || s2 === 'bottom';
    if (v1 && v2) {{
      const my = (y1 + y2) / 2, r = Math.min(16, Math.abs(dx) / 2, Math.abs(dy) / 2);
      return [`M ${{x1}} ${{y1}} L ${{x1}} ${{my - sy*r}} Q ${{x1}} ${{my}} ${{x1 + sx*r}} ${{my}} L ${{x2 - sx*r}} ${{my}} Q ${{x2}} ${{my}} ${{x2}} ${{my + sy*r}} L ${{x2}} ${{y2}}`, (x1 + x2) / 2, my];
    }}
    if (!v1 && !v2) {{
      const mx = (x1 + x2) / 2, r = Math.min(16, Math.abs(dx) / 2, Math.abs(dy) / 2);
      return [`M ${{x1}} ${{y1}} L ${{mx - sx*r}} ${{y1}} Q ${{mx}} ${{y1}} ${{mx}} ${{y1 + sy*r}} L ${{mx}} ${{y2 - sy*r}} Q ${{mx}} ${{y2}} ${{mx + sx*r}} ${{y2}} L ${{x2}} ${{y2}}`, mx, (y1 + y2) / 2];
    }}
    const r = Math.min(16, Math.abs(dx), Math.abs(dy));
    if (!v1 && v2) {{
      return [`M ${{x1}} ${{y1}} L ${{x2 - sx*r}} ${{y1}} Q ${{x2}} ${{y1}} ${{x2}} ${{y1 + sy*r}} L ${{x2}} ${{y2}}`, x2, (y1 + y2) / 2];
    }}
    return [`M ${{x1}} ${{y1}} L ${{x1}} ${{y2 - sy*r}} Q ${{x1}} ${{y2}} ${{x1 + sx*r}} ${{y2}} L ${{x2}} ${{y2}}`, (x1 + x2) / 2, y2];
  }}

  let edgePills = '';
  for (const e of DATA.edges) {{
    const s = map[e.fromNode], d = map[e.toNode];
    if (!s || !d) continue;
    if ((s.track && state.collapsed.has(s.track)) || (d.track && state.collapsed.has(d.track))) continue;
    const dim = (!matchesFilter(s) && !matchesFilter(d)) ? 0.18 : 1;
    const s1 = e.fromSide || 'bottom', s2 = e.toSide || 'top';
    const [x1, y1] = anchor(s, s1);
    const [x2, y2] = anchor(d, s2);
    let [pathD, mx, my] = orthoPath(x1, y1, s1, x2, y2, s2);
    const col = (e.color || '#2E5E4E').toUpperCase();
    const dashed = (col === '#9E474E' || col === '#2B6E73') ? 'stroke-dasharray="6 4"' : '';
    const sw = col === '#2E5E4E' ? 2.5 : 1.8;
    body += `<path opacity="${{dim}}" d="${{pathD}}" fill="none" stroke="${{col}}" stroke-width="${{sw}}" ${{dashed}} marker-end="url(#m_${{col.slice(1)}})"/>`;
    if (e.label) {{
      let ew = 0;
      for (const ch of e.label) ew += ch.charCodeAt(0) > 255 ? 14 : 8;
      const pw = Math.max(54, Math.ceil(ew + 24));
      const isVert = (s2 === 'top' || s2 === 'bottom') && s1 !== s2;
      [mx, my] = resolveLabel(mx, my, pw, 26, isVert);
      edgePills += `<g class="edge-pill" opacity="${{dim}}"><rect x="${{mx-pw/2}}" y="${{my-13}}" width="${{pw}}" height="26" rx="13" fill="${{isDark ? '#1E293B' : '#FFFFFF'}}" stroke="${{col}}" stroke-width="1.3"/><text x="${{mx}}" y="${{my+4.5}}" text-anchor="middle" font-size="13" font-weight="700" fill="${{col}}">${{esc(e.label)}}</text></g>`;
    }}
  }}

  for (const c of cards) {{
    if (c.track && state.collapsed.has(c.track)) continue;
    const pal = DATA.palette[c.status] || DATA.palette.partial;
    const dim = matchesFilter(c) ? 1 : 0.22;
    const sel = state.selected === c.id;
    const fill = isDark ? (c.status === 'pass' ? '#132A22' : c.status === 'fail' ? '#2B171A' : c.status === 'planned' ? '#13282A' : '#1E293B') : pal.fill;
    const tCol = isDark ? '#F1F5F9' : pal.text;
    const mCol = isDark ? '#CBD5E1' : pal.muted;
    const dash = pal.dash ? `stroke-dasharray="${{pal.dash}}"` : '';
    const sw = sel ? 3.2 : (c.status === 'pass' || c.status === 'root' ? 2 : 1.6);
    body += `<g class="node-g" data-id="${{c.id}}" opacity="${{dim}}" tabindex="0" role="button" aria-label="${{esc(c.title)}}">`;
    body += `<rect class="card-bg" x="${{c.x}}" y="${{c.y}}" width="${{c.width}}" height="${{c.height}}" rx="12" fill="${{fill}}" stroke="${{pal.hex}}" stroke-width="${{sw}}" ${{dash}}/>`;
    body += `<foreignObject x="${{c.x + 14}}" y="${{c.y + 10}}" width="${{c.width - 28}}" height="${{c.height - 20}}"><div xmlns="http://www.w3.org/1999/xhtml" class="card-wrap"><div class="card-t" style="color:${{tCol}}">${{pal.glyph}} ${{esc(c.title)}}</div><div class="card-d" style="color:${{mCol}}">${{esc(c.summary)}}</div></div></foreignObject></g>`;
  }}
  body += edgePills + groupPills + '</g>';
  svg.innerHTML = defs + body;

  svg.querySelectorAll('.node-g').forEach(el => {{
    const open = () => {{ state.selected = el.dataset.id; renderTree(); renderDrawer(); }};
    el.addEventListener('click', ev => {{ ev.stopPropagation(); open(); }});
    el.addEventListener('keydown', ev => {{ if (ev.key === 'Enter' || ev.key === ' ') {{ ev.preventDefault(); open(); }} }});
  }});
  svg.querySelectorAll('.grp-toggle').forEach(el => {{
    const tog = () => {{
      const tid = el.dataset.tid;
      state.collapsed.has(tid) ? state.collapsed.delete(tid) : state.collapsed.add(tid);
      renderTree();
    }};
    el.addEventListener('click', ev => {{ ev.stopPropagation(); tog(); }});
    el.addEventListener('keydown', ev => {{ if (ev.key === 'Enter' || ev.key === ' ') {{ ev.preventDefault(); tog(); }} }});
  }});
}}

function applyTransform() {{
  const vp = document.getElementById('vp');
  if (vp) vp.setAttribute('transform', `translate(${{state.tx}},${{state.ty}}) scale(${{state.zoom}})`);
  svg.classList.toggle('zoom-overview', state.zoom < 0.62);
}}

function fitView() {{
  const rect = stage.getBoundingClientRect();
  const sx = (rect.width - 40) / bounds.w;
  const sy = (rect.height - 50) / bounds.h;
  state.zoom = Math.max(0.25, Math.min(1.15, Math.min(sx, sy)));
  state.tx = (rect.width - bounds.w * state.zoom) / 2 - bounds.minX * state.zoom;
  state.ty = 24 - bounds.minY * state.zoom;
  applyTransform();
}}

let dragging = false, lx = 0, ly = 0;
stage.addEventListener('mousedown', e => {{ if (e.target.closest('.node-g,.grp-toggle')) return; dragging = true; lx = e.clientX; ly = e.clientY; }});
window.addEventListener('mousemove', e => {{ if (!dragging) return; state.tx += e.clientX - lx; state.ty += e.clientY - ly; lx = e.clientX; ly = e.clientY; applyTransform(); }});
window.addEventListener('mouseup', () => {{ dragging = false; }});
stage.addEventListener('wheel', e => {{
  e.preventDefault();
  const rect = stage.getBoundingClientRect();
  const mx = e.clientX - rect.left, my = e.clientY - rect.top;
  const factor = e.deltaY < 0 ? 1.12 : 0.89;
  const nz = Math.max(0.2, Math.min(2.5, state.zoom * factor));
  state.tx = mx - (mx - state.tx) * (nz / state.zoom);
  state.ty = my - (my - state.ty) * (nz / state.zoom);
  state.zoom = nz;
  applyTransform();
}}, {{ passive: false }});

document.querySelectorAll('[data-filter]').forEach(btn => btn.addEventListener('click', () => {{
  state.filter = btn.dataset.filter;
  document.querySelectorAll('[data-filter]').forEach(b => b.setAttribute('aria-pressed', String(b === btn)));
  renderTree();
}}));
document.getElementById('zoomIn').onclick = () => {{ state.zoom = Math.min(2.5, state.zoom * 1.18); applyTransform(); }};
document.getElementById('zoomOut').onclick = () => {{ state.zoom = Math.max(0.2, state.zoom * 0.84); applyTransform(); }};
document.getElementById('zoomFit').onclick = fitView;
document.getElementById('themeBtn').onclick = () => {{
  const cur = document.documentElement.getAttribute('data-theme');
  document.documentElement.setAttribute('data-theme', cur === 'dark' ? 'light' : 'dark');
  renderTree();
}};
window.addEventListener('keydown', e => {{ if (e.key === 'Escape' && state.selected) {{ state.selected = null; renderTree(); renderDrawer(); }} }});

renderTree();
renderDrawer();
fitView();
window.addEventListener('resize', fitView);
</script>
</body>
</html>
"""
    out_path = out_path.resolve()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(html_doc, encoding="utf-8")


def cmd_export_svg(args: argparse.Namespace) -> int:
    docs_dir = Path(args.docs_dir).resolve()
    tree_json = docs_dir / "tree.json"
    canvas_path = docs_dir / "TREE.canvas"
    project_title = ""
    if tree_json.exists():
        spec = _read_json(tree_json)
        project_title = spec.get("project", "")
        canvas = build_canvas(spec, compact=True)
    elif canvas_path.exists():
        canvas = _read_json(canvas_path)
    else:
        print(f"ERROR: Neither {tree_json} nor {canvas_path} found.", file=sys.stderr)
        return 1
    out_path = Path(args.output).resolve()
    vb_w, vb_h = _write_svg(canvas, out_path, project_title=project_title)
    print(f"Exported SVG -> {out_path} ({vb_w}x{vb_h})")
    return 0


def cmd_export_html(args: argparse.Namespace) -> int:
    docs_dir = Path(args.docs_dir).resolve()
    tree_json = docs_dir / "tree.json"
    if not tree_json.exists():
        print(f"ERROR: {tree_json} not found.", file=sys.stderr)
        return 1
    spec = _read_json(tree_json)
    out_path = Path(args.output).resolve()
    _write_html(spec, docs_dir / "TRIALS.md", out_path)
    print(f"Exported Interactive HTML -> {out_path}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="trial_tree",
        description="Local-first research experiment tracker (SVG + Interactive HTML + Markdown + optional Obsidian Canvas).",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_init = sub.add_parser("init", help="Scaffold a new Trial Tree docs directory")
    p_init.add_argument("docs_dir", help="Target docs directory (e.g. ./docs)")
    p_init.add_argument("--project", required=True, help="Project display name")
    p_init.add_argument("--canvas", action="store_true", help="Also generate optional Obsidian TREE.canvas")
    p_init.add_argument("--obsidian-config", action="store_true", help="Write fast-indexing .obsidian/app.json + CSS snippet")
    p_init.add_argument("--force", action="store_true", help="Overwrite existing files")
    p_init.set_defaults(func=cmd_init)

    p_render = sub.add_parser("render", help="Render TREE.svg + TREE.html (+ optional TREE.canvas) from tree.json")
    p_render.add_argument("docs_dir", help="Docs directory containing tree.json")
    p_render.add_argument("--canvas", action="store_true", help="Also write optional Obsidian TREE.canvas")
    p_render.set_defaults(func=cmd_render)

    p_val = sub.add_parser("validate", help="Validate tree.json, TREE.svg XML, overlaps, wikilinks, and line budgets")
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

    p_svg = sub.add_parser("export-svg", help="Render tree.json/TREE.canvas to a standalone publication-grade SVG")
    p_svg.add_argument("docs_dir", help="Docs directory containing tree.json or TREE.canvas")
    p_svg.add_argument("-o", "--output", required=True, help="Output .svg path")
    p_svg.set_defaults(func=cmd_export_svg)

    p_html = sub.add_parser("export-html", help="Render a standalone interactive TREE.html viewer")
    p_html.add_argument("docs_dir", help="Docs directory containing tree.json")
    p_html.add_argument("-o", "--output", required=True, help="Output .html path")
    p_html.set_defaults(func=cmd_export_html)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
