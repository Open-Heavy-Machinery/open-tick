# open-tick's documents

The [README](../README.md) says what open-tick is and how to try it. This page lists everything else.

## Using open-tick

- [guide.md](guide.md): what open-tick is in detail, building, the example's runs, the Tang Nano 20K bridge on the pins, using it from an application, the repository's layout and its checks.
- The C API: `tools/api_docs.sh` generates the reference of `core/include/opentick/` from the headers' comments ([api/](api/)), and CI uploads it as the artifact `api-reference`.

## The formats

What open-tick reads and writes, for anyone who writes a scenario or reads a run:

| Document | What it defines |
|---|---|
| [trace-format.md](trace-format.md) | the trace: one row per step, columns the application registers |
| [criteria-format.md](criteria-format.md) | the oracle's acceptance criteria |
| [verdict-format.md](verdict-format.md) | the oracle's verdicts, as a file |
| [frame-log-format.md](frame-log-format.md) | the frame log: every CAN frame of a run, with two times |
| [profile-format.md](profile-format.md) | profiles: a machine described in YAML, with the provenance of each value |
| [link-faults.md](link-faults.md) | transport faults between a sender and a receiver |
| [cosim-protocol.md](cosim-protocol.md) | the lockstep co-simulation protocol, between a bench and a peer |
| [bridge-protocol.md](bridge-protocol.md) | the Tang Nano 20K bridge: its protocol, its fidelity contract and a hard run's budget |

## For developers

What changed, what is next and why, for whoever works on open-tick. None of it is needed to use it.

Before a pull request: [CONTRIBUTING.md](../CONTRIBUTING.md), how to set up, the checks CI runs and how to run them locally, and the rules of this repository.

| Document | What it holds |
|---|---|
| [VISION.md](../VISION.md) | why it exists, its vocabulary and its decisions, including what it is not |
| [ARCHITECTURE.md](../ARCHITECTURE.md) | how the code is built: zones, modules, the rules between them |
| [ROADMAP.md](../ROADMAP.md) | the milestones, done and planned, with their criteria |
| [CHANGELOG.md](../CHANGELOG.md) | every release's changes |
| [open-crank-integration.md](open-crank-integration.md) | how open-crank came to run on open-tick: the trial on a copy, then the two moves |
| [measurements/](measurements/) | measurements on real hardware, each with its README and its data |

The findings (what broke, what was learnt, and the trap each one left) are in the family's [wiki](https://open-heavy-machinery.github.io/open-wiki/findings/).

### Where it stands

The README's former status paragraph, as it was at v0.6.0, except for its one *(planned)*, which open-crank `v1.1.0` has since shipped:

**Status: the scenario format is stable, the rest tested or experimental, as [OHM 1.0](https://github.com/Open-Heavy-Machinery/.github/blob/main/releases/ohm-1.0.md) *(planned)* lists it. v0.6.0 is done: a lockstep co-simulation link. A physics engine this project does not write runs as a peer process, in lockstep with the machine's step, over a local socket, with a Python reference peer ([docs/cosim-protocol.md](cosim-protocol.md)); open-crank v1.1 puts MuJoCo's crane behind it. v0.5.0 is done: profiles, machines described by YAML files compiled to C at build time, with the provenance of every value checked ([docs/profile-format.md](profile-format.md)); open-crank v0.5's machines, one engine or two, are profiles. v0.4.0 is done: the Tang Nano 20K bridge. A simulation can now drive a microcontroller's pins with microsecond timing (a 60−2 crank wheel and a cam from the plant's angle) and capture what it sends back (injector pulses), with the bridge's oscillator pacing the run, a budget of every run's timing, and a fidelity contract that refuses a run the bridge cannot hold. [open-crank](https://github.com/Open-Heavy-Machinery/open-crank) v0.4.0 runs its Level 2 on it: an engine ECU on a NUCLEO-G431KB, in a closed loop with the simulated engine. Before that: v0.3 (transport faults) and v0.3.1 (frame logs).** The machine-independent parts of [open-crank](https://github.com/Open-Heavy-Machinery/open-crank) live here as a library, and open-crank runs on it as a git submodule, with traces byte-identical to before the move (v0.1). Since v0.2 the acceptance oracle lives here too: open-crank's acceptance suite grades on it with verdicts identical to before the move, and so does the flywheel example ([docs/open-crank-integration.md](open-crank-integration.md)). Since v0.3, links put transport faults (lost, delayed, jittered or corrupted frames, bus-off) between a sender and a receiver, driven by the scenario ([docs/link-faults.md](link-faults.md)); open-crank's fault scenarios run on them. Anything marked *(planned)* does not exist yet. The decisions are in [VISION.md](../VISION.md), the code in [ARCHITECTURE.md](../ARCHITECTURE.md), the plan in [ROADMAP.md](../ROADMAP.md).
