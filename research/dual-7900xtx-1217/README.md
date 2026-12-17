# Almond on a dual RX 7900 XTX box: DeepSeek-V4.1-Flash-1214, Unsloth GGUFs, speed research

Status: **parked 2026-12-17.** Everything measured on 2026-12-16 and 2026-12-17 is recorded here.
Branch `autoresearch/261217-almond-speed`, based on upstream `vincalkr/Almond` main at `dbf3c99`.

Headline (UD-IQ1_M, real prose prompts): generation 12.6 -> 20.6 tok/s, prompts 1.4x to 2.6x faster,
short prompts 6.8 -> 19.6 tok/s. Quality checks unchanged.

## 1. The box

| Part | Detail |
|---|---|
| GPUs | 2x Radeon RX 7900 XTX (gfx1100, 24 GiB each), each on PCIe 3.0 x8 (~6 to 7.4 GB/s host to device) |
| Display card | PCI bus 0a = HIP device 0. Used as the *peer* (second) card: `"gpu": [1, 0]` |
| CPU | Ryzen 9 5950X, 16 cores, AVX2 (no AVX-512) |
| RAM | 125 GiB DDR4, ~38.5 GB/s |
| Disk | Kingston NV3 NVMe on PCIe 3, ~2 to 3 GB/s sequential, ~4.4 ms per random 10 MiB read |
| Software | ROCm 7.15 (user-space install), Linux 6.8, Almond `build-hip-fused` |

Compared with the Almond author's box this one has slower RAM, a much slower NVMe, PCIe 3 instead of 5
and no AVX-512. Most of what follows is about working around those four things.

## 2. Model

`unsloth/DeepSeek-V4.1-Flash-1214-GGUF`, quant **UD-IQ1_M**: 250.4 GB in 5 shards, expert weights 139.8 GB,
Engram table IQ4_NL in shard 5. 40 layers x 384 experts, top-k 6.

Expert quant mix by layer count (gate / up / down):

| Layers | gate | up | down |
|---|---|---|---|
| 5 | IQ1_S | IQ1_S | IQ1_S |
| 15 | IQ1_S | IQ1_S | IQ2_XXS |
| 10 | IQ2_XXS | IQ2_XXS | IQ2_S |
| 8 | IQ2_XXS | IQ2_XXS | IQ2_XS |
| 2 | IQ2_XS | IQ2_XS | IQ2_XS |

Earlier quants tested on the same box and then deleted: UD-Q2_K_XL (12-16) and UD-IQ2_XXS (12-17).

Runtime memory layout with the tuned config: RAM arena 104 GiB holds 12,729 experts, file tier 294,
card 0 about 16.3 GiB of expert slots (~2,200 experts), peer card 22 GiB (2,948 experts).

## 3. Code changes on this branch

Four commits on top of upstream (`git log dbf3c99..`), 10 files, +366 / -29.

### `a60891e` Unsloth GGUF support
Upstream Almond targets its own packs. To load Unsloth's files:
- `include/almond/artifact/gguf_reader.hpp`: accept a metadata-only first shard that ends before the
  aligned data start; IQ1_S tensor size (256 elements / 50 bytes).
- `src/ds41/ds41_engram.cpp/.hpp`: Q5_K Engram table rows (176 B per row). Bit-exact against ggml on 2,000 rows.
- `src/kernels/cuda/iq_kernels.cu`, `native_mmvq.cu`: IQ1_S (type 19) expert kernels (`vec_dot_iq1_s`,
  `Fmt<19>`, `dq_iq1_s`, gate/up and MMVQ lists); IQ3_S (21) and IQ1_S (19) allowed as the expert *down* type.
- `src/prefill/moe_mmq.cu`: IQ1_S in the prompt MMQ path (20 layers were falling back to MMVQ).
  `ALMOND_CHUNK_CHECK=0` relative error: MMQ 1.78% vs MMVQ 1.76%, i.e. the same.

### `364473d` Faster expert-cache seed / reclaim
`src/ds41/ds41_moe.cpp`: reader threads copy their pinned buffers straight to the VRAM slots with
`cudaMemcpy`, outside the mutex; 16 readers (`ALMOND_SEED_THREADS`). Seed 9.2 s -> 7.5 s (now NVMe-bound).

### `2b02adb` Loan sized to the prompt batch
`src/ds41/ds41_generate.cpp`: `ALMOND_SERVE_LEND_ADAPT=1`. A prompt batch borrows VRAM from the expert cache.
Upstream lends a fixed amount, or releases the whole cache and re-seeds it from disk afterwards.
Now the loan is `max(lend_gib, max(1, vram_margin) + 4.3 + 0.3 + 0.95 * batch_width / 1024)` GiB.
Also `ALMOND_SEED_PROF` and opt-in buffered seed reads (`ALMOND_SEED_BUFFERED=1`, no gain here).

