# SPDX-License-Identifier: Apache-2.0
"""open-tick's lockstep co-simulation peer, the reference implementation.

The protocol is docs/cosim-protocol.md; the bench's side is open-tick's C
(opentick/cosim.h, opentick/host/cosim.h). This module needs only Python's
standard library, CPython 3.10 or later, on Linux (AF_UNIX SOCK_SEQPACKET).

A peer declares what it expects and gives, then answers one STEP per step:

    import otk_cosim

    def step(k, values):            # values: the bench's, in declared order
        (omega,) = values
        return [torque(omega)]      # the peer's, in declared order

    peer = otk_cosim.Peer(step_ns=10_000_000, to_peer=["omega_rad_s"], to_bench=["load_nm"])
    raise SystemExit(peer.run(step))

The bench starts the peer with the link's descriptor in OTK_COSIM_FD. The peer
must not read a clock to decide anything: it advances exactly one step per
STEP, so a run is as deterministic as its own arithmetic.

Run as a program, this file is an echo peer for tests and for measuring the
round trip (see --help).
"""

import math
import os
import socket
import struct
import sys
import time

if sys.version_info < (3, 10):
    raise SystemExit("otk_cosim needs CPython 3.10 or later, not %d.%d" % sys.version_info[:2])

VERSION = 1
MAGIC = b"OTKC"
HELLO, ACCEPT, REFUSE, STEP, REPLY, BYE = 1, 2, 3, 4, 5, 6
REFUSE_VERSION, REFUSE_STEP, REFUSE_VECTORS, REFUSE_OTHER = 1, 2, 3, 4
MAX_VECTORS = 64
NAME_MAX = 63
TEXT_MAX = 200
HEADER = struct.Struct("<4sBBH")
MSG_MAX = HEADER.size + 12 + 2 * MAX_VECTORS * (1 + NAME_MAX)
ENV_FD = "OTK_COSIM_FD"

# Exit codes of Peer.run()
EXIT_OK = 0          # the bench said BYE
EXIT_REFUSED = 2     # the peer refused the bench's HELLO
EXIT_PROTOCOL = 3    # a malformed message, or the bench went away without BYE


class CosimError(Exception):
    """A protocol error; .name is the protocol's error name ("protocol", "vectors", ...)."""

    def __init__(self, name, text):
        super().__init__("co-simulation %s: %s" % (name, text))
        self.name = name


def name_valid(name):
    if not (1 <= len(name) <= NAME_MAX) or not ("a" <= name[0] <= "z"):
        return False
    return all(c in "abcdefghijklmnopqrstuvwxyz0123456789_." for c in name)


def _check_names(names):
    names = list(names)
    if len(names) > MAX_VECTORS:
        raise CosimError("vectors", "%d values, more than %d" % (len(names), MAX_VECTORS))
    for n in names:
        if not isinstance(n, str) or not name_valid(n):
            raise CosimError("vectors", "%r is not a valid name ([a-z][a-z0-9_.]{0,62})" % (n,))
    if len(set(names)) != len(names):
        raise CosimError("vectors", "a name appears twice in %r" % (names,))
    return names


def header(kind, version=VERSION):
    return HEADER.pack(MAGIC, version, kind, 0)


def encode_decl(kind, step_ns, to_peer, to_bench, version=VERSION):
    """A HELLO or an ACCEPT."""
    to_peer, to_bench = _check_names(to_peer), _check_names(to_bench)
    if kind not in (HELLO, ACCEPT) or not (0 < step_ns < 2**64):
        raise CosimError("protocol", "bad kind or step")
    body = struct.pack("<QHH", step_ns, len(to_peer), len(to_bench))
    for n in to_peer + to_bench:
        b = n.encode("ascii")
        body += bytes([len(b)]) + b
    return header(kind, version) + body


def parse_header(msg):
    """(version, kind) of a message, or CosimError("protocol")."""
    if len(msg) < HEADER.size:
        raise CosimError("protocol", "a message of %d bytes, shorter than its header" % len(msg))
    magic, version, kind, reserved = HEADER.unpack_from(msg)
    if magic != MAGIC or reserved != 0:
        raise CosimError("protocol", "not an open-tick co-simulation message")
    return version, kind


