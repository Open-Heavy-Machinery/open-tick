# SPDX-License-Identifier: Apache-2.0
"""Tests of open-tick's profile compiler (tools/profile/otk_profile.py).

Every rule of the strict loader and of provenance has a test that a profile
breaking it fails, and that the error names the file, the line and the key
(docs/profile-format.md). Run with the installer's Python:

    "$(tools/profile/install.sh)" -I -B -m unittest discover -s tools/profile/tests
"""

import os
import struct
import sys
import tempfile
import textwrap
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(HERE)))
sys.path.insert(0, os.path.dirname(HERE))

import otk_profile as op  # noqa: E402

SCHEMA = """\
otk-profile-schema: 1
application: test
provenance:
  Choice: A choice.
  Estimate: An estimate.
c:
  include: [t.h]
kinds:
  engine:
    sections:
      plant:
        c: {type: TPlant, name: "PLANT_{NAME}"}
        fields:
          inertia: {type: real, unit: kg·m², min: 0, max: 100}
          step_ms: {type: uint, min: 1, max: 1000}
          address: {type: uint, format: hex, max: 253}
          offset: {type: int, min: -10, max: 10}
          enabled: {type: bool}
          label: {type: string}
          mode: {type: enum, values: {idle: T_IDLE, run: T_RUN}}
          torque: {type: curve, x: {unit: rpm, min: 0}, y: {unit: Nm}}
      fidelity:
        fidelity: {source: test 1}
  machine:
    sections:
      wiring:
        c: {type: TMachine, name: "MACHINE_{NAME}"}
        fields:
          engine: {type: ref, kind: engine, section: plant}
          engines:
            type: list
            c_type: TInst
            count_member: count
            max_len: 2
            item:
              type: record
              fields:
                address: {type: uint, format: hex, max: 253}
"""

ENGINE = """\
otk-profile: 1
kind: engine
name: six
plant:
  inertia: {value: 1.85, provenance: Estimate, note: A note.}
  step_ms: {value: 10, provenance: Choice}
  address: {value: 0x00, provenance: Choice}
  offset: {value: -3, provenance: Choice}
  enabled: {value: true, provenance: Choice}
  label: {value: "six", provenance: Choice}
  mode: {value: run, provenance: Choice}
  torque: {value: [[600, 950], [1000, 1280]], provenance: Estimate}
fidelity:
  - {signal: crank, direction: to_dut, transport: rotary, max_rate_hz: 2400, logic_v: 3.3, provenance: Choice}
"""

MACHINE = """\
otk-profile: 1
kind: machine
name: single
wiring:
  engine: {value: six, provenance: Choice}
  engines:
    - address: {value: 0x00, provenance: Choice}
"""


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = self.tmp.name

    def tearDown(self):
        self.tmp.cleanup()

    def write(self, name, text):
        path = os.path.join(self.dir, name)
        with open(path, "w", encoding="utf-8") as fp:
            fp.write(text)
        return path

    def load(self, engine=ENGINE, machine=MACHINE, schema=SCHEMA):
        s = self.write("schema.yml", schema)
        paths = [self.write("six.yml", engine)]
        if machine is not None:
            paths.append(self.write("single.yml", machine))
        return op.load_all(s, paths)

    def fails(self, message_part, line=None, key=None, file="six.yml", **kw):
        """The load fails; the error names the file, the line and the key."""
        with self.assertRaises(op.ProfileError) as cm:
            self.load(**kw)
        e = cm.exception
        self.assertIn(message_part, e.message, str(e))
        self.assertEqual(os.path.basename(e.file), file, str(e))
        if line is not None:
            self.assertEqual(e.line, line, str(e))
        if key is not None:
            self.assertEqual(e.key, key, str(e))
        return e


def engine_with(old, new):
    assert old in ENGINE, old
    return ENGINE.replace(old, new, 1)


