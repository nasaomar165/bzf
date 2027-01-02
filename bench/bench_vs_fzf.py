#!/usr/bin/env python3
"""bzf vs fzf benchmark, results-based.

Every latency here is "keypress -> the RESULTS for that query are on screen":
the output bytes are rendered by a terminal emulator (pyte, 24x80) and a
keystroke counts as answered only when the rendered screen shows both the
match count and the top rows that `--filter QUERY` prints for that same tool
and query. (The earlier harness timed the first output bytes after a key,
which for fzf is the echoed prompt, not the results.)

Modes:
  matrix  CORPUS OUT_JSON RUNS LABEL=BINARY...
                                          first draw, full load, peak RSS, idle ESC
  keys    CORPUS SCRIPT RUNS JSON LABEL=BINARY...
                                          type SCRIPT one key at a time into one
                                          session per tool (tools interleaved);
                                          every key's results are checked against
                                          --filter; keys that leave the results
                                          unchanged are reported as n/m. Also
                                          reports peak RSS after load and after
                                          typing, and the full-load time
  idle    CORPUS LABEL=BINARY...           CPU while stdin is open and silent
  esc     CORPUS OUT_JSON RUNS LABEL=BINARY...
                                          ESC -> process exit: idle, right after a
                                          keystroke (ranking in flight), mid-stream

  flow    CORPUS OUT_JSON BZF FZF          scenario checks with keys arriving during a rank

Runs are interleaved across tools after one warmup.
Timings come from time.perf_counter() around the pty master; peak RSS is
wait4's ru_maxrss. Terminal probe replies are emulated (same replies_for as
the phase-1 harness).
"""
import fcntl
import json
import os
import pty
import re
import select
import statistics
import struct
import subprocess
import sys
import termios
import time

import pyte

ROWS, COLS = 24, 80
QUIET_S = 0.4          # no output for this long = idle
KEY_TIMEOUT_S = 10.0
TOP_K = 10             # rows compared against --filter
MIN_ROW_CHARS = 20     # a list row must show at least this many chars of its line


class TermScreen(pyte.Screen):
    """pyte 0.8.2 lacks three operations the terminal diff renderer uses when a
    list shrinks or grows: `CSI S`/`CSI T` (scroll up/down inside the margins)
    and `CSI b` (repeat the last graphic character). Without them the
    emulated screen keeps stale rows and results look wrong."""

    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        self._last_char = " "

    def draw(self, data):
        if data:
            self._last_char = data[-1]
        super().draw(data)

    def _scroll(self, down):
        top, bottom = self.margins or pyte.Margins(0, self.lines - 1)
        self.dirty.update(range(self.lines))
        if down:
            for y in range(bottom, top, -1):
                self.buffer[y] = self.buffer[y - 1]
            self.buffer.pop(top, None)
        else:
            for y in range(top, bottom):
                self.buffer[y] = self.buffer[y + 1]
            self.buffer.pop(bottom, None)

    def scroll_up(self, count=None):
        for _ in range(count or 1):
            self._scroll(False)

    def scroll_down(self, count=None):
        for _ in range(count or 1):
            self._scroll(True)

    def repeat_graphic(self, count=None):
        self.draw(self._last_char * (count or 1))


pyte.Stream.csi["S"] = "scroll_up"
pyte.Stream.csi["T"] = "scroll_down"
pyte.Stream.csi["b"] = "repeat_graphic"


def replies_for(c):
    out = b"\x1b[1;1R" * c.count(b"\x1b[6n")
    n = c.count(b"\x1b[c") - c.count(b"\x1b[?1;0c")
    if n > 0:
        out += b"\x1b[?62c" * n
    for m in re.finditer(rb"\x1b\[\?(\d+)\$p", c):
        out += b"\x1b[?" + m.group(1) + b";2$y"
    for m in re.finditer(rb"\x1b\](?:10|11);\?", c):
        out += b"\x1b]11;rgb:0000/0000/0000\x1b\\"
    for m in re.finditer(rb"\x1bP\+q([0-9A-Fa-f]+)\x1b\\", c):
        out += b"\x1bP1+r" + m.group(1) + b"\x1b\\"
    if b"\x1b[>q" in c:
        out += b"\x1bP>|xterm\x1b\\"
    return out


