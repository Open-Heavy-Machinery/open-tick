/* SPDX-License-Identifier: Apache-2.0 */
/*
 * The co-simulation protocol's codec (docs/cosim-protocol.md). ISO C only.
 *
 * Every message begins with the same 8 bytes:
 *
 *     0  'O' 'T' 'K' 'C'   magic
 *     4  u8   protocol version (1)
 *     5  u8   kind (OtkCosimKind)
 *     6  u16  reserved, 0
 *
 * HELLO and ACCEPT:  u64 step_ns, u16 n_to_peer, u16 n_to_bench, then each
 *                    name as u8 length and its bytes, to_peer first.
 * REFUSE:            u16 reason, u8 text length, the text.
 * STEP and REPLY:    u64 k, then the values, binary64 each.
 * BYE:               u64 steps exchanged.
 */

#include <opentick/cosim.h>

#include <float.h>
#include <math.h>
#include <stdio.h>
#include <string.h>

/* Values cross the link as their bits: this needs binary64 doubles. */
typedef char otk_cosim_double_is_binary64[(sizeof(double) == 8U && FLT_RADIX == 2 && DBL_MANT_DIG == 53) ? 1 : -1];

static const uint8_t MAGIC[4] = { 'O', 'T', 'K', 'C' };

static const char *const ERROR_NAMES[OTK_COSIM_E_COUNT] = {
    [OTK_COSIM_OK] = "ok",
    [OTK_COSIM_E_VERSION] = "version",
    [OTK_COSIM_E_STEP] = "step",
    [OTK_COSIM_E_VECTORS] = "vectors",
    [OTK_COSIM_E_REFUSED] = "refused",
    [OTK_COSIM_E_TIMEOUT] = "timeout",
    [OTK_COSIM_E_PEER_EXITED] = "peer_exited",
    [OTK_COSIM_E_PROTOCOL] = "protocol",
    [OTK_COSIM_E_NONFINITE] = "nonfinite",
    [OTK_COSIM_E_SYSTEM] = "system",
};

const char *otk_cosim_error_name(OtkCosimError e) {
    if ((int)e < 0 || e >= OTK_COSIM_E_COUNT) {
        return "unknown";
    }
    return ERROR_NAMES[e];
}

static void put_u16(uint8_t *p, uint16_t v) {
    p[0] = (uint8_t)(v & 0xFFU);
    p[1] = (uint8_t)(v >> 8);
}

static void put_u64(uint8_t *p, uint64_t v) {
    for (unsigned i = 0; i < 8U; i++) {
        p[i] = (uint8_t)((v >> (8U * i)) & 0xFFU);
    }
}

static uint16_t get_u16(const uint8_t *p) {
    return (uint16_t)(p[0] | (p[1] << 8));
}

static uint64_t get_u64(const uint8_t *p) {
    uint64_t v = 0U;
    for (unsigned i = 0; i < 8U; i++) {
        v |= (uint64_t)p[i] << (8U * i);
    }
    return v;
}

static void put_header(uint8_t *p, OtkCosimKind kind) {
    memcpy(p, MAGIC, sizeof(MAGIC));
    p[4] = (uint8_t)OTK_COSIM_VERSION;
    p[5] = (uint8_t)kind;
    p[6] = 0U;
    p[7] = 0U;
}

/* The header's kind if the magic and the reserved bytes are right, else 0.
 * The version is not checked here: the caller decides what a mismatch means. */
static unsigned header_kind(const uint8_t *msg, size_t len) {
    if (len < OTK_COSIM_HEADER_BYTES || memcmp(msg, MAGIC, sizeof(MAGIC)) != 0 || msg[6] != 0U || msg[7] != 0U) {
        return 0U;
    }
    return msg[5];
}