class TestValid(Base):
    def test_loads(self):
        schema, profiles = self.load()
        p = profiles["six"].sections["plant"]
        self.assertEqual(p["inertia"].value, 1.85)
        self.assertEqual(p["inertia"].provenance, "Estimate")
        self.assertEqual(p["inertia"].note, "A note.")
        self.assertEqual(p["address"].value, 0)
        self.assertEqual(p["torque"].value, [(600.0, 950.0), (1000.0, 1280.0)])

    def test_the_files_of_the_repository_load(self):
        fly = os.path.join(ROOT, "examples", "flywheel", "profiles")
        op.load_all(os.path.join(fly, "schema.yml"), [os.path.join(fly, "flywheel.yml")])
        t = os.path.join(ROOT, "tests", "profile")
        op.load_all(os.path.join(t, "schema.yml"), [os.path.join(t, n) for n in ("six.yml", "vee.yml", "pair.yml")])


class TestStrictLoader(Base):
    def test_duplicate_key(self):
        e = self.fails("duplicate key (first on line 5)", line=6, key="plant.inertia",
                       engine=engine_with("  step_ms:", "  inertia: {value: 2, provenance: Choice}\n  step_ms:"))
        self.assertIn("six.yml:6: plant.inertia:", str(e))

    def test_duplicate_key_inside_a_leaf(self):
        self.fails("duplicate key", line=5, key="plant.inertia.value",
                   engine=engine_with("{value: 1.85, provenance: Estimate, note: A note.}",
                                      "{value: 1.85, value: 2, provenance: Estimate}"))

    def test_yaml11_booleans_where_a_number_is_expected(self):
        for word in ("on", "off", "yes", "no", "y", "n", "On", "NO"):
            with self.subTest(word=word):
                self.fails(f"'{word}' is a YAML 1.1 boolean", line=6,
                           engine=engine_with("{value: 10, provenance: Choice}", "{value: %s, provenance: Choice}" % word))

    def test_yaml11_boolean_where_a_string_is_expected(self):
        self.fails("'no' is a YAML 1.1 boolean", line=10, engine=engine_with('{value: "six"', "{value: no"))

    def test_yaml11_boolean_where_a_bool_is_expected(self):
        self.fails("'yes' is a YAML 1.1 boolean", line=9, engine=engine_with("{value: true", "{value: yes"))

    def test_quoted_boolean_word_is_a_string(self):
        _, profiles = self.load(engine=engine_with('{value: "six"', '{value: "no"'))
        self.assertEqual(profiles["six"].sections["plant"]["label"].value, "no")

    def test_yaml11_numbers(self):
        for text, what in (("010", "leading zero"), ("1_000", "'_'"), ("1:30", "sexagesimal"),
                           (".inf", "not a finite number"), ("-.inf", "not a finite number"),
                           (".nan", "not a finite number"), ("00.5", "leading zero")):
            with self.subTest(text=text):
                self.fails(what, line=5,
                           engine=engine_with("{value: 1.85,", "{value: %s," % text))

    def test_numbers_that_are_fine(self):
        for text, expected in (("0", 0.0), ("0.5", 0.5), ("-0.25", -0.25), ("1e3", 1000.0), ("2.5E-7", 2.5e-7),
                               (".5", 0.5), ("+3", 3.0), ("7.", 7.0)):
            with self.subTest(text=text):
                _, profiles = self.load(engine=engine_with("{value: 1.85,", "{value: %s," % text),
                                        schema=SCHEMA.replace("min: 0, max: 100}", "min: -10, max: 10000}"))
                self.assertEqual(profiles["six"].sections["plant"]["inertia"].value, expected)

    def test_hex_for_whole_numbers(self):
        _, profiles = self.load(engine=engine_with("{value: 0x00,", "{value: 0xFD,"))
        self.assertEqual(profiles["six"].sections["plant"]["address"].value, 253)

    def test_unknown_key_in_a_section(self):
        self.fails("unknown key", line=6, key="plant.stepms",
                   engine=engine_with("  step_ms:", "  stepms: {value: 1, provenance: Choice}\n  step_ms:"))

    def test_unknown_key_in_a_leaf(self):
        self.fails("unknown key", line=6, key="plant.step_ms.unit",
                   engine=engine_with("{value: 10, provenance: Choice}", "{value: 10, provenance: Choice, unit: ms}"))

    def test_unknown_top_level_key(self):
        self.fails("unknown key", key="extra", engine=ENGINE + "extra: 1\n")

    def test_missing_key(self):
        self.fails("missing key 'step_ms'", line=4, key="plant",
                   engine=engine_with("  step_ms: {value: 10, provenance: Choice}\n", ""))

    def test_missing_section(self):
        self.fails("missing key 'fidelity'", line=1, engine=ENGINE[:ENGINE.index("fidelity:")])

    def test_missing_value(self):
        self.fails("missing key 'value'", line=6, key="plant.step_ms",
                   engine=engine_with("{value: 10, provenance: Choice}", "{provenance: Choice}"))

    def test_wrong_types(self):
        cases = (
            ("{value: 1.85,", '{value: "1.85",', "expected a number, found a string", 5),
            ("{value: 1.85,", "{value: true,", "expected a number, found a boolean", 5),
            ("{value: 10,", "{value: 10.5,", "expected a whole number, found a number with a fraction", 6),
            ("{value: 10,", "{value: 10.0,", "expected a whole number", 6),
            ("{value: true,", "{value: 1,", "expected true or false, found a whole number", 9),
            ('{value: "six",', "{value: 6,", "expected a string, found a whole number", 10),
            ("{value: 1.85,", "{value: [1],", "expected a number, found a list", 5),
            ("{value: 1.85,", "{value: ~,", "expected a number, found nothing", 5),
        )
        for old, new, msg, line in cases:
            with self.subTest(new=new):
                self.fails(msg, line=line, engine=engine_with(old, new))

    def test_out_of_range(self):
        self.fails("101.0 is above the maximum, 100", line=5, engine=engine_with("{value: 1.85,", "{value: 101,"))
        self.fails("-1.0 is below the minimum, 0", line=5, engine=engine_with("{value: 1.85,", "{value: -1,"))
        self.fails("is below the minimum, 1", line=6, engine=engine_with("{value: 10,", "{value: 0,"))
        self.fails("254 is above the maximum, 253", line=7, engine=engine_with("{value: 0x00,", "{value: 0xFE,"))
        self.fails("-11 is below the minimum, -10", line=8, engine=engine_with("{value: -3,", "{value: -11,"))

    def test_negative_uint(self):
        schema = SCHEMA.replace("step_ms: {type: uint, min: 1, max: 1000}", "step_ms: {type: uint}")
        self.fails("negative", line=6, schema=schema, engine=engine_with("{value: 10,", "{value: -1,"))

    def test_enum(self):
        self.fails("'walk' is not one of idle, run", line=11, engine=engine_with("{value: run,", "{value: walk,"))

    def test_curve(self):
        self.fails("x values increase strictly", line=12,
                   engine=engine_with("[[600, 950], [1000, 1280]]", "[[600, 950], [600, 1280]]"))
        self.fails("at least 2 points", line=12, engine=engine_with("[[600, 950], [1000, 1280]]", "[[600, 950]]"))
        self.fails("a point is [x, y]", line=12, engine=engine_with("[[600, 950], [1000, 1280]]", "[[600, 950, 1], [1000, 1]]"))
        self.fails("x = -1.0 is below the minimum", line=12,
                   engine=engine_with("[[600, 950], [1000, 1280]]", "[[-1, 950], [1000, 1280]]"))

    def test_multiline_note(self):
        self.fails("a note is one line", key="plant.inertia.note",
                   engine=engine_with("note: A note.}", 'note: "two\\nlines"}'))

    def test_folded_note_is_one_line(self):
        _, profiles = self.load(engine=engine_with("{value: 1.85, provenance: Estimate, note: A note.}",
                                                   "\n    value: 1.85\n    provenance: Estimate\n    note: >-\n      folded\n      note"))
        self.assertEqual(profiles["six"].sections["plant"]["inertia"].note, "folded note")

    def test_tags_are_refused(self):
        self.fails("tag", line=5, engine=engine_with("{value: 1.85,", "{value: !!binary aGVsbG8=,"))
        self.fails("tag", line=5, engine=engine_with("{value: 1.85,", "{value: !!python/tuple [1],"))
        self.fails("tag", line=5, engine=engine_with("{value: 1.85,", "{value: !custom 1,"))

    def test_merge_keys_are_refused(self):
        self.fails("merge keys", engine=engine_with("  step_ms: {value: 10, provenance: Choice}",
                                                    "  step_ms: {<<: {value: 10}, provenance: Choice}"))

    def test_quoted_key_is_refused(self):
        self.fails("plain (unquoted) string", line=6,
                   engine=engine_with("  step_ms: {value: 10", '  "step_ms": {value: 10'))

    def test_one_document(self):
        self.fails("exactly one YAML document", engine=ENGINE + "---\nfoo: 1\n")
        self.fails("exactly one YAML document", engine="")

    def test_invalid_yaml(self):
        self.fails("not valid YAML", line=5, engine=engine_with("{value: 1.85,", "{value: [1.85,"))

    def test_name_is_the_file_name(self):
        self.fails("the name is the file's name", line=3, key="name", engine=engine_with("name: six", "name: seven"))

    def test_unknown_kind(self):
        self.fails("unknown kind", line=2, key="kind", engine=engine_with("kind: engine", "kind: pump"))

    def test_format_version(self):
        self.fails("this compiler reads version 1", line=1, engine=engine_with("otk-profile: 1", "otk-profile: 2"))