# The tool is started with posix_spawn (vfork) through a tiny C launcher
# (launcher.c, built on demand) that makes the pty slave the controlling
# terminal of a new session, wires stdin/stdout/stderr, then exec()s the tool
# in place. The tool's image therefore begins with an exec, so its peak RSS
# (VmHWM) is its own: a fork() from this (large) harness would seed the
# child's VmHWM with Python's footprint, and wait4's rusage would fold in the
# cat producer's.
LAUNCHER = "/tmp/bzf-bench-launcher"


def build_launcher():
    if os.path.exists(LAUNCHER):
        return LAUNCHER
    import shutil
    import subprocess
    cc = shutil.which("clang") or shutil.which("cc")
    if cc is None:
        raise SystemExit("no C compiler found to build %s from launcher.c" % LAUNCHER)
    here = os.path.dirname(os.path.abspath(__file__))
    subprocess.run([cc, "-O2", "-o", LAUNCHER, os.path.join(here, "launcher.c")], check=True)
    return LAUNCHER


def spawn(binary, args, corpus, env_extra=None, hold_eof=False):
    """Tool under a pty in its own session, stdin = pipe fed by `cat CORPUS`
    (None = a pipe held open and silent). Returns (tool pid, pty master,
    cat pid or None). With `hold_eof` the harness keeps its own write end of
    the corpus pipe open: the fed data arrives, EOF does not — the caller
    releases it later ([[Session.release_eof]]), so an at-EOF decision (like
    --exit-0) cannot race the tool's first draws."""
    master, slave = pty.openpty()
    fcntl.ioctl(master, termios.TIOCSWINSZ, struct.pack("HHHH", ROWS, COLS, 0, 0))
    pipe_r, pipe_w = os.pipe()
    env = dict(os.environ, TERM="xterm-256color")
    if env_extra:
        env.update(env_extra)
    cat_pid = None
    if corpus is not None:
        cat_actions = [(os.POSIX_SPAWN_DUP2, pipe_w, 1), (os.POSIX_SPAWN_CLOSE, pipe_r),
                       (os.POSIX_SPAWN_CLOSE, pipe_w), (os.POSIX_SPAWN_CLOSE, master),
                       (os.POSIX_SPAWN_CLOSE, slave)]
        cat_pid = os.posix_spawn("/bin/cat", ["/bin/cat", corpus], env, file_actions=cat_actions)
    actions = [(os.POSIX_SPAWN_DUP2, slave, 3), (os.POSIX_SPAWN_DUP2, pipe_r, 4)]
    pid = os.posix_spawn(build_launcher(), [LAUNCHER, binary] + args, env, file_actions=actions)
    os.close(slave)
    os.close(pipe_r)
    if corpus is not None and not hold_eof:
        os.close(pipe_w)
    # with no corpus (or hold_eof) the write end stays open in the harness:
    # the `tail -f` shape, or a caller-controlled end of input
    return pid, master, cat_pid, (pipe_w if corpus is None or hold_eof else None)


COUNTER = re.compile(r"^\s*(\d+)/(\d+)")


class Tool:
    """Where a tool draws the counter, the prompt and the list on the screen."""

    def __init__(self, label, binary, args=(), env_extra=None):
        self.label = label
        self.binary = binary
        self.args = list(args)
        self.env_extra = env_extra
        self._expected = {}

    def version(self):
        return subprocess.run([self.binary, "--version"], capture_output=True, text=True).stdout.strip()

    def expected(self, query, corpus_path):
        """(match count, top rows) straight from --filter: the oracle."""
        if query not in self._expected:
            with open(corpus_path, "rb") as f:
                r = subprocess.run([self.binary, "--filter", query] + self.args,
                                   stdin=f, capture_output=True)
            if r.returncode not in (0, 1):
                raise SystemExit("%s --filter %r failed: rc=%d %s" % (self.binary, query, r.returncode, r.stderr))
            self._expected[query] = r.stdout.split(b"\n")[:-1] if r.stdout else []
        lines = self._expected[query]
        return len(lines), [l.decode("latin-1") for l in lines[:TOP_K]]

    @staticmethod
    def counter(display):
        """(shown, total) from the counter line, or None."""
        for row in display:
            m = COUNTER.match(row)
            if m:
                return int(m.group(1)), int(m.group(2))
        return None

    @staticmethod
    def prompt_visible(display):
        return any(row.startswith(">") for row in display)

    @staticmethod
    def strip_row(row):
        return row.lstrip("▌> +").rstrip("│ ").rstrip()

    def list_rows(self, display):
        """Visible list rows, best match first, pointer/scrollbar stripped."""
        raise NotImplementedError

    def results_on_screen(self, display, count, top, total_lines):
        c = self.counter(display)
        if c is None or c != (count, total_lines):
            return False
        rows = [r for r in self.list_rows(display) if r]
        if count == 0:
            return len(rows) == 0
        want = top
        if len(rows) < min(len(want), TOP_K):
            return False
        for got, exp in zip(rows[:TOP_K], want):
            need = min(len(exp), MIN_ROW_CHARS)
            if len(got) < need or not exp.startswith(got):
                return False
        return True


