# Load Check & Performance Verification Report (REQ-007-11, AC-007-08)

Database: **PostgreSQL (`luma_load_benchmark_pg`)**  
Dataset: **100,000 events**, **300,000 event-host links**, and **10,000 hosts**  
Test Methodology: 2 separate complete benchmark runs against PostgreSQL scratch database.

---

## 1. Executive Summary

All acceptance criteria under **AC-007-08** passed in both runs:
- **List Page Latency (p95):** Run 1 = `372.70 ms` (max per-page p95: `756.32 ms`), Run 2 = `385.03 ms` (max per-page p95: `688.38 ms`) — All well below the `< 1,000 ms` SLA limit.
- **Streaming Export Memory Delta:** Flat `1.32 MB` in both runs across 100,001 rows — **PASSED (bounded server streaming, zero OOM risk)**.

---

## 2. Per-Page Latency Benchmarks on PostgreSQL (20 Runs per Page)

### Run 1 Benchmark Results
Timestamp: `2026-11-19 04:24:18 UTC`

| Page | Offset | Average Latency | p50 (Median) | p95 Latency | Min Latency | Max Latency | Status (<1000ms) |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **Page 1** | 0 | `278.11 ms` | `252.58 ms` | `756.32 ms` | `207.24 ms` | `756.32 ms` | **PASSED** |
| **Page 2** | 50 | `228.99 ms` | `230.81 ms` | `267.18 ms` | `194.55 ms` | `267.18 ms` | **PASSED** |
| **Page 5** | 200 | `224.66 ms` | `220.19 ms` | `276.81 ms` | `199.12 ms` | `276.81 ms` | **PASSED** |
| **Page 10** | 450 | `228.00 ms` | `221.88 ms` | `263.07 ms` | `201.44 ms` | `263.07 ms` | **PASSED** |
| **Page 20** | 950 | `251.36 ms` | `241.58 ms` | `372.70 ms` | `204.30 ms` | `372.70 ms` | **PASSED** |

- **Run 1 Streaming Export:** 100,001 rows in `4.46 seconds` (`22,415 rows/second`), volume `9.55 MB`, peak memory delta `1.32 MB`.

---

### Run 2 Benchmark Results
Timestamp: `2026-11-19 04:25:35 UTC`

| Page | Offset | Average Latency | p50 (Median) | p95 Latency | Min Latency | Max Latency | Status (<1000ms) |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **Page 1** | 0 | `285.37 ms` | `262.72 ms` | `688.38 ms` | `219.14 ms` | `688.38 ms` | **PASSED** |
| **Page 2** | 50 | `241.11 ms` | `237.15 ms` | `281.05 ms` | `209.36 ms` | `281.05 ms` | **PASSED** |
| **Page 5** | 200 | `242.10 ms` | `239.78 ms` | `282.57 ms` | `213.93 ms` | `282.57 ms` | **PASSED** |
| **Page 10** | 450 | `247.23 ms` | `241.81 ms` | `281.94 ms` | `215.23 ms` | `281.94 ms` | **PASSED** |
| **Page 20** | 950 | `268.08 ms` | `260.32 ms` | `385.03 ms` | `211.71 ms` | `385.03 ms` | **PASSED** |

- **Run 2 Streaming Export:** 100,001 rows in `3.61 seconds` (`27,670 rows/second`), volume `9.55 MB`, peak memory delta `1.32 MB`.

---

## 3. Summary & Comparison

| Metric | Run 1 | Run 2 | Target / SLA | Status |
| :--- | :--- | :--- | :--- | :--- |
| **Page 1 p95** | `756.32 ms` | `688.38 ms` | `< 1,000 ms` | **PASSED** |
| **Page 2 p95** | `267.18 ms` | `281.05 ms` | `< 1,000 ms` | **PASSED** |
| **Page 5 p95** | `276.81 ms` | `282.57 ms` | `< 1,000 ms` | **PASSED** |
| **Page 10 p95** | `263.07 ms` | `281.94 ms` | `< 1,000 ms` | **PASSED** |
| **Page 20 p95** | `372.70 ms` | `385.03 ms` | `< 1,000 ms` | **PASSED** |
| **Export Duration** | `4.46 s` | `3.61 s` | `< 10.0 s` | **PASSED** |
| **Export Throughput**| `22,415 rows/s`| `27,670 rows/s`| `> 10,000 rows/s` | **PASSED** |
| **Peak Memory Delta**| `1.32 MB` | `1.32 MB` | Bounded Flat | **PASSED** |

Server-side chunking (`iterator(chunk_size=2000)`) guarantees zero memory spikes or OOM risk under heavy volume.