### `6d0f57d` CPU share for prompt chunks
`src/ds41/ds41_moe.cpp`, `fork_weighted_sum.cuh`, `iq_kernels.hpp`.
In a prompt chunk, routing is very skewed: at 1.2K tokens 51% of the touched experts handle 8 rows or
fewer; at 8K, 21%. Streaming a 9 MB expert over PCIe 3 to compute 3 rows is a bad trade.
`chunk_cpu_plan` picks arena experts that are not in VRAM, in ascending row count, and hands them to the
CPU pool (`run_split_multi_native`) on a `std::async` thread while the card streams the busy ones.
`chunk_cpu_join` uploads the rows and scatters them into the chunk's output (`scatter_rows` kernel).

| Env | Meaning |
|---|---|
| `ALMOND_CHUNK_CPU_ROWS` | 0 off, N>0 fixed row threshold, **-1 auto** (take experts while CPU time <= remaining stream time) |
| `ALMOND_CHUNK_CPU_MIN` | smallest chunk that uses it (64) |
| `ALMOND_CHUNK_CPU_MAXROWS`, `_GIBS` (link speed, 5.9), `_ROWMS` (start of the ms-per-row EMA, 0.18) | tuning |
| `ALMOND_CHUNK_CPU_PROF=1` | per-prompt line: experts on CPU, pool ms, how long the card waited |
| `ALMOND_CHUNK_ROWHIST=1` | diagnostic row histogram |

## 4. Tuned configuration

`configs/ds41-iq1m.json` is the tuned config; `configs/ds41-iq1m-before-ar.json` is what it replaced.
The whole difference:

| Setting | Before | After | Effect |
|---|---|---|---|
| `ALMOND_VRAM_BG` | 1 | **0** | generation +61% |
| `ALMOND_PEER_GIB` | 19 | **22** | generation +8% |
| `ALMOND_TIER_BATCH_PCIE` | (1) | **0** | short prompts ~3x, generation -3% |
| `ALMOND_SERVE_BATCH_KEEP` | 1024 | **1000000** | with LEND_ADAPT: no cache rebuild after prompts |
| `ALMOND_SERVE_LEND_ADAPT` | - | **1** | new code |
| `ALMOND_CHUNK_CPU_ROWS` | - | **-1** | new code |

Set earlier and still in place: `ALMOND_PEER_DISJOINT=0` (peer card copies hot arena experts; with 1 it
held only 2.9 of 19 GiB), `--arena-gib 104`, `"gpu": [1, 0]`.

Why `ALMOND_VRAM_BG=0` matters so much here: after each layer Almond promoted one expert (~9 MB) into
card 0 in the background, and the next GPU graph waited for that copy. On PCIe 3.0 x8 this was 19 ms per
token in the decode profile's "finish" phase.

Decode profile per token (`ALMOND_DEC_PROF=1`), ms:

| | begin | attn_router | tier | finish | total |
|---|---|---|---|---|---|
| Before | 2 | 28 | 34 | 19 | ~83 |
| After | 1.8 | 21 | 25 | 1.3 | ~49 |

## 5. Results

### 5.1 Final, real prose prompts (UD-IQ1_M)

Prompts are slices of Almond's own docs; wall time is prompt plus 8 reply tokens.

| | Original config | Tuned (final run) |
|---|---|---|
| Generation | 12.6 tok/s | **20.6 tok/s** |
| Short prompt (~20 tokens) | 6.8 tok/s (~2.5 s) | **19.6 tok/s (~0.5 to 1 s)** |
| 171-token prompt | 19 tok/s | **43 tok/s** |
| 1.2K-token prompt | 53 tok/s, 27.6 s | **128 tok/s, 10.6 s** |
| 4.4K-token prompt | 187 tok/s, 29.1 s | **271 tok/s, 17.3 to 19.4 s** |
| 17.7K-token prompt | 292 tok/s, 65.8 s | **396 tok/s, 47.3 s** |

Best single run during the loop (experiment 14): generation 21.1, prompts 145 / 288 / 401 tok/s, walls
9.3 / 17.1 / 46.6 s.

**Synthetic text overstates prompt speed about 2x.** Until experiment 13 the benchmark used random words
from an 18-word list, which touches few experts. Numbers marked "synthetic" below are only comparable
with each other.

### 5.2 Quality

| Check | Result |
|---|---|
| Prompt-path perplexity, 1,103 tokens, CPU share off / auto / fixed 8 | 7.1887 / 7.1976 / 7.2245 |
| Prompt-path perplexity, 4,598 tokens, CPU share off / auto | 7.7509 / 7.7250 |
| Greedy, 8 prompts, tuned config | 8/8 correct; 4/8 word-for-word identical to llama.cpp, the rest diverge at near-tie word choices |
| IQ1_S MMQ kernel vs double reference | 1.78% rel. error (MMVQ 1.76%) |