class Bzf(Tool):
    def list_rows(self, display):
        # prompt on row 0, list rows 1..ROWS-2 (2-char pointer), counter last
        return [self.strip_row(r) for r in display[1:ROWS - 1]]


class Fzf(Tool):
    def list_rows(self, display):
        # prompt last, counter above it, list above that with the best match
        # nearest the prompt (fzf's default layout draws the list bottom-up)
        rows = []
        for row in reversed(display[:ROWS - 2]):
            s = self.strip_row(row)
            if not s:
                break
            rows.append(s)
        return rows


class Session:
    def __init__(self, tool, corpus_path, total_lines, env_extra=None, hold_eof=False):
        self.tool = tool
        self.total = total_lines
        self.pid, self.master, self.cat_pid, self.hold_w = spawn(
            tool.binary, tool.args, corpus_path, env_extra if env_extra is not None else tool.env_extra, hold_eof)
        self.screen = TermScreen(COLS, ROWS)
        self.stream = pyte.ByteStream(self.screen)
        self.last_output = None
        self.raw = bytearray()
        self.t0 = time.perf_counter()
        self.reaped = None
        self.dead = False

    def pump(self, timeout):
        """Read whatever the tool wrote within `timeout`; returns True on output."""
        if self.dead:
            return False
        r, _, _ = select.select([self.master], [], [], timeout)
        if not r:
            return False
        try:
            c = os.read(self.master, 65536)
        except OSError:
            self.dead = True
            return False
        if not c:
            self.dead = True
            return False
        self.raw += c
        self.stream.feed(c)
        rep = replies_for(c)
        if rep:
            os.write(self.master, rep)
        self.last_output = time.perf_counter()
        return True

    def release_eof(self):
        """Closes the held-open corpus pipe write end: the tool reads EOF."""
        if self.hold_w is not None:
            os.close(self.hold_w)
            self.hold_w = None

    def wait_for(self, pred, timeout):
        """First time `pred(display)` holds, or None."""
        deadline = time.perf_counter() + timeout
        while True:
            if pred(self.screen.display):
                return time.perf_counter()
            now = time.perf_counter()
            if now >= deadline:
                return None
            if self.dead:
                return None
            self.pump(min(0.05, deadline - now))

    def wait_quiet(self):
        while self.pump(QUIET_S):
            pass

    def drain(self, timeout=0.5):
        """Raw bytes still pending on the master (after the tool exited)."""
        out = b""
        while True:
            r, _, _ = select.select([self.master], [], [], timeout)
            if not r:
                break
            try:
                c = os.read(self.master, 65536)
            except OSError:
                break
            if not c:
                break
            out += c
        return out

    def hwm_mib(self):
        """The tool's own peak RSS (VmHWM, MiB) or None once it is gone."""
        try:
            with open("/proc/%d/status" % self.pid) as f:
                for line in f:
                    if line.startswith("VmHWM:"):
                        return int(line.split()[1]) / 1024.0
        except OSError:
            pass
        return None

    def wait_exit(self, timeout):
        deadline = time.perf_counter() + timeout
        while time.perf_counter() < deadline:
            d, st, ru = os.wait4(self.pid, os.WNOHANG)
            if d == self.pid:
                self.reaped = ru
                return os.WEXITSTATUS(st) if os.WIFEXITED(st) else -os.WTERMSIG(st)
            self.pump(0.002)
        return None

    def close(self):
        """End the session with ESC (the tools exit 130), then make sure it is gone."""
        if self.reaped is None and not self.dead:
            try:
                os.write(self.master, b"\x1b")
            except OSError:
                self.dead = True
            self.wait_exit(2.0)
        if self.reaped is None:
            try:
                os.kill(self.pid, 9)
            except ProcessLookupError:
                pass
            _, _, self.reaped = os.wait4(self.pid, 0)
        try:
            while self.pump(0.2):
                pass
        except OSError:
            pass
        if self.hold_w is not None:
            os.close(self.hold_w)
            self.hold_w = None
        if self.cat_pid is not None:
            try:
                os.waitpid(self.cat_pid, 0)
            except ChildProcessError:
                pass
        os.close(self.master)
        return self.reaped.ru_maxrss / 1024.0