class TestProvenance(Base):
    def test_missing_provenance(self):
        e = self.fails("missing key 'provenance'", line=6, key="plant.step_ms",
                       engine=engine_with("{value: 10, provenance: Choice}", "{value: 10}"))
        self.assertIn("six.yml:6: plant.step_ms: missing key 'provenance'", str(e))

    def test_bare_value_has_no_provenance(self):
        self.fails("expected a mapping, found a whole number", line=6, key="plant.step_ms",
                   engine=engine_with("{value: 10, provenance: Choice}", "10"))

    def test_unknown_provenance(self):
        self.fails("unknown provenance 'Guess' (known: Choice, Estimate)", line=6, key="plant.step_ms.provenance",
                   engine=engine_with("{value: 10, provenance: Choice}", "{value: 10, provenance: Guess}"))

    def test_provenance_is_case_sensitive(self):
        self.fails("unknown provenance 'choice'", line=6,
                   engine=engine_with("{value: 10, provenance: Choice}", "{value: 10, provenance: choice}"))

    def test_missing_provenance_in_a_list_item(self):
        self.fails("missing key 'provenance'", line=7, key="wiring.engines.0.address", file="single.yml",
                   machine=MACHINE.replace("{value: 0x00, provenance: Choice}", "{value: 0x00}"))

    def test_missing_provenance_in_a_fidelity_row(self):
        self.fails("missing key 'provenance'", line=14, key="fidelity.0",
                   engine=engine_with("logic_v: 3.3, provenance: Choice}", "logic_v: 3.3}"))

    def test_the_compiler_exits_1_and_names_it(self):
        s = self.write("schema.yml", SCHEMA)
        p = self.write("six.yml", engine_with("{value: 10, provenance: Choice}", "{value: 10}"))
        import contextlib
        import io
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            rc = op.main(["c", "--schema", s, "--out", os.path.join(self.dir, "gen"), p])
        self.assertEqual(rc, 1)
        self.assertIn("six.yml:6: plant.step_ms: missing key 'provenance'", err.getvalue())
        self.assertFalse(os.path.exists(os.path.join(self.dir, "gen.c")))


