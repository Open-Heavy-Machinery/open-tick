/* SPDX-License-Identifier: Apache-2.0 */
/**
 * @file cosim.h
 * @brief The lockstep co-simulation link's transport: a peer process on a
 *        local socket (docs/cosim-protocol.md).
 *
 *     static const char *const TO_PEER[] = { "omega_rad_s" };
 *     static const char *const TO_BENCH[] = { "load_nm", "wheel_rpm" };
 *     const OtkCosimDecl decl = { 10000000U, 1U, TO_PEER, 2U, TO_BENCH };
 *     char *const argv[] = { "python3", "peer.py", NULL };
 *     OtkCosimLink link;
 *     if (!otk_cosim_spawn(&link, argv, &decl, NULL)) {
 *         fprintf(stderr, "%s\n", otk_cosim_message(&link));   // names the error
 *     }
 *     while (running) {
 *         double in[1] = { omega }, out[2];
 *         if (!otk_cosim_step(&link, in, out)) {
 *             break;                                          // the run fails
 *         }
 *         ...
 *     }
 *     otk_cosim_close(&link);
 *
 * The bench owns time: one otk_cosim_step() is one step of the bench, and
 * the peer advances exactly one step per exchange. Nothing here reads a
 * clock except to bound how long to wait for the peer, so a free-running
 * run is as deterministic as the peer is.
 *
 * The peer is started with posix_spawnp() in a process group of its own and
 * one end of an AF_UNIX SOCK_SEQPACKET socketpair; the environment variable
 * OTK_COSIM_FD gives it that descriptor's number. Linux only, like the rest
 * of the host zone.
 */

#ifndef OPENTICK_HOST_COSIM_H
#define OPENTICK_HOST_COSIM_H

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#include <opentick/cosim.h>

#define OTK_COSIM_DEFAULT_HANDSHAKE_MS 10000U /**< a peer may load a model before it answers */
#define OTK_COSIM_DEFAULT_STEP_MS 500U        /**< so a silent peer fails the run within 1 s */
#define OTK_COSIM_ENV_FD "OTK_COSIM_FD"

typedef struct {
    uint32_t handshake_timeout_ms; /**< from the spawn to the peer's answer */
    uint32_t step_timeout_ms;      /**< from a STEP to its REPLY */
} OtkCosimTimeouts;

typedef struct {
    int fd;  /**< the bench's end, -1 when closed */
    int pid; /**< the peer's process (and its process group), 0 when none */
    size_t n_to_peer, n_to_bench;
    uint64_t k; /**< the next step's number: steps exchanged so far */
    OtkCosimTimeouts timeouts;
    OtkCosimError error;       /**< the first error, sticky */
    char message[400];         /**< "co-simulation <error name>: ..." once error != OK */
    uint8_t buf[OTK_COSIM_MSG_MAX];
} OtkCosimLink;

/** @brief The default timeouts. */
OtkCosimTimeouts otk_cosim_default_timeouts(void);

/**
 * @brief Starts the peer @p argv (argv[0] is looked up in PATH) and does the handshake.
 * @param timeouts NULL for the defaults.
 * @return true when the peer accepted. On false, otk_cosim_error() names why
 *         and the peer, if it started, has been stopped.
 */
bool otk_cosim_spawn(OtkCosimLink *l, char *const argv[], const OtkCosimDecl *decl, const OtkCosimTimeouts *timeouts);

/**
 * @brief One step: sends @p to_peer (n_to_peer values), waits for the peer's
 *        REPLY into @p to_bench (n_to_bench values).
 * @return false on any error, which is sticky: the run must stop.
 */
bool otk_cosim_step(OtkCosimLink *l, const double *to_peer, double *to_bench);

/**
 * @brief Ends the run: a BYE, then up to 1 s for the peer to exit before it is
 *        killed. After an error the peer is killed at once. Safe to call twice.
 * @return The peer's exit status (0 to 255), or -1 if it was killed or never ran.
 */
int otk_cosim_close(OtkCosimLink *l);

/** @brief OTK_COSIM_OK, or the first error. */
OtkCosimError otk_cosim_error(const OtkCosimLink *l);

/** @brief The error's sentence, beginning "co-simulation <name>:"; "" when there is none. */
const char *otk_cosim_message(const OtkCosimLink *l);

#endif /* OPENTICK_HOST_COSIM_H */