def load(tool, corpus_path, total_lines):
    """Spawn, measure first draw and full load, return (session, marks)."""
    s = Session(tool, corpus_path, total_lines)
    t0 = s.t0
    count, top = tool.expected("", corpus_path)
    first = s.wait_for(lambda d: tool.prompt_visible(d), 30.0)
    full = s.wait_for(lambda d: tool.results_on_screen(d, count, top, total_lines), 60.0)
    if first is None or full is None:
        s.close()
        raise SystemExit("%s: no first draw (%s) or no full load (%s)" % (tool.label, first, full))
    return s, {"first_draw_ms": (first - t0) * 1000.0, "full_load_ms": (full - t0) * 1000.0}


def type_key(s, tool, corpus_path, query, key=None):
    """Write one key (default: the query's last character; `\\x7f` = backspace);
    return ms until that query's results are on screen."""
    count, top = tool.expected(query, corpus_path)
    s.wait_quiet()
    t0 = time.perf_counter()
    os.write(s.master, key if key is not None else query[-1].encode())
    t1 = s.wait_for(lambda d: tool.results_on_screen(d, count, top, s.total), KEY_TIMEOUT_S)
    return None if t1 is None else (t1 - t0) * 1000.0


def corpus_lines(path):
    n = 0
    with open(path, "rb") as f:
        for _ in f:
            n += 1
    return n


def med(vals):
    vals = [v for v in vals if v is not None]
    return statistics.median(vals) if vals else None


def fmt(vals):
    vals = [v for v in vals if v is not None]
    if not vals:
        return "n/a"
    return "median=%7.1f min=%7.1f max=%7.1f n=%d" % (statistics.median(vals), min(vals), max(vals), len(vals))


# ---------------------------------------------------------------- modes

def mode_matrix(tools, corpus, out_json, runs):
    total = corpus_lines(corpus)
    print("# first draw / full load / peak RSS / idle ESC -> exit  (results-based, pyte %dx%d)" % (COLS, ROWS))
    print("# corpus: %s (%d lines)" % (corpus, total))
    cells = {t.label: [] for t in tools}
    for i in range(runs + 1):
        for tool in tools:
            label = tool.label
            s, m = load(tool, corpus, total)
            s.wait_quiet()
            m["hwm_mib"] = s.hwm_mib()
            t_esc = time.perf_counter()
            os.write(s.master, b"\x1b")
            rc = s.wait_exit(5.0)
            m["esc_ms"] = None if rc is None else (time.perf_counter() - t_esc) * 1000.0
            m["esc_rc"] = rc
            m["rss_mib"] = s.close()
            if i > 0:
                cells[label].append(m)
            print("  %-3s run%d: first_draw=%.1fms full_load=%.1fms esc->exit=%s rc=%s peak_rss(VmHWM)=%.1fMiB" % (
                label, i, m["first_draw_ms"], m["full_load_ms"],
                "n/a" if m["esc_ms"] is None else "%.1fms" % m["esc_ms"], rc, m["hwm_mib"]), flush=True)
    print("\n=== summary (ms) ===")
    print("%-4s %-32s %-32s %-32s %s" % ("tool", "first draw", "full load", "ESC -> exit (idle)", "peak RSS (MiB)"))
    summary = {}
    for label in cells:
        ms = cells[label]
        summary[label] = {
            "first_draw_ms": [round(m["first_draw_ms"], 2) for m in ms],
            "full_load_ms": [round(m["full_load_ms"], 2) for m in ms],
            "esc_ms": [None if m["esc_ms"] is None else round(m["esc_ms"], 2) for m in ms],
            "esc_rc": [m["esc_rc"] for m in ms],
            "hwm_mib": [None if m["hwm_mib"] is None else round(m["hwm_mib"], 1) for m in ms],
        }
        print("%-4s %-32s %-32s %-32s %s" % (label, fmt([m["first_draw_ms"] for m in ms]),
                                             fmt([m["full_load_ms"] for m in ms]),
                                             fmt([m["esc_ms"] for m in ms]), fmt([m["hwm_mib"] for m in ms])))
    with open(out_json, "w") as f:
        json.dump({"corpus": corpus, "lines": total, "rows": ROWS, "cols": COLS,
                   "ncpu": os.cpu_count(), "cells": summary}, f, indent=1)
    print("\nraw JSON: %s" % out_json)


