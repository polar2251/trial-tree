```mermaid
flowchart TD
    T0("T0 Scope & Kill Criteria\nLock MRR@10 ≥ 0.72, p95 ≤ 60 ms, Recall@20 ≥ 0.90")
    subgraph G1 ["Track 1 · Retrieval Baseline"]
        direction TB
        T1_1("T1.1 Dense Bi-Encoder\nMRR@10 0.58 · Fast (14 ms) but misses exact IDs")
        T1_X("T1.1 HyDE Expansion\np95 310 ms (5× budget) · Hallucinated error codes")
        T1_2("T1.2 BM25 + Dense RRF\nMRR@10 0.69 · Recall@20 0.92 (19 ms)")
    end
    subgraph G2 ["Track 2 · Reranking & Calibration"]
        direction TB
        T2_2("T2.2 Cross-Encoder v2\nMRR@10 0.76 · p95 44 ms · Clears Kill Criteria")
        T2_1("T2.1 Cross-Encoder v1\nMRR@10 0.41 · Query/doc truncation bug")
        T2_3("T2.3 Abstain Gate\nHigh-conf precision 84% · Tables still weak")
    end
    subgraph G3 ["Track 3 · Queued Extensions"]
        direction TB
        T3_1("T3.1 Table-Aware Chunks\nPreserve markdown headers across long tables")
        T3_2("T3.2 INT8 ONNX Reranker\nCut CPU p95 latency from 44 ms to < 25 ms")
        T3_3("T3.3 Hard-Negative Mining\nMine near-miss API pairs to lift MRR@10 > 0.80")
    end
    T0 ==> T1_1
    T1_1 -. killed .-> T1_X
    T1_1 ==> T1_2
    T1_2 -. bug .-> T2_1
    T2_1 -. fix .-> T2_2
    T1_2 ==> T2_2
    T2_2 ==> T2_3
    T2_3 -. planned .-> T3_1
    T2_3 -. planned .-> T3_2
    T2_3 -. planned .-> T3_3
    classDef root fill:#F1F3F5,stroke:#5C6773,stroke-width:2px,color:#242B33
    classDef pass fill:#EAF4F0,stroke:#2E5E4E,stroke-width:2px,color:#18332A
    classDef partial fill:#EDF2F7,stroke:#3B5B78,stroke-width:1.5px,color:#1E3346
    classDef fail fill:#F9ECEE,stroke:#7C3238,stroke-width:1.5px,stroke-dasharray:5 4,color:#4D1D21
    classDef planned fill:#EBF5F6,stroke:#2B6E73,stroke-width:1.5px,stroke-dasharray:4 3,color:#183D40
    class T0 root
    class T1_1,T2_3 partial
    class T1_X,T2_1 fail
    class T1_2,T2_2 pass
    class T3_1,T3_2,T3_3 planned
    style G1 fill:#FAFBFC,stroke:#DCE2E8,color:#4A5568
    style G2 fill:#FAFBFC,stroke:#DCE2E8,color:#4A5568
    style G3 fill:#FAFBFC,stroke:#DCE2E8,color:#4A5568
```
