---
project: Compact-RAG
updated: 2026-12-08
tags: [research, trial-log, rag]
---

# Compact-RAG Trial Log

- **Overview**: [[OVERVIEW|OVERVIEW.md]] | **Canvas**: [[TREE.canvas|TREE.canvas]]
- **Quick Jump**: [[#T2. Track 2 · Reranking & Calibration|T2 (Active)]] · [[#Planned|Planned]] · [[#T1. Track 1 · Retrieval Baseline|T1]] · [[#T0. Scope & Kill Criteria|T0]]
- **Policy**: Judge every run against pre-locked Kill Criteria (MRR@10 ≥ 0.72, Recall@20 ≥ 0.90, p95 ≤ 60 ms); record Failure Type and Revisit Trigger for every failed or discarded branch.

---

## T0. Scope & Kill Criteria

### T0 Scope & Kill Criteria
- **Verdict**: PASS | **Files**: [[OVERVIEW|OVERVIEW.md]]
- **Change**: Locked Leave-One-Repo-Out (LORO) split and quantitative Kill Criteria before model selection.
- **Takeaway**: Eliminates chunk-overlap leakage across train and test splits.

---

## T1. Track 1 · Retrieval Baseline

### T1.1 Dense Bi-Encoder
- **Verdict**: PARTIAL (Bi-Encoder) / KILLED (HyDE) | **Files**: `scripts/eval_retrieval.py`
- **Change**: Benchmarked 384-d bi-encoder alone and with LLM HyDE query expansion.

| Variant | MRR@10 | Recall@20 | p95 Latency |
|---|---:|---:|---:|
| Dense Bi-Encoder | 0.58 | 0.81 | **14 ms** |
| Dense + HyDE | 0.61 | 0.83 | 310 ms (5× over budget) |

- **Takeaway**: Pure dense retrieval misses exact error codes and CLI flags; HyDE violates latency budget.

> [!warning] Failure Analysis & Revisit Trigger (HyDE)
> - **Failure Type**: Hypothesis / Method — LLM expansion adds 296 ms and hallucinates non-existent error codes.
> - **Revisit Trigger**: Revisit only for offline batch indexing where latency > 300 ms is acceptable.

### T1.2 BM25 + Dense RRF
- **Verdict**: PASS | **Files**: `scripts/eval_hybrid_rrf.py`
- **Change**: Fused BM25 lexical scores with Dense Bi-Encoder via RRF (k=60).

| Split | MRR@10 | Recall@20 | p95 Latency |
|---|---:|---:|---:|
| TechDocs-Bench | **0.69** (+0.11) | **0.92** (+0.11) | 19 ms |

- **Takeaway**: Clears Recall@20 ≥ 0.90 with 41 ms headroom left for a second-stage reranker.

---

## T2. Track 2 · Reranking & Calibration

### T2.1 Cross-Encoder v1
- **Verdict**: FAIL | **Files**: `scripts/eval_reranker_v1.py`
- **Change**: Added 22M-param Cross-Encoder over top-40 RRF candidates.

| Split | MRR@10 | p95 Latency | vs T1.2 |
|---|---:|---:|---|
| TechDocs-Bench | 0.41 | 43 ms | -0.28 regression |

- **Takeaway**: Immediate failure; inspection revealed `truncation="only_first"` silently clipped the query instead of the passage.

> [!warning] Failure Analysis & Revisit Trigger
> - **Failure Type**: Bug / Setup — tokenizer truncated queries to 32 tokens when passages exceeded 512 tokens.
> - **Revisit Trigger**: Fix truncation to `only_second` and rerun immediately (resolved in T2.2).

### T2.2 Cross-Encoder v2
- **Verdict**: PASS | **Files**: `scripts/eval_reranker_v2.py`
- **Change**: Fixed tokenizer truncation (`only_second`) and batched top-40 scoring on fp16.

| Split | MRR@10 | Recall@20 | p95 Latency |
|---|---:|---:|---:|
| TechDocs-Bench | **0.76** (+0.07) | **0.92** | **44 ms** |

- **Takeaway**: Clears all three Kill Criteria with 16 ms latency margin.

### T2.3 Confidence Abstain Gate
- **Verdict**: PARTIAL | **Files**: `scripts/eval_abstain_gate.py`
- **Change**: Temperature-scaled Cross-Encoder logits and abstained when top-1 probability < 0.70.

| Subset | Precision@1 | Coverage | ECE |
|---|---:|---:|---:|
| Overall | 0.76 | 100% | 0.041 |
| Conf ≥ 0.70 | **0.84** (+8 pp) | 72% | **0.024** |
| TableQA-Long | 0.58 | 64% | 0.089 |

- **Takeaway**: Abstention lifts precision to 84%, but long markdown tables still degrade recall by 18%.

---

## Planned
- **T3.1 Table-Aware Chunking**: Preserve markdown table headers across chunk boundaries to recover TableQA-Long recall.
- **T3.2 INT8 ONNX Reranker**: Quantize T2.2 Cross-Encoder to cut CPU p95 latency from 44 ms to < 25 ms.
- **T3.3 Hard-Negative Mining**: Mine near-miss API identifier pairs to push TechDocs-Bench MRR@10 above 0.80.
