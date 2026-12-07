/* SPDX-License-Identifier: Apache-2.0 */
/*
 * otk-cosim-probe: measures the co-simulation link's round trip
 * (docs/cosim-protocol.md, "Measured round trip").
 *
 *     otk-cosim-probe [--n 20000] [--to-peer 16] [--to-bench 24] [--csv out.csv] -- <peer> [args...]
 *     otk-cosim-probe [--n ...] --c-peer
 *
 * The probe is the bench: it spawns the peer, does the handshake with value
 * names x0.. and y0.. (as the reference echo peer, tools/cosim/otk_cosim.py,
 * declares them by default from counts), then times each otk_cosim_step(),
 * from the STEP's send to the REPLY's decode, on CLOCK_MONOTONIC. The first
 * 100 exchanges warm up and are not counted. --c-peer runs this program
 * itself as an echo peer written in C, for the transport's own floor.
 *
 * Prints one line: n, p50, p90, p99, max and mean in microseconds. --csv
 * writes every counted exchange's nanoseconds, one per line.
 */

#define _POSIX_C_SOURCE 200809L

#include <errno.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/socket.h>
#include <time.h>

#include <opentick/cosim.h>
#include <opentick/host/cosim.h>

#define WARMUP 100U
#define STEP_NS 10000000U

static uint64_t now_ns(void) {
    struct timespec ts;
    (void)clock_gettime(CLOCK_MONOTONIC, &ts);
    return (uint64_t)ts.tv_sec * 1000000000U + (uint64_t)ts.tv_nsec;
}

static int cmp_u64(const void *a, const void *b) {
    const uint64_t x = *(const uint64_t *)a, y = *(const uint64_t *)b;
    return (x > y) - (x < y);
}

static char g_names[2][OTK_COSIM_MAX_VECTORS][8];
static const char *g_name_ptr[2][OTK_COSIM_MAX_VECTORS];

static void make_names(size_t n_peer, size_t n_bench) {
    for (size_t i = 0; i < OTK_COSIM_MAX_VECTORS; i++) {
        (void)snprintf(g_names[0][i], sizeof(g_names[0][i]), "x%zu", i);
        (void)snprintf(g_names[1][i], sizeof(g_names[1][i]), "y%zu", i);
        g_name_ptr[0][i] = g_names[0][i];
        g_name_ptr[1][i] = g_names[1][i];
    }
    (void)n_peer;
    (void)n_bench;
}

/* The echo peer in C (--serve): accepts any HELLO, answers value i = in[i mod n] + i + k. */
static int serve(void) {
    const char *fd_s = getenv(OTK_COSIM_ENV_FD);
    if (fd_s == NULL) {
        fprintf(stderr, "otk-cosim-probe --serve: %s is not set\n", OTK_COSIM_ENV_FD);
        return 2;
    }
    const int fd = atoi(fd_s);
    static uint8_t buf[OTK_COSIM_MSG_MAX];
    ssize_t n = recv(fd, buf, sizeof(buf), 0);
    if (n < 20) {
        return 3;
    }
    buf[5] = OTK_COSIM_ACCEPT; /* the same declaration back */
    const size_t n_in = (size_t)(buf[16] | (buf[17] << 8)), n_out = (size_t)(buf[18] | (buf[19] << 8));
    if (send(fd, buf, (size_t)n, 0) != n) {
        return 3;
    }
    double in[OTK_COSIM_MAX_VECTORS], out[OTK_COSIM_MAX_VECTORS];
    for (uint64_t k = 0;; k++) {
        n = recv(fd, buf, sizeof(buf), 0);
        if (n <= 0) {
            return 3;
        }
        if (buf[5] == OTK_COSIM_BYE) {
            return 0;
        }
        if (otk_cosim_decode_values(buf, (size_t)n, OTK_COSIM_STEP, k, in, n_in) != OTK_COSIM_OK) {
            return 3;
        }
        for (size_t i = 0; i < n_out; i++) {
            out[i] = (n_in > 0U ? in[i % n_in] : 0.0) + (double)i + (double)k;
        }
        const size_t len = otk_cosim_encode_values(buf, sizeof(buf), OTK_COSIM_REPLY, k, out, n_out);
        if (send(fd, buf, len, 0) != (ssize_t)len) {
            return 3;
        }
    }
}

static void usage(void) {
    fprintf(stderr, "usage: otk-cosim-probe [--n <exchanges>] [--to-peer <count>] [--to-bench <count>] [--csv <out>]\n"
                    "                       (-- <peer> [args...] | --c-peer)\n");
}

static bool parse_count(const char *s, unsigned long max, unsigned long *out) {
    char *end = NULL;
    errno = 0;
    const unsigned long v = strtoul(s, &end, 10);
    if (s[0] < '0' || s[0] > '9' || *end != '\0' || errno != 0 || v > max) {
        return false;
    }
    *out = v;
    return true;
}

