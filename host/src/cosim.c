/* SPDX-License-Identifier: Apache-2.0 */
/*
 * The co-simulation link's transport (opentick/host/cosim.h,
 * docs/cosim-protocol.md): the peer as a child process on an AF_UNIX
 * SOCK_SEQPACKET socketpair. SEQPACKET keeps message boundaries, so one
 * send() is one message and one recv() reads it whole, and a peer that exits
 * closes its end, which the bench reads as end of file at once.
 */

#define _GNU_SOURCE /* SOCK_CLOEXEC, MSG_NOSIGNAL, environ */

#include <opentick/host/cosim.h>

#include <errno.h>
#include <fcntl.h>
#include <poll.h>
#include <signal.h>
#include <spawn.h>
#include <stdarg.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/socket.h>
#include <sys/wait.h>
#include <time.h>
#include <unistd.h>

extern char **environ;

OtkCosimTimeouts otk_cosim_default_timeouts(void) {
    const OtkCosimTimeouts t = { OTK_COSIM_DEFAULT_HANDSHAKE_MS, OTK_COSIM_DEFAULT_STEP_MS };
    return t;
}

static bool fail(OtkCosimLink *l, OtkCosimError e, const char *fmt, ...) {
    if (l->error != OTK_COSIM_OK) {
        return false; /* the first error is the one that counts */
    }
    l->error = e;
    int n = snprintf(l->message, sizeof(l->message), "co-simulation %s: ", otk_cosim_error_name(e));
    if (n < 0 || (size_t)n >= sizeof(l->message)) {
        return false;
    }
    va_list ap;
    va_start(ap, fmt);
    (void)vsnprintf(l->message + n, sizeof(l->message) - (size_t)n, fmt, ap);
    va_end(ap);
    return false;
}

static uint64_t now_ms(void) {
    struct timespec ts;
    (void)clock_gettime(CLOCK_MONOTONIC, &ts);
    return (uint64_t)ts.tv_sec * 1000U + (uint64_t)ts.tv_nsec / 1000000U;
}

/* The peer's exit, if it has exited: "exited with status 3", "was killed by signal 9". */
static void describe_exit(OtkCosimLink *l, char *out, size_t cap) {
    out[0] = '\0';
    if (l->pid <= 0) {
        return;
    }
    int status = 0;
    pid_t r = 0;
    for (int i = 0; i < 50; i++) { /* it closed its end: give it up to 50 ms to be reaped */
        r = waitpid(l->pid, &status, WNOHANG);
        if (r != 0) {
            break;
        }
        const struct timespec ms = { 0, 1000000L };
        (void)nanosleep(&ms, NULL);
    }
    if (r == l->pid) {
        l->pid = 0;
        if (WIFEXITED(status)) {
            (void)snprintf(out, cap, "; it exited with status %d", WEXITSTATUS(status));
        } else if (WIFSIGNALED(status)) {
            (void)snprintf(out, cap, "; it was killed by signal %d", WTERMSIG(status));
        }
    }
}

/* Waits up to timeout_ms for one message; its length, or 0 after fail(). */
static size_t receive(OtkCosimLink *l, uint32_t timeout_ms, const char *what) {
    const uint64_t deadline = now_ms() + timeout_ms;
    for (;;) {
        const uint64_t t = now_ms();
        const int left = t >= deadline ? 0 : (int)(deadline - t);
        struct pollfd p = { l->fd, POLLIN, 0 };
        const int r = poll(&p, 1, left);
        if (r < 0 && errno == EINTR) {
            continue;
        }
        if (r < 0) {
            fail(l, OTK_COSIM_E_SYSTEM, "poll: %s", strerror(errno));
            return 0U;
        }
        if (r == 0) {
            fail(l, OTK_COSIM_E_TIMEOUT, "no %s from the peer within %u ms (step %llu)", what, (unsigned)timeout_ms,
                 (unsigned long long)l->k);
            return 0U;
        }
        const ssize_t n = recv(l->fd, l->buf, sizeof(l->buf), MSG_TRUNC);
        if (n < 0 && errno == EINTR) {
            continue;
        }
        if (n < 0) {
            if (errno == ECONNRESET) {
                break;
            }
            fail(l, OTK_COSIM_E_SYSTEM, "recv: %s", strerror(errno));
            return 0U;
        }
        if (n == 0) {
            break;
        }
        if ((size_t)n > sizeof(l->buf)) {
            fail(l, OTK_COSIM_E_PROTOCOL, "the peer sent a message of %zd bytes, above the %zu a message may have",
                 n, sizeof(l->buf));
            return 0U;
        }
        return (size_t)n;
    }
    char how[64];
    describe_exit(l, how, sizeof(how));
    fail(l, OTK_COSIM_E_PEER_EXITED, "the peer closed the link while the bench waited for its %s (step %llu)%s", what,
         (unsigned long long)l->k, how);
    return 0U;
}

