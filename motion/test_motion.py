"""Synthetic unit tests and optional independent readback of a local appearance build."""
import argparse
from hashlib import sha256
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
import zipfile
import zlib

if __package__ in (None, ""):
    sys.dont_write_bytecode = True
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import numpy as np
from motion.archive import Donor, Game, HEADER, TOC_RECORD, TRE_RECORD, crc, normalize
from motion.build import ICON, validate_destination, write_files
from motion.checks import verify
from motion.generate import verify_donor
from motion.portrait import portrait
from motion.retarget import channels, encode, inv, mul, unit


def write_toc(root, sku, entries):
    """Construct a small client index and data file using only fabricated test bytes."""
    tre = f"synthetic{sku}.tre"
    pool = tre.encode() + b"\0"
    body = bytearray()
    rows = bytearray()
    names = bytearray()
    for key, data in entries.items():
        compressed = zlib.compress(data) if data else b""
        rows += TOC_RECORD.pack(2, 0, crc(key), len(names), len(body), len(data), len(compressed))
        names += key.encode() + b"\0"
        body += compressed
    header = HEADER.pack(b" COT1000", 0, len(entries), len(rows), len(names), 0, 1, len(pool))
    (root / f"sku{sku}_client.toc").write_bytes(header + pool + rows + names)
    (root / tre).write_bytes(body)


def make_tre(key, data):
    names = key.encode() + b"\0"
    row = TRE_RECORD.pack(crc(key), len(data), HEADER.size, 0, 0, 0)
    table = zlib.compress(row)
    packed = zlib.compress(names)
    header = HEADER.pack(b"EERT5000", 1, HEADER.size + len(data), 2, len(table), 2, len(packed), len(names))
    return header + data + table + packed


class ReaderTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.game = self.root / "game"
        self.game.mkdir()
        write_toc(self.game, 0, {"a/test": b"first", "remove": b"test"})
        write_toc(self.game, 1, {"remove": b""})
        write_toc(self.game, 2, {"b": b"test"})
        write_toc(self.game, 3, {"a/test": b"last"})

    def test_stock_order_and_removal(self):
        game = Game(self.game)
        self.assertEqual(game.read("A\\Test"), b"last")
        self.assertEqual(set(game.keys()), {"a/test", "b"})
        self.assertNotIn("remove", game)
        self.assertIsNone(game.get("remove"))
        with self.assertRaises(KeyError):
            game.read("remove")

    def test_optional_priorities(self):
        a, b = self.root / "a.tre", self.root / "b.tre"
        a.write_bytes(make_tre("a/test", b"one"))
        b.write_bytes(make_tre("a/test", b"two"))
        self.assertEqual(Game(self.game, trees=[a, b]).read("a/test"), b"two")
        loose = self.root / "loose"
        (loose / "A").mkdir(parents=True)
        (loose / "A/Test").write_bytes(b"loose")
        self.assertEqual(Game(self.game, trees=[a, b], loose=loose).read("a/test"), b"loose")

    def test_zip_and_tre_agree(self):
        key = "appearance/skeleton/hk77_player.skt"
        tre, archive = self.root / "sample.tre", self.root / "sample.zip"
        tre.write_bytes(make_tre(key, b"example"))
        with zipfile.ZipFile(archive, "w", compression=zipfile.ZIP_DEFLATED) as z:
            z.writestr("swg_native_overrides/" + key, b"example")
            z.writestr("other/" + key, b"ignored")
        for path in (archive, tre):
            with Donor(path) as source:
                self.assertEqual(source.read(key), b"example")
                with self.assertRaises(ValueError):
                    source.read("unrelated")
                with self.assertRaises(KeyError):
                    source.read("appearance/lat/hk77_player.lat")

    def test_donor_hash_mismatch(self):
        with self.assertRaises(ValueError):
            verify_donor(lambda key: b"unknown", {"synthetic"})

    def test_truncated_toc_and_data(self):
        (self.game / "synthetic0.tre").write_bytes(b"")
        (self.game / "synthetic3.tre").write_bytes(b"")
        with self.assertRaises(ValueError):
            Game(self.game).read("a/test")
        (self.game / "sku3_client.toc").write_bytes(b"")
        with self.assertRaises(ValueError):
            Game(self.game)

    def test_invalid_paths_and_no_overwrite(self):
        for key in ("/absolute", "../x", "x/../y", "z:/other", "..\\outside", "x//y", "./file"):
            with self.assertRaises(ValueError):
                normalize(key)
        with self.assertRaises(ValueError):
            validate_destination(self.game / "build", self.game, None)
        out = validate_destination(self.root / "out", self.game, None)
        with self.assertRaises(ValueError):
            write_files(out, {"appearance/../bad": b"bad"})
        write_files(out, {"appearance/test": b"first"})
        with self.assertRaises(ValueError):
            write_files(out, {"appearance/test": b"overwrite"})
        self.assertEqual((out / "appearance/test").read_bytes(), b"first")

    def test_quaternions_and_channels(self):
        q = unit(np.array([[[2., 1., -3., 4.], [1., 0., 0., 0.]]]))
        actual = channels(encode(q, b"QCHN"), b"QCHN", 4, 1, 2)
        np.testing.assert_allclose(actual, q, atol=1e-6)
        np.testing.assert_allclose(mul(actual, inv(actual)), [[[1, 0, 0, 0]] * 2], atol=1e-6)


def readback(game, directory):
    """Validate the loose resources without access to any donor or existing build."""
    assets = {normalize(k.relative_to(directory).as_posix()): k.read_bytes()
              for k in directory.rglob("*") if k.is_file()}
    assert len(assets) == 837
    digest = sha256()
    for name, data in sorted(assets.items()):
        digest.update(name.encode("ascii") + b"\0" + sha256(data).digest())
    assert assets.pop(ICON) == portrait(game), "Portrait differs from local model render"
    report = verify(game, assets)
    print(f"PASS 837 files, {report['frames']} frames and {report['actions']} actions")
    print("Combined resource SHA-256", digest.hexdigest())


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Run Python without -O")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--game", type=Path)
    parser.add_argument("--out", type=Path)
    parser.add_argument("--loose", type=Path)
    parser.add_argument("--tree", type=Path, action="append", default=[])
    args = parser.parse_args()
    if bool(args.game) != bool(args.out):
        parser.error("Provide both --game and --out to check a full build")
    result = unittest.main(argv=[sys.argv[0]], exit=False).result
    if not result.wasSuccessful():
        raise SystemExit(1)
    if args.game:
        readback(Game(args.game, loose=args.loose, trees=args.tree), args.out)
