/* SPDX-License-Identifier: Apache-2.0 */
/*
 * The co-simulation codec (opentick/cosim.h, docs/cosim-protocol.md): the
 * bytes of each message against tests/data/cosim/vectors.txt, which the
 * Python peer's tests read too, and every refusal the handshake can give.
 *
 * Usage: test_cosim <tests/data/cosim/vectors.txt>
 */

#include <float.h>
#include <math.h>
#include <stdio.h>
#include <string.h>

#include <opentick/cosim.h>

#include "check.h"

static const char *const TO_PEER[] = { "omega_rad_s" };
static const char *const TO_BENCH[] = { "load_nm", "load_wheel_rpm" };
static const OtkCosimDecl DECL = { 10000000U, 1U, TO_PEER, 2U, TO_BENCH };

static const char *g_vectors_path;

/* The bytes named @p name in the vectors file; their count, or 0. */
static size_t vector(const char *name, uint8_t *out, size_t cap) {
    FILE *f = fopen(g_vectors_path, "r");
    if (f == NULL) {
        return 0U;
    }
    char line[2048];
    size_t n = 0U;
    while (fgets(line, sizeof(line), f) != NULL) {
        const size_t len = strlen(name);
        if (line[0] == '#' || strncmp(line, name, len) != 0 || line[len] != ' ') {
            continue;
        }
        const char *p = line + len + 1;
        while (p[0] != '\0' && p[0] != '\n' && n < cap) {
            unsigned byte = 0U;
            if (sscanf(p, "%2x", &byte) != 1) {
                break;
            }
            out[n++] = (uint8_t)byte;
            p += 2;
        }
        break;
    }
    fclose(f);
    return n;
}

static void same_bytes(const char *name, const uint8_t *got, size_t got_len) {
    uint8_t want[OTK_COSIM_MSG_MAX];
    const size_t want_len = vector(name, want, sizeof(want));
    CHECK(want_len > 0U);
    CHECK(got_len == want_len);
    CHECK(want_len > 0U && got_len == want_len && memcmp(got, want, want_len) == 0);
}

static void test_bytes_match_the_vectors(void) {
    uint8_t buf[OTK_COSIM_MSG_MAX];
    same_bytes("hello", buf, otk_cosim_encode_decl(buf, sizeof(buf), OTK_COSIM_HELLO, &DECL));
    same_bytes("accept", buf, otk_cosim_encode_decl(buf, sizeof(buf), OTK_COSIM_ACCEPT, &DECL));
    const double omega = 157.07963267948966;
    same_bytes("step", buf, otk_cosim_encode_values(buf, sizeof(buf), OTK_COSIM_STEP, 3U, &omega, 1U));
    const double reply[2] = { 0.1, 1500.0 };
    same_bytes("reply", buf, otk_cosim_encode_values(buf, sizeof(buf), OTK_COSIM_REPLY, 3U, reply, 2U));
    same_bytes("bye", buf, otk_cosim_encode_bye(buf, sizeof(buf), 500U));
}

static void test_names(void) {
    CHECK(otk_cosim_name_valid("omega_rad_s"));
    CHECK(otk_cosim_name_valid("crane.hook_t"));
    CHECK(otk_cosim_name_valid("x0"));
    CHECK(!otk_cosim_name_valid(""));
    CHECK(!otk_cosim_name_valid("0x"));
    CHECK(!otk_cosim_name_valid("_x"));
    CHECK(!otk_cosim_name_valid("Omega"));
    CHECK(!otk_cosim_name_valid("a b"));
    CHECK(!otk_cosim_name_valid("a-b"));
    CHECK(!otk_cosim_name_valid(NULL));
    char longest[OTK_COSIM_NAME_MAX + 2U];
    memset(longest, 'a', sizeof(longest));
    longest[OTK_COSIM_NAME_MAX] = '\0';
    CHECK(otk_cosim_name_valid(longest));
    longest[OTK_COSIM_NAME_MAX] = 'a';
    longest[OTK_COSIM_NAME_MAX + 1U] = '\0';
    CHECK(!otk_cosim_name_valid(longest));
}

