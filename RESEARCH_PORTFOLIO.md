# HyperYam | Research Portfolio

**Independent Technology Development** · Selected historical benchmark highlights · 23 December 2026

[Visit HyperYam and explore the interactive research demonstrations](https://hyperyam.com)

HyperYam develops six experimental research technologies. **Regulation** is available as an Open-Source Research Release (Regulation v0.1.1-experimental, MIT License). **Signal, Pattern Core, Pattern Memory, Event Core and Grid** are proprietary Research Previews.

## Selected benchmark highlights

The most striking recorded results are placed first for readability. The order is editorial, not a scientific ranking: the technologies address different tasks, use different metrics and were evaluated in different experiments.

| Technology | Recorded highlight | Essential qualification |
|---|---|---|
| **Grid** | **76,000 modeled nodes; 918,045 → 0 discarded tasks** from 10,133,334 generated tasks. In a separate stress case: 1,048,800 → 0 discards per seed. | Synthetic fixed-blockade task models; pending work remained and computational cost increased in Grid V38. |
| **Pattern Memory** | **0 → 2,976/3,000 (99.20%)** original Rare-pattern recall after an environment shift; **99.47%** shifted-pattern recall. A selected checkpoint recorded **1,000/1,000 hits at 2.298 µs median query latency**. | Native C++ synthetic tests. The 100% result is one checkpoint; overlap remains a limitation. |
| **Pattern Core** | **2.713–2.733 µs median query time** across 10,000–1,000,000 training events, with 97.9–99.5% standard recall. Separate vector test: **2.251 µs**, 100% standard recall and **8.88 MB RSS increase** at one million events. | Distinct protocols; RSS increase is not total RAM. Rare and overlapping patterns remain harder. |
| **Event Core** | **102.1858 → 1.4208 ms** mean adapter tick time in the final 100 ticks, approximately **71.9×** lower than the earlier build. | Single-threaded synthetic workload; same final checksum and audit/log counts. |
| **Regulation** | **0.831 vs. 0.736** normalized simulation throughput under combined disturbances, with **30/30 paired wins** against the adaptive circuit breaker. Separate torus replication: 0.822 vs. 0.666. | Historical synthetic agent simulations; weaker results under environment change. |
| **Signal** | **100/100 steps detected**, **3/300 false step alarms**; separately, a 300 ms target delay recovered as 300 ms from decoded MP4 timestamps. | Retrospective synthetic holdout and generated files; not robust real-time detection. |

[Explore the HyperYam Research Release and Research Previews](https://hyperyam.com)

## Grid — Research Preview

Experimental task routing and queue regulation. The following two results are from separate simulations, not a single integrated deployment.

**Grid V38 fixed-routing comparison:** serial native C++, 76,000 modeled nodes, 20 neighbors, 100 ticks, fixed blockade, identical workload of 10,133,334 generated tasks.

| Recorded outcome | Reference | Fixed rerouting |
|---|---:|---:|
| Discarded tasks | 918,045 | **0** |
| Completed tasks | 8,941,067 | 10,014,107 |
| Still pending | 274,222 | 119,227 |
| Measured loop time | 26.09 ms | 85.34 ms |

The zero-discard outcome is specific to the tested blockade and workload. More tasks were completed at higher computational cost, and outstanding work remained. Loop time includes initialization but excludes graph construction. Modeled nodes are not physical servers.

A separate Grid V36-A4 stress study recorded **1,048,800 → 0 discarded tasks per seed** in its 76,000-node, 20-neighbor contiguous-blockade case (360 ticks, three seeds; 19,000 tasks still pending). The full documented matrix contained 270 runs. At higher nominal inflow, loss-free behavior did not hold generally.

In the Grid V38 explicit-message comparison, the same modeled task outcome was obtained with 152 million counted in-memory messages and 375.71 ms measured loop time. This is not physical network traffic or a network-throughput claim.

**Separate closed-loop FIFO comparison:** feedback reduced peak queue depth from 270 to **24**, increased essential delivery from 98.9% to **100%**, and reduced expiries from 1,056 to zero under the recorded simulated workload.

Limitations: neither experiment establishes real network throughput, physical network latency, universal loss-free routing, or the performance of a combined product.

**Evidence.** Historical Grid results report: Grid V38 fixed-routing and explicit-message comparisons, Grid V36-A4 stress matrix, and Grid Closed Loop v1. The experiments represent different components, not an integrated deployment.


## Pattern Memory — Research Preview

Experimental protection against eviction of previously observed patterns. Native C++ Pattern Memory A2b comparison with and without the protection, Ubuntu/WSL2, synthetic 128-dimensional data, 24 runs, 500,000 insertions per run.

| Rare-pattern scenario at end of environment B block (AABAA) | Unprotected | Protected |
|---|---:|---:|
| Original A recall | 0/3,000 (0%) | **2,976/3,000 (99.20%)** |
| Shifted B recall | 2,206/3,000 (73.53%) | **2,984/3,000 (99.47%)** |
| Rare query latency (mean of checkpoint P50 values) | 2.058 µs | 2.079 µs |

**Single-checkpoint result: 1,000/1,000 correct shifted-B pattern queries at 2.298 µs median query latency (P95: 2.884 µs).** This was the protected Rare AABAA run, seed 3003, after 228,000 insertions in block 3 (training and evaluation on B). The same checkpoint recorded no wrong or rejected pattern queries and no false accepts in either of the two 1,000-query noise groups. It is a selected checkpoint, not a 100% average across seeds or a worst-case timing result.

The protection retained 10, 12 and 14 pre-shift A representatives across the three initializations; the unprotected reference retained none. No false accepts were recorded for either noise group in the archived Rare switch series. Across the same fine-diagnostic protocol, the mean of checkpoint median insertion times was 18.131 µs without protection and 19.096 µs with protection. The corresponding Overlap query means were 2.185 and 2.187 µs.

Estimated model-storage overhead was approximately 1.9–2.0 kB in this comparison; this is not total process RSS.

Limitations: protection did not improve the tested overlap endpoint (original A: 0/3,000 in both versions; shifted B: 2,701/3,000 (90.03%) in both; 314/3,000 B-like noise queries falsely accepted in both). External benchmark class assignments and generated patterns do not establish real-data generalization.

**Additional, separate persistence test:** final Rare recall was 2,986/3,000 (99.53%) with persistence versus 2,954/3,000 (98.47%) after reset. Overlap was 2,791/3,000 (93.03%) in both, with 320/3,000 pattern-like false accepts. This uses a different evaluation protocol and must not be pooled with the Rare switch results above.

**Evidence.** Archived native C++ fine-diagnostic results and version comparison; the selected checkpoint was checked directly against `fein_rare_3003_AABAA_experiment_punkte.csv` (event 228000, B evaluation). Historical Pattern Memory results report for the aggregate and separate persistence comparisons.


## Pattern Core — Research Preview

Experimental streaming pattern representation and retrieval. The archived native Pattern Core A2b streaming comparison used synthetic data and a budget of up to 512 representatives.

| Standard workload (training events) | Recall | Query P50 | Query P95 | Process RSS (steady/peak) |
|---|---:|---:|---:|---:|
| 10,000 | 99.5% | 2.713 µs | 3.416 µs | 5,300 KiB |
| 100,000 | 97.9% | 2.717 µs | 3.270 µs | 6,012 KiB |
| 1,000,000 | 98.8% | 2.733 µs | 3.424 µs | 13,052 KiB |

**Median query latency remained close to 2.7 µs across these three workloads (a 100× increase in training-stream size).** The one-million-event case refers to training-stream size, not one million timed queries. Process memory increased with workload size. Both random and pattern-like noise were fully rejected in these standard tests under the shared benchmark protocol (1,000 queries per noise category at 10k and 100k; 250 per category at 1M). Online K-Means and DenStream also achieved full rejection in these tests.

In a separate three-replicate experiment, each using 100,000 synthetic training events and 1,000 held-out pattern queries plus 1,000 random-noise queries, the recorded recall and random-noise rejection were both 100% in all three replicates under the benchmark's external decision rules. All reached 512 representatives; the target of 50–120 was not met.

### Streaming comparison at 100,000 standard training events

The four implementations used the same input order, a cap of 512 representatives and a shared external calibration protocol.

| Method | Recall | Median query time | Median update time |
|---|---:|---:|---:|
| Pattern Core A2b Original | 97.9% | 2.717 µs | 23.412 µs |
| Online K-Means | 99.9% | 19.567 µs | 19.762 µs |
| BIRCH | 20.0% | 0.598 µs | 0.810 µs |
| DenStream | 99.7% | 0.990 µs | 85.289 µs |

Across the three standard workloads, the tested Online K-Means implementation had approximately 7.20–7.46× the median single-query latency of Pattern Core A2b, but higher recall, lower process RSS and faster median updates. DenStream had faster standard queries. This is not a general speed or memory advantage.

Pattern Core A2b reached **72.2% recall on Rare** and **90.6% on Overlap** in separate 100,000-event streaming scenarios. On Overlap, it falsely accepted **95 of 1,000** pattern-like noise queries. The representative cap does not specify a common memory budget in bytes. Timing and recall apply to the tested implementations and settings.

### Separate archived vector search benchmark

The 2 December 2026 experiment used synthetic 128-dimensional Float32 data on Ubuntu/WSL2, with separate calibration and test queries. It recorded Pattern Core A2b, Pattern Core A4, FAISS IVF-PQ, HNSW, LSH and exact search (FAISS IndexFlatIP). The following are archived measurements, **not an equivalent-workload leaderboard**.

| Method (1 million standard training events) | Reported recall | Reported query P50 | Reported process RSS increase | Serialized index |
|---|---:|---:|---:|---:|
| Pattern Core A2b Original | 100% | 2.251 µs | 8.88 MB | Not available |
| Pattern Core A4 (separate historical variant) | 99.2% | 31.438 µs | 9.07 MB | Not available |
| HNSW | 100% | 29.07 µs | 777.78 MB | 660.56 MB |
| FAISS IVF-PQ | 100% | 100.04 µs | 119.26 MB | 24.26 MB |
| LSH | 99.6% | 778.23 µs | 120.72 MB | 64.05 MB |
| Exact search (FAISS IndexFlatIP) | 100% | 3,013.55 µs | 1,021.08 MB | 512.00 MB |

Pattern Core A2b retained 512 representatives at one million input events (0.0512% of the event count). This is not a statement about preserved information or equivalent retrieval functionality. Pattern Core A2b uses representative-based class assignment; the reference indexes return original-vector identities and use different pattern acceptance rules. Pattern Core A2b timed individual calls; the reference methods timed batches and reported batch time per query. RSS increases use different process and loading procedures and are not total RSS or serialized index sizes. No speedup or memory-saving factor across these methods is claimed.

Recorded reference configurations: HNSW M=16, ef_construction=200, ef_search=100; FAISS IVF-PQ m=16, 8-bit codes, nlist=256 and nprobe=16 at one million events; LSH eight tables of twelve bits. ScaNN was not measured. The Pattern Core A2b vector-test overlap figure is deliberately not used as a headline because its acceptance rule differs from the shared streaming test. The applicable streaming Overlap recall is **90.6%**, with its documented false accepts.

**Evidence.** Streaming comparison, `results_raw.csv`, common-budget profile with shared external calibration. Vector comparison, `BERICHT_FAIRER_VERGLEICH.md`, `results_baselines.csv` and final the archived corrected RSS results CSV; one-million-event rows cross-checked against the archived CSVs.


## Event Core — Research Preview

Experimental management of scheduled interventions and state changes.

In an archived single-threaded native C++ comparison (Event Core v0.3 versus Event Core v0.3.1), approximately 265 interventions per tick were supplied over 600 ticks in a synthetic workload.

| Mean adapter tick time | Earlier version | Revised version |
|---|---:|---:|
| First 100 ticks | 4.7554 ms | 1.8126 ms |
| Last 100 ticks | 102.1858 ms | **1.4208 ms** |

The final checksum and audit/log entry counts matched in both runs (158,671 audit entries and 314,358 log entries). In a separate acceptance comparison, 28 D1–D3 pairs were byte-identical. The approximately 71.9× ratio applies only to the last 100-tick mean in this experiment.

Limitations: the timing excludes observation generation. It is not a tail-latency measurement or a general scheduler benchmark; memory durability and concurrent administrative use are not established.

**Evidence.** Archived Event Core S2b performance and acceptance reports; single-threaded C++17 execution (GCC 13.3.0).


## Regulation — Multi-Agent Regulation

An experimental approach to multi-agent system stability inspired by Le Chatelier's principle.

| Historical synthetic scenario | HyperYam Regulation | Adaptive circuit breaker |
|---|---:|---:|
| Combined disturbances | 0.831 | 0.736 |
| Environment change | 0.812 | 0.867 |

The table reports mean normalized simulator throughput across 30 held-out seeds per scenario. HyperYam Regulation led in all 30 paired runs under combined disturbances, a scenario excluded from parameter tuning. Under environment change, the adaptive circuit breaker led on average.

The separate four-dimensional torus experiment used 81 nodes, eight neighbors per node and 30 fresh seeds per arm. Regulation scored **0.822 vs. 0.666** under combined disturbances and **0.757 vs. 0.890** under environment change. Both comparisons use simulated agents. Parameter transfer and adaptation to changing environments remain open questions.

An approximate reproduction on the original 100-node, six-neighbor graph returned **0.832 vs. 0.736** (combined disturbances) and **0.806 vs. 0.867** (environment change). The original parameters were available only to three decimal places; exact reproduction is not established.

In the separate 81-node torus diagnostic, targeted edge restriction outperformed random restriction in all 30 paired runs for each of four propagation-related scenarios. The results were 0.922 vs. 0.746 (contagion), 0.926 vs. 0.841 (runaway), 0.822 vs. 0.588 (combined disturbances) and 0.758 vs. 0.510 (cascade). This diagnostic is not the adaptive circuit breaker comparison; the subsequent restriction schedules may diverge through feedback. The full topology replication comprised 3,150 simulation runs of 300 ticks, including controls and alternative topologies.

A separate archived retuning study (`out10`, three repetitions across four conditions) reported positive aggregate throughput differences in all 12 cells, ranging from +0.036 to +0.083; combined-disturbance differences ranged from +0.114 to +0.207. In the harsh condition, both regulators became stuck in 30/30 runs. These are condition-specific synthetic findings, not real-world AI safety measurements.

**Evidence.** Historical fleet benchmark, `out4/results4.md`, sections 1 and 3. Topology replication, the archived Regulation topology replication report, primary results for the 81-node torus.

Additional evidence: topology replication report and archived regulation source/test audit (`out10`). The original fleet scores are retained from the supplied research reports; the underlying original `out4` raw rows were not re-read for this overview.


## Signal — Research Preview

Experimental signal diagnostics and event detection.

- **100/100 steps detected** in a retrospective synthetic holdout (Signal BA-07.2b).
- **3/300 false step alarms** across outliers, ramps and temporary changes.
- A separate controlled MP4 experiment recovered a target constant offset of **300 ms as 300 ms** from decoded timestamps.

Other selected, separate experiments:

- **96/96 ideal drift cases detected**, with decisions withheld for all 96 slow-period cases (Signal BA-05.2). Under tested nonzero noise levels, Signal BA-05.3 detected **0/96** drift cases; robust weak-signal detection is not established.
- In generated MP4 files, the target 8 s oscillation was estimated at 7.926 s. The separate mixed clip produced estimates of 8.056 s and 11.102 ms/s (12 events over 22 s).
- In a synthetic heavy-clutter pairing test (100 seeds per scenario), mean false pairings fell from 26.64 to 12.32, precision increased from 50.97% to 70.03%, and recall from 53.20% to 55.24%. In deceptive high-quality clutter, recall fell from 65.80% to 52.33% without a precision gain.

Limitations: the step result is retrospective. A different prospective test produced 34/120 false provisional reports. Generated clips are not field recordings; robust real-time detection is not established.

**Evidence.** Archived Signal results report, Signal BA-07.2b, Signal BA-05.2/05.3, Signal PTS/Long-Fix and stress quality/neighbor-gate experiments.

## Research scope and rights

All figures above refer to specific archived experiments. No common cross-technology performance metric is implied. The measured results describe specific implementations and test conditions, not production readiness or independent external replication. No new benchmark was conducted for this overview. The underlying evidence for the proprietary research previews remains private; their results are reported as project-recorded findings, not independent external validation.

The MIT License applies to the specifically released Regulation v0.1.1-experimental snapshot. Signal, Pattern Core, Pattern Memory, Event Core and Grid remain proprietary — all rights reserved. This overview does not grant access or licenses to their implementations and does not extend the MIT license to those technologies.

Critical technical feedback on the research and its limitations is welcome.

[Visit the HyperYam website](https://hyperyam.com)