The settings only change where an expert is cached or computed; no expert is skipped.

### 5.3 Autoresearch log (20 experiments)

Rule: up to 25 experiments, stop after 5 in a row without gain. It stopped at 20 (6 without gain).
Full table: `results/autoresearch/results.tsv`. Columns pp764/pp3k/pp12k are misnamed: from experiment 14
they are 1.2K / 4.4K / 17.7K real tokens.

| # | Experiment | Outcome |
|---|---|---|
| 0 | baseline (synthetic) | gen 12.45, short 6.8, prompts 126 / 253 / 510 |
| 1 | transparent huge pages for the arena | discard, neutral |
| 2 | 12 CPU threads | discard, neutral |
| 3 | HIP spin-wait | discard, neutral |
| 4 | `BATCH_KEEP=0` | discard, neutral |
| 5 | `ALMOND_VRAM_BG=0` | **keep**: gen 12.45 -> 20.0, finish 19 -> 3 ms |
| 6 | `VRAM_BG_WIN=1` | discard: promotions still block (gen 14.5) |
| 7 | `ALMOND_PEER_GIB=22` | **keep**: gen 21.6 |
| 8 | `ALMOND_TIER_BATCH_PCIE=0` | **keep**: short prompts 8.5 -> 20 tok/s, gen -3% |
| 9 | `BATCH_KEEP=4096` | discard: 4K prompt runs in 512-column chunks |
| 10 | unlocked seed copy, 16 readers (code) | **keep**: seed 9.2 -> 7.55 s |
| 11 | buffered seed reads | discard: page cache cannot hold the 16 GiB head |
| 12 | `LEND_ADAPT` (code) | **keep**: 4K wall 23.6 -> 11.3 s (synthetic) |
| 13 | `BATCH_KEEP` unlimited | **keep**: 16K wall 38 -> 24.4 s (synthetic) |
| 14 | CPU share of prompt chunks, auto (code) | **keep**: real text from here; see 5.1 |
| 15 | `LEND_STAGE` 1024 | discard, neutral |
| 16 | partial cache reclaim (code) | discard: first prompt faster, later prompts slower; reverted |
| 17 | huge pages retest | discard |
| 18 | `TIER_GRAPH` | discard |
| 19 | `IQ_PREFETCH` 4096 | discard |
| 20 | context 65536 | discard: frees only 0.16 GiB |

CPU-share threshold sweep (4 real prompts, `results/autoresearch/raw/e14-cpu-rows-sweep.txt`):

| `ALMOND_CHUNK_CPU_ROWS` | 1.2K | 4.3K | 4.5K | 1.1K |
|---|---|---|---|---|
| 0 (off) | 59 tok/s, 28.6 s | 192, 24.6 s | 199, 24.6 s | 76, 15.5 s |
| 16 | 140, 17.0 s | 270, 18.1 s | 277, 18.1 s | 126, 9.8 s |
| 48 | 76, 24.1 s | 212, 22.5 s | 230, 21.5 s | 85, 14.0 s |

Too high a threshold makes the card wait for the CPU (8 s at 48 vs 2.7 s at 16), hence the auto balance.

### 5.4 Earlier results (settle protocol, synthetic prompts)

`harness/ds41-settle.sh`: 4 passes of 3 generation prompts x 256 tokens, then prompts of
764 / 3K / 6K / 12K tokens, twice each. Raw files in `results/settle/` where they survived.

| Quant | Engine / config | Generation tok/s | Prompt tok/s @ 764 / 3K / 6K / 12K | Short prompt |
|---|---|---|---|---|
| UD-Q2_K_XL | llama.cpp (Unsloth engine) | ~8 | 47 / 99 / 114 / 118 | |
| UD-Q2_K_XL | Almond, arena 92 | ~7.0 (5.9 to 8.5) | 65 / 151 / 287 / 370 | |
| UD-IQ2_XXS | llama.cpp | 9.2 | 56 / 137 / 162 / 169 | ~25 tok/s |
| UD-IQ2_XXS | Almond, arena 92 | ~8.6 (7.5 to 9.6) | 83 / 179 / 317 / 406 | ~4.4 tok/s |
| UD-IQ2_XXS | Almond, arena 104 | ~9.3 (8.2 to 10.1) | | |
| UD-IQ1_M | llama.cpp | ~10.2 (9.3 to 11.2) | 127 / 324 / 365 / 368 | ~30 tok/s |
| UD-IQ1_M | Almond, arena 104 | ~11.4 (10.9 to 12.0) | 99 / 187 / 304 / 372 | ~6.5 tok/s |
| UD-IQ1_M | Almond + `PEER_DISJOINT=0` + IQ1_S MMQ | ~12.5 (12.3 to 13.0) | 100 / 196 / 349 / 442 | ~7 tok/s |

