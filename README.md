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

Version 0.1.0, young. Built and measured on Linux x86-64 only, with Blood
0.0.28 (pre-alpha). Prebuilt binaries are published on GitHub Releases and
require glibc 2.34+ and an x86-64-v3 CPU (AVX2).

## Performance

1,000,000 lines, **2-core** Xeon, against fzf 0.77.0, medians of 5 runs.
Details and limits: [docs/BENCHMARKS.md](docs/BENCHMARKS.md).

| | bzf | fzf |
|---|---:|---:|
| peak RSS, empty query | 54.6 MiB | 118.2 MiB |
| full load (paths) | 57 ms | 131 ms |
| first draw | 4.7 ms | 36 ms |
| binary size | 1.1 MiB | 5.5 MiB |

fzf is faster at aborting while input is still streaming (13 ms vs 31.5 ms).
Nothing has been measured on more than 2 cores, and fzf scales with cores.

## Install

### Prebuilt binary (Linux x86-64)

Download the release archive and `SHA256SUMS.txt` from
[GitHub Releases](https://github.com/nasaomar165/bzf/releases):

```sh
ver=0.1.0
base="https://github.com/nasaomar165/bzf/releases/download/v${ver}"
archive="bzf-${ver}-linux-x86_64.tar.gz"

curl -fsSLO "${base}/${archive}"
curl -fsSLO "${base}/SHA256SUMS.txt"
grep "  ${archive}\$" SHA256SUMS.txt | sha256sum -c -
tar -xzf "${archive}"
mkdir -p ~/.local/bin
install -m 755 "bzf-${ver}-linux-x86_64/bzf" ~/.local/bin/bzf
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
| `-h`, `--help` / `-v`, `--version` | help / version |

**Search syntax:** `'word` exact, `^word` prefix, `word$` suffix, `!word`
negation; spaces separate terms; `\ ` is a literal space.

**Keys:** arrows or ctrl-p/n/k/j move; Home/End/PageUp/PageDown jump; ctrl-u
clears; ctrl-w deletes a word; TAB marks; Enter accepts; Esc, ctrl-c, ctrl-g,
ctrl-q abort.

**Exit codes:** 0 selection or matches, 1 nothing, 2 usage or read error,
130 aborted.

## Behavior notes

- An empty query keeps input order.
- Marked lines are printed in the order they were marked, including lines the
  current query hides.
- Input is shown while it is still arriving (`tail -f log | bzf` works).
- Lines that are not valid UTF-8 are kept and printed byte for byte. For
  matching, each invalid byte counts as `?`.
- A trailing `\r` is stripped.

## Not in bzf

Preview windows, `--delimiter`/`--nth`, key bindings, multi-line items, shell
integration, ANSI color input, Windows support, and most other fzf options.

## How it works

Input is stored in slabs of 4096 lines with 32-bit offsets. An empty query
builds no result list. Ranking uses a byte-level engine on a worker pool and
is cancelled when the query changes. Recent results are cached, so backspace
is immediate. See [docs/DEVELOPMENT.md](docs/DEVELOPMENT.md).

## Testing

`blood test` runs 80 tests. `bench/parity.py OLD NEW` compares two binaries
through terminal scenarios and `--filter` output. Run both after changing the
ranking engine or upgrading Blood.

## Credits and license

The behavior and search syntax follow fzf by Junegunn Choi (MIT). bzf is
released under the MIT license, see [LICENSE](LICENSE).