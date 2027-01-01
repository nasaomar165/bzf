/* bench launcher: makes the pty slave on fd 3 the controlling terminal of a
 * new session, wires fd 4 -> stdin and fd 3 -> stdout/stderr, then exec()s the
 * tool in place. Started with posix_spawn (vfork) by bench_vs_fzf.py, so the
 * tool's memory image begins with an exec and its peak RSS is its own.
 *
 *   launcher BINARY [ARG...]        (fds 3 = pty slave, 4 = stdin pipe)
 */
#define _XOPEN_SOURCE 700
#include <fcntl.h>
#include <stdio.h>
#include <stdlib.h>
#include <sys/ioctl.h>
#include <unistd.h>

int main(int argc, char **argv)
{
    if (argc < 2) {
        fprintf(stderr, "launcher: missing binary\n");
        return 126;
    }
    if (setsid() < 0) {
        perror("launcher: setsid");
        return 126;
    }
    if (ioctl(3, TIOCSCTTY, 0) < 0) {
        perror("launcher: TIOCSCTTY");
        return 126;
    }
    if (dup2(4, 0) < 0 || dup2(3, 1) < 0 || dup2(3, 2) < 0) {
        perror("launcher: dup2");
        return 126;
    }
    int fd;
    for (fd = 3; fd < 1024; fd++)
        close(fd);
    execv(argv[1], argv + 1);
    perror("launcher: execv");
    return 127;
}
