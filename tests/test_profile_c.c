/* SPDX-License-Identifier: Apache-2.0 */
/**
 * @file test_profile_c.c
 * @brief The profile compiler's C, compiled: every field type of
 *        tests/profile/schema.yml, from tests/profile/{six,vee,pair}.yml:
 *        a curve whose points carry their own provenance, an optional
 *        section (vee leaves it out) and optional refs (NULL).
 *        Doubles are compared bit for bit with the literal a person would
 *        write: the compiler must print them so they parse to the same bits.
 */
#include <stdio.h>
#include <string.h>

#include "check.h"
#include "test_profiles.h" /* generated */

static int same_bits(double a, double b) {
    return memcmp(&a, &b, sizeof(a)) == 0;
}

static void test_engine(void) {
    const TpEngine *e = &TP_ENGINE_SIX;
    CHECK(same_bits(e->inertia, 1.85));
    CHECK(e->torque.count == 3U);
    CHECK(same_bits(e->torque.xs[0], 600.0) && same_bits(e->torque.ys[0], 950.0));
    CHECK(same_bits(e->torque.xs[1], 1000.0) && same_bits(e->torque.ys[1], 1280.5));
    CHECK(same_bits(e->torque.xs[2], 1900.0) && same_bits(e->torque.ys[2], 1200.0));
    CHECK(e->id == 0x18FEF100U);
    CHECK(e->offset == -7);
    CHECK(e->enabled);
    CHECK(strcmp(e->label, "six \"A6\" \xe2\x80\x94 10.5 L") == 0);
    CHECK(e->mode == TP_MODE_RUN);

    const TpEngine *v = &TP_ENGINE_VEE;
    CHECK(same_bits(v->inertia, 0.1));
    CHECK(v->torque.count == 2U);
    CHECK(same_bits(v->torque.xs[1], 1e3) && same_bits(v->torque.ys[1], 2.5e-7));
    CHECK(same_bits(v->torque.ys[0], 0.1));
    CHECK(v->id == 0U && v->offset == 1000 && !v->enabled && v->label[0] == '\0' && v->mode == TP_MODE_IDLE);
}

static void test_machine(void) {
    const TpMachine *m = &TP_MACHINE_PAIR;
    CHECK(m->n_engines == 2U);
    CHECK(m->engines[0].address == 0x00U && m->engines[0].engine == &TP_ENGINE_SIX);
    CHECK(m->engines[1].address == 0x01U && m->engines[1].engine == &TP_ENGINE_VEE);
    CHECK(m->n_periods == 3U);
    CHECK(m->periods_ms[0] == 10U && m->periods_ms[1] == 20U && m->periods_ms[2] == 500U);
    CHECK(same_bits(m->band.lo, 675.5) && same_bits(m->band.hi, 824.25));
    CHECK(m->spare == &TP_ENGINE_SIX);
    /* optional refs: to a section the engine has, to one it leaves out, and left empty */
    CHECK(m->engines[0].level2 == &TP_LEVEL2_SIX && same_bits(TP_LEVEL2_SIX.width_us, 1600.0));
    CHECK(m->engines[1].level2 == NULL);
    CHECK(m->standby == NULL);
}

int main(void) {
    RUN_TEST(test_engine);
    RUN_TEST(test_machine);
    return check_report();
}
