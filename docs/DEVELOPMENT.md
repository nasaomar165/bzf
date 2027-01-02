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
| 7: preview | `--preview`/`--preview-window` (`preview.blood`): std.sys `spawn_io` with own process group + merged stderr + null stdin, a mutex child slot with a defer group-kill on every exit, 30 ms debounce, zero-timeout `read_stdout_within` polls, 512 KiB/4000-line cap, shell-quoted placeholders `{}` `{r}` `{q}` `{n}` `{+}`, `FZF_PREVIEW_COLUMNS/LINES`, full-window SGR drawing with wrap and a scroll indicator | 146 tests; `sleep 10` + ESC exits in 26 ms with no orphans; `yes` caps at 512 KiB; without `--preview` RSS 54.6/54.7 MiB and load/ESC unchanged |
| 7 fixes: review round | single-pass placeholder expansion (no double substitution), `hidden` wired to the state + re-show re-runs the command, `pump_key_ready` polls the real `/dev/tty` fd (not stdout), later-`--preview-window` parts win consistently, `border-horizontal` keeps the full width and draws only over its own half | 151 tests; pre-fix vs fixed: RSS 54.7 = 54.7 MiB, load/ESC within noise; with stdout as a capture pipe, mid-stream ESC 29-30 → 25.7 ms |
| v0.3.0 final review | UTF-8-safe `draw_preview_line`: the old take = min(columns, bytes) cut multi-byte sequences and wrapped at a fraction of the width (proven with pyte: 16 of 110 ─ bars and 1 of 34 Arabic columns drawn); nowrap now passes the whole segment to `put_str_range` (cluster-clipped), wrap walks char boundaries with `str_width_with` and draws contiguous chunks from their start column (a char wider than the window is skipped, never a hang), SGR carries across rows. `bzf_sig_take` is one `__atomic_exchange_n` (the read-then-clear race could swallow a signal landing between). `SigGuard.take()` now gates the pool path's commit (inside `is_finished`, before the held-ENTER decision) and the cooperative held-ENTER wait — SIGTERM during a held ENTER exits 128+sig with nothing printed on BOTH paths | 162 tests; pty: Arabic + ─ render under wrap/nowrap (110/110 and 48/48 bars, 34/34 Arabic cols; old build 16 and 1); held-ENTER + SIGTERM 6/6 rc 143 no pick (old 6/6 rc 0 with the pick printed); GLIBC_ max 2.34; PARITY OK x2 |
| v0.3.0 QA fixes | B1: EOF on the preview pipe no longer `close()`s (a blocking waitpid froze the UI for a live child that redirected its stdout — `exec >/dev/null; sleep 30`; a backgrounded `sleep 30 &` lingered as an orphan): every end-of-child path (EOF, error, kill, defer) is now `block()` → `abort()` (group kill + reap) → `set_pgid(0)` → `unblock()`. B2: `SigGuard.install` moved AFTER the pre-UI phase — the select-1 stream swallowed TERM/INT/HUP while waiting for stdin and printed the pick with rc 0; before the terminal opens there is no child to guard, so signals keep their default disposition. B3: outer `FZF_PREVIEW_*` env vars are excluded from the copied environment (ours appended after, no duplicates under any map policy), and a malformed pair falls back to `rc.env = .None` (inherit — never a wiped `PATH`). sigguard.c: `sig_atomic_t`, errno saved/restored in the handler, an inherited `SIG_IGN` (nohup) is respected by `install`. Version 0.3.0 | 157 tests; 8/8 pty acceptance (freeze gone: ESC 26 ms; SIGTERM 143; bg-sleep no orphan; select-1 TERM/INT/HUP kill at once with nothing printed; window size beats outer 999/999); old binary proven frozen + swallowing |
| v0.3.0 blockers | the signal guard (`sigguard.c` + `SigGuard` extern service): SIGHUP/SIGINT/SIGQUIT/SIGTERM kill the preview group from an async-signal-safe C handler, pgid in a C global, spawn bracketed by sigmask block/unblock, exit 128+sig through the normal cleanup — armed only with `--preview`; the preview command crosses as raw bytes (`RawCommand` + `spawn_stdout_raw` + `EnvMap`): a `caf\xe9 \xff.txt` line reaches `sh -c` as those very bytes (list still shows the shadow); cooperative chunked ranking on `width<=1 \|\| chunks<=1` (keyboard yields every 4 chunks, held-ENTER/ESC guard, cancel = no commit/no cache/held cleared, survivor cache served) — the multi-core rules on one thread; parity harness `hold_eof` (the corpus pipe's EOF is the harness's to release) kills the `exit-0` startup race | 156 tests; signals 4/4 (143/129/130/131, terminal restored, zero orphans); `od` bytes exact; `BLOOD_THREADS=1` ENTER-then-ESC 20/20, ESC after_key 43.7→27.5 ms; zero-cost RSS 54.7=54.7 |