The llama.cpp rows for UD-Q2_K_XL and UD-IQ1_M have no surviving raw file; the numbers are from session notes.

Tried on UD-IQ1_M and reverted: `ALMOND_SERVE_STEP_MAX=768` (764-token prompt dropped to 32 tok/s),
`--prompt-batch 16384` (12K: 355 tok/s).

### 5.5 Why this box is slower than the author's (UD-IQ2_XXS investigation)

- GPU kernel time per token is ~25 ms, the same as the author's. The GPU sat idle ~80% of the time waiting on the host.
- Decode VRAM hit rate (~65%) also matches the author's logs. The gap is the cost per miss:
  CPU experts 23 vs 12.8 ms/token (RAM 38.5 vs 61 GB/s; experts ~18% bigger), and
  file-tier reads 21.6 vs 1.7 ms/token (NVMe).
- No effect: `--threads 8`, 64K context. Buffered decode reads (`ALMOND_DECODE_DIRECT=0`): worse. Peer card off: -21%.
- Kept: arena 92 -> 104 GiB (one-shot 8.74 -> 9.72 tok/s). 108 works but leaves 9 GB of RAM.

One-shot runs behind these numbers: `results/oneshot/ab-*`, `prof240`, `os80`.

## 6. Known leftovers and ideas

- **First larger prompt after a server start** fails its cache reclaim ("no VRAM for another expert-cache
  chunk") and costs one full re-seed, ~7.5 s. It does not recur.
- **Large prompts** are bound by one card's PCIe 3.0 x8 link. Untried: use the peer card's link and its
  resident experts in the chunk path. That is a sizeable engine change.
- **Generation** now sits at ~40 CPU experts per token at ~0.35 ms each plus a ~21 ms dense floor.
- Remaining levers outside the engine: faster RAM or NVMe, a smaller pack (the author's GSQ-RCO), `--skip-miss` (quality cost).

## 7. Reproducing

Paths in the scripts are this box's (`/workspace/almond-src`, `/workspace/mroc_llama_workspace`); adjust them.

```sh
# build (ROCm env + cmake first), then:
harness/almond-serve.sh local/ds41-iq1m.json 8150      # server; stop with SIGTERM (SIGINT is ignored)
harness/bench.sh local/ds41-iq1m.json label            # start, benchmark, stop. QUICK=1, Q4K=1, KEEP=1, SYNTH=1
python3 harness/mk.py ar-eN.json ALMOND_X=1 -ALMOND_Y --arg=VAL   # derive an experiment config from local/ar-cur.json
CFG=local/ds41-iq1m.json IDS=harness/real1k.i32 harness/oneshot.sh 0 out --ppl   # prompt-path perplexity
python3 harness/greedy-ref.py ... ; python3 harness/greedy-cmp.py a.json b.json   # 8 greedy prompts, compare
```

Pitfalls met:
- Always source the ROCm env before running. A run without it poisons `~/.cache/comgr` ("Couldn't create
  blit kernels", then a fake out-of-memory); fix with `rm -rf ~/.cache/comgr`.
- Almond ignores `cache_prompt: false` and restores prompts from its conversation disk cache; `bench.sh`
  deletes that cache and uses fresh text per prompt.
- `DS41_META=local/rco-1214-meta/meta.gguf` is needed for the `hidden_size` key with Unsloth files.
- Avoid `setup.sh` power tuning (needs sudo); `DS41_POWER_TUNE=0`.

## 8. What is in this folder

| Path | Content |
|---|---|
| `configs/` | tuned config, the one before it, `ar-base` / `ar-cur`, every experiment config (`ar-e*`, `ar-q*`, `ar-p*`), earlier `ds41-unsloth*` configs |
| `harness/` | `bench.sh`, `bench.py`, `mk.py`, `almond-serve.sh`, `oneshot*.sh`, `greedy-*.py`, `ds41-settle.sh`, `ds41.sh` (llama.cpp launcher), token-id files |
| `results/autoresearch/` | `results.tsv`, `handoff.json`, raw outputs |
| `results/settle/` | raw settle runs |
| `results/oneshot/` | one-shot runs: perplexity (`ppl*`), profiles (`prof*`), kernel checks (`chk*`), A/B runs (`ab-*`) |
| `results/*.json` | greedy answers: Almond vs llama.cpp, per quant and for the final config |
| `logs/` | engine and server logs across all runs |
