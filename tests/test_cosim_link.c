/* SPDX-License-Identifier: Apache-2.0 */
/*
 * The co-simulation link against real peer processes (opentick/host/cosim.h):
 * open-tick's reference peer in Python, tools/cosim/otk_cosim.py, run as its
 * echo program, made to misbehave on purpose. ROADMAP v0.6, criteria 1 and 3:
 * a mismatched version or set of values is refused at the handshake, by the
 * peer and by the bench; a peer that stops answering and a peer that exits
 * each fail the run with a named error within 1 s.
 *
 * Usage: test_cosim_link <python3> <tools/cosim/otk_cosim.py>
 */

#define _POSIX_C_SOURCE 200809L

#include <math.h>
#include <stdio.h>
#include <string.h>
#include <time.h>

#include <opentick/host/cosim.h>

#include "check.h"

static const char *g_python;
static const char *g_peer;

static const char *const TO_PEER[] = { "x0", "x1" };
static const char *const TO_BENCH[] = { "y0", "y1", "y2" };
static const OtkCosimDecl DECL = { 10000000U, 2U, TO_PEER, 3U, TO_BENCH };

static double now_ms(void) {
    struct timespec ts;
    (void)clock_gettime(CLOCK_MONOTONIC, &ts);
    return (double)ts.tv_sec * 1e3 + (double)ts.tv_nsec / 1e6;
}

/* Spawns the echo peer with up to six extra arguments (NULL-terminated). */
static bool spawn_echo(OtkCosimLink *l, const OtkCosimTimeouts *t, const char *a0, const char *a1, const char *a2,
                       const char *a3) {
    char *argv[12];
    int n = 0;
    argv[n++] = (char *)g_python;
    argv[n++] = (char *)"-I";
    argv[n++] = (char *)g_peer;
    argv[n++] = (char *)"--to-peer";
    argv[n++] = (char *)"2";
    argv[n++] = (char *)"--to-bench";
    argv[n++] = (char *)"3";
    const char *extra[4] = { a0, a1, a2, a3 };
    for (int i = 0; i < 4 && extra[i] != NULL; i++) {
        argv[n++] = (char *)extra[i];
    }
    argv[n] = NULL;
    return otk_cosim_spawn(l, argv, &DECL, t);
}

/* Steps until the link fails or @p max steps pass; the number of good steps. */
static unsigned run_steps(OtkCosimLink *l, unsigned max, double *fail_ms) {
    double in[2], out[3];
    for (unsigned k = 0; k < max; k++) {
        in[0] = 0.5 * (double)k;
        in[1] = -1.0;
        const double t0 = now_ms();
        if (!otk_cosim_step(l, in, out)) {
            *fail_ms = now_ms() - t0;
            return k;
        }
        /* the echo: y_i = x_(i mod 2) + i + k */
        CHECK(out[0] == in[0] + (double)k);
        CHECK(out[1] == in[1] + 1.0 + (double)k);
        CHECK(out[2] == in[0] + 2.0 + (double)k);
    }
    return max;
}

static void test_a_clean_run(void) {
    static OtkCosimLink l;
    CHECK(spawn_echo(&l, NULL, NULL, NULL, NULL, NULL));
    double fail_ms = 0.0;
    CHECK(run_steps(&l, 500U, &fail_ms) == 500U);
    CHECK(l.k == 500U);
    CHECK(otk_cosim_error(&l) == OTK_COSIM_OK);
    CHECK(strcmp(otk_cosim_message(&l), "") == 0);
    CHECK(otk_cosim_close(&l) == 0); /* BYE: the peer exits 0 */
    CHECK(otk_cosim_close(&l) == -1); /* twice is harmless */
}