## Lessons

- `std.sys.IoChild` is linear: hold it in `Mutex<Option<IoChild>>`, and
  inside `Mutex.with` closures always `let old = move s` (consume it) before
  assigning — and assign exactly once per path; the checker rejects a second
  overwrite. `defer { match Mutex.into_inner(move slot) { .Some(ch) =>
  IoChild.abort(move ch), .None => () } }` kills the child's process group
  on every early return.
- A debounce/poll helper that runs after the frame draw must return
  "active" for one MORE round after it changes content (a `content_dirty`
  flag read at return time, not the entry snapshot) — otherwise the loop
  blocks forever on the keyboard and the new content is never drawn.
- Reducing the pump budget to shave ESC latency cost 3 ms of load; polling
  the keyboard's readiness between pump reads gives instant keys at zero
  load cost — but poll the keyboard's OWN descriptor (`open_host` returns
  the `/dev/tty` fd), never fd 1: under `f=$(find . | bzf)` stdout is the
  shell's capture pipe, and its readiness says nothing about keys (the
  probe then never fires and mid-stream ESC waits out the budget: 29-30 ms
  instead of 25.7).
- Placeholder expansion must be one strict left-to-right pass, not chained
  `.replace()` calls: what a placeholder produces is re-scanned by the next
  replace, so a `{q}` inside the line text (or a `{}` inside a marked line)
  gets expanded inside an already-substituted value — breaking quotes open.
- A control key's real bytes beat its name: terminals send ctrl-/ as 0x1f,
  which decoders report as ctrl-_ (0x1f + 0x40). Matching
  `kc == '/' && ctrl` never fires from a real keyboard — match both
  spellings, and verify binds through a pty with real bytes, not only
  `handle_key` unit tests.
- Geometry helpers must take their origin, not assume column 0:
  `draw_h_border` drew from column 0, so a right-half preview's horizontal
  border painted over the list. Same for content insets: a horizontal-only
  border has no left/right sides, so the inner width is the full width
  (drawing and `FZF_PREVIEW_COLUMNS` must agree).
- When a "no room to draw" branch kills or cancels a preview run, also
  invalidate the remembered target (`want_valid = false`) if anything was
  in flight or never finished — otherwise re-showing the window on the same
  line shows the corpse of the killed run forever, because nothing looks
  changed.
- Blood has no signal API in std — but a root package may ship its own C:
  `ffi: Ffi { symbols: [...], common: Link { c_sources: [...] } }` plus an
  `extern service` binds it. The whole signal guard is ~40 lines of C with
  `volatile` globals (async-signal-safe by inspection); the Blood side only
  arms it (`install`), brackets spawns (`block`/`unblock` around
  spawn+set_pgid closes the stale-pgid race), and polls `take()` at the
  loop top, around the keyboard wait, and inside the ranking loops.
- `Host.read` RETRIES `EINTR` (`HostRead.Retry`): a no-SA_RESTART handler
  alone never wakes a blocked read. With the guard armed, cap every wait at
  one tick (20 ms) so the flag is seen; without `--preview` nothing is
  installed and waits stay unbounded (zero-cost holds).
- `std.sys.spawn_io`'s `Command` is str-only; `std.sys.RawCommand` +
  `spawn_stdout_raw` take `argv` as raw `Bytes` (stdout: `.Inherit` is the
  placeholder for the owned pipe) and `EnvMap` carries the environment —
  the preview command's bytes are the line's own bytes. A `ReadPipeChild`
  replaces the `IoChild` in the slot (pid() = the group id, read_within(0)
  polls, close() reaps).
- A view into a `mut st` param cannot cross into the same call that takes
  `mut st` (BIR LenderKilled): hand the preview target over as an owned
  `Vec<u8>` and clone the query into a local first.
