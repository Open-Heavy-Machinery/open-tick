#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""otk_profile: open-tick's profile compiler (docs/profile-format.md).

A profile is a YAML file that describes a machine, or a part of one, by its
parameters, wiring, provenance and fidelity requirements; never its equations.
The application's schema says which sections a profile has, which C struct
each section becomes, and which provenance labels exist. This compiler checks
profiles against their schema with a strict loader and generates:

    c         C initialisers for the schema's structs (<out>.h and <out>.c)
    fidelity  the machine-side fidelity file (otk-fidelity 1)
    doc       the tables of the application's parameter document, between
              <!-- profile:<name>.<section> --> and <!-- /profile -->
    check     nothing: load and check only

    otk_profile.py c        --schema S --out build/gen/profiles  P.yml...
    otk_profile.py fidelity --schema S --profile NAME --out f.csv P.yml...
    otk_profile.py doc      --schema S --doc parameters.md (--check|--write) P.yml...
    otk_profile.py check    --schema S P.yml...

Errors name the file, the line and the key, one per line, and exit 1; a usage
error exits 2. Needs Python 3.10 to 3.14 and PyYAML, installed by
tools/profile/install.sh into a venv of its own.
"""

from __future__ import annotations

import argparse
import math
import os
import re
import sys

try:
    import yaml
except ImportError:  # pragma: no cover - the installer provides it
    sys.stderr.write("otk_profile: PyYAML is missing; run tools/profile/install.sh and use its Python\n")
    sys.exit(2)

FORMAT_VERSION = 1  # otk-profile and otk-profile-schema
TOOL = "otk_profile.py"


class ProfileError(Exception):
    """One error, with where it is: 'file:line: key: message'."""

    def __init__(self, file, line, key, message):
        self.file, self.line, self.key, self.message = file, line, key, message
        where = f"{file}:{line}" if line else file
        super().__init__(f"{where}: {key}: {message}" if key else f"{where}: {message}")


# ---- The strict loader -------------------------------------------------------
#
# PyYAML composes the node graph (it parses; every node keeps its line); this
# module turns nodes into values itself, so that the YAML 1.1 surprises PyYAML
# would accept never reach a profile:
#   - a duplicate key, which PyYAML keeps silently (the last one wins);
#   - yes/no/on/off/y/n, which YAML 1.1 reads as booleans;
#   - 010 (octal in 1.1, ten in 1.2), 1_000, 1:30 (sexagesimal), .inf, .nan;
#   - a key that is not a plain string, explicit tags, merge keys (<<).
# Booleans are true and false only; a quoted scalar is always a string.


class Node:
    """A loaded value and the line it came from (1-based)."""

    __slots__ = ("value", "line", "key_line")

    def __init__(self, value, line):
        self.value = value
        self.line = line
        self.key_line = None  # the line of the key this value belongs to, if any


_RE_INT = re.compile(r"[-+]?(0|[1-9][0-9]*)\Z")
_RE_HEX = re.compile(r"0x[0-9a-fA-F]+\Z")
_RE_FLOAT = re.compile(r"[-+]?(\.[0-9]+|[0-9]+\.[0-9]*|[0-9]+(?=[eE]))([eE][-+]?[0-9]+)?\Z")
_RE_LEADING_ZERO = re.compile(r"[-+]?0[0-9_]+(\.[0-9_]*)?([eE][-+]?[0-9]+)?\Z")
_RE_UNDERSCORE_NUM = re.compile(r"[-+]?[0-9][0-9_]*_[0-9_]*(\.[0-9_]*)?\Z")
_RE_SEXAGESIMAL = re.compile(r"[-+]?[0-9][0-9_]*(:[0-5]?[0-9])+(\.[0-9_]*)?\Z")
_RE_NONFINITE = re.compile(r"[-+]?\.(inf|Inf|INF|nan|NaN|NAN)\Z")
_YAML11_BOOLS = {"y", "Y", "yes", "Yes", "YES", "n", "N", "no", "No", "NO", "on", "On", "ON", "off", "Off", "OFF"}
_NULLS = {"", "~", "null", "Null", "NULL"}
_STANDARD_TAGS = {"tag:yaml.org,2002:" + t for t in ("str", "int", "float", "bool", "null", "map", "seq")}


def _scalar(node, file):
    line = node.start_mark.line + 1
    text = node.value
    if node.tag not in _STANDARD_TAGS:
        raise ProfileError(file, line, None, f"tag '{node.tag}' is not allowed")
    if node.style is not None:  # quoted or block: always a string
        return Node(text, line)
    if text in _NULLS:
        return Node(None, line)
    if text in ("true", "True", "TRUE"):
        return Node(True, line)
    if text in ("false", "False", "FALSE"):
        return Node(False, line)
    if text in _YAML11_BOOLS:
        raise ProfileError(file, line, None, f"'{text}' is a YAML 1.1 boolean: write true or false, or quote it")
    if _RE_NONFINITE.match(text):
        raise ProfileError(file, line, None, f"'{text}' is not a finite number")
    if _RE_LEADING_ZERO.match(text):
        raise ProfileError(file, line, None, f"'{text}' has a leading zero (octal in YAML 1.1): write it without, or quote it")
    if _RE_UNDERSCORE_NUM.match(text):
        raise ProfileError(file, line, None, f"'{text}': digits separated by '_' are YAML 1.1 only: write them together, or quote it")
    if _RE_SEXAGESIMAL.match(text):
        raise ProfileError(file, line, None, f"'{text}' is a YAML 1.1 sexagesimal number: quote it")
    if _RE_INT.match(text):
        return Node(int(text), line)
    if _RE_HEX.match(text):
        return Node(int(text, 16), line)
    if _RE_FLOAT.match(text):
        return Node(float(text), line)
    return Node(text, line)


def _convert(node, file, seen, path=""):
    if isinstance(node, yaml.ScalarNode):
        try:
            return _scalar(node, file)
        except ProfileError as e:
            raise ProfileError(e.file, e.line, path or None, e.message)
    line = node.start_mark.line + 1
    if node.tag not in _STANDARD_TAGS:
        raise ProfileError(file, line, None, f"tag '{node.tag}' is not allowed")
    if id(node) in seen:
        raise ProfileError(file, line, None, "a recursive alias is not allowed")
    seen = seen | {id(node)}
    if isinstance(node, yaml.SequenceNode):
        return Node([_convert(n, file, seen, f"{path}.{i}" if path else str(i)) for i, n in enumerate(node.value)], line)
    out = {}
    for key_node, value_node in node.value:
        kline = key_node.start_mark.line + 1
        if not isinstance(key_node, yaml.ScalarNode) or key_node.style is not None:
            raise ProfileError(file, kline, None, "a key must be a plain (unquoted) string")
        key = key_node.value
        kpath = f"{path}.{key}" if path else key
        if key == "<<":
            raise ProfileError(file, kline, kpath, "merge keys are not allowed")
        if not re.match(r"[A-Za-z_][A-Za-z0-9_.-]*\Z", key):
            raise ProfileError(file, kline, kpath, "a key is a name: letters, digits, '_', '-' and '.'")
        if key in out:
            raise ProfileError(file, kline, kpath, f"duplicate key (first on line {out[key][0]})")
        child = _convert(value_node, file, seen, kpath)
        child.key_line = kline
        out[key] = (kline, child)
    return Node(_KeyedDict({k: v for k, (_, v) in out.items()}, {k: kl for k, (kl, _) in out.items()}), line)


class _KeyedDict(dict):
    """A mapping that also knows the line of each key."""

    def __init__(self, items, key_lines):
        super().__init__(items)
        self.key_lines = key_lines


def load_yaml(path):
    """Loads one YAML document strictly; returns its root Node."""
    try:
        with open(path, "rb") as fp:
            raw = fp.read()
    except OSError as e:
        raise ProfileError(path, 0, None, f"cannot read: {e.strerror}")
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        raise ProfileError(path, 0, None, "not UTF-8")
    try:
        docs = list(yaml.compose_all(text, Loader=yaml.SafeLoader))
    except yaml.MarkedYAMLError as e:
        line = e.problem_mark.line + 1 if e.problem_mark else 0
        raise ProfileError(path, line, None, f"not valid YAML: {e.problem}")
    except yaml.YAMLError as e:
        raise ProfileError(path, 0, None, f"not valid YAML: {e}")
    if len(docs) != 1 or docs[0] is None:
        raise ProfileError(path, 0, None, "a file holds exactly one YAML document")
    return _convert(docs[0], path, frozenset())


# ---- Checking helpers ----------------------------------------------------------


class Ctx:
    """Where a value is: its file and the dotted key path to it."""

    def __init__(self, file, path=""):
        self.file, self.path = file, path

    def at(self, key):
        return Ctx(self.file, f"{self.path}.{key}" if self.path else str(key))

    def err(self, node_or_line, message):
        line = node_or_line.line if isinstance(node_or_line, Node) else node_or_line
        return ProfileError(self.file, line, self.path or None, message)


def _type_name(v):
    if v is None:
        return "nothing (null)"
    if isinstance(v, bool):
        return "a boolean"
    if isinstance(v, int):
        return "a whole number"
    if isinstance(v, float):
        return "a number with a fraction"
    if isinstance(v, str):
        return "a string"
    if isinstance(v, list):
        return "a list"
    return "a mapping"


def need_map(node, ctx, required=(), optional=()):
    """A mapping with exactly the required keys and some of the optional ones."""
    if not isinstance(node.value, dict):
        raise ctx.err(node, f"expected a mapping, found {_type_name(node.value)}")
    allowed = set(required) | set(optional)
    lines = getattr(node.value, "key_lines", {})
    for k in node.value:
        if k not in allowed:
            known = ", ".join(sorted(allowed)) or "none"
            raise ProfileError(ctx.file, lines.get(k, node.line), ctx.at(k).path, f"unknown key (known: {known})")
    for k in required:
        if k not in node.value:
            raise ctx.err(node.key_line or node.line, f"missing key '{k}'")
    return node.value


def need_str(node, ctx, pattern=None, what=None):
    if not isinstance(node.value, str):
        raise ctx.err(node, f"expected a string, found {_type_name(node.value)}")
    if pattern is not None and not re.match(pattern + r"\Z", node.value):
        raise ctx.err(node, f"'{node.value}' is not {what}")
    return node.value


def need_list(node, ctx):
    if not isinstance(node.value, list):
        raise ctx.err(node, f"expected a list, found {_type_name(node.value)}")
    return node.value


def need_number(node, ctx):
    v = node.value
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        raise ctx.err(node, f"expected a number, found {_type_name(v)}")
    return v


def need_bool(node, ctx):
    if not isinstance(node.value, bool):
        raise ctx.err(node, f"expected true or false, found {_type_name(node.value)}")
    return node.value


IDENT = r"[a-z][a-z0-9_]*"
C_IDENT = r"[A-Za-z_][A-Za-z0-9_]*"


# ---- The schema ------------------------------------------------------------------

SCALAR_TYPES = ("real", "int", "uint", "bool", "string", "enum")
FIELD_TYPES = SCALAR_TYPES + ("curve", "ref", "list", "record")
FIDELITY_COLUMNS = ("max_rate_hz", "resolution_ns", "latency_ns", "jitter_ns", "logic_v")
FIDELITY_DIRECTIONS = ("to_dut", "from_dut")
FIDELITY_TRANSPORTS = ("rotary", "capture", "analog", "level")


class Field:
    """One field of a section or a record, as the schema declares it."""

    def __init__(self, name, spec, ctx, kinds_seen):
        self.name = name
        d = need_map(spec, ctx, required=("type",),
                     optional=("unit", "min", "max", "c", "format", "values", "x", "y", "members",
                               "min_points", "kind", "section", "item", "c_type", "count_member",
                               "min_len", "max_len", "fields", "doc", "optional"))
        self.type = need_str(d["type"], ctx.at("type"))
        if self.type not in FIELD_TYPES:
            raise ctx.at("type").err(d["type"], f"unknown type '{self.type}' (known: {', '.join(FIELD_TYPES)})")
        allowed = {
            "real": {"unit", "min", "max", "c", "doc"},
            "int": {"unit", "min", "max", "c", "format", "doc"},
            "uint": {"unit", "min", "max", "c", "format", "doc"},
            "bool": {"c", "doc"},
            "string": {"c", "doc"},
            "enum": {"values", "c", "doc"},
            "curve": {"x", "y", "members", "min_points", "c", "doc"},
            "ref": {"kind", "section", "optional", "c", "doc"},
            "list": {"item", "c_type", "count_member", "min_len", "max_len", "c", "doc"},
            "record": {"fields", "c", "doc"},
        }[self.type] | {"type"}
        for k in d:
            if k not in allowed:
                raise ProfileError(ctx.file, d.key_lines.get(k, spec.line), ctx.at(k).path,
                                   f"not a key of a '{self.type}' field")
        self.c = need_str(d["c"], ctx.at("c"), C_IDENT, "a C member name") if "c" in d else name
        self.doc = need_str(d["doc"], ctx.at("doc")) if "doc" in d else None
        self.unit = need_str(d["unit"], ctx.at("unit")) if "unit" in d else None
        self.min = need_number(d["min"], ctx.at("min")) if "min" in d else None
        self.max = need_number(d["max"], ctx.at("max")) if "max" in d else None
        if self.type in ("int", "uint"):
            for b, k in ((self.min, "min"), (self.max, "max")):
                if b is not None and not isinstance(b, int):
                    raise ctx.at(k).err(d[k], "the bound of a whole number is a whole number")
            if self.type == "uint" and self.min is not None and self.min < 0:
                raise ctx.at("min").err(d["min"], "a uint is never negative")
        self.format = None
        if "format" in d:
            self.format = need_str(d["format"], ctx.at("format"))
            if self.format != "hex":
                raise ctx.at("format").err(d["format"], "the only format is 'hex'")
        self.values = None
        if self.type == "enum":
            if "values" not in d:
                raise ctx.err(spec, "an enum needs 'values' (label: C identifier)")
            vm = need_map(d["values"], ctx.at("values"), optional=tuple(d["values"].value)
                          if isinstance(d["values"].value, dict) else ())
            if not vm:
                raise ctx.at("values").err(d["values"], "an enum has at least one value")
            self.values = {k: need_str(v, ctx.at("values").at(k), C_IDENT, "a C identifier") for k, v in vm.items()}
        if self.type == "curve":
            self.x = self._axis(d, "x", ctx)
            self.y = self._axis(d, "y", ctx)
            members = {"x": "x", "y": "y", "n": "n"}
            if "members" in d:
                mm = need_map(d["members"], ctx.at("members"), required=("x", "y", "n"))
                members = {k: need_str(v, ctx.at("members").at(k), C_IDENT, "a C member name") for k, v in mm.items()}
            self.members = members
            self.min_points = 2
            if "min_points" in d:
                self.min_points = need_number(d["min_points"], ctx.at("min_points"))
                if not isinstance(self.min_points, int) or self.min_points < 1:
                    raise ctx.at("min_points").err(d["min_points"], "a whole number of at least 1")
        if self.type == "ref":
            for k in ("kind", "section"):
                if k not in d:
                    raise ctx.err(spec, f"a ref needs '{k}'")
            self.ref_kind = need_str(d["kind"], ctx.at("kind"), IDENT, "a kind name")
            self.ref_section = need_str(d["section"], ctx.at("section"), IDENT, "a section name")
            # optional: the value may be null, or name a profile without that (optional) section: NULL in C
            self.optional = need_bool(d["optional"], ctx.at("optional")) if "optional" in d else False
        if self.type == "list":
            for k in ("item", "c_type", "count_member"):
                if k not in d:
                    raise ctx.err(spec, f"a list needs '{k}'")
            self.item = Field("item", d["item"], ctx.at("item"), kinds_seen)
            if self.item.type in ("list", "curve"):
                raise ctx.at("item").err(d["item"], f"a list of {self.item.type}s is not supported")
            self.c_type = need_str(d["c_type"], ctx.at("c_type"), C_IDENT, "a C type name")
            self.count_member = need_str(d["count_member"], ctx.at("count_member"), C_IDENT, "a C member name")
            self.min_len = self._len(d, "min_len", ctx, 1)
            self.max_len = self._len(d, "max_len", ctx, None)
        if self.type == "record":
            if "fields" not in d:
                raise ctx.err(spec, "a record needs 'fields'")
            self.fields = parse_fields(d["fields"], ctx.at("fields"), kinds_seen)

    @staticmethod
    def _axis(d, k, ctx):
        if k not in d:
            return {"unit": None, "min": None, "max": None}
        a = need_map(d[k], ctx.at(k), optional=("unit", "min", "max"))
        return {
            "unit": need_str(a["unit"], ctx.at(k).at("unit")) if "unit" in a else None,
            "min": need_number(a["min"], ctx.at(k).at("min")) if "min" in a else None,
            "max": need_number(a["max"], ctx.at(k).at("max")) if "max" in a else None,
        }

    @staticmethod
    def _len(d, k, ctx, default):
        if k not in d:
            return default
        v = need_number(d[k], ctx.at(k))
        if not isinstance(v, int) or v < 0:
            raise ctx.at(k).err(d[k], "a whole number, not negative")
        return v


def parse_fields(node, ctx, kinds_seen):
    d = need_map(node, ctx, optional=tuple(node.value) if isinstance(node.value, dict) else ())
    if not d:
        raise ctx.err(node, "at least one field")
    fields = []
    for name, spec in d.items():
        if not re.match(IDENT + r"\Z", name):
            raise ProfileError(ctx.file, d.key_lines.get(name, node.line), ctx.at(name).path,
                               "a field name is lower case: letters, digits and '_'")
        fields.append(Field(name, spec, ctx.at(name), kinds_seen))
    return fields


class Section:
    def __init__(self, name, spec, ctx, kinds_seen):
        self.name = name
        d = need_map(spec, ctx, optional=("title", "c", "fields", "fidelity", "optional"))
        self.title = need_str(d["title"], ctx.at("title")) if "title" in d else None
        # optional: a profile may leave the section out; no struct is generated for it then
        self.optional = need_bool(d["optional"], ctx.at("optional")) if "optional" in d else False
        self.fidelity = None
        if "fidelity" in d:
            for k in ("c", "fields"):
                if k in d:
                    raise ctx.at(k).err(d[k], "a fidelity section has no C struct and no fields of its own")
            f = need_map(d["fidelity"], ctx.at("fidelity"), required=("source",))
            self.fidelity = {"source": need_str(f["source"], ctx.at("fidelity").at("source"),
                                                r"[^;\n]+", "a source without ';'")}
            self.fields = []
            self.c_type = self.c_name = None
            return
        for k in ("c", "fields"):
            if k not in d:
                raise ctx.err(spec, f"a section needs '{k}' (or 'fidelity')")
        c = need_map(d["c"], ctx.at("c"), required=("type", "name"))
        self.c_type = need_str(c["type"], ctx.at("c").at("type"), C_IDENT, "a C type name")
        self.c_name = need_str(c["name"], ctx.at("c").at("name"), r"([A-Za-z_][A-Za-z0-9_]*)?(\{NAME\})?[A-Za-z0-9_]*",
                               "a C name pattern with at most one {NAME}")
        if "{NAME}" not in self.c_name:
            raise ctx.at("c").at("name").err(c["name"], "the C name needs {NAME}, the profile's name in upper case")
        self.fields = parse_fields(d["fields"], ctx.at("fields"), kinds_seen)

    def c_ident(self, profile_name):
        return self.c_name.replace("{NAME}", profile_name.upper())


class Schema:
    def __init__(self, path):
        self.path = path
        root = load_yaml(path)
        ctx = Ctx(path)
        d = need_map(root, ctx, required=("otk-profile-schema", "application", "provenance", "kinds"),
                     optional=("c",))
        v = d["otk-profile-schema"]
        if v.value != FORMAT_VERSION or isinstance(v.value, bool):
            raise ctx.at("otk-profile-schema").err(v, f"this compiler reads version {FORMAT_VERSION}")
        self.application = need_str(d["application"], ctx.at("application"))
        pm = d["provenance"]
        prov = need_map(pm, ctx.at("provenance"), optional=tuple(pm.value) if isinstance(pm.value, dict) else ())
        if not prov:
            raise ctx.at("provenance").err(pm, "at least one provenance label")
        self.provenance = {}
        for label, meaning in prov.items():
            if not re.match(r"[A-Z][A-Za-z0-9]*\Z", label):
                raise ctx.at("provenance").at(label).err(meaning, "a label starts with a capital: letters and digits")
            self.provenance[label] = need_str(meaning, ctx.at("provenance").at(label))
        self.includes = []
        if "c" in d:
            c = need_map(d["c"], ctx.at("c"), optional=("include",))
            if "include" in c:
                for i, n in enumerate(need_list(c["include"], ctx.at("c").at("include"))):
                    self.includes.append(need_str(n, ctx.at("c").at("include").at(i), r"[A-Za-z0-9_./-]+",
                                                  "a header path"))
        km = d["kinds"]
        kinds = need_map(km, ctx.at("kinds"), optional=tuple(km.value) if isinstance(km.value, dict) else ())
        if not kinds:
            raise ctx.at("kinds").err(km, "at least one kind of profile")
        self.kinds = {}
        for kind, kspec in kinds.items():
            kctx = ctx.at("kinds").at(kind)
            if not re.match(IDENT + r"\Z", kind):
                raise kctx.err(kspec, "a kind name is lower case: letters, digits and '_'")
            kd = need_map(kspec, kctx, required=("sections",))
            sm = kd["sections"]
            secs = need_map(sm, kctx.at("sections"), optional=tuple(sm.value) if isinstance(sm.value, dict) else ())
            if not secs:
                raise kctx.at("sections").err(sm, "at least one section")
            sections = {}
            for sname, sspec in secs.items():
                if not re.match(IDENT + r"\Z", sname):
                    raise kctx.at("sections").at(sname).err(sspec, "a section name is lower case: letters, digits and '_'")
                sections[sname] = Section(sname, sspec, kctx.at("sections").at(sname), None)
            if sum(1 for s in sections.values() if s.fidelity) > 1:
                raise kctx.at("sections").err(sm, "at most one fidelity section")
            self.kinds[kind] = sections
        # every ref names a kind and a struct section that exist
        for kind, sections in self.kinds.items():
            for s in sections.values():
                for f in _walk_fields(s.fields):
                    if f.type == "ref":
                        target = self.kinds.get(f.ref_kind, {}).get(f.ref_section)
                        if target is None or target.fidelity is not None:
                            raise ProfileError(path, 0, f"kinds.{kind}.sections.{s.name}",
                                               f"field '{f.name}' refers to {f.ref_kind}.{f.ref_section}, "
                                               "which is not a struct section of this schema")


def _walk_fields(fields):
    for f in fields:
        yield f
        if f.type == "record":
            yield from _walk_fields(f.fields)
        if f.type == "list":
            yield f.item
            if f.item.type == "record":
                yield from _walk_fields(f.item.fields)


# ---- Profiles --------------------------------------------------------------------


class Value:
    """A checked leaf of a profile: its value, provenance and note."""

    __slots__ = ("value", "provenance", "note", "line", "points")

    def __init__(self, value, provenance, note, line):
        self.value, self.provenance, self.note, self.line = value, provenance, note, line
        self.points = None  # a curve's points' (provenance, note), when each point carries its own


class Profile:
    def __init__(self, path, schema):
        self.path = path
        root = load_yaml(path)
        ctx = Ctx(path)
        meta = ("otk-profile", "kind", "name")
        d = need_map(root, ctx, required=meta, optional=tuple(root.value) if isinstance(root.value, dict) else ())
        v = d["otk-profile"]
        if v.value != FORMAT_VERSION or isinstance(v.value, bool):
            raise ctx.at("otk-profile").err(v, f"this compiler reads version {FORMAT_VERSION}")
        self.kind = need_str(d["kind"], ctx.at("kind"))
        if self.kind not in schema.kinds:
            raise ctx.at("kind").err(d["kind"], f"unknown kind (known: {', '.join(schema.kinds)})")
        self.name = need_str(d["name"], ctx.at("name"), IDENT, "a profile name (lower case: letters, digits, '_')")
        stem = os.path.splitext(os.path.basename(path))[0]
        if self.name != stem:
            raise ctx.at("name").err(d["name"], f"the name is the file's name without .yml ('{stem}')")
        self.description = need_str(d["description"], ctx.at("description")) if "description" in d else None
        sections = schema.kinds[self.kind]
        need_map(root, ctx, required=meta + tuple(n for n, sec in sections.items() if not sec.optional),
                 optional=("description",) + tuple(n for n, sec in sections.items() if sec.optional))
        self.sections = {}  # only the sections present: an optional one may be absent
        self.schema = schema
        for sname, sec in sections.items():
            if sname not in d:
                continue
            sctx = ctx.at(sname)
            if sec.fidelity is not None:
                self.sections[sname] = self._fidelity(d[sname], sctx)
            else:
                sd = need_map(d[sname], sctx, required=tuple(f.name for f in sec.fields))
                self.sections[sname] = {f.name: self._field(f, sd[f.name], sctx.at(f.name)) for f in sec.fields}

    # A leaf: {value: ..., provenance: Label, note: "..."}.
    def _leaf(self, node, ctx):
        d = need_map(node, ctx, required=("value", "provenance"), optional=("note",))
        p = d["provenance"]
        label = need_str(p, ctx.at("provenance"))
        if label not in self.schema.provenance:
            raise ctx.at("provenance").err(p, f"unknown provenance '{label}' (known: {', '.join(self.schema.provenance)})")
        note = None
        if "note" in d:
            note = need_str(d["note"], ctx.at("note")).strip()
            if "\n" in note:
                raise ctx.at("note").err(d["note"], "a note is one line (fold it with >-)")
        return d["value"], label, note

    def _scalar(self, f, node, ctx):
        v = node.value
        if f.type == "real":
            v = need_number(node, ctx)
            v = float(v)
        elif f.type in ("int", "uint"):
            if isinstance(v, bool) or not isinstance(v, int):
                raise ctx.err(node, f"expected a whole number, found {_type_name(v)}")
            if f.type == "uint" and v < 0:
                raise ctx.err(node, f"{v} is negative; a uint is never")
        elif f.type == "bool":
            v = need_bool(node, ctx)
        elif f.type == "string":
            v = need_str(node, ctx)
            if any(ord(c) < 0x20 or ord(c) == 0x7F for c in v):
                raise ctx.err(node, "a string has no control characters")
        elif f.type == "enum":
            v = need_str(node, ctx)
            if v not in f.values:
                raise ctx.err(node, f"'{v}' is not one of {', '.join(f.values)}")
        elif f.type == "ref":
            if v is None and getattr(f, "optional", False):
                return None
            v = need_str(node, ctx, IDENT, "a profile name")
        if f.type in ("real", "int", "uint"):
            if f.min is not None and v < f.min:
                raise ctx.err(node, f"{_num(v)} is below the minimum, {_num(f.min)}")
            if f.max is not None and v > f.max:
                raise ctx.err(node, f"{_num(v)} is above the maximum, {_num(f.max)}")
        return v

    def _field(self, f, node, ctx):
        if f.type == "record":
            d = need_map(node, ctx, required=tuple(g.name for g in f.fields))
            return {g.name: self._field(g, d[g.name], ctx.at(g.name)) for g in f.fields}
        if f.type == "list" and f.item.type == "record":
            items = need_list(node, ctx)
            self._check_len(f, items, node, ctx)
            return [self._field(f.item, n, ctx.at(i)) for i, n in enumerate(items)]
        if f.type == "curve" and isinstance(node.value, dict) and "points" in node.value:
            return self._curve_points(f, node, ctx)
        raw, label, note = self._leaf(node, ctx)
        vctx = ctx.at("value")
        if f.type == "curve":
            pts = need_list(raw, vctx)
            if len(pts) < f.min_points:
                raise vctx.err(raw, f"a curve here has at least {f.min_points} points")
            out = []
            for i, p in enumerate(pts):
                pair = need_list(p, vctx.at(i))
                if len(pair) != 2:
                    raise vctx.at(i).err(p, "a point is [x, y]")
                x = float(need_number(pair[0], vctx.at(i)))
                y = float(need_number(pair[1], vctx.at(i)))
                for val, ax, which in ((x, f.x, "x"), (y, f.y, "y")):
                    if ax["min"] is not None and val < ax["min"]:
                        raise vctx.at(i).err(p, f"{which} = {_num(val)} is below the minimum, {_num(ax['min'])}")
                    if ax["max"] is not None and val > ax["max"]:
                        raise vctx.at(i).err(p, f"{which} = {_num(val)} is above the maximum, {_num(ax['max'])}")
                if out and x <= out[-1][0]:
                    raise vctx.at(i).err(p, "a curve's x values increase strictly")
                out.append((x, y))
            return Value(out, label, note, raw.line)
        if f.type == "list":
            items = need_list(raw, vctx)
            self._check_len(f, items, raw, vctx)
            return Value([self._scalar(f.item, n, vctx.at(i)) for i, n in enumerate(items)], label, note, raw.line)
        return Value(self._scalar(f, raw, vctx), label, note, raw.line)

    # A curve whose points carry their own provenance:
    # {points: [{x: ..., y: ..., provenance: Label, note: "..."}, ...]}
    def _curve_points(self, f, node, ctx):
        d = need_map(node, ctx, required=("points",))
        pctx = ctx.at("points")
        pts = need_list(d["points"], pctx)
        if len(pts) < f.min_points:
            raise pctx.err(d["points"], f"a curve here has at least {f.min_points} points")
        out, meta = [], []
        for i, pn in enumerate(pts):
            ictx = pctx.at(i)
            pd = need_map(pn, ictx, required=("x", "y", "provenance"), optional=("note",))
            x = float(need_number(pd["x"], ictx.at("x")))
            y = float(need_number(pd["y"], ictx.at("y")))
            for val, ax, which in ((x, f.x, "x"), (y, f.y, "y")):
                if ax["min"] is not None and val < ax["min"]:
                    raise ictx.at(which).err(pd[which], f"{_num(val)} is below the minimum, {_num(ax['min'])}")
                if ax["max"] is not None and val > ax["max"]:
                    raise ictx.at(which).err(pd[which], f"{_num(val)} is above the maximum, {_num(ax['max'])}")
            if out and x <= out[-1][0]:
                raise ictx.at("x").err(pd["x"], "a curve's x values increase strictly")
            label = need_str(pd["provenance"], ictx.at("provenance"))
            if label not in self.schema.provenance:
                raise ictx.at("provenance").err(pd["provenance"],
                                                f"unknown provenance '{label}' (known: {', '.join(self.schema.provenance)})")
            note = None
            if "note" in pd:
                note = need_str(pd["note"], ictx.at("note")).strip()
                if "\n" in note:
                    raise ictx.at("note").err(pd["note"], "a note is one line (fold it with >-)")
            out.append((x, y))
            meta.append((label, note))
        v = Value(out, None, None, node.line)
        v.points = meta
        return v

    @staticmethod
    def _check_len(f, items, node, ctx):
        if len(items) < f.min_len:
            raise ctx.err(node, f"at least {f.min_len} item(s)")
        if f.max_len is not None and len(items) > f.max_len:
            raise ctx.err(node, f"at most {f.max_len} item(s)")

    def _fidelity(self, node, ctx):
        rows = need_list(node, ctx)
        out, seen = [], {}
        for i, rn in enumerate(rows):
            rctx = ctx.at(i)
            d = need_map(rn, rctx, required=("signal", "direction", "transport", "provenance"),
                         optional=FIDELITY_COLUMNS + ("note",))
            sig = need_str(d["signal"], rctx.at("signal"), r"[a-z][a-z0-9_]*", "a signal name (lower case: letters, digits, '_')")
            if sig in seen:
                raise rctx.at("signal").err(d["signal"], f"signal '{sig}' is already declared (item {seen[sig]})")
            seen[sig] = i
            direction = need_str(d["direction"], rctx.at("direction"))
            if direction not in FIDELITY_DIRECTIONS:
                raise rctx.at("direction").err(d["direction"], f"'{direction}' is not one of {', '.join(FIDELITY_DIRECTIONS)}")
            transport = need_str(d["transport"], rctx.at("transport"))
            if transport not in FIDELITY_TRANSPORTS:
                raise rctx.at("transport").err(d["transport"], f"'{transport}' is not one of {', '.join(FIDELITY_TRANSPORTS)}")
            label = need_str(d["provenance"], rctx.at("provenance"))
            if label not in self.schema.provenance:
                raise rctx.at("provenance").err(d["provenance"], f"unknown provenance '{label}' (known: {', '.join(self.schema.provenance)})")
            cols = {}
            for c in FIDELITY_COLUMNS:
                if c not in d or d[c].value is None:
                    cols[c] = None
                    continue
                if c == "logic_v":
                    v = float(need_number(d[c], rctx.at(c)))
                    if v <= 0.0 or abs(v * 1000.0 - round(v * 1000.0)) > 1e-9:
                        raise rctx.at(c).err(d[c], "volts above zero, with at most three decimals")
                else:
                    v = d[c].value
                    if isinstance(v, bool) or not isinstance(v, int) or v < 0:
                        raise rctx.at(c).err(d[c], f"a whole number, not negative (found {_type_name(v)})")
                cols[c] = v
            note = None
            if "note" in d:
                note = need_str(d["note"], rctx.at("note")).strip()
                if "\n" in note:
                    raise rctx.at("note").err(d["note"], "a note is one line (fold it with >-)")
            out.append({"signal": sig, "direction": direction, "transport": transport, "provenance": label,
                        "note": note, "line": rn.line, **cols})
        return out


def _num(v):
    return repr(float(v)) if isinstance(v, float) else str(v)


def load_all(schema_path, profile_paths):
    schema = Schema(schema_path)
    profiles = {}
    for p in profile_paths:
        prof = Profile(p, schema)
        if prof.name in profiles:
            raise ProfileError(p, 0, "name", f"profile '{prof.name}' is also {profiles[prof.name].path}")
        profiles[prof.name] = prof
    # every ref points at a loaded profile of the right kind
    for prof in profiles.values():
        for sname, sec in schema.kinds[prof.kind].items():
            if sec.fidelity is None and sname in prof.sections:
                _check_refs(sec.fields, prof.sections[sname], profiles, Ctx(prof.path, sname))
    return schema, profiles


def _check_refs(fields, values, profiles, ctx):
    for f in fields:
        v = values[f.name]
        if f.type == "ref":
            if v.value is None:
                continue  # an optional ref left empty
            target = profiles.get(v.value)
            if target is None:
                raise ctx.at(f.name).at("value").err(v.line, f"no profile named '{v.value}' was given")
            if target.kind != f.ref_kind:
                raise ctx.at(f.name).at("value").err(v.line, f"'{v.value}' is a {target.kind}, not a {f.ref_kind}")
            if f.ref_section not in target.sections and not f.optional:
                raise ctx.at(f.name).at("value").err(
                    v.line, f"'{v.value}' has no section '{f.ref_section}', and this ref is not optional")
        elif f.type == "record":
            _check_refs(f.fields, v, profiles, ctx.at(f.name))
        elif f.type == "list" and f.item.type == "record":
            for i, item in enumerate(v):
                _check_refs(f.item.fields, item, profiles, ctx.at(f.name).at(i))
        elif f.type == "list" and f.item.type == "ref":
            for name in v.value:
                target = profiles.get(name)
                if target is None or target.kind != f.item.ref_kind:
                    raise ctx.at(f.name).at("value").err(v.line, f"no {f.item.ref_kind} profile named '{name}' was given")
                if f.item.ref_section not in target.sections:
                    raise ctx.at(f.name).at("value").err(v.line, f"'{name}' has no section '{f.item.ref_section}'")


# ---- C -------------------------------------------------------------------------------


def c_real(x):
    """A double literal that parses back to the same bits (Python's repr is the shortest that does)."""
    r = repr(float(x))
    if "e" not in r and "." not in r:  # repr always has one of them for floats; keep C from reading an int
        r += ".0"
    return r


def c_string(s):
    out = []
    for ch in s:
        if ch in ('"', "\\"):
            out.append("\\" + ch)
        elif ord(ch) < 0x80:
            out.append(ch)
        else:
            out.extend("\\x%02x" % b for b in ch.encode("utf-8"))
            out.append('" "')  # end the hex escape: the next character might be a hex digit
    return '"' + "".join(out) + '"'


def c_scalar(f, v, schema, profiles):
    if f.type == "real":
        return c_real(v)
    if f.type == "uint":
        return (f"0x{v:02X}U" if f.format == "hex" else f"{v}U") + ("LL" if v > 0xFFFFFFFF else "")
    if f.type == "int":
        if f.format == "hex":
            return f"-0x{-v:02X}" if v < 0 else f"0x{v:02X}"
        return str(v) + ("LL" if abs(v) > 0x7FFFFFFF else "")
    if f.type == "bool":
        return "true" if v else "false"
    if f.type == "string":
        return c_string(v)
    if f.type == "enum":
        return f.values[v]
    if f.type == "ref":
        if v is None or f.ref_section not in profiles[v].sections:
            return "NULL"  # an optional ref: left empty, or the profile has no such section
        target = profiles[v]
        return "&" + schema.kinds[target.kind][f.ref_section].c_ident(target.name)
    raise AssertionError(f.type)


class CEmitter:
    def __init__(self, schema, profiles):
        self.schema, self.profiles = schema, profiles
        self.statics = []

    def init(self, fields, values, base, indent):
        pad = "    " * indent
        lines = []
        for f in fields:
            v = values[f.name]
            lines.append(f"{pad}.{f.c} = {self.member(f, v, base + '_' + f.name.upper(), indent)},")
            if f.type in ("list",):
                lines.append(f"{pad}.{f.count_member} = {len(v.value if isinstance(v, Value) else v)}U,")
        return lines

    def member(self, f, v, base, indent):
        if f.type == "record":
            inner = self.init(f.fields, v, base, indent + 1)
            return "{\n" + "\n".join(inner) + "\n" + "    " * indent + "}"
        if f.type == "curve":
            xs = ", ".join(c_real(x) for x, _ in v.value)
            ys = ", ".join(c_real(y) for _, y in v.value)
            self.statics.append(f"static const double {base}_X[{len(v.value)}] = {{ {xs} }};")
            self.statics.append(f"static const double {base}_Y[{len(v.value)}] = {{ {ys} }};")
            m = f.members
            return f"{{ .{m['x']} = {base}_X, .{m['y']} = {base}_Y, .{m['n']} = {len(v.value)}U }}"
        if f.type == "list":
            if f.item.type == "record":
                items = []
                for i, item in enumerate(v):
                    inner = self.init(f.item.fields, item, f"{base}_{i}", 1)
                    items.append("    {\n" + "\n".join("    " + l for l in inner) + "\n    },")
                body = "\n".join(items)
                self.statics.append(f"static const {f.c_type} {base}[{len(v)}] = {{\n{body}\n}};")
            else:
                vals = ", ".join(c_scalar(f.item, x, self.schema, self.profiles) for x in v.value)
                self.statics.append(f"static const {f.c_type} {base}[{len(v.value)}] = {{ {vals} }};")
            return base
        return c_scalar(f, v.value, self.schema, self.profiles)


def _header_comment(schema, profiles, what):
    srcs = ", ".join([os.path.basename(schema.path)] + sorted(os.path.basename(p.path) for p in profiles.values()))
    return f"/* {what}. Generated by {TOOL} (otk-profile {FORMAT_VERSION}) from {srcs}: do not edit. */"


def emit_c(schema, profiles, out_base):
    guard = re.sub(r"[^A-Za-z0-9]", "_", os.path.basename(out_base)).upper() + "_H"
    decls, defs = [], []
    for name in sorted(profiles):
        prof = profiles[name]
        for sname, sec in schema.kinds[prof.kind].items():
            if sec.fidelity is not None or sname not in prof.sections:
                continue
            ident = sec.c_ident(prof.name)
            decls.append(f"extern const {sec.c_type} {ident};")
            em = CEmitter(schema, profiles)
            body = em.init(sec.fields, prof.sections[sname], ident, 1)
            src = f"{os.path.basename(prof.path)}, section {sname}"
            defs.append(f"/* {src} */")
            defs.extend(em.statics)
            defs.append(f"const {sec.c_type} {ident} = {{\n" + "\n".join(body) + "\n};")
            defs.append("")
    h = [_header_comment(schema, profiles, "Profiles' structs"), f"#ifndef {guard}", f"#define {guard}", "",
         "#include <stdbool.h>", "#include <stddef.h>", "#include <stdint.h>", ""]
    h += [f'#include "{i}"' for i in schema.includes]
    h += [""] + decls + ["", f"#endif /* {guard} */", ""]
    c = [_header_comment(schema, profiles, "Profiles' structs"), "", f'#include "{os.path.basename(out_base)}.h"', ""]
    c += defs
    _write(out_base + ".h", "\n".join(h))
    _write(out_base + ".c", "\n".join(c))


def _write(path, text):
    """Writes only if the content changed, so that make does not rebuild for nothing."""
    try:
        with open(path, "r", encoding="utf-8", newline="") as fp:
            if fp.read() == text:
                return
    except OSError:
        pass
    d = os.path.dirname(path)
    if d:
        os.makedirs(d, exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="\n") as fp:
        fp.write(text)
    os.replace(tmp, path)


# ---- Fidelity ------------------------------------------------------------------------


def _fid_volts(v):
    s = f"{v:.3f}".rstrip("0").rstrip(".")
    return s


def fidelity_text(schema, prof):
    sec = next((s for s in schema.kinds[prof.kind].values() if s.fidelity is not None), None)
    if sec is None:
        raise ProfileError(prof.path, 0, None, f"a {prof.kind} has no fidelity section in {schema.path}")
    if sec.name not in prof.sections:
        raise ProfileError(prof.path, 0, None, f"'{prof.name}' leaves out its optional section '{sec.name}'")
    lines = [f"# otk-fidelity 1; side=machine; source={sec.fidelity['source']}",
             "signal,direction,transport," + ",".join(FIDELITY_COLUMNS)]
    for r in prof.sections[sec.name]:
        cells = [r["signal"], r["direction"], r["transport"]]
        for c in FIDELITY_COLUMNS:
            v = r[c]
            cells.append("" if v is None else _fid_volts(v) if c == "logic_v" else str(v))
        lines.append(",".join(cells))
    return "\n".join(lines) + "\n"


# ---- Document tables -----------------------------------------------------------------

_MARK_OPEN = re.compile(r"<!-- profile:([a-z][a-z0-9_]*)\.([a-z][a-z0-9_]*) -->\Z")
_MARK_CLOSE = "<!-- /profile -->"


def _md(s):
    return s.replace("|", "\\|")


def _doc_num(v):
    """A number for people: 3000 rather than 3000.0; otherwise Python's shortest repr."""
    if isinstance(v, float) and v.is_integer() and abs(v) < 1e15:
        return str(int(v))
    return _num(v)


def _doc_value(f, v):
    def with_unit(text, unit):
        return f"{text} {unit}" if unit else text

    if f.type == "real":
        return with_unit(_doc_num(v), f.unit)
    if f.type in ("int", "uint"):
        text = (f"-0x{-v:02X}" if v < 0 else f"0x{v:02X}") if f.format == "hex" else str(v)
        return with_unit(text, f.unit)
    if f.type == "bool":
        return "true" if v else "false"
    if f.type == "string":
        return '"' + v + '"'
    if f.type == "ref" and v is None:
        return "none"
    if f.type in ("enum", "ref"):
        return f"`{v}`"
    raise AssertionError(f.type)


def _doc_rows(fields, values, prefix):
    rows = []
    for f in fields:
        v = values[f.name]
        key = f"{prefix}{f.name}"
        if f.type == "record":
            rows += _doc_rows(f.fields, v, key + ".")
            continue
        if f.type == "list" and f.item.type == "record":
            for i, item in enumerate(v):
                rows += _doc_rows(f.item.fields, item, f"{key}[{i}].")
            continue
        if f.type == "curve":
            axes = f" ({f.x['unit'] or '·'} → {f.y['unit'] or '·'})" if (f.x["unit"] or f.y["unit"]) else ""
            name = f"`{key}`{axes}"
            if v.points is not None:
                # one row per run of consecutive points with the same provenance and note
                runs = []
                for (x, y), (label, note) in zip(v.value, v.points):
                    if runs and runs[-1][0] == (label, note):
                        runs[-1][1].append((x, y))
                    else:
                        runs.append(((label, note), [(x, y)]))
                for (label, note), pts in runs:
                    text = ", ".join(f"{_doc_num(x)} → {_doc_num(y)}" for x, y in pts)
                    rows.append(f"| {_md(name)} | {_md(text)} | {label} | {_md(note or '')} |")
                continue
            text = ", ".join(f"{_doc_num(x)} → {_doc_num(y)}" for x, y in v.value)
        elif f.type == "list":
            name = f"`{key}`"
            text = ", ".join(_doc_value(f.item, x) for x in v.value)
            if f.item.unit:
                text = f"{text} ({f.item.unit})"
        else:
            name = f"`{key}`"
            text = _doc_value(f, v.value)
        rows.append(f"| {_md(name)} | {_md(text)} | {v.provenance} | {_md(v.note or '')} |")
    return rows


def doc_table(schema, prof, sname):
    sec = schema.kinds[prof.kind][sname]
    if sec.fidelity is not None:
        lines = ["| Signal | Direction | Transport | " + " | ".join(f"`{c}`" for c in FIDELITY_COLUMNS)
                 + " | Provenance | Notes |",
                 "|---|---|---|" + "---|" * len(FIDELITY_COLUMNS) + "---|---|"]
        for r in prof.sections[sname]:
            cells = [f"`{r['signal']}`", r["direction"], r["transport"]]
            for c in FIDELITY_COLUMNS:
                v = r[c]
                cells.append("" if v is None else _fid_volts(v) if c == "logic_v" else str(v))
            cells += [r["provenance"], _md(r["note"] or "")]
            lines.append("| " + " | ".join(cells) + " |")
        return lines
    return ["| Parameter | Value | Provenance | Notes |", "|---|---|---|---|"] + \
        _doc_rows(sec.fields, prof.sections[sname], "")


def render_doc(schema, profiles, doc_path):
    """The document with every marked table regenerated; errors for bad markers."""
    try:
        with open(doc_path, "r", encoding="utf-8", newline="") as fp:
            text = fp.read()
    except OSError as e:
        raise ProfileError(doc_path, 0, None, f"cannot read: {e.strerror}")
    lines = text.split("\n")
    out, i, seen = [], 0, {}
    while i < len(lines):
        line = lines[i]
        m = _MARK_OPEN.match(line.strip())
        if line.strip() == _MARK_CLOSE:
            raise ProfileError(doc_path, i + 1, None, f"{_MARK_CLOSE} without its opening marker")
        if m is None:
            if line.strip().startswith("<!-- profile"):
                raise ProfileError(doc_path, i + 1, None,
                                   "a profile marker is exactly '<!-- profile:<name>.<section> -->'")
            out.append(line)
            i += 1
            continue
        name, sname = m.group(1), m.group(2)
        key = f"{name}.{sname}"
        if key in seen:
            raise ProfileError(doc_path, i + 1, None, f"{key} is already marked on line {seen[key]}")
        seen[key] = i + 1
        prof = profiles.get(name)
        if prof is None:
            raise ProfileError(doc_path, i + 1, None, f"no profile named '{name}' was given")
        if sname not in schema.kinds[prof.kind]:
            raise ProfileError(doc_path, i + 1, None, f"a {prof.kind} has no section '{sname}'")
        if sname not in prof.sections:
            raise ProfileError(doc_path, i + 1, None, f"'{name}' leaves out its optional section '{sname}'")
        j = i + 1
        while j < len(lines) and lines[j].strip() != _MARK_CLOSE:
            if _MARK_OPEN.match(lines[j].strip()):
                raise ProfileError(doc_path, j + 1, None, f"a marker inside {key}'s table, which is not closed")
            j += 1
        if j == len(lines):
            raise ProfileError(doc_path, i + 1, None, f"{key}'s table has no {_MARK_CLOSE}")
        out.append(line)
        out += doc_table(schema, prof, sname)
        out.append(lines[j])
        i = j + 1
    return text, "\n".join(out)


def _diff_line(old, new):
    a, b = old.split("\n"), new.split("\n")
    for n, (x, y) in enumerate(zip(a, b)):
        if x != y:
            return n + 1, x, y
    n = min(len(a), len(b))
    return n + 1, a[n] if n < len(a) else "(end of file)", b[n] if n < len(b) else "(end of file)"


# ---- Command line ----------------------------------------------------------------------


def main(argv=None):
    ap = argparse.ArgumentParser(prog=TOOL, description="open-tick's profile compiler (docs/profile-format.md)")
    ap.add_argument("--version", action="version", version=f"{TOOL} otk-profile {FORMAT_VERSION}")
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name, help_ in (("check", "load and check only"), ("c", "C initialisers: <out>.h and <out>.c"),
                        ("fidelity", "the machine-side fidelity file of one profile"),
                        ("doc", "the tables of a parameter document")):
        p = sub.add_parser(name, help=help_)
        p.add_argument("--schema", required=True)
        p.add_argument("profiles", nargs="+", metavar="PROFILE.yml")
        if name == "c":
            p.add_argument("--out", required=True, help="path without extension")
        if name == "fidelity":
            p.add_argument("--profile", required=True, help="the profile's name")
            p.add_argument("--out", required=True)
        if name == "doc":
            p.add_argument("--doc", required=True)
            g = p.add_mutually_exclusive_group(required=True)
            g.add_argument("--check", action="store_true", help="fail if the tables differ from the profiles")
            g.add_argument("--write", action="store_true", help="rewrite the tables in place")
    args = ap.parse_args(argv)
    try:
        schema, profiles = load_all(args.schema, args.profiles)
        if args.cmd == "c":
            emit_c(schema, profiles, args.out)
        elif args.cmd == "fidelity":
            if args.profile not in profiles:
                raise ProfileError(args.schema, 0, None, f"no profile named '{args.profile}' was given")
            _write(args.out, fidelity_text(schema, profiles[args.profile]))
        elif args.cmd == "doc":
            old, new = render_doc(schema, profiles, args.doc)
            if args.write:
                _write(args.doc, new)
            elif old != new:
                n, was, should = _diff_line(old, new)
                raise ProfileError(args.doc, n, None,
                                   f"the tables differ from the profiles (run '{TOOL} doc --write'):\n"
                                   f"    document: {was}\n    profiles: {should}")
    except ProfileError as e:
        sys.stderr.write(f"{TOOL}: {e}\n")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
