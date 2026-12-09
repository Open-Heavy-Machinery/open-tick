# open-tick's core API

This reference covers `core/include/opentick/`: open-tick's core, in ISO C11, with no I/O beyond the `FILE *` a caller passes, no clock and no allocation. It is generated from the headers' own comments by Doxygen, and CI fails if a symbol there has none. The host zone (`host/`: pacer, drivers, SocketCAN, the co-simulation link) is not covered here yet.

Pre-1.0: any minor release may change the API (`version.h`).

| Header | What it holds |
|---|---|
| `timebase.h` | simulated time, an unsigned 64-bit count of nanoseconds |
| `signals.h` | the names a scenario may set, registered by the application |
| `scenario.h` | scenarios: time-ordered signal changes, as plain CSV |
| `player.h` | plays a scenario's events into the application |
| `can.h` | CAN and CAN FD frames, and a bounded frame queue |
| `link.h` | one direction of a CAN path, with transport faults |
| `oracle.h` | grades a run from the frames a device under test sends |
| `trace.h` | a run's CSV trace, with columns registered by the application |
| `framelog.h` | every CAN frame of a run, with two times |
| `bridge.h` | the host ↔ bridge protocol: framing, CRC, payloads, a parser |
| `fidelity.h` | the fidelity contract: what a machine requires, what a bridge guarantees |
| `cosim.h` | the lockstep co-simulation protocol's codec |
| `version.h` | open-tick's version |

The formats and protocols these headers implement are specified in the repository's `docs/`: [the trace](https://github.com/Open-Heavy-Machinery/open-tick/blob/main/docs/trace-format.md), [criteria](https://github.com/Open-Heavy-Machinery/open-tick/blob/main/docs/criteria-format.md), [verdicts](https://github.com/Open-Heavy-Machinery/open-tick/blob/main/docs/verdict-format.md), [the frame log](https://github.com/Open-Heavy-Machinery/open-tick/blob/main/docs/frame-log-format.md), [link faults](https://github.com/Open-Heavy-Machinery/open-tick/blob/main/docs/link-faults.md), [the bridge protocol](https://github.com/Open-Heavy-Machinery/open-tick/blob/main/docs/bridge-protocol.md) and [the co-simulation protocol](https://github.com/Open-Heavy-Machinery/open-tick/blob/main/docs/cosim-protocol.md). Where a header and a document disagree, that is a bug.

Generate this reference with `tools/api_docs.sh`.