- Bytes are not columns: a clipping loop that takes min(remaining_columns,
  remaining_bytes) lands inside multi-byte sequences (and wraps scripts at
  a fraction of their width — a 3-byte ─ at a sixth). Pass whole segments
  to `put_str_range` (it stops before any cluster that would overflow), or
  walk `char_end` boundaries and measure with `str_width_with`, drawing
  contiguous chunks from their start column — and skip (never retry) a
  char wider than the whole window.
- A guard flag consumed by "read, then clear" loses any signal landing
  between the two steps: consume with one atomic exchange
  (`__atomic_exchange_n(..., __ATOMIC_ACQ_REL)` in the C helper).
- A signal must gate every commit point, not just the loops that wait: the
  pool path committed at `is_finished` without checking the guard, so a
  held ENTER + SIGTERM printed the pick and exited 0. Check at the commit
  gate itself (before the held-key decision) — and in every held-key wait
  loop, on both the pool and the one-thread path.
- An EOF read on a child pipe means the OUTPUT ended, not the child: a
  command can close its own stdout and keep running (`exec >/dev/null;
  sleep 30`) or leave a backgrounded member in its group. Never reap such a
  child with a blocking `close()` from the UI thread — kill the group and
  reap (`abort()`), under the signal block, zeroing the pgid only after.
- Arm signal handlers as late as the guarded resource exists: a handler
  installed before the pre-UI streaming phase records TERM/INT/HUP that
  nobody checks while blocked on stdin — the signal is swallowed and the
  pick prints with rc 0. Install right before the interactive loop; the
  default disposition is the correct behavior before that.
- A newer edit cancels a running generation AND its held ENTER/TAB (both
  the pool and the one-thread cooperative path clear `st.held` on
  supersede): typing a character after ENTER safely withdraws the ENTER.
  Documented in the README's behavior notes.
- An at-EOF startup decision (`--exit-0`) races the first draws: EOF can
  land before the terminal probes settle, and the settled screen flips
  between "drew then exited" and "exited while drawing". Parity's harness
  now holds the corpus pipe open (`hold_eof`) and releases it after the
  screen settles — the scenario is deterministic and the old flake
  (1-in-8 `exit-0 no match` FAIL, reproduced same-binary-vs-itself) is
  gone.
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

Stage 7 (same 2 cores): without `--preview` — paths load 54.2 vs 52.9 ms
(stage 6, interleaved, within noise), RSS 54.7 vs 54.6 MiB, ESC
idle/after-key/midstream 26.9/27.4/27.9 ms (midstream improved from 31.5 in
stage 5 by clamping the pump round to a pending lone-ESC timer and polling
keyboard readiness between pump reads).

v0.3.0 blockers (same 2 cores): zero-cost prev-vs-new RSS 54.7 = 54.7 MiB,
load 55.7 vs 57.3, ESC unchanged; vs fzf 0.77.0 — words 37.9 vs 122.6,
paths 55.2 vs 125.8, `--preview true` 38.5 vs 123.1 (RSS 31.6 vs 95.7),
keys `leaeera`+BS×3 2.8-33.6 vs 4.3-95.6 (RSS typed 69.2 vs 226.7), ESC
idle/after-key/midstream 26.9/27.1/27.7 vs 103.8/105.8/19.5. One core
(BLOOD_THREADS=1): ESC after_key 43.7 → 27.5 ms, ENTER-then-ESC 20/20
(was FAIL at 55 ms: the sync path printed the selection).

Stage 7 fixes (same 2 cores): pre-fix vs fixed, interleaved — RSS
54.7 = 54.7 MiB, load 52.4 vs 52.6 ms, ESC unchanged; vs fzf 0.77.0 —
words load 35.0 vs 112.6 ms, paths 56.8 vs 126.0, `--preview true` on
34.2 vs 125.5 (RSS 31.6 vs 93.9 MiB), keys `leaeera`+BS×3 2.8-32.7 vs
4.7-79.4 ms (RSS after typing 69.5 vs 232.3), ESC idle/after-key/midstream
26.7/27.0/27.8 vs 103.7/106.3/13.9. With stdout as a capture pipe
(`$(...)`), mid-stream ESC 29-30 ms before the kbd-fd fix, 25.7 after.