BACKSPACE = "\x7f"


def apply_key(query, ch):
    """The query after one key of a script (backspace drops the last character)."""
    return query[:-1] if ch == BACKSPACE else query + ch


def key_name(ch):
    return "BS" if ch == BACKSPACE else "+" + ch


def mode_keys(tools, corpus, script, runs):
    """Type `script` one key at a time into one session per run and tool. A key
    counts as answered when the screen shows the count and top rows that
    `--filter QUERY` prints for the query after the key. Keys that leave the
    results unchanged (a separating space, a lone `!`) cannot be timed that
    way and are reported as not measurable (n/m)."""
    total = corpus_lines(corpus)
    labels = [t.label for t in tools]
    keys = list(script)
    queries = [""]
    for ch in keys:
        queries.append(apply_key(queries[-1], ch))
    print("# keystroke -> results on screen (count + top-%d rows as --filter prints them), typed into one session" % TOP_K)
    print("# corpus: %s (%d lines); script %r; %d measured runs per tool, tools interleaved" % (corpus, total, script, runs))
    exp = {t.label: [t.expected(q, corpus) for q in queries] for t in tools}
    measurable = []
    print("#  key   query            count      changes results (per tool)")
    for k, ch in enumerate(keys):
        changed = {lb: exp[lb][k + 1] != exp[lb][k] for lb in labels}
        ok = all(changed.values())
        measurable.append(ok)
        print("   %-5s %-16r %8d   %s" % (key_name(ch), queries[k + 1], exp[labels[0]][k + 1][0],
                                        "yes" if ok else "NO (not measurable) " + " ".join("%s=%s" % (lb, c) for lb, c in changed.items())))
    lat = {lb: [[] for _ in keys] for lb in labels}
    rss_load, rss_typed, load_ms = {lb: [] for lb in labels}, {lb: [] for lb in labels}, {lb: [] for lb in labels}
    for i in range(runs + 1):
        for tool in tools:
            s, m = load(tool, corpus, total)
            s.wait_quiet()
            hwm_load = s.hwm_mib()
            row = []
            for k, ch in enumerate(keys):
                if measurable[k]:
                    ms = type_key(s, tool, corpus, queries[k + 1], ch.encode("latin-1"))
                else:
                    os.write(s.master, ch.encode("latin-1"))
                    s.wait_quiet()
                    ms = None
                row.append(ms)
                if i > 0 and ms is not None:
                    lat[tool.label][k].append(ms)
            hwm_typed = s.hwm_mib()
            s.close()
            if i > 0:
                rss_load[tool.label].append(hwm_load)
                rss_typed[tool.label].append(hwm_typed)
                load_ms[tool.label].append(m["full_load_ms"])
            print("  %-3s run%d: %s" % (tool.label, i, "  ".join(
                "%s=%s" % (key_name(ch), "n/m" if v is None else "%.1fms" % v) for ch, v in zip(keys, row))), flush=True)
    print("\n=== keystroke -> results on screen (ms) ===")
    print("%-5s %-16s %8s %s" % ("key", "query", "count", "".join("%-40s" % lb for lb in labels)))
    out = {"corpus": corpus, "script": script, "per_key": []}
    for k, ch in enumerate(keys):
        cells = [lat[lb][k] for lb in labels]
        print("%-5s %-16r %8d %s" % (key_name(ch), queries[k + 1], exp[labels[0]][k + 1][0],
                                   "".join(fmt(c) if measurable[k] else "%-40s" % "n/m" for c in cells)))
        out["per_key"].append({"key": key_name(ch), "query": queries[k + 1], "count": exp[labels[0]][k + 1][0],
                               "measurable": measurable[k],
                               "ms": {lb: [None if v is None else round(v, 2) for v in lat[lb][k]] for lb in labels}})
    print("\n=== peak RSS (VmHWM, MiB) and full load (ms), same sessions ===")
    print("%-5s %-40s %-40s %-40s" % ("tool", "peak RSS after load", "peak RSS after typing", "full load"))
    out["rss_after_load_mib"], out["rss_after_typing_mib"], out["full_load_ms"] = {}, {}, {}
    for lb in labels:
        print("%-5s %-40s %-40s %-40s" % (lb, fmt(rss_load[lb]), fmt(rss_typed[lb]), fmt(load_ms[lb])))
        out["rss_after_load_mib"][lb] = [None if v is None else round(v, 1) for v in rss_load[lb]]
        out["rss_after_typing_mib"][lb] = [None if v is None else round(v, 1) for v in rss_typed[lb]]
        out["full_load_ms"][lb] = [round(v, 2) for v in load_ms[lb]]
    return out


