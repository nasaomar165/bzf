# Benchmarks

Machine: Intel Xeon, **2 cores**, 7.9 GiB RAM, Linux 5.10. Blood 0.0.28,
Clang 19.1.7, fzf 0.77.0. Medians of 5 interleaved runs, 1,000,000 lines.
These are one machine's numbers. Pty timings include about 3.5 ms of harness
polling.

## Load and memory (path corpus)

| metric | bzf | fzf |
|---|---:|---:|
| first draw | 4.7 ms | 36.3 ms |
| full load | 57.0 ms | 131.0 ms |
| peak RSS | 54.6 MiB | 118.2 MiB |
| Esc, idle | 28.1 ms | 104.0 ms |
| Esc, just after a key | 34.0 ms | 216.6 ms |
| Esc, mid-stream | 31.5 ms | **13.0 ms** |

## Keypress to results (word corpus, typing `leaeera`)

| query | matches | bzf | fzf |
|---|---:|---:|---:|
| `l` | 675,406 | 34.8 ms | 79.5 ms |
| `le` | 407,947 | 30.0 ms | 56.5 ms |
| `lea` | 170,138 | 28.7 ms | 49.8 ms |
| `leae` | 52,899 | 11.5 ms | 24.0 ms |
| `leaee` | 14,638 | 8.4 ms | 15.6 ms |
| `leaeer` | 2,750 | 6.1 ms | 8.7 ms |
| `leaeera` | 420 | 4.6 ms | 6.3 ms |

## Backspace

| back to | bzf | fzf |
|---|---:|---:|
| `leaeer` | 3.2 ms | 3.3 ms |
| `leaee` | 3.0 ms | 3.2 ms |
| `leae` | 2.7 ms | 3.2 ms |
| `lea` | 2.1 ms | 35.2 ms |

## Memory in the same sessions (word corpus)

| | bzf | fzf |
|---|---:|---:|
| after load | 31.3 MiB | 95.6 MiB |
| after typing | 68.9 MiB | 216.8 MiB |

A query that matches every line costs more than the empty query: `--filter`
on the path corpus with a match-all term peaked at 137 MiB in a separate check.

## Not measured

More than 2 cores, macOS, arm64, and very long lines at scale.

## Reproduce

Needs Python 3 with `pyte`, a C compiler and fzf.

```sh
python3 bench/gen_corpus.py words /tmp/bench-words-1m.txt
python3 bench/gen_corpus.py paths /tmp/bench-1m.txt
python3 bench/bench_vs_fzf.py matrix /tmp/bench-1m.txt out.json 5 bzf=./bzf fzf=$(which fzf)
python3 bench/bench_vs_fzf.py keys /tmp/bench-words-1m.txt leaeera 5 keys.json bzf=./bzf fzf=$(which fzf)
```