def decode_decl(msg):
    """(step_ns, to_peer, to_bench) of a HELLO or an ACCEPT (the version is not checked)."""
    _, kind = parse_header(msg)
    if kind not in (HELLO, ACCEPT) or len(msg) < HEADER.size + 12:
        raise CosimError("protocol", "not a HELLO or an ACCEPT")
    step_ns, n_peer, n_bench = struct.unpack_from("<QHH", msg, HEADER.size)
    names, at = [], HEADER.size + 12
    for _ in range(n_peer + n_bench):
        if at >= len(msg) or at + 1 + msg[at] > len(msg):
            raise CosimError("protocol", "a name runs past the message's end")
        names.append(msg[at + 1:at + 1 + msg[at]].decode("ascii", "replace"))
        at += 1 + msg[at]
    if at != len(msg):
        raise CosimError("protocol", "%d bytes after the last name" % (len(msg) - at))
    return step_ns, names[:n_peer], names[n_peer:]


def encode_refuse(reason, text, version=VERSION):
    b = text.encode("utf-8")[:TEXT_MAX]
    return header(REFUSE, version) + struct.pack("<HB", reason, len(b)) + b


# Every step encodes and decodes: the structs and headers are made once.
_BODY = [struct.Struct("<Q%dd" % n) for n in range(MAX_VECTORS + 1)]
_HEADERS = {kind: header(kind) for kind in (STEP, REPLY)}


def encode_values(kind, k, values):
    """A STEP or a REPLY: binary64 values, bit for bit."""
    values = tuple(map(float, values))
    if len(values) > MAX_VECTORS or kind not in _HEADERS:
        raise CosimError("protocol", "a STEP or REPLY holds at most %d values" % MAX_VECTORS)
    if not all(map(math.isfinite, values)):
        raise CosimError("nonfinite", "a value at step %d is not finite" % k)
    return _HEADERS[kind] + _BODY[len(values)].pack(k, *values)


def decode_values(msg, kind, k, n):
    if len(msg) != HEADER.size + 8 + 8 * n or msg[:HEADER.size] != _HEADERS.get(kind):
        if len(msg) >= HEADER.size:
            parse_header(msg)  # names a message that is not open-tick's
        raise CosimError("protocol", "expected a message of kind %d with %d values for step %d" % (kind, n, k))
    got_k, *values = _BODY[n].unpack_from(msg, HEADER.size)
    if got_k != k:
        raise CosimError("protocol", "step %d where %d was expected" % (got_k, k))
    if not all(map(math.isfinite, values)):
        raise CosimError("nonfinite", "a value at step %d is not finite" % k)
    return values


def encode_bye(steps):
    return header(BYE) + struct.pack("<Q", steps)


def compare(mine, theirs):
    """None when the declarations match; else (reason, text) for a REFUSE."""
    m_step, m_peer, m_bench = mine
    t_step, t_peer, t_bench = theirs
    if m_step != t_step:
        return REFUSE_STEP, "the peer steps %d ns; the bench steps %d ns" % (m_step, t_step)
    for side, m, t in (("to the peer", m_peer, t_peer), ("to the bench", m_bench, t_bench)):
        if m != t:
            return REFUSE_VECTORS, "values %s: the peer declares %s, the bench %s" % (side, ",".join(m), ",".join(t))
    return None


