#!/usr/bin/env python3
"""Colored-input benchmark.

  bench_ansi.py load CORPUS RUNS LABEL=COMMAND...
      time from start until the counter shows every line (stdin is a pipe);
      runs are interleaved across tools
  bench_ansi.py ansi CORPUS RUNS OUTDIR BZF FZF
      the matrix and keys modes of bench_vs_fzf.py with --ansi on both tools
"""
import os, pty, select, signal, statistics, sys, time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bench_vs_fzf as b  # noqa: E402


def load(cmd, corpus, total):
    want = b"%d/%d" % (total, total)
    start = time.perf_counter()
    pid, fd = pty.fork()
    if pid == 0:
        os.environ["TERM"] = "xterm-256color"
        os.execvp("sh", ["sh", "-c", "stty rows 24 cols 80; cat %s | %s" % (corpus, cmd)])
    out, res = b"", None
    while time.perf_counter() - start < 30:
        if select.select([fd], [], [], 0.005)[0]:
            try:
                out = out[-4096:] + os.read(fd, 65536)
            except OSError:
                break
            if want in out:
                res = (time.perf_counter() - start) * 1000
                break
    os.killpg(pid, signal.SIGKILL)
    os.waitpid(pid, 0)
    os.close(fd)
    return res


def main():
    mode, corpus, runs = sys.argv[1], sys.argv[2], int(sys.argv[3])
    if mode == "load":
        tools = [s.split("=", 1) for s in sys.argv[4:]]
        total = b.corpus_lines(corpus)
        res = {label: [] for label, _ in tools}
        for i in range(runs + 1):
            for label, cmd in tools:
                r = load(cmd, corpus, total)
                if r is None:
                    raise SystemExit("%s never finished loading" % label)
                if i:  # run 0 is the warmup
                    res[label].append(r)
        for label, v in res.items():
            print("%-8s load %.1f ms [%.1f-%.1f]" % (label, statistics.median(v), min(v), max(v)))
    else:
        out, bzf, fzf = sys.argv[4:7]
        tools = [b.Bzf("bzf", bzf, args=["--ansi"]), b.Fzf("fzf", fzf, args=["--ansi"])]
        b.mode_matrix(tools, corpus, os.path.join(out, "ansi-matrix.json"), runs)
        b.mode_keys(tools, corpus, "file_123\x7f\x7f\x7f", runs)


if __name__ == "__main__":
    main()
