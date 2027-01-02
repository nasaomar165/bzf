#!/usr/bin/env python3
"""Behavioural parity of two bzf binaries (phase 1 vs phase 2) under a pty.

Each scenario is a key script typed into one session. For every scenario both
binaries must produce the same exit code, the same printed selection (the
lines written after the terminal is restored) and the same settled screen
(the rendered list and counter just before the selection key). `--filter`
outputs are compared byte for byte on every corpus.

  parity.py OLD_BZF NEW_BZF
"""
import os
import re
import select
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bench_vs_fzf as b  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))


def write_corpus(path, data):
    with open(path, "wb") as f:
        f.write(data)
    return path


def corpora():
    c = {}
    lines = [l for l in open("/tmp/bench-words-1m.txt", "rb").read().split(b"\n") if l][:20000]
    c["words20k"] = write_corpus("/tmp/parity-words20k.txt", b"\n".join(lines) + b"\n")
    c["crlf"] = write_corpus("/tmp/parity-crlf.txt", b"alpha\r\nbeta\r\nalphabet\r\n")
    c["bad"] = write_corpus("/tmp/parity-bad.txt", b"first\nbad\xffline\nthird\nba\xd8\xad\xc3\n\nlast")
    c["small"] = write_corpus("/tmp/parity-small.txt", b"ab\na-b\naxxb\nab\nzzz\na b\nAB-ab\naab\ncab\nab-ab\nb\nabab\n")
    c["empty"] = write_corpus("/tmp/parity-empty.txt", b"")
    # the full 1M-line corpus: enough full chunks for the phase-3 survivor cache
    c["words1m"] = "/tmp/bench-words-1m.txt"
    return c


def run(binary, args, corpus, script, settle_s=0.6, hold_eof=False):
    """Returns (rc, printed, settled_screen_rows). The settled screen is the
    rendered state just before the script's last step (the selection or abort
    key); `printed` is what the tool wrote after leaving the alternate screen.
    With `hold_eof` the corpus pipe's end of input is the harness's to
    release, after the screen settled: an at-EOF decision (--exit-0) then
    always sees a drawn UI, never a race between EOF and the first draws."""
    tool = b.Bzf("bzf", binary, args)
    s = b.Session(tool, corpus, 0, None, hold_eof)
    for step in script[:-1]:
        if isinstance(step, float):
            time.sleep(step)
        else:
            os.write(s.master, step)
            time.sleep(0.05)
        while s.pump(0.05):
            pass
    time.sleep(settle_s)
    while s.pump(0.1):
        pass
    if hold_eof:
        s.release_eof()
    screen = [r.rstrip() for r in s.screen.display]
    last = script[-1]
    if isinstance(last, float):
        time.sleep(last)
        while s.pump(0.1):
            pass
        rc = s.wait_exit(5.0)
    else:
        os.write(s.master, last)
        rc = s.wait_exit(5.0)
    s.pump(0.3)
    raw = bytes(s.raw)
    s.close()
    at = raw.rfind(b"\x1b[?1049l")
    printed = raw[at + 8:] if at >= 0 else b""
    return rc, printed, screen


