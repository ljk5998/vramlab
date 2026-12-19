---
title: "GPT-6.3 Astra’s CUDA C++ vs. PTX on an RTX 5060 Ti"
date: 2026-12-19
lastmod: 2026-12-19
draft: false
author: "Sinhyeok Lee"
slug: "gpt-6-3-astra-ptx-cuda-rtx-5060-ti"
description: "I timed ten CUDA C++ and PTX pairs on an RTX 5060 Ti. None cleared my 5% threshold. Then I changed just the stores in two RMSNorm kernels."
tags: ["gpt-6-3-astra", "cuda", "ptx", "rtx-5060-ti", "benchmarks"]
images: ["/images/og-default.png"]
showToc: true
primaryHub: "/benchmarks"
relatedReading:
  - page: "/posts/llama-cpp-mixed-kv-cache-rtx-5060-ti"
    reason: "On the same GPU, I traced where llama.cpp ran Flash Attention after I changed one CUDA build option."
---

Two of the RMSNorm kernels GPT-6.3 Astra wrote in PTX used two instructions to store 64 bytes per thread. Its CUDA C++ versions took four. I could see the difference in the machine code on my RTX 5060 Ti.

The two pairs gave me different winners. The median of the paired time ratios favored PTX by 0.57% in one pair and CUDA C++ by 0.04% in the other. I'd asked Astra to write each kernel from scratch. The versions also differed in how they loaded the data and summed the squares.

I went back to the two PTX files and split each 256-bit store into two 128-bit stores. I left the rest of the source alone. This time **the original wide-store kernels were 0.75% and 0.47% faster**.

<div class="lab-conditions">
<strong>Measured on</strong> 2026-12-19 · GeForce RTX 5060 Ti 8 GB · 32 MiB L2 · NVIDIA driver 610.88 · Ubuntu under WSL2 · CUDA Toolkit 13.2.2 · PTX 9.2 · <code>sm_120</code> · FP32
</div>

[All 600 paired rounds as CSV](/data/astra-20261219/rounds.csv) · [Kernel sources, prompts, disassembly and measurement records](/data/astra-20261219/records.zip)

## What I asked Astra to write

