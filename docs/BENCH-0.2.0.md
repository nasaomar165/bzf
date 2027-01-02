# bzf 0.2.0: changes and benchmarks

Date: 2027-01-01

## 1. New since v0.1.0

- **`--ansi`**: matching and printing use the plain text; the list keeps the input's colors.
- **Look and layout**: `--color`, `--layout`, `--border`, `--header`, `--pointer`, `--marker`.
- **Ordering**: `--tac` and `--no-sort`.
- **Query editing**: cursor movement (ctrl-a/e/b/f), ctrl-d, ctrl-k.
- **Performance fix** for reading input that contains `ESC` bytes.
- Tests went from 80 to 131.

**Behavior change:** `ctrl-k` used to move the selection up. It now deletes to the end of the query.

### The performance fix
Reading stdin went through the `terminal` library's keyboard decoder, whose fast
path stops at the first `ESC`. bzf now reads stdin directly with `poll` and
`read`. v0.1.0 is affected on any colored input.

## 2. Method

- **Machine: 1 core** (Ubuntu 24.04 sandbox). Do not compare these numbers with 2-core reports.
- `old` is the v0.1.0 binary published on GitHub. `new` is 0.2.0 built with `--release --opt 3`.
- fzf 0.77.0. Each corpus has 1,000,000 lines.
- Medians of 5 runs after a warmup, tools interleaved. Typing with `--ansi` uses 3 runs.
- Lower is better in every table.

## 3. Colored input

Time until the counter shows every line (ms):

| tool | median | min–max |
|---|---|---|
| bzf 0.1.0 | 830.7 | 825.3–836.6 |
| bzf 0.2.0 | **31.3** | 31.0–31.4 |
| bzf 0.2.0 `--ansi` | **60.2** | 60.0–60.9 |
| fzf | 532.5 | 532.0–533.2 |
| fzf `--ansi` | 533.4 | 528.3–533.6 |

Without `--ansi`, loading is **26x faster** than v0.1.0. With `--ansi`, it is about **9x faster** than fzf.

| with `--ansi` | bzf 0.2.0 | fzf |
|---|---|---|
| first draw (ms) | 3.8 | 81.7 |
| peak RSS after load (MiB) | 66.1 | 209.4 |
| peak RSS after typing (MiB) | 116.8 | 517.5 |
| `file_1` (ms) | 41.4 | 136.8 |
| `file_12` | 26.9 | 56.9 |
| `file_123` | 25.1 | 38.7 |
| backspace to `file_12` | 2.0 | 39.9 |
| backspace to `file_1` | 2.1 | 121.2 |
| backspace to `file_` | 1.9 | 306.9 |

## 4. Plain input: no loading regression

| metric | old | new | fzf |
|---|---|---|---|
| first draw, paths (ms) | 3.7 | 3.5 | 57.6 |
| full load, paths | 44.1 | 42.3 | 161.1 |
| peak RSS, paths (MiB) | 54.8 | 54.8 | 112.4 |
| full load, words (ms) | 31.5 | 31.5 | 171.9 |
| peak RSS, words (MiB) | 31.6 | 31.6 | 89.1 |
| ESC when idle (ms) | 29.8 | 28.2 | 107.8 |
| ESC right after a key | 62.0 | 62.0 | 311.0 |
| ESC while loading | 32.0 | 32.1 | 48.1 |

## 5. Typing (words corpus), ms

| query | old | new | fzf |
|---|---|---|---|
| `l` | 32.9 | 33.4 | 145.5 |
| `le` | 33.7 | 34.0 | 91.0 |
| `lea` | 30.5 | 31.1 | 92.1 |
| `leae` | 26.0 | 26.4 | 34.7 |
| `leaee` | 24.5 | 24.4 | 25.1 |
| `leaeer` | 24.4 | 24.1 | **13.6** |
| `leaeera` | 23.9 | 23.7 | **8.9** |
| BS `leaeer` | 2.4 | 2.5 | 4.3 |
| BS `leaee` | 2.3 | 2.4 | 4.5 |
| BS `leae` | 2.0 | 2.0 | 3.9 |
| BS `lea` | 1.6 | 1.6 | 50.1 |
| `leax` | 21.3 | 20.6 | 30.7 |
| `leaxy` | 20.1 | 18.9 | **9.0** |

Several terms:

| query | old | new | fzf |
|---|---|---|---|
| `lima` | 25.9 | 26.2 | 55.3 |
| `lima e` | 33.2 | 34.1 | 73.6 |
| `lima ec` | 31.8 | 32.8 | 36.7 |
| `lima ech` | 34.4 | 35.4 | **19.4** |
| `lima echo` | 34.8 | 35.7 | **14.4** |
| `lima echo !z` | 35.1 | 36.6 | **20.5** |

## 6. Where bzf does not win

- **Narrow queries on 1 core:** fzf is faster (bold fzf numbers in section 5).
  v0.1.0 behaves the same way.
- **Several terms:** 0.2.0 is about 1 ms slower than 0.1.0 on most keys after `lima`.
- **1 core:** Enter followed by Esc during ranking prints the selection instead
  of aborting (20 of 20 tries). `BLOOD_THREADS=2` avoids it.

## 7. Gates

`check` passes, `lint` has 0 findings, tests 131/131, GLIBC 2.34, and
`bench/parity.py` against the published v0.1.0: **PARITY OK**.
Binary size went from 1,153,456 to 1,206,992 bytes.

## 8. Reproducing

    python3 bench/gen_corpus.py ansi /tmp/col.txt
    python3 bench/bench_ansi.py load /tmp/col.txt 5 new=./bzf "fzf=fzf --ansi"
    python3 bench/bench_ansi.py ansi /tmp/col.txt 5 /tmp ./bzf "$(which fzf)"

Raw logs are in `bench/results-0.2.0/`.
