# SPDX-License-Identifier: Apache-2.0
"""The reference peer's tests (tools/cosim/otk_cosim.py): its codec against
tests/data/cosim/vectors.txt, which the C codec's test reads too, and the
peer's loop against a bench played by the test over a socketpair.

    python3 -I -m unittest discover -s tools/cosim/tests -v
"""

import math
import os
import socket
import struct
import sys
import threading
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, "..", "..", "..")
sys.path.insert(0, os.path.join(HERE, ".."))
import otk_cosim as c  # noqa: E402

TO_PEER = ["omega_rad_s"]
TO_BENCH = ["load_nm", "load_wheel_rpm"]


def vectors():
    out = {}
    with open(os.path.join(ROOT, "tests", "data", "cosim", "vectors.txt")) as f:
        for line in f:
            if line.startswith("#") or not line.strip():
                continue
            name, hexbytes = line.split()
            out[name] = bytes.fromhex(hexbytes)
    return out


class Codec(unittest.TestCase):
    def test_bytes_match_the_vectors(self):
        v = vectors()
        self.assertEqual(c.encode_decl(c.HELLO, 10_000_000, TO_PEER, TO_BENCH), v["hello"])
        self.assertEqual(c.encode_decl(c.ACCEPT, 10_000_000, TO_PEER, TO_BENCH), v["accept"])
        self.assertEqual(c.encode_refuse(c.REFUSE_VECTORS, "no load_wheel_rpm"), v["refuse_vectors"])
        self.assertEqual(c.encode_values(c.STEP, 3, [157.07963267948966]), v["step"])
        self.assertEqual(c.encode_values(c.REPLY, 3, [0.1, 1500.0]), v["reply"])
        self.assertEqual(c.encode_bye(500), v["bye"])
        self.assertEqual(c.decode_decl(v["hello"]), (10_000_000, TO_PEER, TO_BENCH))

    def test_values_cross_bit_for_bit(self):
        vals = [-0.0, sys.float_info.min / 4, sys.float_info.max, -1 / 3, 0.1, 1e-300]
        msg = c.encode_values(c.REPLY, 2**40, vals)
        got = c.decode_values(msg, c.REPLY, 2**40, 6)
        self.assertEqual(struct.pack("<6d", *vals), struct.pack("<6d", *got))
        self.assertTrue(math.copysign(1.0, got[0]) < 0)
        for bad in ([math.nan], [math.inf], [-math.inf]):
            with self.assertRaises(c.CosimError) as e:
                c.encode_values(c.STEP, 0, bad)
            self.assertEqual(e.exception.name, "nonfinite")

    def test_decode_refuses_what_is_wrong(self):
        msg = c.encode_values(c.REPLY, 5, [1.0, 2.0])
        for args in ((c.REPLY, 6, 2), (c.REPLY, 5, 1), (c.STEP, 5, 2)):
            with self.assertRaises(c.CosimError) as e:
                c.decode_values(msg, *args)
            self.assertEqual(e.exception.name, "protocol")
        with self.assertRaises(c.CosimError):
            c.decode_values(b"XTKC" + msg[4:], c.REPLY, 5, 2)
        nan = msg[:16] + struct.pack("<d", math.nan) + msg[24:]
        with self.assertRaises(c.CosimError) as e:
            c.decode_values(nan, c.REPLY, 5, 2)
        self.assertEqual(e.exception.name, "nonfinite")
        with self.assertRaises(c.CosimError):
            c.decode_decl(c.encode_decl(c.HELLO, 1, ["a"], ["b"])[:-1])

    def test_names(self):
        for good in ("omega_rad_s", "crane.hook_t", "x0", "a" * 63):
            self.assertTrue(c.name_valid(good), good)
        for bad in ("", "0x", "_x", "Omega", "a b", "a-b", "a" * 64):
            self.assertFalse(c.name_valid(bad), bad)
        with self.assertRaises(c.CosimError):
            c.encode_decl(c.HELLO, 1, ["a", "a"], [])
        with self.assertRaises(c.CosimError):
            c.encode_decl(c.HELLO, 1, ["v%d" % i for i in range(65)], [])
        longest = c.encode_decl(c.HELLO, 1, ["a%062d" % i for i in range(64)], ["b%062d" % i for i in range(64)])
        self.assertEqual(len(longest), c.MSG_MAX)

    def test_compare(self):
        mine = (10, ["a"], ["b", "c"])
        self.assertIsNone(c.compare(mine, (10, ["a"], ["b", "c"])))
        self.assertEqual(c.compare(mine, (20, ["a"], ["b", "c"]))[0], c.REFUSE_STEP)
        self.assertEqual(c.compare(mine, (10, ["a"], ["c", "b"]))[0], c.REFUSE_VECTORS)
        self.assertEqual(c.compare(mine, (10, ["a", "b"], ["c"]))[0], c.REFUSE_VECTORS)