static void test_declarations(void) {
    CHECK(otk_cosim_decl_valid(&DECL));
    OtkCosimDecl d = DECL;
    d.step_ns = 0U;
    CHECK(!otk_cosim_decl_valid(&d));
    static const char *const TWICE[] = { "a", "b", "a" };
    d = DECL;
    d.to_bench = TWICE;
    d.n_to_bench = 3U;
    CHECK(!otk_cosim_decl_valid(&d));
    /* the same name in both directions is fine: they are different values */
    static const char *const SAME[] = { "omega_rad_s" };
    d = DECL;
    d.to_bench = SAME;
    d.n_to_bench = 1U;
    CHECK(otk_cosim_decl_valid(&d));
    /* none in a direction is fine too */
    d = DECL;
    d.n_to_peer = 0U;
    d.to_peer = NULL;
    CHECK(otk_cosim_decl_valid(&d));
    /* 64 values is the limit; 65 is refused */
    static char names[65][8];
    static const char *ptr[65];
    for (int i = 0; i < 65; i++) {
        (void)snprintf(names[i], sizeof(names[i]), "v%d", i);
        ptr[i] = names[i];
    }
    d = DECL;
    d.to_peer = ptr;
    d.n_to_peer = 64U;
    CHECK(otk_cosim_decl_valid(&d));
    uint8_t buf[OTK_COSIM_MSG_MAX];
    CHECK(otk_cosim_encode_decl(buf, sizeof(buf), OTK_COSIM_HELLO, &d) > 0U);
    d.n_to_peer = 65U;
    CHECK(!otk_cosim_decl_valid(&d));
    CHECK(otk_cosim_encode_decl(buf, sizeof(buf), OTK_COSIM_HELLO, &d) == 0U);
    /* a HELLO with every name at its longest fits OTK_COSIM_MSG_MAX */
    static char longest[2][64][64];
    static const char *lp[2][64];
    for (int s = 0; s < 2; s++) {
        for (int i = 0; i < 64; i++) {
            memset(longest[s][i], 'a', 63);
            longest[s][i][0] = (char)('a' + s);
            longest[s][i][61] = (char)('a' + i / 26);
            longest[s][i][62] = (char)('a' + i % 26);
            longest[s][i][63] = '\0';
            lp[s][i] = longest[s][i];
        }
    }
    const OtkCosimDecl big = { 1U, 64U, lp[0], 64U, lp[1] };
    CHECK(otk_cosim_decl_valid(&big));
    CHECK(otk_cosim_encode_decl(buf, sizeof(buf), OTK_COSIM_HELLO, &big) == OTK_COSIM_MSG_MAX);
    CHECK(otk_cosim_encode_decl(buf, OTK_COSIM_MSG_MAX - 1U, OTK_COSIM_HELLO, &big) == 0U);
    /* only HELLO and ACCEPT carry a declaration */
    CHECK(otk_cosim_encode_decl(buf, sizeof(buf), OTK_COSIM_STEP, &DECL) == 0U);
}