static bool transmit(OtkCosimLink *l, size_t len, const char *what) {
    for (;;) {
        const ssize_t n = send(l->fd, l->buf, len, MSG_NOSIGNAL);
        if (n == (ssize_t)len) {
            return true;
        }
        if (n < 0 && errno == EINTR) {
            continue;
        }
        if (n < 0 && (errno == EPIPE || errno == ECONNRESET)) {
            char how[64];
            describe_exit(l, how, sizeof(how));
            return fail(l, OTK_COSIM_E_PEER_EXITED, "the peer closed the link before the bench's %s (step %llu)%s",
                        what, (unsigned long long)l->k, how);
        }
        return fail(l, OTK_COSIM_E_SYSTEM, "send: %s", n < 0 ? strerror(errno) : "short write");
    }
}

/* Kills the peer's whole process group and reaps it. */
static void kill_peer(OtkCosimLink *l) {
    if (l->pid > 0) {
        (void)kill(-l->pid, SIGKILL);
        (void)waitpid(l->pid, NULL, 0);
        l->pid = 0;
    }
}

bool otk_cosim_spawn(OtkCosimLink *l, char *const argv[], const OtkCosimDecl *decl, const OtkCosimTimeouts *timeouts) {
    memset(l, 0, sizeof(*l));
    l->fd = -1;
    l->timeouts = timeouts != NULL ? *timeouts : otk_cosim_default_timeouts();
    if (argv == NULL || argv[0] == NULL) {
        return fail(l, OTK_COSIM_E_SYSTEM, "no peer program given");
    }
    if (!otk_cosim_decl_valid(decl)) {
        return fail(l, OTK_COSIM_E_VECTORS,
                    "the bench's declaration is not valid (step 0, a bad or repeated name, or more than %u values)",
                    OTK_COSIM_MAX_VECTORS);
    }
    l->n_to_peer = decl->n_to_peer;
    l->n_to_bench = decl->n_to_bench;
    uint8_t hello[OTK_COSIM_MSG_MAX];
    const size_t hello_len = otk_cosim_encode_decl(hello, sizeof(hello), OTK_COSIM_HELLO, decl);

    int sv[2];
    if (socketpair(AF_UNIX, SOCK_SEQPACKET, 0, sv) != 0) {
        return fail(l, OTK_COSIM_E_SYSTEM, "socketpair: %s", strerror(errno));
    }
    /* the bench's end must not leak into the peer, or its exit would not close the link */
    (void)fcntl(sv[0], F_SETFD, FD_CLOEXEC);
    l->fd = sv[0];

    /* the environment, with OTK_COSIM_FD set to the peer's end */
    size_t n_env = 0U;
    while (environ != NULL && environ[n_env] != NULL) {
        n_env++;
    }
    char **envp = calloc(n_env + 2U, sizeof(char *));
    char fd_var[32];
    (void)snprintf(fd_var, sizeof(fd_var), "%s=%d", OTK_COSIM_ENV_FD, sv[1]);
    if (envp == NULL) {
        close(sv[1]);
        return fail(l, OTK_COSIM_E_SYSTEM, "out of memory");
    }
    size_t at = 0U;
    for (size_t i = 0; i < n_env; i++) {
        if (strncmp(environ[i], OTK_COSIM_ENV_FD "=", sizeof(OTK_COSIM_ENV_FD)) != 0) {
            envp[at++] = environ[i];
        }
    }
    envp[at++] = fd_var;
    envp[at] = NULL;

    posix_spawnattr_t attr;
    (void)posix_spawnattr_init(&attr);
    (void)posix_spawnattr_setflags(&attr, POSIX_SPAWN_SETPGROUP);
    (void)posix_spawnattr_setpgroup(&attr, 0); /* its own group: a timeout kills the peer and its children */
    pid_t pid = 0;
    const int rc = posix_spawnp(&pid, argv[0], NULL, &attr, argv, envp);
    (void)posix_spawnattr_destroy(&attr);
    free(envp);
    close(sv[1]);
    if (rc != 0) {
        close(l->fd);
        l->fd = -1;
        return fail(l, OTK_COSIM_E_SYSTEM, "cannot start the peer '%s': %s", argv[0], strerror(rc));
    }
    l->pid = (int)pid;

    memcpy(l->buf, hello, hello_len);
    if (!transmit(l, hello_len, "HELLO")) {
        kill_peer(l);
        return false;
    }
    const size_t n = receive(l, l->timeouts.handshake_timeout_ms, "answer to the HELLO");
    if (n == 0U) {
        kill_peer(l);
        return false;
    }
    char why[OTK_COSIM_TEXT_MAX + 64U];
    const OtkCosimError e = otk_cosim_check_answer(l->buf, n, hello, hello_len, why, sizeof(why));
    if (e != OTK_COSIM_OK) {
        fail(l, e, "%s", why);
        kill_peer(l);
        return false;
    }
    return true;
}

