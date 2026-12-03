# The profile format

A profile is a YAML file that describes a machine, or a part of one, by its **parameters, wiring, provenance and fidelity requirements: never its equations**. The equations stay in C. open-tick's profile compiler, [`tools/profile/otk_profile.py`](../tools/profile/otk_profile.py), checks profiles against the application's schema and generates, at build time and into the build directory:

- **C initialisers** for the structs the schema names;
- **the machine-side fidelity file** (`otk-fidelity 1`, [bridge-protocol.md §7](bridge-protocol.md#7-the-fidelity-contract-version-1));
- **the tables of the application's parameter document**, between markers. The document stays committed, and a test fails while a table differs from the profiles.

This document is the contract. The format's version is **`otk-profile 1`**, the schema's **`otk-profile-schema 1`**; both are the first line of their files. A change that a version 1 compiler would read differently is a new version.

`otk-flywheel`'s machine is a profile: its schema is [examples/flywheel/profiles/schema.yml](../examples/flywheel/profiles/schema.yml), its profile [examples/flywheel/profiles/flywheel.yml](../examples/flywheel/profiles/flywheel.yml) and its document [examples/flywheel/parameters.md](../examples/flywheel/parameters.md). Every field type is exercised by [tests/profile/](../tests/profile/).

## Who owns what

| What | Where | Owner |
|---|---|---|
| The compiler, this format, the strict loader | `tools/profile/` | open-tick |
| The schema: sections, structs, units, ranges, provenance labels | in the application (open-crank: `profiles/schema.yml` *(planned, v0.5)*) | the application |
| The profiles | in the application (open-crank: `profiles/engines/*.yml`, `profiles/machines/*.yml` *(planned, v0.5)*) | the application |
| The structs the C fills | the application's headers, named in the schema | the application |

The compiler runs only for applications that use profiles: open-tick's `core/` stays ISO C with no new dependency, and an application that includes open-tick without profiles needs no Python.

## Installing and running

```sh
tools/profile/install.sh          # a venv in ~/.cache/open-tick/profile, PyYAML pinned by SHA-256; prints its python
```

It needs `python3` 3.10 to 3.14 and no sudo; `--check` installs nothing and exits 1 if the venv is missing or was built from another lock. The directory is `$OTK_PROFILE_DIR`, or `${XDG_CACHE_HOME:-~/.cache}/open-tick/profile`.

```sh
PY=$(tools/profile/install.sh)
$PY tools/profile/otk_profile.py check    --schema S P.yml...
$PY tools/profile/otk_profile.py c        --schema S --out build/gen/profiles P.yml...   # profiles.h, profiles.c
$PY tools/profile/otk_profile.py fidelity --schema S --profile NAME --out f.csv P.yml...
$PY tools/profile/otk_profile.py doc      --schema S --doc parameters.md (--check | --write) P.yml...
```

Every profile a run needs is given on the command line: a reference names a profile given there. An error names the file, the line and the key, and exits 1; a usage error exits 2. With `step_ms`'s provenance left out of the flywheel's profile:

```
otk_profile.py: profiles/flywheel.yml:28: machine.step_ms: missing key 'provenance'
```

**In CMake**, [`tools/profile/OtkProfile.cmake`](../tools/profile/OtkProfile.cmake):

```cmake
include(path/to/open-tick/tools/profile/OtkProfile.cmake)
otk_profile_c(TARGET my_sim SCHEMA profiles/schema.yml PROFILES profiles/a.yml OUT ${CMAKE_CURRENT_BINARY_DIR}/gen/my_profiles)
otk_profile_fidelity(NAME my_fidelity SCHEMA profiles/schema.yml PROFILE a PROFILES profiles/a.yml OUT <file.csv>)
otk_profile_doc_test(NAME my_parameters_doc SCHEMA profiles/schema.yml DOC docs/parameters.md PROFILES profiles/a.yml)
```

The C is regenerated whenever the schema, a profile or the compiler changes. The Python is `OTK_PROFILE_PYTHON`, by default the installer's venv; configuring stops and says what to run if it is missing, or if the venv was built from another `requirements.lock`.

## The YAML the loader accepts

PyYAML parses; the compiler turns the parsed nodes into values itself, so that YAML 1.1's surprises never reach a profile. These are errors, each with its file, line and key:

| Written | Why it is refused |
|---|---|
| a key twice in one mapping | PyYAML keeps the last one silently |
| `yes`, `no`, `on`, `off`, `y`, `n` (any case) unquoted | YAML 1.1 reads them as booleans. Booleans are `true` and `false` only; quote the word to mean the word |
| `010`, `00.5` | a leading zero: octal in YAML 1.1 |
| `1_000`, `1:30` | YAML 1.1's digit separators and base 60 |
| `.inf`, `.nan` | every number is finite |
| a key that is not a plain name, or `<<` | keys are names (letters, digits, `_`, `-`, `.`); merge keys are not allowed |
| a tag (`!!binary`, `!!python/…`, `!custom`) | values are plain YAML |
| a file with no document or more than one | one file, one document |
| an unknown key, a missing key | everything the schema declares is present, and nothing else |
| a wrong type, a value out of its range | per the schema, below |

A **quoted** scalar is always a string. An unquoted one is, in order: nothing (`null`, `~`, empty), a boolean (`true`, `false`), a whole number (`42`, `-3`, `0x1F`), a number with a fraction or an exponent (`0.5`, `.5`, `7.`, `1e3`, `2.5E-7`), or else a string. A whole number is accepted where a number with a fraction is expected (`3000` for 3000.0); the reverse is an error.

## A schema

```yaml
otk-profile-schema: 1
application: otk-flywheel          # for people
provenance:                        # the closed set of labels, each with its meaning
  Estimate: Engineering judgement, with the reasoning given.
  Choice: A decision of the example, not a property of any real machine.
  Derived: Computed from other entries.
c:
  include: [flywheel_params.h]     # the headers that declare the structs
kinds:                             # the kinds of profile
  machine:
    sections:
      plant:
        title: The DC motor and the flywheel        # optional, for people
        c: {type: FlywheelPlant, name: "PLANT_{NAME}"}
        fields:
          inertia_kgm2: {type: real, unit: kg·m², min: 0.000001}
      fidelity:
        fidelity: {source: otk-flywheel}
```

- **`provenance`:** labels start with a capital letter. A profile's value carries exactly one of them.
- **`kinds`:** each kind lists its sections. A **struct section** becomes one `const` struct per profile: `c.type` is the C type, and `c.name` the variable's name, where `{NAME}` is the profile's name in upper case (`PLANT_FLYWHEEL`). A **fidelity section** (`fidelity: {source: …}`) has rows instead of fields and becomes the fidelity file; a kind has at most one. A section marked **`optional: true`** may be left out of a profile: then no struct is generated for it (open-crank: an engine with no Level 2 numbers).
- **Fields** are generated in the schema's order, as designated initialisers (`.inertia_kgm2 = 0.002,`). `c:` renames the C member when it differs from the field's name.

### Field types

| `type` | YAML value | C | Keys besides `type` |
|---|---|---|---|
| `real` | a number | a `double` literal that parses to the same bits | `unit`, `min`, `max` |
| `int` | a whole number | decimal, or `0x…` | `unit`, `min`, `max`, `format: hex` |
| `uint` | a whole number, not negative | `10U`, or `0x00U` | `unit`, `min`, `max`, `format: hex` |
| `bool` | `true`, `false` | `true`, `false` | |
| `string` | a string, no control characters | a C string literal | |
| `enum` | one of the labels | the label's C identifier | `values: {label: C_IDENTIFIER, …}` |
| `curve` | `[[x, y], …]`, x strictly increasing | two `static const double` arrays and `{ .x = …, .y = …, .n = N }` | `x`/`y: {unit, min, max}`, `members: {x, y, n}` (the C member names), `min_points` (default 2) |
| `ref` | the name of another profile of `kind` | `&` that profile's `section` struct | `kind`, `section`, `optional` |
| `list` | a list of `item`s | a `static const <c_type>` array, and its length in `count_member` | `item` (a field type: not a list or a curve), `c_type`, `count_member`, `min_len` (default 1), `max_len` |
| `record` | a mapping of its `fields` | a nested initialiser | `fields` |

Every type also takes `doc` (for people) and `c` (the C member name).

**An optional ref** (`optional: true`) is `NULL` in C when its value is `null`, or when the profile it names leaves out the (optional) section it points to; the C reading it checks for `NULL`. A ref that is not optional to a profile without that section is an error, and so is `null`.

## A profile

```yaml
otk-profile: 1
kind: machine
name: flywheel                     # the file's name without .yml; lower case
description: …                     # optional, for people

plant:                             # one key per section of the kind, no more
  inertia_kgm2:
    value: 0.002
    provenance: Choice
    note: Small enough that a step of target speed settles within a second.
```

- **Every value carries a provenance.** A leaf is a mapping of `value`, `provenance` and an optional one-line `note` (fold a long one with `>-`). A bare value has no provenance and is an error; so are a missing `provenance` and a label the schema does not define.
- **A `record`** is a mapping of its fields, each a leaf; **a `list` of records** is a list of such mappings. Their leaves carry their own provenance.
- **A `list` of scalars** is one leaf: its whole `value` has one provenance. **A `curve`** is either one leaf (`value: [[x, y], …]`, one provenance for every point) or a list of points that each carry their own: `points: [{x: …, y: …, provenance: …, note: …}, …]`. The two give the same C.
- **An optional section** may be left out; every other section is required.
- **A fidelity section** is a list of rows. Each row has `signal`, `direction` (`to_dut`, `from_dut`), `transport` (`rotary`, `capture`, `analog`, `level`), `provenance`, an optional `note`, and any of `max_rate_hz`, `resolution_ns`, `latency_ns`, `jitter_ns` (whole numbers) and `logic_v` (volts, at most three decimals). A column left out is empty in the file: no requirement. Signals are unique.

## What is generated

**C.** `<out>.h` includes `<stdbool.h>`, `<stddef.h>`, `<stdint.h>` and the schema's headers, and declares `extern const <type> <NAME>;` for every struct section of every profile given. `<out>.c` defines them, profile by profile in name order. Doubles are printed with Python's `repr`, the shortest decimal that parses back to the same double, so a value written in a profile gives the same bits as the same literal written in C, and a trace stays byte-identical when a hand-written struct moves to a profile. The files are rewritten only when their content changes.

**The fidelity file.**

```
# otk-fidelity 1; side=machine; source=otk-flywheel
signal,direction,transport,max_rate_hz,resolution_ns,latency_ns,jitter_ns,logic_v
wheel,to_dut,rotary,2900,100,,,3.3
speed_analog,to_dut,analog,,,,,
```

`source` is the schema's. Rows are in the profile's order.

**Document tables.** In a Markdown document, a table is marked by two lines, each alone on its line:

```
<!-- profile:flywheel.plant -->
<!-- /profile -->
```

`doc --write` replaces what lies between them with the generated table; `doc --check` fails, naming the first line that differs, while they differ. A struct section's table has the columns Parameter, Value (with its unit), Provenance and Notes; a record's fields are named `band.lo`, a list item's `engines[0].address`, and a curve is shown as `600 → 950, 1000 → 1280`, one row per run of consecutive points with the same provenance and note. An optional ref left empty shows `none`. A fidelity section's table has one column per fidelity column, then Provenance and Notes. Text outside the markers is the document's own. A marker naming a profile not given, a section its kind lacks, or an optional section the profile leaves out, is an error.

## Why

- **Profiles, not C, for a machine's description.** A machine's wiring (instances, addresses, links) and the provenance of each number are reviewable in one file, and the provenance is checked, where a hand-written parameter document is not (open-crank v0.5, `ROADMAP.md`).
- **YAML with a strict loader.** YAML is readable and takes comments; its 1.1 surprises (`no` as false, silent duplicate keys) are the reason for the loader's rules.
- **The compiler is Python, outside `core/`.** It runs at build time on the host. PyYAML is pinned by SHA-256 in [`tools/profile/requirements.lock`](../tools/profile/requirements.lock) and installed into a venv of its own, as the FPGA toolchain is.