class TestRefsAndLists(Base):
    def test_ref_to_a_missing_profile(self):
        self.fails("no profile named 'vee'", line=5, key="wiring.engine.value", file="single.yml",
                   machine=MACHINE.replace("{value: six,", "{value: vee,"))

    def test_ref_to_the_wrong_kind(self):
        self.fails("'single' is a machine, not a engine", file="single.yml",
                   machine=MACHINE.replace("{value: six,", "{value: single,"))

    def test_list_too_long(self):
        three = MACHINE + "    - address: {value: 0x01, provenance: Choice}\n" * 2
        self.fails("at most 2 item(s)", file="single.yml", machine=three)

    def test_list_too_short(self):
        self.fails("at least 1 item(s)", file="single.yml",
                   machine=MACHINE[:MACHINE.index("  engines:")] + "  engines: []\n")


class TestFidelity(Base):
    def test_rows(self):
        bad = (
            ("direction: to_dut", "direction: both", "'both' is not one of to_dut, from_dut"),
            ("transport: rotary", "transport: pwm", "'pwm' is not one of"),
            ("max_rate_hz: 2400", "max_rate_hz: -1", "not negative"),
            ("max_rate_hz: 2400", "max_rate_hz: 2400.5", "a whole number"),
            ("logic_v: 3.3", "logic_v: 3.3333", "at most three decimals"),
            ("logic_v: 3.3", "logic_v: 0", "above zero"),
            ("signal: crank", "signal: Crank", "not a signal name"),
        )
        for old, new, msg in bad:
            with self.subTest(new=new):
                self.fails(msg, line=14, engine=engine_with(old, new))

    def test_duplicate_signal(self):
        row = ENGINE[ENGINE.index("  - {signal"):]
        self.fails("already declared", line=15, engine=ENGINE + row)

    def test_text(self):
        schema, profiles = self.load()
        self.assertEqual(op.fidelity_text(schema, profiles["six"]),
                         "# otk-fidelity 1; side=machine; source=test 1\n"
                         "signal,direction,transport,max_rate_hz,resolution_ns,latency_ns,jitter_ns,logic_v\n"
                         "crank,to_dut,rotary,2400,,,,3.3\n")