bool otk_cosim_step(OtkCosimLink *l, const double *to_peer, double *to_bench) {
    if (l->error != OTK_COSIM_OK) {
        return false;
    }
    const size_t len = otk_cosim_encode_values(l->buf, sizeof(l->buf), OTK_COSIM_STEP, l->k, to_peer, l->n_to_peer);
    if (len == 0U) {
        return fail(l, OTK_COSIM_E_NONFINITE, "the bench's value to the peer at step %llu is not finite",
                    (unsigned long long)l->k);
    }
    if (!transmit(l, len, "STEP")) {
        return false;
    }
    const size_t n = receive(l, l->timeouts.step_timeout_ms, "REPLY");
    if (n == 0U) {
        return false;
    }
    const OtkCosimError e = otk_cosim_decode_values(l->buf, n, OTK_COSIM_REPLY, l->k, to_bench, l->n_to_bench);
    if (e == OTK_COSIM_E_NONFINITE) {
        return fail(l, e, "the peer's REPLY at step %llu holds a value that is not finite", (unsigned long long)l->k);
    }
    if (e != OTK_COSIM_OK) {
        return fail(l, e, "the peer's answer to STEP %llu is not a REPLY of %zu values for that step",
                    (unsigned long long)l->k, l->n_to_bench);
    }
    l->k++;
    return true;
}

int otk_cosim_close(OtkCosimLink *l) {
    int status = -1;
    if (l->fd >= 0) {
        if (l->error == OTK_COSIM_OK && l->pid > 0) {
            const size_t len = otk_cosim_encode_bye(l->buf, sizeof(l->buf), l->k);
            (void)send(l->fd, l->buf, len, MSG_NOSIGNAL);
            /* a well-behaved peer exits after BYE: up to 1 s for it */
            const uint64_t deadline = now_ms() + 1000U;
            while (now_ms() < deadline) {
                int st = 0;
                const pid_t r = waitpid(l->pid, &st, WNOHANG);
                if (r == l->pid) {
                    l->pid = 0;
                    status = WIFEXITED(st) ? WEXITSTATUS(st) : -1;
                    break;
                }
                const struct timespec ms = { 0, 1000000L };
                (void)nanosleep(&ms, NULL);
            }
        }
        close(l->fd);
        l->fd = -1;
    }
    kill_peer(l);
    return status;
}

OtkCosimError otk_cosim_error(const OtkCosimLink *l) {
    return l->error;
}

const char *otk_cosim_message(const OtkCosimLink *l) {
    return l->error == OTK_COSIM_OK ? "" : l->message;
}
