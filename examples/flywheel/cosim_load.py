# SPDX-License-Identifier: Apache-2.0
"""otk-flywheel's co-simulated load: a second flywheel, in its own process.

    otk-flywheel examples/flywheel/step.csv --cosim-peer "python3 -I examples/flywheel/cosim_load.py"

The motor's flywheel drives a load wheel through a viscous coupling (a fluid
clutch), and the load wheel turns a fan. The bench sends the motor wheel's
speed at the start of each 10 ms step; this peer answers with the coupling's
torque on the motor for that step, then advances the load wheel by one step:

    torque     = c_coupling * (omega_motor - omega_load)
    J_load * d(omega_load)/dt = torque - c_fan * omega_load^2

It is the smallest second machine that proves open-tick's link is generic: it
is not a crane and knows nothing of CAN. Like otk-flywheel's plant it is a
sketch with made-up values, not a model of anything. It uses only Python's
standard library and open-tick's reference peer, tools/cosim/otk_cosim.py.
"""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "tools", "cosim"))
import otk_cosim  # noqa: E402  (found through the line above, also under python3 -I)

STEP_NS = 10_000_000
DT = STEP_NS / 1e9
J_LOAD = 0.004      # kg m^2: twice the motor's flywheel
C_COUPLING = 0.01   # N m s/rad: about 10 rad/s of slip at the fan's load at 1500 rpm
C_FAN = 4e-6        # N m s^2/rad^2: about 0.1 N m at 157 rad/s


class LoadWheel:
    def __init__(self):
        self.omega = 0.0  # rad/s

    def step(self, k, values):
        (omega_motor,) = values
        torque = C_COUPLING * (omega_motor - self.omega)
        self.omega += DT * (torque - C_FAN * self.omega * self.omega) / J_LOAD
        if self.omega < 0.0:
            self.omega = 0.0
        return [torque, self.omega * 30.0 / 3.141592653589793]


def main():
    wheel = LoadWheel()
    peer = otk_cosim.Peer(step_ns=STEP_NS, to_peer=["omega_rad_s"], to_bench=["load_nm", "load_wheel_rpm"])
    return peer.run(wheel.step)


if __name__ == "__main__":
    raise SystemExit(main())