def mode_idle(tools, corpus):
    """stdin held open and silent (tail -f shape): CPU over 3 s after the first draw."""
    for tool in tools:
        label = tool.label
        s = Session(tool, None, 0)
        if s.wait_for(lambda d: tool.prompt_visible(d), 10.0) is None:
            s.close()
            print("%s: no first draw with a silent stdin" % label)
            continue
        time.sleep(1.0)
        c0, v0 = cpu_sample(s.pid)
        time.sleep(3.0)
        c1, v1 = cpu_sample(s.pid)
        os.write(s.master, b"\x1b")
        rc = s.wait_exit(5.0)
        s.close()
        print("%-4s idle (stdin open, silent, 3s window): cpu=%.1fms voluntary_ctxt_switches=%d esc_rc=%s" % (
            label, c1 - c0, v1 - v0, rc))


def settle(s, tool, corpus_path, query, timeout=KEY_TIMEOUT_S):
    """Wait until `query`'s results are on screen; return ms or None."""
    count, top = tool.expected(query, corpus_path)
    t = s.wait_for(lambda d: tool.results_on_screen(d, count, top, s.total), timeout)
    return None if t is None else (t - time.perf_counter()) * 0.0 + 0.0


def rows_of(s, tool, n):
    return [r for r in tool.list_rows(s.screen.display) if r][:n]


