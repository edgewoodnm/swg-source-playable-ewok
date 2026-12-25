"""No game inputs required. Use a tiny synthetic motion set in a temporary tree."""
import json
from pathlib import Path
import stat
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).absolute().parent))
import assemble as a
from ewok_iff import form, u32


def table(columns, types=None, rows=()):
    t = a.Table.__new__(a.Table)
    t.cols, t.types, t.rows = columns, types or ["s"] * len(columns), rows
    return t.dump()


def put(path, body):
    path.parent.mkdir(exist_ok=True, parents=True)
    path.write_bytes(body if isinstance(body, bytes) else json.dumps(body).encode())


class Assembly(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name).resolve()
        self.paths = [root / n for n in ("data", "native", "motion", "ui", "out")]
        data, native, motion, ui, self.out = self.paths
        tool = a.data_tool
        idx = dict(male_column=21, female_column=22, stat_block=10)
        names = [f"column{i}" for i in range(20)] + ["Male Ewok", "Female Ewok"]
        tables = {
            a.GEAR: table(["first"] + names),
            a.INFO: table(["label", "id", "sex"], ["s", "I", "I"],
                          [[name, u32(22), u32(i % 2)] for i, name in enumerate(names)]),
            a.STATS: table([f"c{i}" for i in range(61)] + ["ewk_" + n for n in "lck pre str con sta agi".split()]),
        }
        before = a.sha(b"synthetic original")
        manifest, labels = {}, {}
        for side in a.SIDES:
            required = tool.SERVER_INPUTS if side == "server" else tool.SHARED_INPUTS
            inputs = {k: before for k in required}
            manifest[side] = {"inputs": inputs, "files": {}}
            for key in required:
                k = key.replace("human", "ewok")
                raw = tables.get(k, b"generated")
                put(data / side / k, raw)
                manifest[side]["files"][k] = dict(before=inputs.get(k), after=a.sha(raw),
                                                  layer=tool.layer(k) if side == "server" else side)
            labels[side] = {}
            for k in a.UI[side]:
                put(ui / side / k, b"caption")
                labels[side][k] = a.sha(b"caption")
        put(data / "manifest.json", manifest)
        put(data / "indices.json", idx)
        put(data / "registrations.json", tool.registration())
        put(ui / "ui.json", labels)
        files = {}
        for k in a.NATIVE:
            put(native / k, b"edited")
            files[k] = dict(before=before, after=a.sha(b"edited"))
        put(native / "audit.json", dict(indices=idx, files=files))
        clips = {"appearance/animation/sample.ans": form(b"KFAT", b"test"),
                 "texture/test.dds": b"DDS " + bytes(8) + u32(64) * 2 + bytes(64) + b"DXT5" + bytes(4136)}
        for k, raw in clips.items():
            put(motion / k, raw)
        digest = a.sha(("\n".join(sorted(clips)) + "\n").encode())
        mock = patch.object(a, "MOTION_NAMES", digest)
        mock.start()
        self.addCleanup(mock.stop)

    def rejected(self):
        with self.assertRaises(ValueError):
            a.assemble(*self.paths)
        self.assertFalse(self.out.exists())

    def test_verified_install_and_no_overwrite(self):
        self.out.mkdir()
        expected = a.assemble(*self.paths)
        report = self.out / "inventory.json"
        self.assertEqual(json.loads(report.read_bytes()), expected)
        self.assertEqual(expected, {k: a.sha(p.read_bytes()) for k, p in a.walk(self.out).items() if p != report})
        self.assertEqual({k.split("/")[0] for k in expected}, {"source", "client", "server", "audit"})
        with self.assertRaises(ValueError):
            a.assemble(*self.paths)
        self.assertEqual(json.loads(report.read_bytes()), expected)

    def test_index_conflict(self):
        p = self.paths[0] / "indices.json"
        put(p, dict(male_column=22, female_column=23, stat_block=10))
        self.rejected()
        q = self.paths[1] / "audit.json"
        put(q, {**json.loads(q.read_bytes()), "indices": json.loads(p.read_bytes())})
        self.rejected()  # Even agreeing metadata must fit the actual columns.

    def test_tampered_outputs(self):
        for i, key in [(0, "server/" + a.STATS), (1, "script/library/skill.java"),
                       (2, "appearance/animation/sample.ans"), (3, "client/ui/ui_styles.inc")]:
            path = self.paths[i] / key
            old = path.read_bytes()
            put(path, old + b"!")
            self.rejected()
            put(path, old)
        put(self.paths[0] / "accidental.txt", b"extra")
        self.rejected()

    def test_unsafe_layout(self):
        for target in (self.paths[0], self.paths[1] / "extra"):
            with self.assertRaises(ValueError):
                a.assemble(*self.paths[:4], target)
        original = Path.lstat
        for trap in (self.paths[0] / "server", self.paths[1] / "audit.json", self.out):
            for mode, flags in [(stat.S_IFLNK, 0), (stat.S_IFDIR, 0x400)]:
                def fake(p):
                    if p == trap:
                        return SimpleNamespace(st_mode=mode, st_file_attributes=flags)
                    return original(p)
                with patch.object(Path, "lstat", fake):
                    with self.assertRaisesRegex(ValueError, "reparse point"):
                        a.assemble(*self.paths)
                self.assertFalse(self.out.exists())


if __name__ == "__main__":
    unittest.main(verbosity=2)
