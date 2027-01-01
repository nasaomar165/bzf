# Benchmarks

Primary numbers are from a **4-core** GitHub Actions runner (`ubuntu-24.04`),
comparing `bzf 0.1.0` (Blood 0.0.28, `--release --opt 3`) against `fzf 0.77.0`.
All timings are **medians of 5 interleaved runs** on 1,000,000 lines, measuring
keypress-to-results-on-screen via `pyte` (80×24). Memory is `VmHWM` (peak RSS).

## 1. Interactive matrix — 4 cores (1M paths)

| metric | bzf | fzf 0.77.0 | ratio |
|---|---:|---:|---:|
| first draw | **2.8 ms** `[2.7–3.1]` | 29.4 ms `[28.8–30.6]` | 10.5× faster |
| full load | **54.8 ms** `[51.4–90.4]` | 124.1 ms `[121.8–130.0]` | 2.3× faster |
| peak RSS (`VmHWM`) | **54.8 MiB** `[54.8–54.8]` | 113.1 MiB `[113.1–113.3]` | 2.1× lighter |
| Esc, idle | **29.0 ms** `[28.7–29.7]` | 110.7 ms `[110.4–111.2]` | 3.8× faster |
| Esc, just after a key | **31.9 ms** `[31.2–32.7]` | 146.9 ms `[141.8–152.4]` | 4.6× faster |
| Esc, mid-stream (30 ms) | 33.1 ms `[33.0–33.5]` | **19.6 ms** `[19.1–20.2]` | fzf 1.7× faster |

## 2. Keypress to results — 4 cores (1M words)

### Forward typing (`leaeera`)

| query | matches | bzf | fzf 0.77.0 |
|---|---:|---:|---:|
| `l` | 675,406 | **22.4 ms** `[22.0–22.8]` | 59.8 ms `[51.3–61.3]` |
| `le` | 407,947 | **17.2 ms** `[16.4–17.3]` | 33.9 ms `[33.0–62.6]` |
| `lea` | 170,138 | **15.8 ms** `[15.2–16.8]` | 43.1 ms `[24.1–52.5]` |
| `leae` | 52,899 | **7.9 ms** `[7.6–10.9]` | 16.3 ms `[16.2–30.9]` |
| `leaee` | 14,638 | **6.2 ms** `[5.9–6.6]` | 10.9 ms `[10.7–11.1]` |
| `leaeer` | 2,750 | **4.8 ms** `[4.5–5.2]` | 7.4 ms `[7.3–8.0]` |
| `leaeera` | 420 | **3.8 ms** `[3.8–3.8]` | 6.2 ms `[6.0–6.4]` |

### Backspace and re-branching (`leaeera` → `lea` → `leaxy`)

| key | query | matches | bzf | fzf 0.77.0 |
|---|---|---:|---:|---:|
| `BS` | `leaeer` | 2,750 | **2.6 ms** | 4.6 ms |
| `BS` | `leaee` | 14,638 | **2.4 ms** | 3.8 ms |
| `BS` | `leae` | 52,899 | **2.2 ms** | 3.7 ms |
| `BS` | `lea` | 170,138 | **1.7 ms** | 22.2 ms |
| `+x` | `leax` | 3,504 | **5.3 ms** | 12.5 ms |
| `+y` | `leaxy` | 1,786 | **2.2 ms** | 5.5 ms |

### Multi-term with negation (`lima echo !z`)

| query | matches | bzf | fzf 0.77.0 |
|---|---:|---:|---:|
| `l` | 675,406 | **22.6 ms** | 60.6 ms |
| `li` | 392,144 | **15.5 ms** | 30.4 ms |
| `lim` | 141,561 | **12.8 ms** | 20.9 ms |
| `lima` | 98,851 | **8.4 ms** | 34.4 ms |
| `lima e` | 75,341 | **9.0 ms** | 21.3 ms |
| `lima ec` | 18,614 | **7.0 ms** | 17.9 ms |
| `lima ech` | 9,073 | **4.4 ms** | 9.3 ms |
| `lima echo` | 5,731 | **3.2 ms** | 8.3 ms |
| `lima echo !z` | 5,568 | **2.9 ms** | 8.2 ms |

