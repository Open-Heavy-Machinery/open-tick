/* SPDX-License-Identifier: Apache-2.0 */
/* The structs of tests/profile/schema.yml: every field type the profile compiler emits. */
#ifndef OTK_TEST_PROFILE_ALL_TYPES_H
#define OTK_TEST_PROFILE_ALL_TYPES_H

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

typedef enum { TP_MODE_IDLE, TP_MODE_RUN } TpMode;

typedef struct {
    const double *xs;
    const double *ys;
    size_t count;
} TpCurve;

typedef struct {
    double inertia;
    TpCurve torque;
    uint32_t id;
    int32_t offset;
    bool enabled;
    const char *label;
    TpMode mode;
} TpEngine;

typedef struct {
    double width_us;
} TpLevel2;

typedef struct {
    uint8_t address;
    const TpEngine *engine;
    const TpLevel2 *level2; /**< NULL when the engine has none */
} TpInstance;

typedef struct {
    double lo;
    double hi;
} TpBand;

typedef struct {
    const TpInstance *engines;
    size_t n_engines;
    const uint16_t *periods_ms;
    size_t n_periods;
    TpBand band;
    const TpEngine *spare;
    const TpEngine *standby; /**< an optional ref left empty: NULL */
} TpMachine;

#endif
