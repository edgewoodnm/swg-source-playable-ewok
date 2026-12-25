"""Synthetic string tests and an optional readback against your game inputs."""
from pathlib import Path
import argparse
import hashlib
import json
import struct
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import build as b


class Tables(unittest.TestCase):
    def test_preserves_utf16(self):
        table = struct.pack("<IBII", 1, 1, 1, 0)
        first = b.labels(table, {"alpha": "\U0001f332"})
        last = b.labels(first, {"beta": "Ewok"})
        self.assertEqual(b.parse_table(last)[2], {"alpha": "\U0001f332", "beta": "Ewok"})
        self.assertRaises(ValueError, b.labels, last, {"alpha": "conflict"})
        self.assertRaises(ValueError, b.parse_table, last + b"x")

    def test_refuse_partial(self):
        self.assertRaises(ValueError, b.selector, "species_ewok_female=")
        self.assertRaises(ValueError, b.styles, "ui_race_ewok_male")
        self.assertRaises(ValueError, b.avatars, "species_ewok")


def verify(client, server, out):
    sha = lambda p: hashlib.sha256(p.read_bytes()).hexdigest()
    report = json.loads((out / "ui.json").read_bytes())
    for key, digest in report["inputs"].items():
        kind, name = key.split("/", 1)
        b.check(sha((client if kind == "client" else server) / name) == digest, "Input changed: " + key)
    for side, base in (("client", client), ("server", server)):
        files = set(b.LABELS) | (set(b.UI) if side == "client" else set())
        b.check(report[side] == {k: sha(out / side / k) for k in files}, "Output changed")
        for name, additions in b.LABELS.items():
            old = b.parse_table((base / name).read_bytes())
            after = b.parse_table((out / side / name).read_bytes())
            b.check(after[2] == old[2] | additions and after[3] >= old[3], "Bad localization")
    name = "ui/ui_avatar_simple.inc"
    before = b.panel(b.markup((client / name).read_bytes().decode("latin1")))
    result = b.markup((out / "client" / name).read_bytes().decode("latin1"))
    current = b.panel(result)
    for i in range(4):
        b.check(b.ET.tostring(before[i]) == b.ET.tostring(current[i]), "Changed stock button row")
    b.check(current[-1].attrib == before[-1].attrib or
            {k:v for k,v in current[-1].attrib.items() if k != "Location"} ==
            {k:v for k,v in before[-1].attrib.items() if k != "Location"}, "Changed tutorial behavior")
    for sex in ("female", "male"):
        values = [c.get("species_ewok_" + sex) for c in result.iter() if "species_ewok_" + sex in c.attrib]
        b.check(values == ["p.target.character.c.species3.ewok.button"], "Bad button binding")
    b.check([e.get("Name") for e in current[4]] ==
            ([e.get("Name") for e in before[4]] if before[4].get("Name") == "species3" else []) + ["ewok"],
            "Previous selector changed")
    last = 0
    for page in current[4]:
        x, y = map(int, page.get("Location").split(","))
        w, h = map(int, page.get("Size").split(","))
        b.check(last <= x and x+w <= 289 and y >= 0 and y+h <= 66, "Invalid icon position")
        last = x+w
    y = 132
    for elem in current[4:]:
        b.check(int(elem.get("Location").split(",")[1]) == y, "Selector row mismatch")
        y += int(elem.get("Size").split(",")[1])
    b.check(y == 606 <= int(current.get("Size").split(",")[1]), "Clipped tutorial checkbox")
    print("Verified labels, old icons, both model bindings and tutorial layout.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("client", "server", "out"):
        parser.add_argument("--" + name, type=Path)
    args = parser.parse_args()
    if any(vars(args).values()):
        if not all(vars(args).values()):
            parser.error("Supply all three paths together")
        verify(**vars(args))
    else:
        unittest.main()
