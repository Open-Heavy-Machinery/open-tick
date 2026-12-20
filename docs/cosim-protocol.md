# The co-simulation protocol

A **co-simulation peer** is a program that this project does not write, such as a physics engine, running as its own process, in lockstep with an application's machine. The machine (the **bench**) owns time: at every step it sends the peer a vector of named values, and the peer answers with its own vector for the same step, then advances exactly one step. This page is the contract between the two, protocol version **1**. It is the same for any machine. [open-crank](https://github.com/Open-Heavy-Machinery/open-crank) puts MuJoCo's crane from [open-crane](https://github.com/Open-Heavy-Machinery/open-crane) behind it, since its `v1.1.0`; [`otk-flywheel`](../examples/flywheel/flywheel.c) runs a second flywheel written in Python through it.

| Side | Code | Language |
|---|---|---|
| The codec: bytes in, bytes out | [`core/include/opentick/cosim.h`](../core/include/opentick/cosim.h) | ISO C, no OS |
| The bench's transport: the peer's process, the socket, the timeouts | [`host/include/opentick/host/cosim.h`](../host/include/opentick/host/cosim.h) | C, Linux |
| The reference peer: its codec and its loop | [`tools/cosim/otk_cosim.py`](../tools/cosim/otk_cosim.py) | Python 3.10 or later, standard library only |

## An example

The bench, in C (`otk-flywheel --cosim-peer`, shortened):

```c
static const char *const TO_PEER[] = { "omega_rad_s" };
static const char *const TO_BENCH[] = { "load_nm", "load_wheel_rpm" };
const OtkCosimDecl decl = { 10000000U, 1U, TO_PEER, 2U, TO_BENCH };   /* a 10 ms step */
char *const argv[] = { "/bin/sh", "-c", cmd, NULL };
if (!otk_cosim_spawn(&link, argv, &decl, NULL)) {
    fprintf(stderr, "%s\n", otk_cosim_message(&link));   /* "co-simulation vectors: ..." */
    return 6;
}
while (running) {
    const double to_peer[1] = { m.omega };
    double to_bench[2];
    if (!otk_cosim_step(&link, to_peer, to_bench)) {
        break;                                           /* the run fails, with the error's name */
    }
    m.peer_load_nm = to_bench[0];
    machine_step(&m);
}
otk_cosim_close(&link);                                  /* BYE; the peer exits 0 */
```

The peer, in Python ([`examples/flywheel/cosim_load.py`](../examples/flywheel/cosim_load.py), shortened):

```python
import otk_cosim

def step(k, values):
    (omega_motor,) = values
    torque = C_COUPLING * (omega_motor - wheel.omega)
    wheel.omega += DT * (torque - C_FAN * wheel.omega ** 2) / J_LOAD
    return [torque, wheel.omega * 30 / math.pi]

peer = otk_cosim.Peer(step_ns=10_000_000, to_peer=["omega_rad_s"], to_bench=["load_nm", "load_wheel_rpm"])
raise SystemExit(peer.run(step))
```

```
otk-flywheel examples/flywheel/step.csv --cosim-peer "python3 -I examples/flywheel/cosim_load.py" --trace out.csv
```

## The link

- **The transport is a local socket:** `AF_UNIX`, `SOCK_SEQPACKET`, a `socketpair()`. SEQPACKET keeps message boundaries, so one send is one message and one receive reads it whole. When the peer's process ends, its end closes and the bench reads that at once. No network transport is part of version 1.
- **The bench starts the peer** with `posix_spawnp()`, in a process group of its own, and gives it its end of the pair in the environment variable **`OTK_COSIM_FD`** (the descriptor's number). The peer must not close or read it before it is ready to answer the HELLO.
- **The bench owns time** (open-crank's [ARCHITECTURE, D6](https://github.com/Open-Heavy-Machinery/open-crank/blob/v1.0.0/ARCHITECTURE.md)). The peer advances exactly one step per STEP and **reads no clock**: whether a run is paced by the wall clock or runs free is the bench's driver's business, not the peer's. A free-running run is then as deterministic as the peer's own arithmetic.

## Messages

Every integer is little-endian. Every value is an IEEE 754 binary64, little-endian: a value crosses the link bit for bit, `-0.0` and subnormals included. A NaN or an infinity is refused by both sides (`nonfinite`).

Every message begins with the same 8 bytes:

| Offset | Size | Field |
|---|---|---|
| 0 | 4 | magic, `OTKC` (`4F 54 4B 43`) |
| 4 | 1 | protocol version, `1` |
| 5 | 1 | kind, below |
| 6 | 2 | reserved, `0` |

| Kind | Name | Sent by | Body after the header |
|---|---|---|---|
| 1 | HELLO | bench | `u64 step_ns`, `u16 n_to_peer`, `u16 n_to_bench`, then each name as `u8` length and its ASCII bytes, the values to the peer first |
| 2 | ACCEPT | peer | the same as HELLO: the peer's own declaration |
| 3 | REFUSE | peer | `u16 reason`, `u8` text length, the text (UTF-8, at most 200 bytes) |
| 4 | STEP | bench | `u64 k`, then `n_to_peer` values |
| 5 | REPLY | peer | `u64 k`, then `n_to_bench` values |
| 6 | BYE | bench | `u64` steps exchanged |

**Names** are 1 to 63 characters from `[a-z0-9_.]`, beginning with a letter, such as `omega_rad_s` or `crane.hook_t`. Within one direction no name appears twice. Each direction has at most 64 values, so the largest message is a HELLO of 8212 bytes. Units go in the name, as in open-tick's other formats.

**REFUSE reasons:** 1 version, 2 step, 3 the values (in number, name or order), 4 another reason of the peer's.

## A run

```mermaid
sequenceDiagram
    participant B as Bench (owns time)
    participant P as Peer (MuJoCo's crane, or any)
    B->>P: HELLO: version, step, the names of the values
    alt the same declaration
        P->>B: ACCEPT: its declaration, byte for byte
    else a difference
        P->>B: REFUSE: reason, text
    end
    loop step k = 0, 1, 2, ...
        B->>P: STEP k, values to the peer
        P->>B: REPLY k, values to the bench (within 500 ms by default)
        Note over P: advances exactly one step
    end
    B->>P: BYE: steps exchanged
    Note over P: exits with status 0
```

1. **The handshake.** The peer compares the HELLO with its own declaration. If they differ it answers REFUSE with the first difference: the version, then the step, then the values. If not, it answers ACCEPT with its declaration. The bench checks the ACCEPT too and requires its body to be **byte for byte its HELLO's**: a peer that accepts without checking is refused by the bench, with the same error names. So a mismatched version, step or set of values never reaches the first step.
2. **The steps.** Step `k` counts from 0 and goes up by one. The bench sends one STEP and waits for its REPLY before anything else: there is exactly one message in flight. A REPLY must carry the STEP's `k` and exactly the declared number of values.
3. **The end.** The bench sends BYE and gives the peer 1 s to exit with status 0. After an error, the bench sends nothing more and kills the peer's process group at once.

What a STEP's values mean, and when in the bench's step they are taken, is the application's to document. In `otk-flywheel` the bench sends the flywheel's speed at the start of step `k` and applies the peer's torque during step `k`.

## Errors

The first error ends the run. Each has a name that the bench's message begins with (`co-simulation <name>: ...`, `otk_cosim_error_name()`) and that the reference peer's `CosimError.name` carries:

| Name | When | Detected |
|---|---|---|
| `version` | the two sides speak different protocol versions | at the handshake, by either side |
| `step` | the two sides declare different step lengths | at the handshake, by either side |
| `vectors` | the named values differ, in number, name or order | at the handshake, by either side |
| `refused` | the peer refused for a reason of its own (reason 4) | at the handshake |
| `timeout` | no answer in time: **500 ms** for a REPLY, 10 s for the HELLO's answer (a peer may load a model first); both can be set (`OtkCosimTimeouts`) | by the bench |
| `peer_exited` | the peer closed the link or ended; the message gives its exit status when it has one | by the bench, at once |
| `protocol` | a malformed message, a wrong kind, a REPLY for another step | by either side |
| `nonfinite` | a NaN or an infinity in a STEP or a REPLY | by either side |
| `system` | the OS refused: the socket, or starting the peer (a program that does not exist) | by the bench |

So **a peer that goes silent fails the run within 1 s** (the 500 ms default) **and one that exits fails it at once**, each with its name. Both are tested (`test_cosim_link`, and `otk-flywheel`'s `example_flywheel_cosim_timeout` and `_peer_exits`, exit code 6).

## Determinism

The bench reads a clock only to bound how long it waits. With the free-run driver and a peer that reads no clock, a co-simulated run is deterministic: two runs of `otk-flywheel` with `cosim_load.py` give the same trace byte for byte (`example_flywheel_cosim_deterministic`, in CI). Across machines the bench's C and the peer's arithmetic can each differ; open-tick does not claim more than one machine.

## Measured round trip

`otk-cosim-probe` is a bench that times each `otk_cosim_step()`, from the STEP's send to the REPLY's decode, over 20 000 exchanges after 100 to warm up. Its values are the sizes the crane needs: 16 to the peer, 24 back.

```
otk-cosim-probe -- python3 -I tools/cosim/otk_cosim.py --to-peer 16 --to-bench 24   # the reference peer in Python
otk-cosim-probe --c-peer                                                             # an echo peer in C: the transport's floor
```

| Where | Peer | p50 | p90 | p99 | max |
|---|---|---|---|---|---|
| CI, `ubuntu-latest`, 4 CPUs, Python 3.10.22 ([run 47821266261](https://github.com/Open-Heavy-Machinery/open-tick/actions/runs/47821266261), 2026-12-07) | Python | 25.4 µs | 30.3 µs | 40.5 µs | 1301 µs |
| The same, Python 3.14.10 | Python | 24.6 µs | 28.0 µs | 40.7 µs | 407 µs |
| The same, both jobs | C | 18.9–19.0 µs | 19.6–21.4 µs | 28.0–30.3 µs | 144–1028 µs |
| The maintainer's laptop (`david-asus`, 2026-12-07), three runs | Python | 9.5–9.9 µs | 10.3–17.8 µs | 19.0–26.0 µs | 219–356 µs |
| The same | C | 5.5 µs | 10.0 µs | 17.0 µs | 301 µs |

The design measured 4.5 µs at p50 between two Python processes over the same kind of socket, with no protocol: no header, no check of the step or of the values. The reference peer's codec costs about 1.7 µs of each exchange, and the bench's `poll()` before each receive a little more. Against MuJoCo's crane, about 420 µs per 10 ms step on the same laptop, the link is about 2 % of a step. CI's runners are virtual machines, where switching between two processes costs more: the floor with a C peer is about 19 µs there, and the Python peer adds about 6 µs. Every CI run uploads its figures (artifacts `cosim-round-trip-python-*`, with every exchange in nanoseconds).

## What version 1 does not do

- No network transport, and no peer started by hand: the bench starts the peer. *(planned only if an application needs it)*
- No value types other than binary64, and no vectors whose size changes during a run.
- No real time of its own: a paced run is paced by the bench's driver.
- Linux only, like the rest of open-tick's host zone; the codec in `core/` builds anywhere.
