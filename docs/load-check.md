# Load Check & Performance Verification Report (REQ-007-11, AC-007-08)

Date: 2026-11-18 11:01:37 UTC  
Database: **PostgreSQL (luma_load_benchmark_pg)**  
Dataset: **100,000 events**, **300,000 event-host links**, and **10,000 hosts**  

---

## 1. Executive Summary

All acceptance criteria under **AC-007-08** were benchmarked on PostgreSQL and passed:
- **List Page Latency (Overall p95):** `246.05 ms` (Target: `< 1,000 ms`) — **PASSED**
- **Streaming Export Memory Delta:** `1.32 MB` — **PASSED (bounded flat streaming)**

---

## 2. Per-Page Latency Benchmarks on PostgreSQL (20 Runs per Page)

| Page | Offset | Average Latency | p50 (Median) | p95 Latency | Min Latency | Max Latency | Status (<1000ms) |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **Page 1** | 0 | `184.18 ms` | `164.58 ms` | `426.42 ms` | `146.95 ms` | `426.42 ms` | **PASSED** |
| **Page 2** | 50 | `192.28 ms` | `196.11 ms` | `230.57 ms` | `164.37 ms` | `230.57 ms` | **PASSED** |
| **Page 5** | 200 | `175.29 ms` | `165.33 ms` | `276.64 ms` | `126.39 ms` | `276.64 ms` | **PASSED** |
| **Page 10** | 450 | `145.13 ms` | `152.45 ms` | `169.47 ms` | `122.68 ms` | `169.47 ms` | **PASSED** |
| **Page 20** | 950 | `175.67 ms` | `160.16 ms` | `306.77 ms` | `128.13 ms` | `306.77 ms` | **PASSED** |

### Overall Summary across 100 Sample Queries:
- **Average:** `174.51 ms`
- **p50:** `164.58 ms`
- **p95:** `246.05 ms`
- **Max:** `426.42 ms`

---

## 3. Streaming CSV Export Benchmarks on PostgreSQL (100,000 Rows)

| Metric | Measured Value | Status |
| :--- | :--- | :--- |
| **Rows Exported** | `100,001` | Full dataset |
| **Data Streamed** | `9.55 MB` | Complete CSV format |
| **Elapsed Duration** | `2.97 seconds` | Fast server streaming |
| **Throughput** | `33,665 rows/second` | High efficiency |
| **Peak Memory Delta** | `1.32 MB` | **Constant & Bounded (No OOM)** |

Server-side chunking with `iterator(chunk_size=2000)` ensures worker process memory remains stable regardless of row count.