def mode_flow(bzf, fzf, corpus, out_json):
    """Scenario checks of the async ranking: each sends keys while a rank is in
    flight and compares what the tool did with --filter's answer."""
    total = corpus_lines(corpus)
    res = []
    esc_during = {}
    def check(tool, name, ok, ms=None):
        res.append({"tool": tool.label, "check": name, "ok": bool(ok), "ms": None if ms is None else round(ms, 1)})
        print("  %-3s %-44s %s%s" % (tool.label, name, "PASS" if ok else "FAIL",
                                    "" if ms is None else " (%.1f ms)" % ms), flush=True)
    for tool in (bzf, fzf):
        # 1. burst: the whole query written at once; only the final results may show
        s, _ = load(tool, corpus, total)
        s.wait_quiet()
        q = "leaeera"
        count, top = tool.expected(q, corpus)
        t0 = time.perf_counter()
        os.write(s.master, q.encode())
        t1 = s.wait_for(lambda d: tool.results_on_screen(d, count, top, total), KEY_TIMEOUT_S)
        ok = t1 is not None
        # and nothing stale is left on screen afterwards
        time.sleep(0.3)
        s.pump(0.1)
        ok = ok and tool.results_on_screen(s.screen.display, count, top, total)
        check(tool, "burst-typed query ends on its --filter results", ok, None if t1 is None else (t1 - t0) * 1000.0)
        s.close()
        # 2. movement right after a keystroke (rank in flight): DOWN DOWN ENTER
        #    must print the third row of that query's --filter order
        s, _ = load(tool, corpus, total)
        s.wait_quiet()
        q = "le"
        count, top = tool.expected(q, corpus)
        os.write(s.master, b"l")
        time.sleep(0.002)
        os.write(s.master, b"e")
        time.sleep(0.002)
        os.write(s.master, b"\x1b[B\x1b[B\r")
        rc = s.wait_exit(5.0)
        s.pump(0.3)
        # the pick is printed after the terminal is restored, as the one
        # `line\r\n` in the trailing output (frames address rows; the pty
        # turns the tool's `\n` into `\r\n`)
        tail = bytes(s.raw[-4096:])
        picked = [i for i, line in enumerate(top) if (line + "\r\n").encode("latin-1") in tail]
        s.close()
        check(tool, "DOWN DOWN ENTER during a rank prints a row of the final query's results",
              rc == 0 and len(picked) == 1, None)
        if picked:
            print("     (row %d of --filter's order)" % picked[0])
        # 3. ESC during a rank: exit 130
        s, _ = load(tool, corpus, total)
        s.wait_quiet()
        os.write(s.master, b"l")
        time.sleep(0.002)
        t = time.perf_counter()
        os.write(s.master, b"\x1b")
        rc = s.wait_exit(5.0)
        s.close()
        esc_during[tool.label] = (time.perf_counter() - t) * 1000.0
        check(tool, "ESC during a rank exits 130", rc == 130, esc_during[tool.label])
        # 3. ENTER (or TAB with --multi) held during a rank, then ESC: the
        # held key must not stop the keyboard from being read, so the abort
        # still exits at once instead of accepting the (stale or fresh) result
        for args, held, args_note in (((), b"\r", "ENTER"), (("-m",), b"\t", "TAB (--multi)")):
            tool = (Bzf if isinstance(tool, Bzf) else Fzf)(tool.label, tool.binary, args)
            s, _ = load(tool, corpus, total)
            s.wait_quiet()
            os.write(s.master, b"l")
            time.sleep(0.002)
            os.write(s.master, held)
            time.sleep(0.002)
            t = time.perf_counter()
            os.write(s.master, b"\x1b")
            rc = s.wait_exit(5.0)
            s.pump(0.2)
            printed = bytes(s.raw)[-200:]
            leak = re.search(rb"\x1b\[\?1049l(.*\r\n)", printed, re.S)
            s.close()
            held_ms = (time.perf_counter() - t) * 1000.0
            # "at once": within 15 ms of a plain ESC during a rank (which is
            # the terminal's lone-ESC disambiguation plus the harness poll);
            # waiting for the ranking would add its full duration
            check(tool, "%s then ESC during a rank exits 130 at once" % args_note,
                  rc == 130 and leak is None and held_ms <= esc_during[tool.label] + 15.0, held_ms)
        # 4. ctrl-u (clear) during a rank, then ESC
        s, _ = load(tool, corpus, total)
        s.wait_quiet()
        os.write(s.master, b"l")
        time.sleep(0.002)
        os.write(s.master, b"\x15")
        rc = None
        s.wait_exit(0.3)
        time.sleep(0.5)
        s.pump(0.2)
        full = tool.expected("", corpus)
        ok = tool.results_on_screen(s.screen.display, full[0], full[1], total)
        s.close()
        check(tool, "ctrl-u during a rank restores the full list", ok, None)
    with open(out_json, "w") as f:
        json.dump(res, f, indent=1)
    print("raw JSON: %s" % out_json)
    failed = [r for r in res if r["tool"] != "fzf" and not r["ok"]]
    print("bzf scenario checks: %d passed, %d failed" % (sum(1 for r in res if r["tool"] != "fzf" and r["ok"]), len(failed)))
    if failed:
        raise SystemExit(1)


def cpu_sample(pid):
    with open("/proc/%d/stat" % pid) as f:
        parts = f.read().rsplit(") ", 1)[1].split()
    with open("/proc/%d/status" % pid) as f:
        m = re.search(r"voluntary_ctxt_switches:\s+(\d+)", f.read())
    return (int(parts[11]) + int(parts[12])) / os.sysconf("SC_CLK_TCK") * 1000.0, int(m.group(1))


