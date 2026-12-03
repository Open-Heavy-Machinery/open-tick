# otk-flywheel's parameters and their provenance

`otk-flywheel` is an example, not an application: its plant is a first-order sketch and its message set is made up. Its machine is a profile, [profiles/flywheel.yml](profiles/flywheel.yml), compiled to C at build time by open-tick's profile compiler ([docs/profile-format.md](../../docs/profile-format.md)) against the example's schema, [profiles/schema.yml](profiles/schema.yml).

The tables below are generated from the profile. Edit the profile, then run

```sh
tools/profile/otk_profile.py doc --schema examples/flywheel/profiles/schema.yml \
    --doc examples/flywheel/parameters.md --write examples/flywheel/profiles/flywheel.yml
```

with the Python that `tools/profile/install.sh` prints. The test `example_flywheel_parameters_doc` fails while a table differs from the profile.

Provenance labels:

| Label | Meaning |
|---|---|
| **Choice** | A decision of the example, not a property of any real machine. |
| **Derived** | Computed from other entries. |
| **Estimate** | Engineering judgement, with the reasoning given. |

The toy controller's gains, its 100 ms speed timeout and the CAN message set are the device under test's and the bus's, not the machine's: they stay in `flywheel.c`.

## The DC motor and the flywheel

<!-- profile:flywheel.plant -->
| Parameter | Value | Provenance | Notes |
|---|---|---|---|
| `inertia_kgm2` | 0.002 kg·m² | Choice | Small enough that a step of target speed settles within a second at the toy controller's gains. |
| `stall_torque_nm` | 1.5 Nm | Choice | The motor's torque at 0 rpm and full duty; the torque falls linearly to zero at the no-load speed. |
| `no_load_rpm` | 3000 rpm | Choice | The motor's no-load speed at full duty. |
| `friction_nm` | 0.02 Nm | Choice | Constant while the wheel turns, zero at rest. |
<!-- /profile -->

## The machine around the plant

<!-- profile:flywheel.machine -->
| Parameter | Value | Provenance | Notes |
|---|---|---|---|
| `step_ms` | 10 ms | Choice | The machine steps every 10 ms; the toy controller runs at the same period and refuses another. |
| `target_period_ms` | 20 ms | Choice | The operator panel's TARGET frame. |
| `duty_timeout_ms` | 100 ms | Choice | A silent controller means zero duty. The oracle's duty_pct goes stale after the same time. |
| `analog_full_scale_rpm` | 3000 rpm | Derived | The motor's no-load speed, so analog output 0 spans the speeds the wheel can reach. |
<!-- /profile -->

## What a hard run requires of the bridge

Generated as the machine's fidelity file (`otk-fidelity 1`, [docs/bridge-protocol.md §7](../../docs/bridge-protocol.md#7-the-fidelity-contract-version-1)); the test `example_flywheel_fidelity` checks that [fidelity.csv](fidelity.csv), the file a hard run is given, is the same byte for byte. An empty cell asks for nothing.

<!-- profile:flywheel.fidelity -->
| Signal | Direction | Transport | `max_rate_hz` | `resolution_ns` | `latency_ns` | `jitter_ns` | `logic_v` | Provenance | Notes |
|---|---|---|---|---|---|---|---|---|---|
| `wheel` | to_dut | rotary | 2900 | 100 |  |  | 3.3 | Choice | Set when the file was added (v0.4), with no reason recorded. 2900 Hz is 58 edges a revolution (a 60−2 wheel) at 3000 rpm, the motor's no-load speed; 100 ns and 3.3 V came with it. |
| `speed_analog` | to_dut | analog |  |  |  |  |  | Choice | Analog output 0 is declared, with no requirement on it. |
<!-- /profile -->