class TestSchema(Base):
    def test_schema_errors(self):
        cases = (
            ("{type: real, unit: kg·m², min: 0, max: 100}", "{type: double}", "unknown type 'double'"),
            ("{type: uint, min: 1, max: 1000}", "{type: uint, min: -1}", "never negative"),
            ("{type: uint, min: 1, max: 1000}", "{type: uint, values: {a: B}}", "not a key of a 'uint' field"),
            ('name: "PLANT_{NAME}"', 'name: "PLANT"', "needs {NAME}"),
            ("Choice: A choice.", "choice: A choice.", "starts with a capital"),
            ("section: plant}", "section: wiring2}", "not a struct section"),
        )
        for old, new, msg in cases:
            with self.subTest(new=new):
                self.assertIn(old, SCHEMA)
                self.fails(msg, file="schema.yml", schema=SCHEMA.replace(old, new, 1))


class TestC(Base):
    def test_reals_round_trip_bit_for_bit(self):
        for x in (0.1, 1.85, 0.002, 1e-300, 5e-324, 1.7976931348623157e308, 123456789.123456789, 2.0 / 3.0,
                  -0.0, 3000.0, 1e16, 0.30000000000000004):
            with self.subTest(x=x):
                lit = op.c_real(x)
                self.assertEqual(struct.pack("<d", float(lit)), struct.pack("<d", x), lit)
                self.assertTrue("." in lit or "e" in lit, lit)

    def test_c_string(self):
        self.assertEqual(op.c_string('a"b\\c'), '"a\\"b\\\\c"')
        self.assertEqual(op.c_string("°C"), '"\\xc2\\xb0" "C"')

    def test_output_is_deterministic(self):
        s = self.write("schema.yml", SCHEMA)
        paths = [self.write("six.yml", ENGINE), self.write("single.yml", MACHINE)]
        a, b = os.path.join(self.dir, "a"), os.path.join(self.dir, "b")
        self.assertEqual(op.main(["c", "--schema", s, "--out", a] + paths), 0)
        self.assertEqual(op.main(["c", "--schema", s, "--out", b] + list(reversed(paths))), 0)
        for ext in (".c", ".h"):
            with open(a + ext) as fa, open(b + ext) as fb:
                self.assertEqual(fa.read().replace('"a.h"', "X").replace("A_H", "X"),
                                 fb.read().replace('"b.h"', "X").replace("B_H", "X"))

    def test_emitted_values(self):
        s = self.write("schema.yml", SCHEMA)
        paths = [self.write("six.yml", ENGINE), self.write("single.yml", MACHINE)]
        out = os.path.join(self.dir, "gen")
        self.assertEqual(op.main(["c", "--schema", s, "--out", out] + paths), 0)
        with open(out + ".c") as fp:
            c = fp.read()
        for piece in (".inertia = 1.85,", ".step_ms = 10U,", ".address = 0x00U,", ".offset = -3,",
                      ".enabled = true,", '.label = "six",', ".mode = T_RUN,",
                      "static const double PLANT_SIX_TORQUE_X[2] = { 600.0, 1000.0 };",
                      ".torque = { .x = PLANT_SIX_TORQUE_X, .y = PLANT_SIX_TORQUE_Y, .n = 2U },",
                      ".engine = &PLANT_SIX,", ".engines = MACHINE_SINGLE_ENGINES,", ".count = 1U,"):
            self.assertIn(piece, c)
        with open(out + ".h") as fp:
            h = fp.read()
        self.assertIn('#include "t.h"', h)
        self.assertIn("extern const TPlant PLANT_SIX;", h)
        self.assertIn("extern const TMachine MACHINE_SINGLE;", h)


