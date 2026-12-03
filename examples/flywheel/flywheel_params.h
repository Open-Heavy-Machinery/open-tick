/* SPDX-License-Identifier: Apache-2.0 */
/**
 * @file flywheel_params.h
 * @brief The flywheel machine's parameters, as structs. Their values are in a
 *        profile (examples/flywheel/profiles/flywheel.yml); open-tick's profile
 *        compiler generates the initialisers at build time
 *        (docs/profile-format.md). Provenance: examples/flywheel/parameters.md.
 */
#ifndef OTK_FLYWHEEL_PARAMS_H
#define OTK_FLYWHEEL_PARAMS_H

#include <stdint.h>

/** @brief The DC motor and the flywheel it spins. */
typedef struct {
    double inertia_kgm2;    /**< flywheel and rotor together */
    double stall_torque_nm; /**< motor torque at 0 rpm, full duty */
    double no_load_rpm;     /**< speed at which the motor's torque at full duty is zero */
    double friction_nm;     /**< constant friction while turning */
} FlywheelPlant;

/** @brief The machine around the plant: its step, its operator panel, its outputs. */
typedef struct {
    uint32_t step_ms;            /**< the simulation step (the application's, never open-tick's) */
    uint32_t target_period_ms;   /**< the operator panel's TARGET frame period */
    uint32_t duty_timeout_ms;    /**< a duty command older than this counts as zero */
    double analog_full_scale_rpm; /**< analog output 0 shows the speed as a fraction of this (hard driver) */
} FlywheelMachine;

#endif /* OTK_FLYWHEEL_PARAMS_H */