SCENARIOS = [
    ("type slowly then ENTER", [], "words20k", [b"l", b"i", b"m", b"a", b" ", b"e", b"c", b"h", b"o", b"\r"]),
    ("burst then ENTER", [], "words20k", [b"lima echo", 0.3, b"\r"]),
    ("burst then ENTER at once", [], "words20k", [b"lima echo\r"]),
    ("backspace edits", [], "words20k", [b"lima", 0.3, b"\x7f\x7f", 0.3, b"kilo", 0.3, b"\r"]),
    ("ctrl-w", [], "words20k", [b"lima echo", 0.3, b"\x17", 0.3, b"\r"]),
    ("ctrl-u clears", [], "words20k", [b"lima", 0.3, b"\x15", 0.3, b"\r"]),
    ("movement HOME END", [], "words20k", [b"lima", 0.5, b"\x1b[H", b"\x1b[F", b"\r"]),
    ("movement pgup pgdn", [], "words20k", [b"lima", 0.5, b"\x1b[6~", b"\x1b[5~", b"\r"]),
    ("ctrl-n ctrl-p", [], "words20k", [b"lima", 0.5, b"\x0e\x0e\x10", b"\r"]),
    ("ESC aborts", [], "words20k", [b"lima", 0.5, b"\x1b"]),
    ("ctrl-c aborts", [], "words20k", [b"lima", 0.5, b"\x03"]),
    ("ctrl-g aborts", [], "words20k", [b"lima", 0.5, b"\x07"]),
    ("ctrl-q aborts", [], "words20k", [b"lima", 0.5, b"\x11"]),
    ("multi: TAB DOWN TAB ENTER", ["-m"], "words20k", [b"lima", 0.5, b"\t", b"\x1b[B", b"\t", b"\r"]),
    ("multi: TAB TAB unmark ENTER", ["-m"], "words20k", [b"lima", 0.5, b"\t", b"\t", b"\r"]),
    ("multi: marks survive a query change", ["-m"], "words20k", [b"lima", 0.5, b"\t", b"\t", b"\x15", 0.5, b"kilo", 0.5, b"\r"]),
    ("startup query", ["-q", "lima echo"], "words20k", [b"\r"]),
    ("exact mode", ["--exact"], "small", [b"ab", 0.3, b"\r"]),
    ("exact with quote", ["--exact"], "small", [b"'ab", 0.3, b"\r"]),
    ("case sensitive +i", ["+i"], "small", [b"AB", 0.3, b"\r"]),
    ("insensitive -i", ["-i"], "small", [b"AB", 0.3, b"\r"]),
    ("negation !", [], "small", [b"!zz", 0.3, b"\r"]),
    ("prefix ^ and suffix $", [], "small", [b"^ab$", 0.3, b"\r"]),
    ("escaped space", [], "small", [b"a\\ b", 0.3, b"\r"]),
    ("no match ENTER exits 1", [], "small", [b"qqq", 0.3, b"\r"]),
    ("inline height", ["--height", "10"], "words20k", [b"lima", 0.5, b"\r"]),
    ("crlf corpus", [], "crlf", [b"alpha", 0.3, b"\r"]),
    ("invalid utf-8 corpus ENTER", [], "bad", [b"line", 0.3, b"\r"]),
    ("empty corpus ENTER exits 1", [], "empty", [b"\r"]),
    ("exit-0 no match", ["-0", "-q", "zzz"], "words20k", [1.0], True),
    ("exit-0 with match stays up", ["-0", "-q", "lima"], "words20k", [0.5, b"\r"], True),
    ("select-1 two matches opens UI", ["-1", "-q", "lima echo"], "words20k", [0.5, b"\r"]),
    ("cache: narrow query, backspaces, ENTER", [], "words1m", [b"leaeera", 0.3, b"\x7f\x7f", 0.3, b"\x7f", 0.3, b"xy", 0.3, b"\r"]),
    ("cache: several terms with negation", [], "words1m", [b"lima echo !z", 0.3, b"\r"]),
    ("cache: typed fast, ENTER right after", [], "words1m", [b"leaeera\r"]),
    ("cache: exact mode narrow query", ["--exact"], "words1m", [b"lima", 0.3, b" e", 0.3, b"\r"]),
]


def filter_parity(old, new, c):
    queries = ["", "l", "lima", "lima echo", "!x", "'ab", "^ab", "b$", "a\\ b", "AB", "ab-ab", "zzz", "line"]
    bad = 0
    for name, path in sorted(c.items()):
        for q in queries:
            for extra in ([], ["--exact"], ["-i"], ["+i"]):
                outs = []
                for binary in (old, new):
                    with open(path, "rb") as f:
                        r = subprocess.run([binary, "--filter", q] + extra, stdin=f, capture_output=True)
                    outs.append((r.returncode, r.stdout, r.stderr))
                if outs[0] != outs[1]:
                    bad += 1
                    print("  FILTER DIFF %s %r %s" % (name, q, extra))
    print("filter parity: %d corpora x %d queries x 4 modes, %d differences" % (len(c), len(queries), bad))
    return bad == 0


