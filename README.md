# bzf

A command-line fuzzy finder: the core of [fzf](https://github.com/junegunn/fzf)
ported to [Blood](https://github.com/anomalyco/blood). It is an independent
project, not affiliated with fzf.

```sh
find . -type f | bzf                          # interactive
git branch | bzf --multi | xargs git checkout # mark several with TAB
bzf --filter 'sig' < lines.txt                # non-interactive
```

## Status

Version 0.3.0, young. Built and measured on Linux x86-64 only, with Blood
0.0.28 (pre-alpha). Prebuilt binaries are published on
[GitHub Releases](https://github.com/nasaomar165/bzf/releases) and require
glibc 2.34+ and an x86-64-v3 CPU (AVX2).

## Performance

**bzf 0.3.0** against fzf 0.77.0: 1,000,000 lines, **4-vCPU** GitHub Actions
runner (`ubuntu-24.04`), medians of 5 interleaved runs, from the
[benchmark workflow](https://github.com/nasaomar165/bzf/actions/workflows/bench.yml).

| metric | bzf 0.3.0 | fzf 0.77.0 |
|---|---:|---:|
| first draw (paths) | 3.8 ms | 27.4 ms |
| full load (paths / words) | 47.3 / 28.8 ms | 120.1 / 124.9 ms |
| full load, `--ansi` colored input | 73.0 ms | 307.7 ms |
| peak RSS, empty query (paths) | 54.9 MiB | 113.2 MiB |
| peak RSS, after typing (words) | 68.5 MiB | 206.9 MiB |
| peak RSS, `--ansi` after load | 66.2 MiB | 198.5 MiB |
| keystroke `l` (675k matches) | 23.5 ms | 55.6 ms |
| keystroke `leaeera` (420 matches) | 3.5 ms | 6.3 ms |
| backspace to `lea` (170k matches) | 1.5 ms | 19.3 ms |
| Esc just after a key | 30.0 ms | 166.2 ms |
| binary size | 1.3 MiB | 5.5 MiB |

Where fzf still wins:
- Aborting while input is still streaming (17.7 ms vs 29.6 ms).
- Idle wakeups when stdin stays open and silent (`tail -f` shape, 3 s window):
  fzf sleeps with 0.0 ms CPU and 0 context switches vs bzf's 10.0 ms CPU and
  213 voluntary context switches.

-Nothing has been measured on 8+ cores yet.

Other measurements:

- [docs/BENCH-0.2.0.md](docs/BENCH-0.2.0.md): 0.2.0 against 0.1.0 and fzf on
  **1 core**, where fzf is faster on some narrow queries.
- [docs/BENCHMARKS.md](docs/BENCHMARKS.md): **0.1.0** tables, including 2→4 core
  scaling, `--filter` and 2M-line checks.

## Install

### Prebuilt binary (Linux x86-64)

Download the release archive and `SHA256SUMS.txt` from
[GitHub Releases](https://github.com/nasaomar165/bzf/releases):

```sh
ver=0.3.0
base="https://github.com/nasaomar165/bzf/releases/download/v${ver}"
archive="bzf-${ver}-linux-x86_64.tar.gz"

curl -fsSLO "${base}/${archive}"
curl -fsSLO "${base}/SHA256SUMS.txt"
grep "  ${archive}\$" SHA256SUMS.txt | sha256sum -c -
tar -xzf "${archive}"
mkdir -p ~/.local/bin
install -m 755 "bzf-${ver}-linux-x86_64/bzf" ~/.local/bin/bzf
```

Releases from 0.2.0 on carry a build provenance attestation. To check it with
the GitHub CLI:

```sh
gh attestation verify "${archive}" --repo nasaomar165/bzf
```

Windows is not supported natively yet; run the Linux binary under WSL.

### From source

Requires Blood 0.0.28 and Clang 16+:

```sh
blood pkg fetch
blood check && blood test && blood lint
blood build --release --opt 3 -o bzf
mkdir -p ~/.local/bin
install -m 755 bzf ~/.local/bin/bzf
```

## Usage

| option | meaning |
|---|---|
| `-q`, `--query STR` | start with a query |
| `-f`, `--filter STR` | print matches, best first, without a UI |
| `--exact` | plain terms match as substrings |
| `-i` / `+i` | ignore case / respect case (default: smart case) |
| `-1`, `--select-1` | accept the only match without opening the UI |
| `-0`, `--exit-0` | exit 1 if nothing matches once input ends |
| `-m`, `--multi` | mark lines with TAB |
| `--height N` | draw N rows inline |
| `--prompt STR` | prompt text |
| `--pointer STR` | pointer of the current line (default `> `) |
| `--marker STR` | multi-select marker (default `+ `) |
| `--header STR` | a header line under the prompt |
| `--layout L` | `reverse` (prompt on top, default) or `default` (prompt at the bottom, arrows flip) |
| `--border B` | `rounded`, `sharp`, `horizontal` or `none` frame |
| `--color SPEC` | theme: `dark`, `light`, `16`, `bw`, and/or `key:color` slots (fg, bg, hl, fg+, bg+, hl+, info, prompt, query, pointer, marker, border, header; color = name, 0-255, `#rrggbb`, `-1`); `NO_COLOR` switches to bw |
| `--tac` | reverse input order (ties break to the later line) |
| `--no-sort` | keep input order instead of ranking |
| `--ansi` | read ANSI colors in the input: match and print the plain text, draw the input's colors |
| `--preview CMD` | run `sh -c CMD` for the current line and show its output beside the list (placeholders: `{}` the quoted line, `{r}` raw, `{q}` the query, `{n}` the line number, `{+}` all marked lines; no placeholder passes CMD as is; the line's own bytes cross — a filename no UTF-8 decoder can carry arrives intact, never as `?`; the child gets `FZF_PREVIEW_COLUMNS`/`FZF_PREVIEW_LINES`, runs in its own process group, is debounced ~30 ms, and its output is capped at 512 KiB / 4000 lines) |
| `--preview-window SPEC` | `:`-separated, any order: `right`/`left`/`up`/`down`, `N%` or `N` cells (default `right:50%`), `border`/`border-rounded`/`border-sharp`/`border-horizontal`/`noborder`, `wrap`/`nowrap`, `hidden`/`nohidden` |
| `-h`, `--help` / `-v`, `--version` | help / version |

**Search syntax:** `'word` exact, `^word` prefix, `word$` suffix, `!word`
negation; spaces separate terms; `\ ` is a literal space.

**Keys:** arrows or ctrl-p/n/j move (ctrl-k is kill-line, not movement);
Home/End/PageUp/PageDown jump; left/right or ctrl-b/f move the text cursor;
ctrl-a/e jump to the text start/end; ctrl-u deletes to the text start; ctrl-k
deletes to the end; ctrl-w deletes a word; ctrl-d deletes forward; backspace
deletes backward. With `--preview`: shift/alt arrows scroll the preview a
line, shift/alt page keys a page, ctrl-/ or alt-p hides or shows it. TAB
marks; Enter accepts; Esc, ctrl-c, ctrl-g, ctrl-q abort (the preview child
and its whole pipeline are killed instantly — `sleep 10` costs nothing).
With `--preview`, SIGHUP/SIGINT/SIGQUIT/SIGTERM kill the preview child's
whole group at once and exit `128 + signal` (129/130/131/143), the terminal
restored.

**Exit codes:** 0 selection or matches, 1 nothing, 2 usage or read error,
130 aborted (128 + signal when a preview runs).

## Behavior notes

- An empty query keeps input order.
- Marked lines are printed in the order they were marked, including lines the
  current query hides.
- ENTER/TAB typed while a rank is still running are held until its results
  commit; a newer edit (or ESC) cancels them with the rank — a character
  typed after ENTER safely withdraws it. This holds on one core too: the
  ranking yields to the keyboard between chunks.
- Input is shown while it is still arriving (`tail -f log | bzf` works).
- Lines that are not valid UTF-8 are kept and printed byte for byte. For
  matching, each invalid byte counts as `?`.
- A trailing `\r` is stripped.
- With `--ansi`, matching, highlighting and printing see the stripped plain
  text; the list is drawn in the input's own colors (OSC hyperlink bodies are
  dropped, the link text stays); `--color=bw` or `NO_COLOR` suppresses them.
- The preview command is stopped, with its whole process group, as soon as its
  output closes. A command that redirects its own output away and keeps
  working does not finish.

## Not in bzf

`--delimiter`/`--nth`, key bindings, multi-line items, shell integration,
Windows support, and most other fzf options.

## How it works

Input is stored in slabs of 4096 lines with 32-bit offsets. An empty query
builds no result list. Ranking uses a byte-level engine on a worker pool and
is cancelled when the query changes. Recent results are cached, so backspace
is immediate. See [docs/DEVELOPMENT.md](docs/DEVELOPMENT.md).

## Testing

`blood test` runs 162 tests. `bench/parity.py OLD NEW` compares two binaries
through terminal scenarios and `--filter` output. Run both after changing the
ranking engine or upgrading Blood (with `NO_COLOR` unset: `env -u NO_COLOR
python3 bench/parity.py OLD NEW`).

## Credits and license

The behavior and search syntax follow fzf by Junegunn Choi (MIT). bzf is
released under the MIT license, see [LICENSE](LICENSE).
