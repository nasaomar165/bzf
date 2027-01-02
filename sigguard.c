/* bzf: the SIGHUP/SIGTERM/SIGINT/SIGQUIT guard for the preview child.
 *
 * Without this, a signal kills bzf outright (the default disposition): the
 * terminal is restored by the runtime's exit cleanup, but the preview child
 * and its whole pipeline keep running in their own process group — orphans.
 *
 * The handler below is async-signal-safe: one sig_atomic_t read, one
 * kill(2), one sig_atomic_t write, errno saved and restored around the
 * call. It kills the preview child's process group at once (the group
 * leader's pid is its pgid: spawn_stdout_raw uses own_group) and records
 * the signal number; the main loop polls bzf_sig_take(), breaks out through
 * its normal cleanup path (terminal restore, child reap) and exits with
 * 128 + sig.
 *
 * bzf_sig_install respects an inherited SIG_IGN (nohup's SIGHUP, a shell
 * job control choice): that disposition stays — the user asked for the
 * signal to be ignored, so it is.
 *
 * bzf_sig_block()/bzf_sig_unblock() bracket the spawn + pgid store on the
 * spawning thread: a signal landing in that window would otherwise read a
 * stale pgid and orphan the fresh child. Blocked signals stay pending and
 * are delivered (handler runs) the moment the mask opens again. */
#include <errno.h>
#include <signal.h>
#include <string.h>

static volatile sig_atomic_t bzf_sig_pgid = 0;
static volatile sig_atomic_t bzf_sig_seen = 0;

static void bzf_sig_handler(int sig) {
    int saved = errno;
    int pgid = bzf_sig_pgid;
    if (pgid > 0) {
        kill(-pgid, SIGKILL);
    }
    bzf_sig_seen = sig;
    errno = saved;
}

static void bzf_sig_fill(sigset_t *set) {
    sigemptyset(set);
    sigaddset(set, SIGHUP);
    sigaddset(set, SIGINT);
    sigaddset(set, SIGQUIT);
    sigaddset(set, SIGTERM);
}

int bzf_sig_install(int sig) {
    struct sigaction old;
    memset(&old, 0, sizeof old);
    if (sigaction(sig, 0, &old) == 0 && old.sa_handler == SIG_IGN) {
        /* inherited ignore (nohup, job control): keep it */
        return 0;
    }
    struct sigaction sa;
    memset(&sa, 0, sizeof sa);
    sa.sa_handler = bzf_sig_handler;
    bzf_sig_fill(&sa.sa_mask); /* the four are masked while the handler runs */
    /* no SA_RESTART: an interrupted poll/read returns EINTR at once, so the
     * wait loops re-examine their deadlines instead of sleeping on */
    return sigaction(sig, &sa, 0);
}

int bzf_sig_restore(int sig) {
    struct sigaction sa;
    memset(&sa, 0, sizeof sa);
    sa.sa_handler = SIG_DFL;
    sigemptyset(&sa.sa_mask);
    return sigaction(sig, &sa, 0);
}

void bzf_sig_set_pgid(int pgid) {
    bzf_sig_pgid = pgid;
}

int bzf_sig_raise(int sig) {
    /* test support: deliver `sig` to this very process (the handler runs,
     * records it, and take() must answer it exactly once) */
    return raise(sig);
}

int bzf_sig_take(void) {
    /* read-and-clear in one atomic step: a signal landing between a plain
     * read and the store would be wiped by the store and swallowed */
    return __atomic_exchange_n(&bzf_sig_seen, 0, __ATOMIC_ACQ_REL);
}

void bzf_sig_block(void) {
    sigset_t set;
    bzf_sig_fill(&set);
    pthread_sigmask(SIG_BLOCK, &set, 0);
}

void bzf_sig_unblock(void) {
    sigset_t set;
    bzf_sig_fill(&set);
    pthread_sigmask(SIG_UNBLOCK, &set, 0);
}