Around [Astra’s December 11 API release](https://help.openai.com/en/articles/9624314-model-release-notes), I saw [Allen Goodman’s post about a 64 KiB demo in ARM assembly](https://x.com/0x00B1/status/2131492760255369600). The size limit made it easy to see what the author had to work with. On my GPU, the number I wanted was elapsed time.

I gave Astra the same arithmetic, thread layout and memory limits in two prompts. One asked for CUDA C++17 with no inline assembly. The other asked for [PTX, NVIDIA’s virtual instruction set](https://docs.nvidia.com/cuda/archive/13.2.1/parallel-thread-execution/index.html). I used `nvcc` to turn the C++ answers into PTX. From there both paths used the same assembler, `ptxas`. I inspected the resulting GPU instructions, or SASS, with `cuobjdump`.

| Job | Timed input | Work per block |
|---|---|---|
| RMSNorm | 4,096 rows × 4,096 floats | 256 threads sum the squares for one row, normalize it and apply a weight vector |
| Vector addition | 16,777,219 elements | 256 threads add up to 1,024 pairs of floats |

I picked 16,777,219 because it leaves three elements after the last full group of four. A four-wide load can get the first 16 million elements right and still read past the end.

I opened a fresh Codex session for each answer. I asked for source only, prohibited tool use and kept the other implementation out of the prompt. I collected all 20 answers before compiling any of them.

| Job | Source | First try | Final pass | Distinct machine-code bodies |
|---|---|---:|---:|---:|
| RMSNorm | CUDA C++ | 5/5 | 5/5 | 5 |
| RMSNorm | PTX | 4/5 | 5/5 | 5 |
| Vector add | CUDA C++ | 5/5 | 5/5 | 4 |
| Vector add | PTX | 5/5 | 5/5 | 3 |

For vector addition, V01 and V02 compiled to identical instructions on the CUDA side. The same happened on the PTX side. V03 and V05 also matched on the PTX side. I counted **17 distinct entry functions** across the 20 final kernels by comparing their instruction bytes.

## The one build that failed

Line 25 of the third RMSNorm PTX answer, R03, read the thread index.

```ptx
mov.u32 %tid, %tid.x;
```

```text
ptxas kernel.ptx, line 25; error   : Unknown video selector: '.x'
ptxas kernel.ptx, line 25; error   : Video selector is not allowed on source operand for instruction 'mov'
ptxas fatal   : Ptx assembly aborted due to errors
```

My wrapper initially took exit code 255 to mean the run had stopped. I fixed it to recognize the source diagnostic together with the assembly failure, then reran the public checks on all 20 original files. R03 failed on the same line.

I sent Astra the original request, its answer and the two diagnostic lines. It renamed its own register from `%tid` to `%tx` in six lines and left the special register `%tid.x` alone.

```ptx
mov.u32 %tx, %tid.x;
```

That was the entire repair. All 20 kernels then passed the output checks and all four Compute Sanitizer tools.

## What the assembler kept

I found the two wide-store cases in R01 and the repaired R03. Here are the static instruction counts from the disassembly. The last column is static shared memory per thread block.

| Kernel | Global loads | Global stores | Registers/thread | Shared/block |
|---|---:|---:|---:|---:|
| R01 CUDA C++ | 8 | 4 × 128 bits | 47 | 32 B |
| R01 PTX | 4 | 2 × 256 bits | 48 | 1,024 B |
| R03 CUDA C++ | 8 | 4 × 128 bits | 45 | 32 B |
| R03 PTX | 4 | 2 × 256 bits | 48 | 32 B |

The PTX versions also halved the load count. In R01, shared memory went from 32 to 1,024 bytes per block. I couldn't tell how much the stores contributed by timing these pairs alone.

## Ten pairs on the same card

I used 30 rounds per pair, 15 in each execution order. In each round I divided the CUDA time by the PTX time. **C/P above 1 favors PTX.** My score for a pair was the median of those 30 ratios.

Before measuring, I set a practical threshold. For either language to win a job, it had to be more than 1.05× as fast in at least four of the five pairs. **No pair median cleared that threshold in either direction.**

| Job | Median of five C/P scores | Range | Pairs over the threshold |
|---|---:|---:|---:|
| RMSNorm | 1.0035 | 0.9991–1.0062 | 0/5 |
| Vector add | 0.9964 | 0.9847–1.0272 | 0/5 |

Across the five pairs per job, the median favored PTX by 0.35% for RMSNorm and CUDA by 0.36% for vector addition.

### Why R01 looks backwards

R01 is a good example of why I kept the rounds paired. Dividing the two time medians in the first row gives `366.16 / 367.05 = 0.9976`. The median of the 30 **within-round** ratios was `1.0057`. The two calculations even pick different winners. Only the second keeps each CUDA batch with the PTX batch I ran next to it.

The time columns are median microseconds per launch. Q1–Q3 covers the middle half of the round ratios. The last two columns give the median ratio for each execution order.

| RMSNorm | CUDA µs | PTX µs | C/P | Q1–Q3 | CUDA first | PTX first |
|---|---:|---:|---:|---:|---:|---:|
| R01 | 366.16 | 367.05 | 1.0057 | 0.9699–1.0310 | 1.0005 | 1.0075 |
| R02 | 361.92 | 359.16 | 1.0062 | 0.9617–1.0427 | 1.0061 | 1.0182 |
| R03 | 372.04 | 368.46 | 0.9996 | 0.9862–1.0179 | 0.9987 | 1.0019 |
| R04 | 352.10 | 350.03 | 1.0035 | 0.9720–1.0292 | 1.0009 | 1.0304 |
| R05 | 348.05 | 348.63 | 0.9991 | 0.9929–1.0014 | 0.9987 | 0.9993 |

### The largest gap changed sign

| Vector add | CUDA µs | PTX µs | C/P | Q1–Q3 | CUDA first | PTX first |
|---|---:|---:|---:|---:|---:|---:|
| V01 | 507.06 | 508.21 | 0.9937 | 0.9850–1.0004 | 1.0001 | 0.9933 |
| V02 | 520.77 | 524.29 | 0.9847 | 0.9572–1.0233 | 0.9950 | 0.9779 |
| V03 | 537.19 | 523.40 | 1.0272 | 0.9811–1.0512 | 1.0383 | 0.9971 |
| V04 | 537.70 | 544.58 | 0.9964 | 0.9753–1.0058 | 0.9934 | 0.9995 |
| V05 | 534.60 | 539.13 | 1.0040 | 0.9932–1.0070 | 0.9987 | 1.0055 |

PTX led by 2.72% in V03 across all 30 rounds. In the 15 rounds where CUDA ran first, PTX led by 3.83%. In the other 15, CUDA led by 0.29%. I don't know what caused the split. If I'd always run CUDA first, I'd have missed it.

## I changed just the PTX stores

I took the two PTX files that used 256-bit stores. Rebuilding them produced the same binary hashes I'd recorded in the first experiment. I made the 128-bit versions with a script. Both sides of this comparison used PTX.

Here is the first store in R01.

```ptx
st.global.v8.f32 [%rd7], {%x0, %x1, %x2, %x3, %x4, %x5, %x6, %x7};
```

I split it at the 16-byte mark.

```ptx
st.global.v4.f32 [%rd7],    {%x0, %x1, %x2, %x3};
st.global.v4.f32 [%rd7+16], {%x4, %x5, %x6, %x7};
```

I did the same for the other eight values. Each thread still wrote the same 16 floats to the same addresses. For each original, the output hashes matched across widths on all 20 test inputs.

| Check | 128-bit version | 256-bit original |
|---|---:|---:|
| Global stores | 4 × `STG.E.128` | 2 × `STG.E.ENL2.256` |
| Global loads | 4 × 256 bits | 4 × 256 bits |
| Registers per thread | 48 | 48 |
| Spill loads / stores | 0 B / 0 B | 0 B / 0 B |
| R01 shared memory per block | 1,024 B | 1,024 B |
| R03 shared memory per block | 32 B | 32 B |

### What two fewer stores bought me

I ran five sets of 30 paired rounds per original. This time I divided the 128-bit time by the 256-bit time in each round. I took the median within each set, then the median of the five set scores. A score of 1.0075 gives a 0.75% speedup for the wider stores.

I calculated the time columns the same way for each width, taking the median within each set and then across the five sets. I kept the same decision rule. A width had to win by more than 5% in at least four of the five sets for that kernel.

| Original | 128-bit µs | 256-bit µs | Median ratio | 256-bit speedup | Sets over 5% |
|---|---:|---:|---:|---:|---:|
| R01 | 351.98 | 349.35 | 1.00754 | **0.75%** | 0/5 |
| R03 | 351.12 | 349.26 | 1.00475 | **0.47%** | 0/5 |

<a href="/images/astra-rmsnorm-stores.svg"><img src="/images/astra-rmsnorm-stores.svg" width="500" height="612" loading="lazy" alt="Speedup with 256-bit stores across five sets per kernel. R01 ranged from 0.67% to 0.83% and R03 from 0.42% to 0.54%."></a>

All ten set medians favored the wider stores. The largest gain was 0.83%. The individual rounds were less tidy. The 256-bit version won 247 rounds, the 128-bit version won 52 and one was a tie.

| Original | Speedup with 128 first | Speedup with 256 first | 256 wins | 128 wins | Ties |
|---|---:|---:|---:|---:|---:|
| R01 | 0.75% | 0.73% | 126 | 23 | 1 |
| R03 | 0.49% | 0.54% | 121 | 29 | 0 |

Both speedup columns refer to the 256-bit version. I used the 15 rounds in each order within each set. The five sets repeat the same two binaries for each original.

I also compared the arithmetic in the disassembly. The sum of squares followed the same reduction order, and each output kept the same sequence of multiplies. The assembler changed register assignments and reordered some independent multiplies. The 256-bit stores also carried the `ENL2` suffix.

That limits what I can say about the 0.75% and 0.47%. I timed whole kernels after a source edit. I didn't measure the latency of a store instruction or count DRAM transactions.

## Which runs I kept

For an A/A check I put the same compiled kernel on both sides. The median time ratio had to fall between 0.98 and 1.02, inclusive. The median absolute deviation (MAD) of the ratios had to stay at or below 0.03.

I set aside my first complete CUDA/PTX run. GPU utilization was 30–47% just before it. Afterward the RMSNorm control had a MAD of 0.06436 and the vector control had a median ratio of 1.02332. I repeated all ten pairs with the same binaries and inputs. All five GPU utilization samples immediately before the repeat were 0%.

| CUDA/PTX control | RMSNorm ratio | MAD | Vector add ratio | MAD |
|---|---:|---:|---:|---:|
| Before repeat | 1.00009 | 0.00118 | 0.99994 | 0.00546 |
| After repeat | 1.00070 | 0.00455 | 0.99681 | 0.00632 |

The ChatGPT window was minimized at the start of that repeat and maximized when the measurement program returned. I don't have the time of the switch. I kept all 300 rounds.

The store-width experiment took three attempts. The first stopped at the opening R03 control (MAD 0.04484). The second failed the closing R01 control (MAD 0.04851). I used only the third attempt, including all 300 rounds. Its 47 host samples showed a peak GPU temperature of 62 °C and no thermal throttling.

| Store-width control | Before or after | Ratio | MAD |
|---|---|---:|---:|
| R01, 128 bits | Before | 1.000444 | 0.002665 |
| R03, 256 bits | Before | 0.999259 | 0.002202 |
| R03, 128 bits | After | 1.000248 | 0.002120 |
| R01, 256 bits | After | 1.000094 | 0.005942 |

## What I'd write first

For these two jobs on this card, I'd start with CUDA C++. All ten CUDA answers passed on the first try. None of the ten paired comparisons gave direct PTX a 5% lead.

Reading Astra's PTX gave me a change small enough to test on its own. I could point to two instructions, split the stores and compare the output hashes. Cutting the store count in half still left 64 bytes to write per thread. On both RMSNorm kernels the gain stayed under 1%.

## Measurement notes and files

| Setting | Value |
|---|---|
| Generation | Codex CLI `0.179.0-alpha.5.1` via my ChatGPT subscription, requested `gpt-6.3-astra` with reasoning effort `high` |
| Sessions | 20 initial answers and one repair, no tool calls in the event logs |
| CUDA C++ | `nvcc -std=c++17 -O3 --ptx -arch=compute_120` with `--ftz=false --prec-div=true --prec-sqrt=true --fmad=false` |
| Both paths | `ptxas -arch=sm_120 -O3 -v`, CUDA Driver API, CUDA event timing |
| Per comparison | 16 warm-ups per side, four rotating buffer sets, 32 launches per timed batch |
| Timed launches | 19,200 for CUDA/PTX and 19,200 for store width, excluding controls and warm-ups |

I recorded the subscription run as `VL-ASTRA-PTX-01 v1.1-codex`. The CLI didn't report a server-side model snapshot or enforce the 16,384-token output limit I'd planned for the API. The largest reported output was 5,151 tokens.

For RMSNorm I allowed explicit fused multiply-add in the sum of squares. I required correctly rounded square root and division. I checked every output against an FP64 reference with an absolute error limit of `2e-5 + 5e-5 × abs(reference)`. Vector sums had to match the FP32 result bit for bit, treating both signs of zero as equal.

I froze the sources and binaries after public checks. The model never saw the held-out results. I ran `memcheck`, `initcheck`, `racecheck` and `synccheck` on eight inputs per kernel. Each tool/input combination counts once.

| Experiment | Ordinary checks passed | Compute Sanitizer checks passed |
|---|---:|---:|
| CUDA C++ vs. PTX | 1,380 | 640 |
| Store width | 240 | 128 |

The [paired rounds](/data/astra-20261219/rounds.csv) include both per-launch times and which side ran first. The [measurement archive](/data/astra-20261219/records.zip) includes the prompts, the failed and repaired R03 sources, the two store edits, disassembly, control results and a short Python script to recalculate the scores. The vector-add bandwidth columns in `pairs.csv` count 12 logical bytes per element, eight read and four written.

These are kernel timings on one GPU at one timed size per job. The 5% rule was my cutoff for choosing an implementation. The measurements leave smaller differences open and tell me nothing about tokens per second in a running model.