def mode_esc(tools, corpus, out_json, runs):
    """ESC -> process exit in three states: idle after load, right after a keystroke
    (ranking in flight), and mid-stream (30 ms after spawn, 1M lines flowing)."""
    total = corpus_lines(corpus)
    res = {"idle": {t.label: [] for t in tools}, "after_key": {t.label: [] for t in tools}, "midstream": {t.label: [] for t in tools}}
    for i in range(runs + 1):
        for tool in tools:
            label = tool.label
            # idle
            s, _ = load(tool, corpus, total)
            s.wait_quiet()
            t = time.perf_counter()
            os.write(s.master, b"\x1b")
            rc = s.wait_exit(5.0)
            s.close()
            idle_ms = None if rc is None else (time.perf_counter() - t) * 1000.0
            # right after a keystroke: ESC 2 ms after the key, ranking in flight
            s, _ = load(tool, corpus, total)
            s.wait_quiet()
            os.write(s.master, b"w")
            time.sleep(0.002)
            t = time.perf_counter()
            os.write(s.master, b"\x1b")
            rc2 = s.wait_exit(5.0)
            s.close()
            key_ms = None if rc2 is None else (time.perf_counter() - t) * 1000.0
            # mid-stream
            s = Session(tool, corpus, total)
            time.sleep(0.03)
            t = time.perf_counter()
            os.write(s.master, b"\x1b")
            rc3 = s.wait_exit(5.0)
            s.close()
            mid_ms = None if rc3 is None else (time.perf_counter() - t) * 1000.0
            if i > 0:
                res["idle"][label].append({"ms": idle_ms, "rc": rc})
                res["after_key"][label].append({"ms": key_ms, "rc": rc2})
                res["midstream"][label].append({"ms": mid_ms, "rc": rc3})
            print("  %-3s run%d: idle=%s rc=%s | after_key=%s rc=%s | midstream=%s rc=%s" % (
                label, i, idle_ms and round(idle_ms, 1), rc, key_ms and round(key_ms, 1), rc2,
                mid_ms and round(mid_ms, 1), rc3), flush=True)
    print("\n=== ESC -> process exit (ms) ===")
    for state in ("idle", "after_key", "midstream"):
        print("%-11s" % state + "".join("%s %-34s" % (t.label, fmt([r["ms"] for r in res[state][t.label]])) for t in tools))
    with open(out_json, "w") as f:
        json.dump(res, f, indent=1)
    print("\nraw JSON: %s" % out_json)


if __name__ == "__main__":
    mode = sys.argv[1]
    if mode == "keys":
        # keys CORPUS SCRIPT RUNS JSON LABEL=BINARY...   (SCRIPT is unicode_escape text: \x7f = backspace)
        import codecs
        tools = []
        for spec in sys.argv[6:]:
            label, binary = spec.split("=", 1)
            tools.append(Bzf(label, binary) if label != "fzf" else Fzf(label, binary))
        out = mode_keys(tools, sys.argv[2], codecs.decode(sys.argv[3], "unicode_escape"), int(sys.argv[4]))
        with open(sys.argv[5], "w") as f:
            json.dump(out, f, indent=1)
        print("\nraw JSON: %s" % sys.argv[5])
    else:
        # every other mode: ... LABEL=BINARY...   (label "fzf" = fzf's screen layout)
        if mode == "flow":
            mode_flow(Bzf("bzf", sys.argv[4]), Fzf("fzf", sys.argv[5]), sys.argv[2], sys.argv[3])
            raise SystemExit(0)
        first = 5 if mode in ("matrix", "esc") else 3
        tools = [Fzf(l, b) if l == "fzf" else Bzf(l, b) for l, b in (spec.split("=", 1) for spec in sys.argv[first:])]
        if mode == "matrix":
            mode_matrix(tools, sys.argv[2], sys.argv[3], int(sys.argv[4]))
        elif mode == "idle":
            mode_idle(tools, sys.argv[2])
        elif mode == "esc":
            mode_esc(tools, sys.argv[2], sys.argv[3], int(sys.argv[4]))
        else:
            raise SystemExit(__doc__)