def drain_fd(fd, timeout):
    out = b""
    while True:
        r, _, _ = select.select([fd], [], [], timeout)
        if not r:
            return out
        try:
            c = os.read(fd, 65536)
        except OSError:
            return out
        if not c:
            return out
        out += c
        rep = b.replies_for(c)
        if rep:
            os.write(fd, rep)


def tty_stdin(binary):
    """Keyboard and data on the same terminal: type a line, ctrl-D, ENTER."""
    import pty
    import fcntl
    import termios
    import struct
    master, slave = pty.openpty()
    fcntl.ioctl(master, termios.TIOCSWINSZ, struct.pack("HHHH", 24, 80, 0, 0))
    pid = os.posix_spawn(b.build_launcher(), [b.build_launcher(), binary], os.environ,
                         file_actions=[(os.POSIX_SPAWN_DUP2, slave, 3), (os.POSIX_SPAWN_DUP2, slave, 4)])
    os.close(slave)
    time.sleep(0.3)
    drain_fd(master, 0.2)
    os.write(master, b"hello\r")
    time.sleep(0.2)
    os.write(master, b"\x04")
    time.sleep(0.5)
    drain_fd(master, 0.2)
    os.write(master, b"\r")
    deadline = time.time() + 5
    raw = b""
    rc = None
    while time.time() < deadline:
        r, _, _ = select.select([master], [], [], 0.05)
        if r:
            try:
                c = os.read(master, 65536)
            except OSError:
                c = b""
            if c:
                raw += c
        d, st = os.waitpid(pid, os.WNOHANG)
        if d == pid:
            rc = os.WEXITSTATUS(st)
            break
    if rc is None:
        os.kill(pid, 9)
        os.waitpid(pid, 0)
    else:
        # drain whatever followed the exit
        try:
            while True:
                r, _, _ = select.select([master], [], [], 0.1)
                if not r:
                    break
                c = os.read(master, 65536)
                if not c:
                    break
                raw += c
        except OSError:
            pass
    os.close(master)
    return rc, raw


def main():
    old, new = sys.argv[1], sys.argv[2]
    c = corpora()
    ok = filter_parity(old, new, c)
    print("\n%-44s %-8s %-8s %s" % ("scenario", "old rc", "new rc", "same selection / same settled screen"))
    for entry in SCENARIOS:
        name, args, corpus, script = entry[0], entry[1], entry[2], entry[3]
        hold = entry[4] if len(entry) > 4 else False
        a = run(old, args, c[corpus], script, hold_eof=hold)
        r = run(new, args, c[corpus], script, hold_eof=hold)
        same = a[0] == r[0] and a[1] == r[1] and a[2] == r[2]
        ok = ok and same
        print("%-44s %-8s %-8s %s%s" % (name, a[0], r[0], "PASS" if same else "FAIL",
                                        "" if same else "  (selection %s, screen %s)" % (a[1] == r[1], a[2] == r[2])))
        if not same:
            print("     old: %r" % a[1][:120])
            print("     new: %r" % r[1][:120])
            for i, (x, y) in enumerate(zip(a[2], r[2])):
                if x != y:
                    print("     row %d old |%s| new |%s|" % (i, x, y))
    t_old = tty_stdin(old)
    t_new = tty_stdin(new)
    same = t_old[0] == t_new[0] and t_old[1].endswith(b"hello\r\n") == t_new[1].endswith(b"hello\r\n") and t_new[1].endswith(b"hello\r\n")
    ok = ok and same
    print("%-44s %-8s %-8s %s" % ("terminal-attached stdin (keyboard = data)", t_old[0], t_new[0], "PASS" if same else "FAIL"))
    print("\nPARITY %s" % ("OK" if ok else "FAILED"))
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
