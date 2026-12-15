# Contributing to open-tick

Pull requests are welcome, from people and from AI agents. This page says how to set up, what to run before you open one, and the rules that keep open-tick a core every machine can trust. A well-argued issue is worth as much as a pull request: the organisation's templates ask for what helps.

## Set up

A C11 compiler, CMake 3.20 or newer, and `python3` 3.10 to 3.14. The host zone (pacer, drivers, SocketCAN, the co-simulation transport) needs Linux; `core/` builds anywhere.

```sh
tools/profile/install.sh        # the profile compiler's Python: a venv in ~/.cache, PyYAML pinned by SHA-256, no sudo
cmake -S . -B build -DOTK_WERROR=ON
cmake --build build -j
```

## Checks before a pull request

CI runs every one of these on each push ([`.github/workflows/ci.yml`](.github/workflows/ci.yml)), and its result is the reference: a figure that depends on the compiler is CI's, not your machine's.

| # | What | Run it locally | CI job |
|---|---|---|---|
| 1 | Build and test, warnings as errors | `ctest --test-dir build --output-on-failure` | `host`: gcc and clang, Debug and Release |
| 2 | Sanitizers | configure with clang and `-fsanitize=address,undefined,float-cast-overflow -fno-sanitize-recover=all` (the job's exact flags), then 1 | `sanitizers` |
| 3 | The dependency rule | `tools/check_deps.sh` | `dependencies` |
| 4 | Every symbol of `core/include/opentick/` documented | `tools/api_docs.sh build/api` (Doxygen pinned, into `~/.cache`) | `api` |
| 5 | The profile compiler | `"$(tools/profile/install.sh)" -I -B -m unittest discover -v -s tools/profile/tests` | `profiles`: Ubuntu and macOS (macOS on `main` and tags only), Python 3.10 and 3.14 |
| 6 | Tests that can fail | `tools/mutation_check.sh` (the SocketCAN mutations need `vcan0`; see its header) | `mutation`, in four shards; skipped when only docs change |
| 7 | The SocketCAN bridge | create `vcan0` (or `unshare -rn`), then `./build/tests/test_socketcan` and `./build/tests/test_hard_can` | `socketcan` |
| 8 | The co-simulation link | `ctest --test-dir build -R cosim --output-on-failure` | `cosim`, Python 3.10 and 3.14 |
| 9 | The gateware, if you touched `gateware/` | `gateware/tang_nano_20k/sim/run.sh build` and `sim/mutations.sh build` (Icarus Verilog) | `gateware`, which also builds the bitstream twice and compares |
| 10 | The README and the guide, verbatim | their commands, as written | `readme` |
| 11 | `core/` on a non-Linux host | the same as 1, on macOS | `core-only` (on `main` and tags only) |

If you cannot run one of them (no `vcan`, no macOS), say so in the pull request; CI will. The macOS jobs run only once the change is on `main`, because hosted macOS runners can leave a pull request queued for a long time.

## Rules that keep it a core

1. **open-tick never depends on an application.** `core/` is ISO C with no I/O beyond the `FILE *` a caller passes, no clock and no allocation; nothing here includes an application's header (`tools/check_deps.sh`). Applications depend on open-tick, never the other way round.
2. **The pull rule.** open-tick builds only what an application's current milestone needs. A feature with no application asking for it waits.
3. **Simulated time never reads a clock.** The machine owns time, in `uint64_t` nanoseconds; a driver decides how fast it passes. Formats never assume a step: the step belongs to the application.
4. **A test that cannot fail proves nothing.** A behaviour applications rely on gets a mutation in `tools/mutation_check.sh`, caught by a test; every survivor is classified with its reason. Mutate a scratch copy, never the working tree.
5. **A test that waits on a socket, a process or a thread has a timeout,** so a failing test fails instead of hanging a job. Stop a process by its id or group, never with a `pkill -f` pattern that can match the shell running it.
6. **Every public symbol of `core/` is documented** in its header: the header's comment is the only home of what it does.
7. **Every value in a profile has its provenance**; a value without one fails the build.
8. **Formats are contracts.** A change to the trace, verdict, frame-log, profile, bridge or co-simulation formats is a change for every application and for open-rig: say so, and version it.
9. **Nothing stronger than the code.** What does not exist yet is marked *(planned)*. Figures in a document or a pull request are copied from the output or the file that holds them.

## Pull requests

- **Description**, in English, with the organisation's template: what changes, the checks above with their results, and the public pages it makes stale (the wiki, the website, the profile).
- **Commits** in English, in the repository's style (`area: what changed`). If an AI agent helped, say so with an `Assisted by:` trailer naming it.
- **Ready for review** only once CI is green on the last commit.