int main(int argc, char **argv) {
    unsigned long n = 20000UL, n_peer = 16UL, n_bench = 24UL;
    const char *csv = NULL;
    char **peer_argv = NULL;
    char *self_argv[3] = { argv[0], (char *)"--serve", NULL };
    for (int i = 1; i < argc; i++) {
        if (strcmp(argv[i], "--serve") == 0) {
            return serve();
        } else if (strcmp(argv[i], "--n") == 0 && i + 1 < argc) {
            if (!parse_count(argv[++i], 100000000UL, &n) || n == 0UL) {
                usage();
                return 2;
            }
        } else if (strcmp(argv[i], "--to-peer") == 0 && i + 1 < argc) {
            if (!parse_count(argv[++i], OTK_COSIM_MAX_VECTORS, &n_peer)) {
                usage();
                return 2;
            }
        } else if (strcmp(argv[i], "--to-bench") == 0 && i + 1 < argc) {
            if (!parse_count(argv[++i], OTK_COSIM_MAX_VECTORS, &n_bench)) {
                usage();
                return 2;
            }
        } else if (strcmp(argv[i], "--csv") == 0 && i + 1 < argc) {
            csv = argv[++i];
        } else if (strcmp(argv[i], "--c-peer") == 0) {
            peer_argv = self_argv;
        } else if (strcmp(argv[i], "--") == 0 && i + 1 < argc) {
            peer_argv = &argv[i + 1];
            break;
        } else {
            usage();
            return 2;
        }
    }
    if (peer_argv == NULL) {
        usage();
        return 2;
    }
    make_names(n_peer, n_bench);
    const OtkCosimDecl decl = { STEP_NS, n_peer, g_name_ptr[0], n_bench, g_name_ptr[1] };
    static OtkCosimLink link;
    if (!otk_cosim_spawn(&link, peer_argv, &decl, NULL)) {
        fprintf(stderr, "otk-cosim-probe: %s\n", otk_cosim_message(&link));
        return 1;
    }
    uint64_t *lat = calloc(n, sizeof(uint64_t));
    if (lat == NULL) {
        otk_cosim_close(&link);
        return 1;
    }
    double in[OTK_COSIM_MAX_VECTORS], out[OTK_COSIM_MAX_VECTORS];
    for (size_t i = 0; i < OTK_COSIM_MAX_VECTORS; i++) {
        in[i] = 1.0 + (double)i;
    }
    for (unsigned long k = 0; k < n + WARMUP; k++) {
        const uint64_t t0 = now_ns();
        if (!otk_cosim_step(&link, in, out)) {
            fprintf(stderr, "otk-cosim-probe: %s\n", otk_cosim_message(&link));
            free(lat);
            otk_cosim_close(&link);
            return 1;
        }
        const uint64_t t1 = now_ns();
        /* the echo's answer is known: check it, so the probe measures a working link */
        if (n_bench > 0UL && out[0] != (n_peer > 0UL ? in[0] : 0.0) + (double)k) {
            fprintf(stderr, "otk-cosim-probe: step %lu: the peer answered %.17g, not the echo\n", k, out[0]);
            free(lat);
            otk_cosim_close(&link);
            return 1;
        }
        if (k >= WARMUP) {
            lat[k - WARMUP] = t1 - t0;
        }
    }
    const int status = otk_cosim_close(&link);
    if (csv != NULL) {
        FILE *f = fopen(csv, "w");
        if (f == NULL) {
            perror("otk-cosim-probe: --csv");
            free(lat);
            return 1;
        }
        fprintf(f, "round_trip_ns\n");
        for (unsigned long i = 0; i < n; i++) {
            fprintf(f, "%llu\n", (unsigned long long)lat[i]);
        }
        fclose(f);
    }
    double sum = 0.0;
    for (unsigned long i = 0; i < n; i++) {
        sum += (double)lat[i];
    }
    qsort(lat, n, sizeof(uint64_t), cmp_u64);
    const unsigned long i50 = n / 2UL, i90 = (unsigned long)((double)n * 0.90), i99 = (unsigned long)((double)n * 0.99);
    printf("otk-cosim-probe: %lu exchanges (%lu values to the peer, %lu back): round trip us p50 %.1f p90 %.1f "
           "p99 %.1f max %.1f mean %.1f; peer exit %d\n",
           n, n_peer, n_bench, (double)lat[i50] / 1e3, (double)lat[i90 < n ? i90 : n - 1UL] / 1e3,
           (double)lat[i99 < n ? i99 : n - 1UL] / 1e3, (double)lat[n - 1UL] / 1e3, sum / (double)n / 1e3, status);
    free(lat);
    return status == 0 ? 0 : 1;
}