OPT_SCHEMA = SCHEMA.replace("""      fidelity:
        fidelity: {source: test 1}
""", """      fidelity:
        optional: true
        fidelity: {source: test 1}
      level2:
        optional: true
        c: {type: TL2, name: "L2_{NAME}"}
        fields:
          width_us: {type: real, min: 0}
""").replace("""          engine: {type: ref, kind: engine, section: plant}
""", """          engine: {type: ref, kind: engine, section: plant}
          l2: {type: ref, kind: engine, section: level2, optional: true}
          strict_l2: {type: ref, kind: engine, section: level2}
""")
OPT_MACHINE = MACHINE.replace("""  engine: {value: six, provenance: Choice}
""", """  engine: {value: six, provenance: Choice}
  l2: {value: six, provenance: Choice}
  strict_l2: {value: six, provenance: Choice}
""")
OPT_ENGINE = ENGINE + "level2:\n  width_us: {value: 1600, provenance: Choice}\n"


class TestOptional(Base):
    def test_c_name_with_digits_before_name(self):
        schema, profiles = self.load(engine=OPT_ENGINE, machine=OPT_MACHINE, schema=OPT_SCHEMA)
        self.assertEqual(schema.kinds["engine"]["level2"].c_ident("six"), "L2_SIX")

    def test_optional_section_left_out(self):
        engine = ENGINE[:ENGINE.index("fidelity:")]  # neither fidelity nor level2
        machine = OPT_MACHINE.replace("  strict_l2: {value: six, provenance: Choice}\n", "")
        schema = OPT_SCHEMA.replace("          strict_l2: {type: ref, kind: engine, section: level2}\n", "")
        s, profiles = self.load(engine=engine, machine=machine, schema=schema)
        self.assertNotIn("level2", profiles["six"].sections)
        out = os.path.join(self.dir, "gen")
        paths = [self.write("six.yml", engine), self.write("single.yml", machine)]
        sp = self.write("schema.yml", schema)
        self.assertEqual(op.main(["c", "--schema", sp, "--out", out] + paths), 0)
        with open(out + ".c") as fp:
            c = fp.read()
        self.assertIn(".l2 = NULL,", c)
        self.assertNotIn("L2_SIX", c)
        with self.assertRaises(op.ProfileError) as cm:
            op.fidelity_text(s, profiles["six"])
        self.assertIn("leaves out its optional section 'fidelity'", cm.exception.message)

    def test_required_section_still_required(self):
        engine = OPT_ENGINE[:OPT_ENGINE.index("plant:")] + OPT_ENGINE[OPT_ENGINE.index("fidelity:"):]
        self.fails("missing key 'plant'", engine=engine, machine=OPT_MACHINE, schema=OPT_SCHEMA)

    def test_a_ref_that_is_not_optional_needs_the_section(self):
        engine = ENGINE  # no level2
        self.fails("'six' has no section 'level2', and this ref is not optional", file="single.yml",
                   key="wiring.strict_l2.value", engine=engine, machine=OPT_MACHINE, schema=OPT_SCHEMA)

    def test_optional_ref_to_the_section(self):
        s = self.write("schema.yml", OPT_SCHEMA)
        paths = [self.write("six.yml", OPT_ENGINE), self.write("single.yml", OPT_MACHINE)]
        out = os.path.join(self.dir, "gen")
        self.assertEqual(op.main(["c", "--schema", s, "--out", out] + paths), 0)
        with open(out + ".c") as fp:
            c = fp.read()
        self.assertIn(".l2 = &L2_SIX,", c)
        self.assertIn("const TL2 L2_SIX = {", c)

    def test_optional_ref_left_empty(self):
        machine = OPT_MACHINE.replace("  l2: {value: six,", "  l2: {value: null,")
        _, profiles = self.load(engine=OPT_ENGINE, machine=machine, schema=OPT_SCHEMA)
        self.assertIsNone(profiles["single"].sections["wiring"]["l2"].value)

    def test_a_ref_that_is_not_optional_cannot_be_empty(self):
        machine = OPT_MACHINE.replace("  strict_l2: {value: six,", "  strict_l2: {value: null,")
        self.fails("expected a string, found nothing", file="single.yml", engine=OPT_ENGINE, machine=machine,
                   schema=OPT_SCHEMA)

    def test_optional_only_on_refs(self):
        self.fails("not a key of a 'real' field", file="schema.yml",
                   schema=SCHEMA.replace("{type: real, unit: kg·m², min: 0, max: 100}",
                                         "{type: real, optional: true}"))

    def test_doc_marker_on_a_section_left_out(self):
        schema, profiles = self.load(engine=ENGINE[:ENGINE.index("fidelity:")], machine=None,
                                     schema=OPT_SCHEMA.replace("""          l2: {type: ref, kind: engine, section: level2, optional: true}
          strict_l2: {type: ref, kind: engine, section: level2}
""", ""))
        path = self.write("parameters.md", "<!-- profile:six.level2 -->\n<!-- /profile -->\n")
        with self.assertRaises(op.ProfileError) as cm:
            op.render_doc(schema, profiles, path)
        self.assertIn("leaves out its optional section 'level2'", cm.exception.message)