/* One handshake that must fail with @p want, and whose message names it. */
static void refused(const char *what, OtkCosimError want, const char *a0, const char *a1, const char *a2) {
    static OtkCosimLink l;
    const bool ok = spawn_echo(&l, NULL, a0, a1, a2, NULL);
    CHECK(!ok);
    CHECK(otk_cosim_error(&l) == want);
    char prefix[64];
    (void)snprintf(prefix, sizeof(prefix), "co-simulation %s:", otk_cosim_error_name(want));
    CHECK(strncmp(otk_cosim_message(&l), prefix, strlen(prefix)) == 0);
    printf("  %s: %s\n", what, otk_cosim_message(&l));
    CHECK(l.pid == 0); /* the peer was stopped */
    otk_cosim_close(&l);
}

static void test_mismatches_are_refused_at_the_handshake(void) {
    /* refused by the peer, which checks the HELLO against its own declaration */
    refused("version, by the peer", OTK_COSIM_E_VERSION, "--version", "2", NULL);
    refused("step, by the peer", OTK_COSIM_E_STEP, "--step-ns", "20000000", NULL);
    refused("vectors, by the peer (a count)", OTK_COSIM_E_VECTORS, "--to-bench", "2", NULL);
    refused("vectors, by the peer (a name)", OTK_COSIM_E_VECTORS, "--to-peer", "x0,x2", NULL);
    refused("vectors, by the peer (the order)", OTK_COSIM_E_VECTORS, "--to-bench", "y0,y2,y1", NULL);
    /* refused by the bench, from a peer that accepts anything and declares its own */
    refused("step, by the bench", OTK_COSIM_E_STEP, "--no-check", "--step-ns", "20000000");
    refused("vectors, by the bench (a count)", OTK_COSIM_E_VECTORS, "--no-check", "--to-bench", "2");
    refused("vectors, by the bench (the order)", OTK_COSIM_E_VECTORS, "--no-check", "--to-peer", "x1,x0");
}

static void test_a_silent_peer_fails_within_1_s(void) {
    static OtkCosimLink l;
    CHECK(spawn_echo(&l, NULL, "--hang-at", "5", NULL, NULL));
    double fail_ms = 0.0;
    CHECK(run_steps(&l, 50U, &fail_ms) == 5U);
    CHECK(otk_cosim_error(&l) == OTK_COSIM_E_TIMEOUT);
    printf("  timeout after %.0f ms: %s\n", fail_ms, otk_cosim_message(&l));
    CHECK(fail_ms >= (double)OTK_COSIM_DEFAULT_STEP_MS - 1.0);
    CHECK(fail_ms < 1000.0);
    CHECK(!otk_cosim_step(&l, (const double[2]){ 0.0, 0.0 }, (double[3]){ 0.0 })); /* sticky */
    const double t0 = now_ms();
    CHECK(otk_cosim_close(&l) == -1); /* killed, at once: it would never read the BYE */
    CHECK(now_ms() - t0 < 200.0);
    CHECK(l.pid == 0);
}

static void test_a_peer_that_exits_fails_within_1_s(void) {
    static OtkCosimLink l;
    CHECK(spawn_echo(&l, NULL, "--exit-at", "7", NULL, NULL));
    double fail_ms = 0.0;
    CHECK(run_steps(&l, 50U, &fail_ms) == 7U);
    CHECK(otk_cosim_error(&l) == OTK_COSIM_E_PEER_EXITED);
    printf("  exit after %.1f ms: %s\n", fail_ms, otk_cosim_message(&l));
    CHECK(fail_ms < 1000.0);
    CHECK(strstr(otk_cosim_message(&l), "status 1") != NULL);
    otk_cosim_close(&l);
}

static void test_a_peer_that_never_answers_the_hello(void) {
    static OtkCosimLink l;
    const OtkCosimTimeouts t = { 300U, 500U };
    char *argv[] = { (char *)g_python, (char *)"-I", (char *)"-c", (char *)"import time; time.sleep(30)", NULL };
    const double t0 = now_ms();
    CHECK(!otk_cosim_spawn(&l, argv, &DECL, &t));
    CHECK(otk_cosim_error(&l) == OTK_COSIM_E_TIMEOUT);
    CHECK(now_ms() - t0 < 1000.0);
    printf("  %s\n", otk_cosim_message(&l));
    otk_cosim_close(&l);
}

