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

## Lessons

- Time keypress to **results on screen**. Timing the first output bytes
  measured fzf's prompt echo and suggested a false 50-100x gap.
- Keep an older build as a reference. The byte engine is a second
  implementation of the ranking, so it must be compared with `rank_lines`.
- `blood build --lto thin` gave no measurable gain, a larger binary and one
  failed terminal scenario in ten runs, so it is off.

## Open items

Measure on 8+ cores; first keystroke is slower than in phase 3 (34.8 vs
30.8 ms); abort mid-stream; idle wakeups while stdin is open; Blood 0.0.30.
