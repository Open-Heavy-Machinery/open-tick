/* SPDX-License-Identifier: Apache-2.0 */
/**
 * @file cosim.h
 * @brief The lockstep co-simulation protocol's codec (docs/cosim-protocol.md).
 *
 * A physics engine that open-tick does not write runs as a peer process. The
 * bench (the application's machine, which owns time) and the peer exchange:
 *
 *     bench -> peer   HELLO    version, step, the named vectors each way
 *     peer -> bench   ACCEPT   the peer's own declaration, which must be the same
 *                   | REFUSE   a reason and a text
 *     then, once per step k = 0, 1, 2, ...
 *     bench -> peer   STEP     k and the vector to the peer
 *     peer -> bench   REPLY    k and the vector to the bench
 *     and at the end
 *     bench -> peer   BYE      the number of steps exchanged
 *
 * This file is the codec only: bytes in, bytes out, ISO C, no OS. The
 * transport (a local socket, the peer's process, timeouts) is the host's:
 * opentick/host/cosim.h. Every integer is little-endian; every value is an
 * IEEE 754 binary64, little-endian, so a value crosses the link bit for bit.
 */

#ifndef OPENTICK_COSIM_H
#define OPENTICK_COSIM_H

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#define OTK_COSIM_VERSION 1U      /**< protocol version, byte 4 of the header */
#define OTK_COSIM_MAX_VECTORS 64U /**< values in each direction */
#define OTK_COSIM_NAME_MAX 63U    /**< characters in a value's name */
#define OTK_COSIM_TEXT_MAX 200U   /**< characters in a REFUSE's text */
#define OTK_COSIM_HEADER_BYTES 8U /**< the header every message begins with: magic, version, kind, reserved */
/** The largest message: a HELLO with every name at its longest. */
#define OTK_COSIM_MSG_MAX \
    (OTK_COSIM_HEADER_BYTES + 12U + 2U * OTK_COSIM_MAX_VECTORS * (1U + OTK_COSIM_NAME_MAX))

/** Message kinds (byte 5 of the header). */
typedef enum {
    OTK_COSIM_HELLO = 1,
    OTK_COSIM_ACCEPT = 2,
    OTK_COSIM_REFUSE = 3,
    OTK_COSIM_STEP = 4,
    OTK_COSIM_REPLY = 5,
    OTK_COSIM_BYE = 6
} OtkCosimKind;

/**
 * What can end a co-simulated run. Each has a stable name
 * (otk_cosim_error_name()) that error messages and tests use.
 */
typedef enum {
    OTK_COSIM_OK = 0,
    OTK_COSIM_E_VERSION,     /**< "version": the two sides speak different protocol versions */
    OTK_COSIM_E_STEP,        /**< "step": the two sides declare different step lengths */
    OTK_COSIM_E_VECTORS,     /**< "vectors": the named values differ, in number, name or order */
    OTK_COSIM_E_REFUSED,     /**< "refused": the peer refused for a reason of its own */
    OTK_COSIM_E_TIMEOUT,     /**< "timeout": the peer did not answer in time */
    OTK_COSIM_E_PEER_EXITED, /**< "peer_exited": the peer closed the link or ended */
    OTK_COSIM_E_PROTOCOL,    /**< "protocol": a malformed message, a wrong kind or a wrong step number */
    OTK_COSIM_E_NONFINITE,   /**< "nonfinite": a value is a NaN or an infinity */
    OTK_COSIM_E_SYSTEM,      /**< "system": the OS refused (socket, spawn); errno is in the message */
    OTK_COSIM_E_COUNT
} OtkCosimError;

/** REFUSE reason codes, as on the wire. */
typedef enum {
    OTK_COSIM_REFUSE_VERSION = 1,
    OTK_COSIM_REFUSE_STEP = 2,
    OTK_COSIM_REFUSE_VECTORS = 3,
    OTK_COSIM_REFUSE_OTHER = 4
} OtkCosimRefuseReason;

/**
 * One side's declaration: the step and the named values each way. Names are
 * 1 to 63 characters from [a-z0-9_.], starting with a letter; within one
 * direction no name appears twice.
 */
typedef struct {
    uint64_t step_ns;            /**< the step, in nanoseconds */
    size_t n_to_peer;            /**< values the bench sends each step */
    const char *const *to_peer;  /**< their names, in the order they are sent */
    size_t n_to_bench;           /**< values the peer sends back each step */
    const char *const *to_bench; /**< their names, in the order they are sent */
} OtkCosimDecl;

/** @brief "version", "step", ..., or "ok"; "unknown" outside the enum. */
const char *otk_cosim_error_name(OtkCosimError e);

/** @brief True when @p name is a valid value name. */
bool otk_cosim_name_valid(const char *name);

/** @brief True when @p d can be sent: a step above 0, valid names, no repeats, at most 64 each way. */
bool otk_cosim_decl_valid(const OtkCosimDecl *d);

/**
 * @brief Encodes a HELLO (the bench's) or an ACCEPT (the peer's, the same body).
 * @return The message's length, or 0 if @p d is not valid or @p cap is too small.
 */
size_t otk_cosim_encode_decl(uint8_t *buf, size_t cap, OtkCosimKind kind, const OtkCosimDecl *d);

/**
 * @brief The bench's check of the peer's answer to its HELLO.
 *
 * OTK_COSIM_OK when @p msg is an ACCEPT whose body is byte for byte the
 * HELLO's. A REFUSE gives E_VERSION, E_STEP, E_VECTORS or E_REFUSED by its
 * reason; an ACCEPT that differs gives the first difference found, in that
 * order; anything else is E_PROTOCOL. @p why gets a sentence for the person
 * reading the error (the peer's text for a REFUSE).
 */
OtkCosimError otk_cosim_check_answer(const uint8_t *msg, size_t len, const uint8_t *hello, size_t hello_len,
                                     char *why, size_t why_cap);

/**
 * @brief Encodes a STEP (bench to peer) or a REPLY (peer to bench).
 * @return The length, or 0 if @p cap is too small, @p n is above the limit or a value is not finite.
 */
size_t otk_cosim_encode_values(uint8_t *buf, size_t cap, OtkCosimKind kind, uint64_t k, const double *values,
                               size_t n);

/**
 * @brief Decodes a STEP or a REPLY of exactly @p n values for step @p k into @p out.
 *
 * E_PEER_EXITED is never returned here. A message of another kind, length,
 * version or step number is E_PROTOCOL; a value that is not finite is
 * E_NONFINITE (and @p out is left partly written).
 */
OtkCosimError otk_cosim_decode_values(const uint8_t *msg, size_t len, OtkCosimKind kind, uint64_t k, double *out,
                                      size_t n);

/** @brief Encodes a BYE after @p steps exchanges. @return 16, or 0 if @p cap is too small. */
size_t otk_cosim_encode_bye(uint8_t *buf, size_t cap, uint64_t steps);

#endif /* OPENTICK_COSIM_H */
