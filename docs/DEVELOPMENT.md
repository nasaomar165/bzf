# Development history

All timings are from the same 2-core machine unless noted. 1M lines.

| stage | what changed | measured effect |
|---|---|---|
| Initial port | fzf core: fuzzy scoring, search syntax, multi-select, `--filter` | 17 tests |
| Correctness | multi-select kept hidden marks and mark order; fzf exit codes; empty query keeps order; `-0`/`-1`/`-f` fixed; resize and `--exact` highlight; invalid UTF-8 no longer drops all input | 44 tests |
| 1: streaming | stdin read on the UI thread while drawing | first draw 163 to 5 ms; abort works with stdin open |
| 2: parallel ranking | 4096-line chunks on a worker pool, cancellable; results-based benchmark harness | `l` 46.0 to 31.5 ms |
| 3: survivor cache | refine from the previous query's matches when provably safe | `leaeera` 17.1 to 4.9 ms |
| 4: data layout | slab storage, u32 offsets, byte engine, no list for the empty query | peak RSS 261.7 to 54.6 MiB; load 139 to 57 ms |
| 4: result history | recent results kept for backspace | backspace to `lea` 22.0 to 2.1 ms |
| 4: lock batching | one cache read and one write per ranking | same speed, less contention |
| 5: highlight | all positive terms highlight (`'exact`, `^prefix`, `suffix$`, `^whole$`, `'boundary'`, `a\ b`), spans offset through the edge trim | 86 tests |
| 5: prompt cursor | a real UTF-8 edit cursor (left/right, ctrl-a/e/b/f/d/k/u/w, insert in the middle) | 92 tests |
| 5: themes | `--color` specs, dark/light/16/bw presets, `#rrggbb`/256/16 colors, `NO_COLOR` | 99 tests |
| 5: layout & order | `--layout=default` (prompt at the bottom, arrows flip), `--border`, `--header`, `--pointer`, `--marker`, `--tac`, `--no-sort` (O(N) merge) | 112 tests, parity green |
| 5: review fixes | `@overflow(wrap)` restored on `sort_rows_opt` (sign-extended `max-score` wraps on mixed-sign scores — proven trap) and `merge_into_opt`; tty-stdin startup honors `--tac`/`--no-sort`; ctrl-k dropped from `ranks_before_key`; `groups_of` skipped under `--no-sort`; full-width selection bar | 113 tests; the mixed-sign counting-sort regression test trapped before the fix |
| 6: ansi input | `--ansi`: pkg/ansi's SIMD scanner strips into the plain slab (matching/highlight/print unchanged), a parallel `AnsiChunk` slab keeps the colored raw, draw merges input SGR with the theme (reset keeps `bg+`, highlight wins) | 131 tests; colored load 953 ms to 52 (see the stdin lesson), `--ansi` load 103 vs fzf 416 ms; RSS without `--ansi` unchanged at 54.6 MiB |

## Lessons

- Never read a data pipe through `terminal.Host.read_from`: it runs the
  keyboard input decoder over every byte, and one ESC byte switches it to
  the per-byte state machine — a second per 40 MB of colored input, with or
  without `--ansi`. Read the pipe directly (`poll(2)` + `read(2)` through
  `std.os.Libc`) and keep the terminal Host for the keyboard only.
- Run `bench/parity.py` with `NO_COLOR` unset (`env -u NO_COLOR ...`): bzf
  honors it (the bw preset) while a pre-5 build does not, so the first frame
  repaints fewer cells and the pty harness's pyte leaves the DCS probe
  payloads visible on the prompt row. Real terminals parse DCS and never
  show this.
- Time keypress to **results on screen**. Timing the first output bytes
  measured fzf's prompt echo and suggested a false 50-100x gap.
- Keep an older build as a reference. The byte engine is a second
  implementation of the ranking, so it must be compared with `rank_lines`.
- `blood build --lto thin` gave no measurable gain, a larger binary and one
  failed terminal scenario in ten runs, so it is off.

## Open items

Measure on 8+ cores; first keystroke is slower than in phase 3 (34.8 vs
30.8 ms); abort mid-stream; idle wakeups while stdin is open; Blood 0.0.30.

## fzf 0.77.0 reference (stage 5, 2 cores)

medians, 1M words / 1M paths: first draw 3.2/4.1 vs 34.7/32.5 ms; full load
34.5/55.6 vs 101.5/123.5 ms; peak RSS 31.4/54.6 vs 93.5/117.8 MiB; typing
`leaeera`+BS×3 all keys 2.7-11.5 vs 8.7-87.6 ms (RSS after typing 68.8 vs
226.8 MiB); ESC idle 26.8 vs 103.8 ms. Only mid-stream ESC still loses
(28.2 vs 15.8 ms).

Stage 6 (same 2 cores): words load 32.9 vs 124.5 ms, paths 66.8 vs 127.0;
colored `--ansi` load 103.4 vs 416.1 ms, RSS 73.3 vs 222.2 MiB; every key of
`leaeera`+BS×3 2.9-33.7 vs 4.6-87.6 ms; ESC idle/after-key 26.8/27.2 vs
104.1/107.5.