POINTS = """  torque:
    points:
      - {x: 600, y: 950, provenance: Choice}
      - {x: 1000, y: 1280, provenance: Choice}
      - {x: 2100, y: 1090, provenance: Estimate, note: Constant power.}
"""


def engine_points(points=POINTS):
    return engine_with("  torque: {value: [[600, 950], [1000, 1280]], provenance: Estimate}\n", points)


class TestCurvePoints(Base):
    def test_loads(self):
        _, profiles = self.load(engine=engine_points())
        t = profiles["six"].sections["plant"]["torque"]
        self.assertEqual(t.value, [(600.0, 950.0), (1000.0, 1280.0), (2100.0, 1090.0)])
        self.assertEqual(t.points, [("Choice", None), ("Choice", None), ("Estimate", "Constant power.")])

    def test_missing_provenance_on_a_point(self):
        self.fails("missing key 'provenance'", line=16, key="plant.torque.points.2",
                   engine=engine_points(POINTS.replace(", provenance: Estimate", "")))

    def test_unknown_provenance_on_a_point(self):
        self.fails("unknown provenance 'Guess'", line=14, key="plant.torque.points.0.provenance",
                   engine=engine_points(POINTS.replace("y: 950, provenance: Choice", "y: 950, provenance: Guess")))

    def test_points_still_increase(self):
        self.fails("increase strictly", line=15, key="plant.torque.points.1.x",
                   engine=engine_points(POINTS.replace("x: 1000", "x: 600")))

    def test_points_and_value_do_not_mix(self):
        self.fails("unknown key", engine=engine_points(POINTS + "    provenance: Choice\n"))

    def test_c_is_the_same_as_with_one_provenance(self):
        s = self.write("schema.yml", SCHEMA)
        one = engine_with("  torque: {value: [[600, 950], [1000, 1280]], provenance: Estimate}\n",
                          "  torque: {value: [[600, 950], [1000, 1280], [2100, 1090]], provenance: Estimate}\n")
        a, b = os.path.join(self.dir, "a"), os.path.join(self.dir, "b")
        self.assertEqual(op.main(["c", "--schema", s, "--out", a, self.write("six.yml", one)]), 0)
        self.assertEqual(op.main(["c", "--schema", s, "--out", b, self.write("six.yml", engine_points())]), 0)
        with open(a + ".c") as fa, open(b + ".c") as fb:
            self.assertEqual(fa.read().replace('"a.h"', '"x.h"'), fb.read().replace('"b.h"', '"x.h"'))

    def test_doc_rows_grouped_by_provenance(self):
        schema, profiles = self.load(engine=engine_points(), machine=None)
        rows = op.doc_table(schema, profiles["six"], "plant")
        self.assertIn("| `torque` (rpm → Nm) | 600 → 950, 1000 → 1280 | Choice |  |", rows)
        self.assertIn("| `torque` (rpm → Nm) | 2100 → 1090 | Estimate | Constant power. |", rows)