bool otk_cosim_name_valid(const char *name) {
    if (name == NULL || !(name[0] >= 'a' && name[0] <= 'z')) {
        return false;
    }
    size_t n = 0U;
    for (; name[n] != '\0'; n++) {
        const char c = name[n];
        const bool ok = (c >= 'a' && c <= 'z') || (c >= '0' && c <= '9') || c == '_' || c == '.';
        if (!ok || n >= OTK_COSIM_NAME_MAX) {
            return false;
        }
    }
    return true;
}

static bool names_valid(const char *const *names, size_t n) {
    if (n > OTK_COSIM_MAX_VECTORS || (n > 0U && names == NULL)) {
        return false;
    }
    for (size_t i = 0; i < n; i++) {
        if (!otk_cosim_name_valid(names[i])) {
            return false;
        }
        for (size_t j = 0; j < i; j++) {
            if (strcmp(names[i], names[j]) == 0) {
                return false;
            }
        }
    }
    return true;
}

bool otk_cosim_decl_valid(const OtkCosimDecl *d) {
    return d != NULL && d->step_ns > 0U && names_valid(d->to_peer, d->n_to_peer) &&
           names_valid(d->to_bench, d->n_to_bench);
}

static size_t put_names(uint8_t *p, const char *const *names, size_t n) {
    size_t at = 0U;
    for (size_t i = 0; i < n; i++) {
        const size_t len = strlen(names[i]);
        p[at++] = (uint8_t)len;
        memcpy(p + at, names[i], len);
        at += len;
    }
    return at;
}

static size_t names_bytes(const char *const *names, size_t n) {
    size_t total = 0U;
    for (size_t i = 0; i < n; i++) {
        total += 1U + strlen(names[i]);
    }
    return total;
}

size_t otk_cosim_encode_decl(uint8_t *buf, size_t cap, OtkCosimKind kind, const OtkCosimDecl *d) {
    if ((kind != OTK_COSIM_HELLO && kind != OTK_COSIM_ACCEPT) || buf == NULL || !otk_cosim_decl_valid(d)) {
        return 0U;
    }
    const size_t len =
        OTK_COSIM_HEADER_BYTES + 12U + names_bytes(d->to_peer, d->n_to_peer) + names_bytes(d->to_bench, d->n_to_bench);
    if (len > cap) {
        return 0U;
    }
    put_header(buf, kind);
    put_u64(buf + 8, d->step_ns);
    put_u16(buf + 16, (uint16_t)d->n_to_peer);
    put_u16(buf + 18, (uint16_t)d->n_to_bench);
    size_t at = 20U;
    at += put_names(buf + at, d->to_peer, d->n_to_peer);
    at += put_names(buf + at, d->to_bench, d->n_to_bench);
    return at;
}

static void say(char *why, size_t cap, const char *text) {
    if (why != NULL && cap > 0U) {
        (void)snprintf(why, cap, "%s", text);
    }
}

