---
project: Compact-RAG
status: active
updated: 2026-12-08
tags: [research, trial-tree, overview, rag]
---

# Compact-RAG Overview

- **Trial Canvas**: [[TREE.canvas|Open TREE.canvas]] | **Trial Log**: [[TRIALS|TRIALS.md]]

## 1. Research Overview
1. **Problem**: Dense bi-encoders miss exact error codes and API identifiers in technical documentation, while full LLM rerankers exceed 60 ms latency budgets.
2. **Approach**: Combine BM25 + Dense Reciprocal Rank Fusion (RRF) with a lightweight Cross-Encoder reranker and a calibrated confidence abstention gate.
3. **Current Result**: T2.2 clears all Kill Criteria (MRR@10 0.76, Recall@20 0.92, p95 44 ms), and T2.3 raises high-confidence answer precision to 84%.

## 2. Current Status & Next
> [!tip] Active Frontier (2026-12-08)
> - **Best Baseline**: T2.2 Cross-Encoder v2 (MRR@10 0.76, p95 44 ms, Recall@20 0.92).
> - **Bottleneck**: Long markdown tables (>4k tokens) still drop recall by 18%.
> - **Next Branches**: [[TREE.canvas]] — T3.1 Table-Aware Chunking · T3.2 INT8 ONNX · T3.3 Hard-Negative Mining.

## 3. Experiment Trial Tree

![Trial Tree](TREE.svg)

## 4. Core Concepts
- **Two-Stage Retrieval**: Fast hybrid recall (BM25 + Dense RRF, top-40) followed by a compact Cross-Encoder reranker.
- **Calibrated Abstain Gate**: When top-1 reranker probability < 0.70, abstain rather than returning a low-confidence hallucination.
- **Strict Split Hygiene**: Hold out entire documentation repositories (Leave-One-Repo-Out) to prevent chunk-level leakage.

> [!info]- Benchmarks
> | Benchmark | Domain | Size | Key Challenge | Target Metric |
> |---|---|---|---|---|
> | **TechDocs-Bench** | API & CLI Docs | 12,400 queries | Exact error codes + flags | MRR@10, Recall@20 |
> | **TableQA-Long** | Spec Sheets | 1,850 queries | Multi-page markdown tables | Recall@20, p95 ms |

> [!note]- Glossary of Abbreviations
> | Term (Full Name) | Meaning |
> |---|---|
> | **RRF** (Reciprocal Rank Fusion) | Rank-based merging of lexical (BM25) and dense retrieval lists |
> | **MRR@10** (Mean Reciprocal Rank at 10) | Average inverse rank of the first relevant passage in top-10 |
> | **HyDE** (Hypothetical Document Embeddings) | Generating a synthetic answer with an LLM before embedding |
> | **LORO** (Leave-One-Repo-Out) | Holding out entire repositories to prevent near-duplicate leakage |