static void test_a_peer_that_exits_before_the_hello(void) {
    static OtkCosimLink l;
    char *argv[] = { (char *)g_python, (char *)"-I", (char *)"-c", (char *)"raise SystemExit(4)", NULL };
    CHECK(!otk_cosim_spawn(&l, argv, &DECL, NULL));
    CHECK(otk_cosim_error(&l) == OTK_COSIM_E_PEER_EXITED);
    printf("  %s\n", otk_cosim_message(&l));
    otk_cosim_close(&l);
}

static void test_a_program_that_does_not_exist(void) {
    static OtkCosimLink l;
    char *argv[] = { (char *)"otk-no-such-peer-program", NULL };
    CHECK(!otk_cosim_spawn(&l, argv, &DECL, NULL));
    CHECK(otk_cosim_error(&l) == OTK_COSIM_E_SYSTEM);
    printf("  %s\n", otk_cosim_message(&l));
    otk_cosim_close(&l);
}

static void test_bad_replies(void) {
    static OtkCosimLink l;
    double fail_ms = 0.0;
    CHECK(spawn_echo(&l, NULL, "--nan-at", "3", NULL, NULL));
    CHECK(run_steps(&l, 50U, &fail_ms) == 3U);
    CHECK(otk_cosim_error(&l) == OTK_COSIM_E_NONFINITE);
    printf("  %s\n", otk_cosim_message(&l));
    otk_cosim_close(&l);

    CHECK(spawn_echo(&l, NULL, "--wrong-k-at", "4", NULL, NULL));
    CHECK(run_steps(&l, 50U, &fail_ms) == 4U);
    CHECK(otk_cosim_error(&l) == OTK_COSIM_E_PROTOCOL);
    printf("  %s\n", otk_cosim_message(&l));
    otk_cosim_close(&l);

    /* the bench refuses to send what is not finite */
    CHECK(spawn_echo(&l, NULL, NULL, NULL, NULL, NULL));
    double out[3];
    const double in[2] = { 1.0, INFINITY };
    CHECK(!otk_cosim_step(&l, in, out));
    CHECK(otk_cosim_error(&l) == OTK_COSIM_E_NONFINITE);
    otk_cosim_close(&l);
}

static void test_an_invalid_declaration(void) {
    static OtkCosimLink l;
    static const char *const BAD[] = { "Omega" };
    const OtkCosimDecl d = { 10000000U, 1U, BAD, 0U, NULL };
    char *argv[] = { (char *)"true", NULL };
    CHECK(!otk_cosim_spawn(&l, argv, &d, NULL));
    CHECK(otk_cosim_error(&l) == OTK_COSIM_E_VECTORS);
    CHECK(l.pid == 0); /* refused before anything was started */
    otk_cosim_close(&l);
}

int main(int argc, char **argv) {
    if (argc != 3) {
        fprintf(stderr, "usage: test_cosim_link <python3> <tools/cosim/otk_cosim.py>\n");
        return 2;
    }
    g_python = argv[1];
    g_peer = argv[2];
    RUN_TEST(test_a_clean_run);
    RUN_TEST(test_mismatches_are_refused_at_the_handshake);
    RUN_TEST(test_a_silent_peer_fails_within_1_s);
    RUN_TEST(test_a_peer_that_exits_fails_within_1_s);
    RUN_TEST(test_a_peer_that_never_answers_the_hello);
    RUN_TEST(test_a_peer_that_exits_before_the_hello);
    RUN_TEST(test_a_program_that_does_not_exist);
    RUN_TEST(test_bad_replies);
    RUN_TEST(test_an_invalid_declaration);
    return check_report();
}