OtkCosimError otk_cosim_check_answer(const uint8_t *msg, size_t len, const uint8_t *hello, size_t hello_len,
                                     char *why, size_t why_cap) {
    const unsigned kind = header_kind(msg, len);
    if (kind == 0U) {
        say(why, why_cap, "the peer's answer is not an open-tick co-simulation message");
        return OTK_COSIM_E_PROTOCOL;
    }
    if (msg[4] != hello[4]) {
        char text[128];
        (void)snprintf(text, sizeof(text), "the peer speaks protocol version %u; the bench speaks %u", msg[4],
                       hello[4]);
        say(why, why_cap, text);
        return OTK_COSIM_E_VERSION;
    }
    if (kind == OTK_COSIM_REFUSE) {
        if (len < OTK_COSIM_HEADER_BYTES + 3U || len != OTK_COSIM_HEADER_BYTES + 3U + msg[10]) {
            say(why, why_cap, "the peer's REFUSE is malformed");
            return OTK_COSIM_E_PROTOCOL;
        }
        char text[OTK_COSIM_TEXT_MAX + 1U];
        const size_t n = msg[10] > OTK_COSIM_TEXT_MAX ? OTK_COSIM_TEXT_MAX : msg[10];
        memcpy(text, msg + 11, n);
        text[n] = '\0';
        char line[OTK_COSIM_TEXT_MAX + 32U];
        (void)snprintf(line, sizeof(line), "the peer refused: %s", text);
        say(why, why_cap, line);
        switch (get_u16(msg + 8)) {
        case OTK_COSIM_REFUSE_VERSION:
            return OTK_COSIM_E_VERSION;
        case OTK_COSIM_REFUSE_STEP:
            return OTK_COSIM_E_STEP;
        case OTK_COSIM_REFUSE_VECTORS:
            return OTK_COSIM_E_VECTORS;
        default:
            return OTK_COSIM_E_REFUSED;
        }
    }
    if (kind != OTK_COSIM_ACCEPT || len < OTK_COSIM_HEADER_BYTES + 12U) {
        say(why, why_cap, "the peer answered the HELLO with something other than ACCEPT or REFUSE");
        return OTK_COSIM_E_PROTOCOL;
    }
    if (get_u64(msg + 8) != get_u64(hello + 8)) {
        char text[128];
        (void)snprintf(text, sizeof(text), "the peer steps %llu ns; the bench steps %llu ns",
                       (unsigned long long)get_u64(msg + 8), (unsigned long long)get_u64(hello + 8));
        say(why, why_cap, text);
        return OTK_COSIM_E_STEP;
    }
    if (len != hello_len || memcmp(msg + 16, hello + 16, len - 16U) != 0) {
        say(why, why_cap, "the peer declares other named values than the bench, in number, name or order");
        return OTK_COSIM_E_VECTORS;
    }
    say(why, why_cap, "accepted");
    return OTK_COSIM_OK;
}

size_t otk_cosim_encode_values(uint8_t *buf, size_t cap, OtkCosimKind kind, uint64_t k, const double *values,
                               size_t n) {
    const size_t len = OTK_COSIM_HEADER_BYTES + 8U + 8U * n;
    if ((kind != OTK_COSIM_STEP && kind != OTK_COSIM_REPLY) || buf == NULL || n > OTK_COSIM_MAX_VECTORS ||
        len > cap || (n > 0U && values == NULL)) {
        return 0U;
    }
    put_header(buf, kind);
    put_u64(buf + 8, k);
    for (size_t i = 0; i < n; i++) {
        if (!isfinite(values[i])) {
            return 0U;
        }
        uint64_t bits;
        memcpy(&bits, &values[i], sizeof(bits));
        put_u64(buf + 16 + 8U * i, bits);
    }
    return len;
}

OtkCosimError otk_cosim_decode_values(const uint8_t *msg, size_t len, OtkCosimKind kind, uint64_t k, double *out,
                                      size_t n) {
    if (header_kind(msg, len) != (unsigned)kind || msg[4] != OTK_COSIM_VERSION ||
        len != OTK_COSIM_HEADER_BYTES + 8U + 8U * n || get_u64(msg + 8) != k) {
        return OTK_COSIM_E_PROTOCOL;
    }
    for (size_t i = 0; i < n; i++) {
        const uint64_t bits = get_u64(msg + 16 + 8U * i);
        memcpy(&out[i], &bits, sizeof(bits));
        if (!isfinite(out[i])) {
            return OTK_COSIM_E_NONFINITE;
        }
    }
    return OTK_COSIM_OK;
}

size_t otk_cosim_encode_bye(uint8_t *buf, size_t cap, uint64_t steps) {
    if (buf == NULL || cap < OTK_COSIM_HEADER_BYTES + 8U) {
        return 0U;
    }
    put_header(buf, OTK_COSIM_BYE);
    put_u64(buf + 8, steps);
    return OTK_COSIM_HEADER_BYTES + 8U;
}