class Peer:
    """One peer: its declaration, and the loop that answers the bench."""

    def __init__(self, step_ns, to_peer, to_bench, fd=None, version=VERSION, check=True):
        self.step_ns = int(step_ns)
        self.to_peer = _check_names(to_peer)
        self.to_bench = _check_names(to_bench)
        self.version = version  # another value only to test a mismatch
        self.check = check      # False only to test the bench's own check
        if fd is None:
            if ENV_FD not in os.environ:
                raise SystemExit("otk_cosim: %s is not set: this program is a peer, started by a bench" % ENV_FD)
            fd = int(os.environ[ENV_FD])
        self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_SEQPACKET, fileno=fd)
        self.steps = 0

    def _send(self, msg):
        self.sock.send(msg)

    def _recv(self):
        msg = self.sock.recv(MSG_MAX + 1)
        if not msg:
            raise CosimError("protocol", "the bench closed the link without a BYE, after %d steps" % self.steps)
        return msg

    def handshake(self):
        """Answers the bench's HELLO. True when accepted; False after a REFUSE."""
        msg = self._recv()
        version, kind = parse_header(msg)
        if kind != HELLO:
            raise CosimError("protocol", "the first message is not a HELLO")
        if version != self.version:
            self._send(encode_refuse(REFUSE_VERSION, "the peer speaks protocol version %d, the bench %d"
                                     % (self.version, version), self.version))
            return False
        if self.version != VERSION:
            # a peer pretending to speak another version refuses every HELLO it cannot read
            self._send(encode_refuse(REFUSE_VERSION, "the peer speaks protocol version %d" % self.version,
                                     self.version))
            return False
        theirs = decode_decl(msg)
        diff = compare((self.step_ns, self.to_peer, self.to_bench), theirs) if self.check else None
        if diff is not None:
            self._send(encode_refuse(*diff))
            return False
        self._send(encode_decl(ACCEPT, self.step_ns, self.to_peer, self.to_bench))
        return True

    def run(self, step, before_step=None):
        """Handshake, then answers every STEP with step(k, values) until BYE. Returns an exit code.

        before_step(k), if given, runs before each step's arithmetic; tests use it to misbehave."""
        try:
            if not self.handshake():
                return EXIT_REFUSED
            n_in, n_out = len(self.to_peer), len(self.to_bench)
            bye = header(BYE)
            while True:
                msg = self._recv()
                if msg[:HEADER.size] == bye:
                    return EXIT_OK
                values = decode_values(msg, STEP, self.steps, n_in)
                if before_step is not None:
                    before_step(self.steps)
                out = list(step(self.steps, values))
                if len(out) != n_out:
                    raise CosimError("vectors", "step() gave %d values; the peer declares %d" % (len(out), n_out))
                self._send(encode_values(REPLY, self.steps, out))
                self.steps += 1
        except CosimError as e:
            print("otk_cosim: %s" % e, file=sys.stderr)
            return EXIT_PROTOCOL
        finally:
            self.sock.close()


def _names(spec, prefix):
    """'a,b,c' or a count ('3' gives prefix0, prefix1, prefix2); '' is none."""
    if spec == "":
        return []
    if spec.isdigit():
        return ["%s%d" % (prefix, i) for i in range(int(spec))]
    return spec.split(",")


def main(argv):
    import argparse

    ap = argparse.ArgumentParser(description="An echo peer: REPLY value i = the STEP's value i mod n, "
                                 "plus i, plus k. For tests and for measuring the round trip.")
    ap.add_argument("--step-ns", type=int, default=10_000_000)
    ap.add_argument("--to-peer", default="1", help="names, comma-separated, or a count (x0, x1, ...)")
    ap.add_argument("--to-bench", default="1", help="names, comma-separated, or a count (y0, y1, ...)")
    ap.add_argument("--version", type=int, default=VERSION, help="pretend to speak another version")
    ap.add_argument("--no-check", action="store_true", help="accept any HELLO, to test the bench's own check")
    ap.add_argument("--exit-at", type=int, help="exit with status 1 on receiving this step")
    ap.add_argument("--hang-at", type=int, help="stop answering at this step")
    ap.add_argument("--nan-at", type=int, help="reply a NaN at this step (bypassing the encoder's check)")
    ap.add_argument("--wrong-k-at", type=int, help="reply with the next step's number at this step")
    a = ap.parse_args(argv)

    peer = Peer(a.step_ns, _names(a.to_peer, "x"), _names(a.to_bench, "y"), version=a.version,
                check=not a.no_check)

    def misbehave(k):
        if k == a.exit_at:
            os._exit(1)
        if k == a.hang_at:
            while True:
                time.sleep(3600)
        if k in (a.nan_at, a.wrong_k_at):
            if k == a.nan_at:
                bad = header(REPLY) + struct.pack("<Q", k) + struct.pack("<d", float("nan")) * len(peer.to_bench)
            else:
                bad = encode_values(REPLY, k + 1, [0.0] * len(peer.to_bench))
            peer._send(bad)
            peer.steps += 1
            raise CosimError("protocol", "misbehaved at step %d on purpose" % k)

    def echo(k, values):
        n = len(values)
        return [(values[i % n] if n else 0.0) + i + k for i in range(len(peer.to_bench))]

    return peer.run(echo, before_step=misbehave)


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
