# Trial Tree Templates & Schema

Reference schemas for `docs/tree.json`, `docs/OVERVIEW.md`, `docs/TRIALS.md`, and `docs/archive/T{N}.md`. Adapt prose language to match the user's conversation language.

---

## 1. `docs/tree.json` (Single Source of Truth for `render`, `export-svg`, `export-mermaid`)

```json
{
  "project": "Demo ML Research",
  "updated": "2026-12-08",
  "dashboard": {
    "best": "T2.1 Hybrid Reranker (MRR@10 0.74, Latency 42 ms)",
    "bottleneck": "Long-context tables (>4k tokens) still drop recall by 18%",
    "next": "T3.1 Table-Aware Chunking · T3.2 Quantized Cross-Encoder"
  },
  "tracks": [
    { "id": "G1", "label": "Track 1 · Retrieval Baseline" },
    { "id": "G2", "label": "Track 2 · Reranking & Calibration" },
    { "id": "G3", "label": "Track 3 · Queued Extensions" }
  ],
  "nodes": [
    {
      "id": "T0",
      "track": null,
      "title": "T0 Scope & Metrics",
      "summary": "Lock MRR@10 ≥ 0.70, p95 ≤ 60 ms Kill Criteria",
      "status": "root",
      "col": 0,
      "log_heading": "T0 Scope & Metrics"
    },
    {
      "id": "T1_1",
      "track": "G1",
      "title": "T1.1 Dense Bi-Encoder",
      "summary": "MRR@10 0.58 · Fast (14 ms) but misses exact IDs",
      "status": "partial",
      "col": 0,
      "log_heading": "T1.1 Dense Bi-Encoder"
    },
    {
      "id": "T1_X",
      "track": "G1",
      "title": "T1.1 HyDE Query Expansion",
      "summary": "Latency 310 ms (5× budget) · Hallucinated terms",
      "status": "fail",
      "col": 1,
      "log_heading": "T1.1 Dense Bi-Encoder"
    }
  ],
  "edges": [
    { "from": "T0", "to": "T1_1", "kind": "main" },
    { "from": "T1_1", "to": "T1_X", "kind": "fail", "label": "killed" }
  ]
}
```

### Valid Field Values
- `status`: `"root"` (`#5C6773`), `"pass"` (`#2E5E4E`), `"partial"` (`#3B5B78`), `"fail"` (`#7C3238`), `"planned"` (`#2B6E73`).
- `col`: `0` (Main Spine), `1` (Right Side Branch — failures or parallel track), `2` (Far-Right Branch — parallel or queued candidate).
- `edge.kind`: `"main"` (`#2E5E4E`), `"partial"` (`#3B5B78`), `"fail"` (`#7C3238`), `"fix"` (`#3B5B78`), `"planned"` (`#2B6E73`).

---

## 2. `docs/OVERVIEW.md` (Target: ≤ 100 lines)

```markdown
---
project: <Project Name>
status: active
updated: YYYY-MM-DD
tags: [research, trial-tree, overview]
---

# <Project Name> Overview

- **Trial Canvas**: [[TREE.canvas|Open TREE.canvas]] | **Trial Log**: [[TRIALS|TRIALS.md]]

## 1. Research Overview
1. **Problem**: Core limitation of prior approaches (1–2 concise sentences).
2. **Approach**: Key idea or architectural mechanism.
3. **Current Result**: Strongest verified outcome to date.

## 2. Current Status & Next
> [!tip] Active Frontier (YYYY-MM-DD)
> - **Best Baseline**: T1.2 — key metrics.
> - **Bottleneck**: Current unresolved limitation.
> - **Next Branches**: [[TREE.canvas]] — T2.1 · T2.2.

## 3. Core Concepts
3–5 concise bullets explaining the shared schema, architecture, or evaluation protocol.

> [!info]- Datasets & Benchmarks
> | Dataset | Domain | Size | Key Inputs | Target |
> |---|---|---|---|---|
> | **Dataset A** | ... | ... | ... | ... |

> [!note]- Glossary of Abbreviations
> | Term (Full Name) | Meaning |
> |---|---|
> | **ABBR** (Full English Name) | Project-specific or easily confused term only |
```

---

## 3. `docs/TRIALS.md` (Target: ≤ 300 lines active)

```markdown
---
project: <Project Name>
updated: YYYY-MM-DD
tags: [research, trial-log]
---

# <Project Name> Trial Log

- **Overview**: [[OVERVIEW|OVERVIEW.md]] | **Canvas**: [[TREE.canvas|TREE.canvas]]
- **Quick Jump**: [[#T1. Track 1|T1]] · [[#Planned|Planned]]
- **Policy**: Judge every run against pre-locked Kill Criteria; log failure type and revisit trigger for every failed or discarded branch.

---

## T1. Track 1

### T1.1 Experiment Name
- **Verdict**: FAIL | **Files**: [run_t1.py](../scripts/run_t1.py) · [report.json](../outputs/t1_report.json)
- **Change**: What was changed and why (1–2 lines).

| Split | Result | vs Baseline |
|---|---|---|
| Val | Metric 0.42 | Below 0.70 threshold |

- **Takeaway**: Concise 1-line conclusion.

> [!warning] Failure Analysis & Revisit Trigger
> - **Failure Type**: Bug / Setup *(or Hypothesis / Method)* — exact root cause.
> - **Revisit Trigger**: Concrete condition under which reviving this branch makes sense.

---

## Planned
- **T2.1 Candidate Branch A**: 1-line goal.
- **T2.2 Candidate Branch B**: 1-line goal.
```