/* The bench's check of each answer the handshake can get. */
static void test_handshake_answers(void) {
    uint8_t hello[OTK_COSIM_MSG_MAX], ans[OTK_COSIM_MSG_MAX];
    char why[256];
    const size_t hl = otk_cosim_encode_decl(hello, sizeof(hello), OTK_COSIM_HELLO, &DECL);

    size_t al = otk_cosim_encode_decl(ans, sizeof(ans), OTK_COSIM_ACCEPT, &DECL);
    CHECK(otk_cosim_check_answer(ans, al, hello, hl, why, sizeof(why)) == OTK_COSIM_OK);

    /* an ACCEPT that differs, found by the bench itself */
    OtkCosimDecl d = DECL;
    d.step_ns = 20000000U;
    al = otk_cosim_encode_decl(ans, sizeof(ans), OTK_COSIM_ACCEPT, &d);
    CHECK(otk_cosim_check_answer(ans, al, hello, hl, why, sizeof(why)) == OTK_COSIM_E_STEP);
    CHECK(strstr(why, "20000000") != NULL);
    static const char *const SWAPPED[] = { "load_wheel_rpm", "load_nm" };
    d = DECL;
    d.to_bench = SWAPPED;
    al = otk_cosim_encode_decl(ans, sizeof(ans), OTK_COSIM_ACCEPT, &d);
    CHECK(otk_cosim_check_answer(ans, al, hello, hl, why, sizeof(why)) == OTK_COSIM_E_VECTORS);
    d = DECL;
    d.n_to_bench = 1U;
    al = otk_cosim_encode_decl(ans, sizeof(ans), OTK_COSIM_ACCEPT, &d);
    CHECK(otk_cosim_check_answer(ans, al, hello, hl, why, sizeof(why)) == OTK_COSIM_E_VECTORS);
    /* the same names, but moved from one direction to the other */
    static const char *const ALL[] = { "omega_rad_s", "load_nm" };
    static const char *const REST[] = { "load_wheel_rpm" };
    const OtkCosimDecl moved = { 10000000U, 2U, ALL, 1U, REST };
    al = otk_cosim_encode_decl(ans, sizeof(ans), OTK_COSIM_ACCEPT, &moved);
    CHECK(al == hl);
    CHECK(otk_cosim_check_answer(ans, al, hello, hl, why, sizeof(why)) == OTK_COSIM_E_VECTORS);

    /* another version in the header */
    al = otk_cosim_encode_decl(ans, sizeof(ans), OTK_COSIM_ACCEPT, &DECL);
    ans[4] = 2U;
    CHECK(otk_cosim_check_answer(ans, al, hello, hl, why, sizeof(why)) == OTK_COSIM_E_VERSION);
    CHECK(strstr(why, "version 2") != NULL);

    /* REFUSE, by reason; the vectors file's refusal among them */
    al = vector("refuse_vectors", ans, sizeof(ans));
    CHECK(al > 0U);
    CHECK(otk_cosim_check_answer(ans, al, hello, hl, why, sizeof(why)) == OTK_COSIM_E_VECTORS);
    CHECK(strstr(why, "no load_wheel_rpm") != NULL);
    const OtkCosimError by_reason[] = { OTK_COSIM_E_REFUSED, OTK_COSIM_E_VERSION, OTK_COSIM_E_STEP,
                                        OTK_COSIM_E_VECTORS, OTK_COSIM_E_REFUSED, OTK_COSIM_E_REFUSED };
    for (unsigned reason = 0U; reason < 6U; reason++) {
        ans[8] = (uint8_t)reason;
        CHECK(otk_cosim_check_answer(ans, al, hello, hl, why, sizeof(why)) == by_reason[reason]);
    }
    ans[10] = (uint8_t)(ans[10] + 1U); /* a text length past the end */
    CHECK(otk_cosim_check_answer(ans, al, hello, hl, why, sizeof(why)) == OTK_COSIM_E_PROTOCOL);

    /* not an answer at all */
    CHECK(otk_cosim_check_answer(hello, hl, hello, hl, why, sizeof(why)) == OTK_COSIM_E_PROTOCOL);
    const double v = 1.0;
    al = otk_cosim_encode_values(ans, sizeof(ans), OTK_COSIM_REPLY, 0U, &v, 1U);
    CHECK(otk_cosim_check_answer(ans, al, hello, hl, why, sizeof(why)) == OTK_COSIM_E_PROTOCOL);
    al = otk_cosim_encode_decl(ans, sizeof(ans), OTK_COSIM_ACCEPT, &DECL);
    ans[0] = 'X';
    CHECK(otk_cosim_check_answer(ans, al, hello, hl, why, sizeof(why)) == OTK_COSIM_E_PROTOCOL);
    CHECK(otk_cosim_check_answer(ans, 3U, hello, hl, why, sizeof(why)) == OTK_COSIM_E_PROTOCOL);
}