class Bench:
    """The bench's side, played by the test on the other end of a socketpair."""

    def __init__(self, peer_kwargs, step):
        self.a, b = socket.socketpair(socket.AF_UNIX, socket.SOCK_SEQPACKET)
        self.a.settimeout(5)  # a test that fails must fail, not hang
        self.peer = c.Peer(fd=b.detach(), **peer_kwargs)
        self.code = None
        self.thread = threading.Thread(target=self._run, args=(step,), daemon=True)
        self.thread.start()

    def _run(self, step):
        self.code = self.peer.run(step)

    def ask(self, msg):
        self.a.send(msg)
        return self.a.recv(c.MSG_MAX + 1)

    def end(self, msg=None):
        if msg is not None:
            self.a.send(msg)
        else:
            self.a.close()
        self.thread.join(5)
        return None if self.thread.is_alive() else self.code


class PeerLoop(unittest.TestCase):
    KW = dict(step_ns=10_000_000, to_peer=TO_PEER, to_bench=TO_BENCH)

    def test_accept_steps_and_bye(self):
        b = Bench(self.KW, lambda k, v: [v[0] * 2.0, float(k)])
        ans = b.ask(c.encode_decl(c.HELLO, 10_000_000, TO_PEER, TO_BENCH))
        self.assertEqual(ans, c.encode_decl(c.ACCEPT, 10_000_000, TO_PEER, TO_BENCH))
        for k in range(100):
            rep = b.ask(c.encode_values(c.STEP, k, [0.25 * k]))
            self.assertEqual(c.decode_values(rep, c.REPLY, k, 2), [0.5 * k, float(k)])
        self.assertEqual(b.end(c.encode_bye(100)), c.EXIT_OK)
        self.assertEqual(b.peer.steps, 100)

    def test_refusals(self):
        cases = [
            (c.encode_decl(c.HELLO, 20_000_000, TO_PEER, TO_BENCH), c.REFUSE_STEP),
            (c.encode_decl(c.HELLO, 10_000_000, TO_PEER, ["load_nm"]), c.REFUSE_VECTORS),
            (c.encode_decl(c.HELLO, 10_000_000, TO_PEER, TO_BENCH[::-1]), c.REFUSE_VECTORS),
            (c.encode_decl(c.HELLO, 10_000_000, TO_PEER, TO_BENCH, version=2), c.REFUSE_VERSION),
        ]
        for hello, reason in cases:
            b = Bench(self.KW, lambda k, v: [0.0, 0.0])
            ans = b.ask(hello)
            version, kind = c.parse_header(ans)
            self.assertEqual(kind, c.REFUSE)
            got = struct.unpack_from("<H", ans, 8)[0]
            self.assertEqual(got, reason)
            self.assertEqual(b.end(), c.EXIT_REFUSED)

    def test_a_bench_that_goes_away(self):
        b = Bench(self.KW, lambda k, v: [0.0, 0.0])
        b.ask(c.encode_decl(c.HELLO, 10_000_000, TO_PEER, TO_BENCH))
        b.ask(c.encode_values(c.STEP, 0, [1.0]))
        self.assertEqual(b.end(), c.EXIT_PROTOCOL)

    def test_a_step_out_of_order(self):
        b = Bench(self.KW, lambda k, v: [0.0, 0.0])
        b.ask(c.encode_decl(c.HELLO, 10_000_000, TO_PEER, TO_BENCH))
        b.a.send(c.encode_values(c.STEP, 1, [1.0]))
        self.assertEqual(b.end(), c.EXIT_PROTOCOL)

    def test_a_step_function_that_gives_too_few(self):
        b = Bench(self.KW, lambda k, v: [0.0])
        b.ask(c.encode_decl(c.HELLO, 10_000_000, TO_PEER, TO_BENCH))
        b.a.send(c.encode_values(c.STEP, 0, [1.0]))
        self.assertEqual(b.end(), c.EXIT_PROTOCOL)


if __name__ == "__main__":
    unittest.main()
