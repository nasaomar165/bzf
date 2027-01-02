#!/usr/bin/env python3
"""Deterministic benchmark corpora for bench_vs_fzf.py.

  paths  -> 1,000,000 path-shaped lines (50 MB), the phase-1 benchmark corpus:
             src/components/widget_NNNNNN/handler_NNNNNN.blood
  words  -> 1,000,000 lines of three words from a 32-word vocabulary plus an id
             (built so that a typed query narrows the count on every key)

  ansi   -> 1,000,000 colored path lines (one SGR color and one reset per line)

Usage: gen_corpus.py paths|words|ansi OUT
"""
import sys

WORDS = ["alpha", "bravo", "charlie", "delta", "echo", "foxtrot", "golf", "hotel",
         "india", "juliet", "kilo", "lima", "mike", "november", "oscar", "papa",
         "quebec", "romeo", "sierra", "tango", "uniform", "victor", "whiskey", "xray",
         "yankee", "zulu", "amber", "cobalt", "ivory", "jade", "ochre", "sepia"]


def lcg(seed):
    x = seed
    while True:
        x = (x * 6364136223846793005 + 1442695040888963407) & (2**64 - 1)
        yield (x >> 33) & 0xFFFFFFFF


def main():
    kind, out = sys.argv[1], sys.argv[2]
    n = 1_000_000
    with open(out, "w") as f:
        if kind == "paths":
            for i in range(n):
                f.write("src/components/widget_%06d/handler_%06d.blood\n" % (i, i))
        elif kind == "words":
            r = lcg(20261231)
            for i in range(n):
                a, b, c = next(r) % 32, next(r) % 32, next(r) % 32
                f.write("%s %s %s %06d\n" % (WORDS[a], WORDS[b], WORDS[c], i))
        elif kind == "ansi":
            for i in range(n):
                f.write("\x1b[3%dmsrc/mod%d\x1b[0m/file_%d.rs\n" % (i % 7 + 1, i % 97, i))
        else:
            sys.exit("unknown corpus kind: %s" % kind)
        sys.exit(0)


if __name__ == "__main__":
    main()