DOC = """\
# Parameters

<!-- profile:six.plant -->
stale
<!-- /profile -->

Text.

<!-- profile:six.fidelity -->
<!-- /profile -->
"""


class TestDoc(Base):
    def render(self, doc):
        schema, profiles = self.load()
        path = self.write("parameters.md", doc)
        return op.render_doc(schema, profiles, path)

    def test_tables(self):
        old, new = self.render(DOC)
        self.assertNotEqual(old, new)
        self.assertIn("| `inertia` | 1.85 kg·m² | Estimate | A note. |", new)
        self.assertIn("| `address` | 0x00 | Choice |  |", new)
        self.assertIn("| `torque` (rpm → Nm) | 600 → 950, 1000 → 1280 | Estimate |  |", new)
        self.assertIn("| `mode` | `run` | Choice |  |", new)
        self.assertIn("| `crank` | to_dut | rotary | 2400 |  |  |  | 3.3 | Choice |  |", new)
        self.assertNotIn("stale", new)
        self.assertIn("Text.", new)
        # the rendered document is stable
        _, again = self.render(new)
        self.assertEqual(again, new)

    def test_check_fails_and_names_the_line(self):
        s = self.write("schema.yml", SCHEMA)
        paths = [self.write("six.yml", ENGINE), self.write("single.yml", MACHINE)]
        doc = self.write("parameters.md", DOC)
        import contextlib
        import io
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            self.assertEqual(op.main(["doc", "--schema", s, "--doc", doc, "--check"] + paths), 1)
        self.assertIn("parameters.md:4: the tables differ from the profiles", err.getvalue())
        self.assertEqual(op.main(["doc", "--schema", s, "--doc", doc, "--write"] + paths), 0)
        self.assertEqual(op.main(["doc", "--schema", s, "--doc", doc, "--check"] + paths), 0)

    def test_bad_markers(self):
        for doc, msg in (
            ("<!-- profile:vee.plant -->\n<!-- /profile -->\n", "no profile named 'vee'"),
            ("<!-- profile:six.pump -->\n<!-- /profile -->\n", "has no section 'pump'"),
            ("<!-- profile:six.plant -->\n", "has no <!-- /profile -->"),
            ("<!-- /profile -->\n", "without its opening marker"),
            ("<!-- profile:six.plant -->\n<!-- /profile -->\n<!-- profile:six.plant -->\n<!-- /profile -->\n",
             "already marked on line 1"),
            ("<!-- profile: six.plant -->\n", "a profile marker is exactly"),
        ):
            with self.subTest(doc=doc):
                with self.assertRaises(op.ProfileError) as cm:
                    self.render(doc)
                self.assertIn(msg, cm.exception.message)
                self.assertEqual(os.path.basename(cm.exception.file), "parameters.md")


if __name__ == "__main__":
    unittest.main()