static void test_values_cross_bit_for_bit(void) {
    const double in[6] = { -0.0, DBL_MIN / 4.0, DBL_MAX, -1.0 / 3.0, 0.1, 1e-300 };
    double out[6];
    uint8_t buf[OTK_COSIM_MSG_MAX];
    const size_t len = otk_cosim_encode_values(buf, sizeof(buf), OTK_COSIM_REPLY, 123456789012U, in, 6U);
    CHECK(len == 8U + 8U + 48U);
    CHECK(otk_cosim_decode_values(buf, len, OTK_COSIM_REPLY, 123456789012U, out, 6U) == OTK_COSIM_OK);
    CHECK(memcmp(in, out, sizeof(in)) == 0);
    CHECK(signbit(out[0]));

    /* each way a REPLY can be wrong */
    CHECK(otk_cosim_decode_values(buf, len, OTK_COSIM_REPLY, 123456789013U, out, 6U) == OTK_COSIM_E_PROTOCOL);
    CHECK(otk_cosim_decode_values(buf, len, OTK_COSIM_REPLY, 123456789012U, out, 5U) == OTK_COSIM_E_PROTOCOL);
    CHECK(otk_cosim_decode_values(buf, len, OTK_COSIM_STEP, 123456789012U, out, 6U) == OTK_COSIM_E_PROTOCOL);
    CHECK(otk_cosim_decode_values(buf, len - 1U, OTK_COSIM_REPLY, 123456789012U, out, 6U) == OTK_COSIM_E_PROTOCOL);
    buf[4] = 2U;
    CHECK(otk_cosim_decode_values(buf, len, OTK_COSIM_REPLY, 123456789012U, out, 6U) == OTK_COSIM_E_PROTOCOL);
    buf[4] = 1U;
    const uint8_t nan_bits[8] = { 0, 0, 0, 0, 0, 0, 0xF8, 0x7F };
    memcpy(buf + 16 + 8 * 2, nan_bits, 8);
    CHECK(otk_cosim_decode_values(buf, len, OTK_COSIM_REPLY, 123456789012U, out, 6U) == OTK_COSIM_E_NONFINITE);
    const uint8_t inf_bits[8] = { 0, 0, 0, 0, 0, 0, 0xF0, 0x7F };
    memcpy(buf + 16 + 8 * 2, inf_bits, 8);
    CHECK(otk_cosim_decode_values(buf, len, OTK_COSIM_REPLY, 123456789012U, out, 6U) == OTK_COSIM_E_NONFINITE);

    /* the encoder refuses what it must not send */
    const double bad[2] = { 1.0, NAN };
    CHECK(otk_cosim_encode_values(buf, sizeof(buf), OTK_COSIM_STEP, 0U, bad, 2U) == 0U);
    const double inf[1] = { -INFINITY };
    CHECK(otk_cosim_encode_values(buf, sizeof(buf), OTK_COSIM_STEP, 0U, inf, 1U) == 0U);
    CHECK(otk_cosim_encode_values(buf, sizeof(buf), OTK_COSIM_HELLO, 0U, in, 1U) == 0U);
    CHECK(otk_cosim_encode_values(buf, 23U, OTK_COSIM_STEP, 0U, in, 1U) == 0U);
    CHECK(otk_cosim_encode_values(buf, 24U, OTK_COSIM_STEP, 0U, in, 1U) == 24U);
    /* no values at all is a valid step */
    CHECK(otk_cosim_encode_values(buf, sizeof(buf), OTK_COSIM_STEP, 7U, NULL, 0U) == 16U);
    CHECK(otk_cosim_decode_values(buf, 16U, OTK_COSIM_STEP, 7U, out, 0U) == OTK_COSIM_OK);
}

static void test_error_names(void) {
    for (int e = 0; e < (int)OTK_COSIM_E_COUNT; e++) {
        const char *name = otk_cosim_error_name((OtkCosimError)e);
        CHECK(name != NULL && strcmp(name, "unknown") != 0);
        for (int f = 0; f < e; f++) {
            CHECK(strcmp(name, otk_cosim_error_name((OtkCosimError)f)) != 0);
        }
    }
    CHECK(strcmp(otk_cosim_error_name(OTK_COSIM_E_TIMEOUT), "timeout") == 0);
    CHECK(strcmp(otk_cosim_error_name(OTK_COSIM_E_PEER_EXITED), "peer_exited") == 0);
    CHECK(strcmp(otk_cosim_error_name(OTK_COSIM_E_COUNT), "unknown") == 0);
}

int main(int argc, char **argv) {
    if (argc != 2) {
        fprintf(stderr, "usage: test_cosim <tests/data/cosim/vectors.txt>\n");
        return 2;
    }
    g_vectors_path = argv[1];
    RUN_TEST(test_bytes_match_the_vectors);
    RUN_TEST(test_names);
    RUN_TEST(test_declarations);
    RUN_TEST(test_handshake_answers);
    RUN_TEST(test_values_cross_bit_for_bit);
    RUN_TEST(test_error_names);
    return check_report();
}
