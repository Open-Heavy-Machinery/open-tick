# open-tick

> The beat a simulated machine keeps. One clock, one step, any machine behind your microcontroller's pins, and an exact statement of how faithful it is.

open-tick turns a simulated machine into what a microcontroller sees: frames on a CAN bus, and edges on its pins with microsecond timing. Every step of the run comes from one clock. An oracle then grades the device under test only by the frames it sends back. It is a C11 library with no machine of its own: the machines live in its siblings. It is part of [Open Heavy Machinery](https://open-heavy-machinery.github.io) ([open-tick's page](https://open-heavy-machinery.github.io/open-tick/)): open tools to practise and develop embedded control for machines you cannot keep at home, starting with heavy machinery.

![The example's flywheel drawn by open-rig: three criteria passed, speed, duty and state over five seconds](docs/images/flywheel-in-open-rig.png)

*The example below, drawn by [open-rig](https://github.com/Open-Heavy-Machinery/open-rig). A toy controller holds a flywheel's speed over CAN. At 4 s the scenario cuts its speed frames. The controller goes to FAULT and stops driving 110 ms later, and the oracle passes all three criteria.*

## Try it

On Linux you need a C11 compiler, CMake 3.20 or newer and `python3` 3.10 to 3.14:

```sh
tools/profile/install.sh     # the profile compiler's Python, into ~/.cache, without sudo
cmake -S . -B build && cmake --build build
./build/otk-flywheel examples/flywheel/step.csv --criteria examples/flywheel/step.accept.csv \
    --trace step.csv --verdicts step.verdicts.csv
```

It prints the run, then `otk-flywheel: PASS (3 of 3 criteria)`. Open `step.csv` as trace A and `step.verdicts.csv` as Verdicts in [open-rig](https://open-heavy-machinery.github.io/open-rig/) to see the image above. The other runs (faults, frame logs, the co-simulation, the Tang Nano 20K) are in [docs/guide.md](docs/guide.md#run-the-example). Whole machines that run on open-tick are in the wiki's [demos](https://open-heavy-machinery.github.io/open-wiki/demos/), from a [controller in memory](https://open-heavy-machinery.github.io/open-wiki/demos/#2b-the-engine-and-its-controller-in-memory) to [your firmware as an engine's ECU](https://open-heavy-machinery.github.io/open-wiki/demos/#5-your-firmware-as-the-engines-own-ecu).

## How it fits

```mermaid
flowchart LR
    fw["<b>Your firmware</b><br/>you write this"]
    bus(["<b>CAN bus</b>, J1939<br/>virtual or real wires"])
    subgraph sim ["The simulated machine, on the PC"]
        engine["Diesel engine + hydraulics<br/><i>open-crank</i>"]
        crane["Crane physics in MuJoCo<br/><i>open-crane</i>"]
        clock["Clock, scenarios, faults<br/><i>open-tick</i>"]
    end
    cab["Cab in the browser<br/><i>open-crane</i>"]
    oracle["Oracle: PASS or FAIL<br/><i>open-tick</i>"]
    rig["Replay in the browser<br/><i>open-rig</i>"]
    fw <-- "run at 1500 rpm / running at 1500 rpm" --> bus
    bus <--> engine
    engine <-. "lockstep, every 10 ms" .-> crane
    clock -.- engine
    cab <--> bus
    bus -. listens .-> oracle
    oracle -- files --> rig
    classDef yours fill:#f0883e33,stroke:#f0883e,stroke-width:3px
    classDef here stroke:#8b949e,stroke-width:4px
    class fw yours
    class clock,oracle here
    style sim fill:#4493f811,stroke:#4493f8,stroke-dasharray:6 6
```

*Your firmware (orange) against the simulated machine (blue). The box with the thick grey border is this repository.*

open-tick is the part every machine shares, so each sibling writes only its machine:

- **[open-crank](https://github.com/Open-Heavy-Machinery/open-crank)** has open-tick as a git submodule. It uses:
  - its scenarios, transport faults, oracle, traces and frame logs, to grade a controller on a virtual or real bus;
  - its profiles, for the machines;
  - its Tang Nano 20K bridge, to put the simulated engine on an ECU's pins for Level 2;
  - its **lockstep co-simulation link**, so that the crane `crane_mj` can hand its joints to MuJoCo. At every step the bench waits for the physics' answer before it moves on. Simulated time therefore stays one clock: the controller's cycle and MuJoCo's step stay together however fast MuJoCo runs. By default, a step with no answer within 500 ms ends the run.
- **[open-crane](https://github.com/Open-Heavy-Machinery/open-crane)** is that MuJoCo crane. It speaks the link through `otk_cosim.py`, open-tick's reference peer, copied from v0.6.0 and pinned by SHA-256.
- **[open-rig](https://github.com/Open-Heavy-Machinery/open-rig)** draws the trace, verdict and frame-log files that open-tick writes. It reads their formats, never an application.

Applications depend on open-tick, never the other way round, and CI checks it. Why each piece exists is in [VISION.md](VISION.md).

## Documents

| To… | Read |
|---|---|
| build, run the examples, use the Tang Nano 20K, link it from an application | [docs/guide.md](docs/guide.md) |
| write or read its files: traces, criteria, verdicts, frame logs, profiles | [docs/README.md](docs/README.md#the-formats) |
| call its C API | the reference that `tools/api_docs.sh` generates from the headers ([docs/api/](docs/api/)); CI uploads it as the artifact `api-reference` |
| know why it is built this way, how it is built, and what comes next | [docs/README.md](docs/README.md#for-developers) |

**Status:** the latest release is [v0.6.0](https://github.com/Open-Heavy-Machinery/open-tick/releases/tag/v0.6.0), the lockstep co-simulation link. Its maturity in [OHM 1.0](https://github.com/Open-Heavy-Machinery/.github/blob/main/releases/ohm-1.0.md) *(planned)*: the scenario format is *stable*; the C core, the file formats and the co-simulation link are *tested*; the FPGA bridge is *experimental*. Anything marked *(planned)* does not exist yet. Apache-2.0, like the rest of the family; never connect any of this to real machinery.