### Memory & load in the word sessions (1M words)

| metric | bzf | fzf 0.77.0 |
|---|---:|---:|
| full load | **32.4 ms** | 121.5 ms |
| peak RSS after load | **31.6 MiB** | 89.9 MiB |
| peak RSS after typing | **68.4 MiB** | 200.6 MiB |

### Async flow & idle (4 cores)

- **Flow scenarios (`bench_vs_fzf.py flow`):** `bzf` passed **6/6** (burst `leaeera` in `9.3 ms` vs `22.1 ms`). `fzf 0.77.0` passed **4/6**, failing `DOWN DOWN ENTER` during an in-flight rank and `ENTER then ESC` during a rank.
- **Idle (3 s, stdin open and silent):** both used `0.0 ms` CPU; `bzf` had `213` voluntary context switches (poll tick) vs `0` for `fzf`.

## 3. Core scaling: 2 cores → 4 cores

Comparing the 2-core Xeon baseline against the 4-core GitHub Actions runner on
the same 1M-word corpus:

| query | bzf (2c → 4c) | fzf (2c → 4c) |
|---|---:|---:|
| `l` (675k) | 34.8 → **22.4 ms** (−36%) | 79.5 → 59.8 ms (−25%) |
| `le` (408k) | 30.0 → **17.2 ms** (−43%) | 56.5 → 33.9 ms (−40%) |
| `lea` (170k) | 28.7 → **15.8 ms** (−45%) | 49.8 → 43.1 ms (−13%) |
| `leae` (53k) | 11.5 → **7.9 ms** (−31%) | 24.0 → 16.3 ms (−32%) |

## 4. Independent black-box suite (2-core Xeon)

A separate Python test and benchmark suite (independent corpora and PTY
emulator, 2-core Xeon KVM, 8.1 GiB RAM) measured areas not covered by the
Actions workflow:

- **Functional & contract checks:** **75 PASS, 0 FAIL**, and 4 documented
  differences (HOME/END list jump vs query cursor, CRLF `\r` stripping, raw
  invalid UTF-8 pass-through vs `U+FFFD`, and fuzzy tie-break order). All 1M
  match sets matched `fzf 0.77.0` exactly, including Unicode/Arabic and 16 KiB
  lines.
- **Cold start (`--version`):** `0.6 ms` vs `1.6 ms` (2.5× faster).
- **`--filter` mode (12 queries across 1M paths and 1M words):** `bzf` was
  faster in **12/12** queries (**1.6×–7.2×** faster) and used less RSS in
  **11/12** (**1.9×–3.4×** lighter). The single exception was empty-query
  `--filter ""` on 1M paths (`139.7 MB` vs `135.5 MB`), where `bzf` currently
  buffers the full output before writing.
- **2M-path scaling:** peak RSS after load **107 MB** vs `233 MB` (2.2×
  lighter); keystroke `src` **151.2 ms** vs `706.9 ms` (4.7× faster); peak RSS
  after `src` **241 MB** vs `606 MB` (2.5× lighter).
- **Burst typing + immediate ENTER (`leaeera` + ENTER):** `bzf` ranked the
  queued query before accepting and printed the correct top match in **12/12**
  runs (`13.0 ms`); `fzf 0.77.0` accepted the stale empty-query top line with
  exit code 0 in **12/12** runs (`1.3 ms`).

## Not measured

8+ cores, macOS, arm64, and very long lines at 1M+ scale.

## Reproduce

Run directly on GitHub via **Actions → Benchmark vs fzf → Run workflow**, or
locally (needs Python 3 with `pyte`, a C compiler, and `fzf`):

```sh
python3 bench/gen_corpus.py words /tmp/bench-words-1m.txt
python3 bench/gen_corpus.py paths /tmp/bench-1m.txt
python3 bench/bench_vs_fzf.py matrix /tmp/bench-1m.txt out.json 5 bzf=./bzf fzf=$(which fzf)
python3 bench/bench_vs_fzf.py keys /tmp/bench-words-1m.txt leaeera 5 keys.json bzf=./bzf fzf=$(which fzf)
```
