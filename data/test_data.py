"""Check the output against both input views. Tests are read-only."""
import argparse
import json
from pathlib import Path
import sys

if not __debug__:
    raise SystemExit("Run with assertions enabled")
sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
import build
from ewok_iff import Table, crc, f32, form, chunk, parts, register, registry_parts, text, u32, unwrap
from ewok_models import MODELS, PLAYER, SERVER, SHARED, SAT, parse_manager
from ewok_tables import (BASIC, COMMON, CONTROLS, GEAR, INFO, LIMITS, MODS, PALETTE, PROFESSIONS,
                         SIZES, SKILLS, STATS, gear, server_stats)

IDS = (2059211422, -183431488, 2118060687, 1262071165, -1102456690)


def reject(call):
    try:
        call()
    except ValueError:
        return
    raise AssertionError("Expected rejection")


def smoke():
    assert [build.registration()[k]["id_i32"] for k in SERVER + SHARED] == list(IDS)
    assert crc("123456789") == 0xfc891918
    reject(lambda: list(parts(b"FORM" + b"\0\0\0\x06" + b"xx")))
    sample = form(b"CSTB", form(b"0000", chunk(b"DATA", u32(1)) + chunk(b"CRCT", u32(3))
                  + chunk(b"STRT", u32(0)) + chunk(b"STNG", text("sample"))))
    new = register(sample, SERVER + SHARED)
    assert registry_parts(new)[2].startswith(registry_parts(sample)[2])
    reject(lambda: register(new, SERVER))
    collision = sample.replace(u32(3), u32(crc(SERVER[0])))
    reject(lambda: register(collision, SERVER))
    for width in (21, 22, 30, 34):
        info = Table.__new__(Table)
        info.types = ["s", "I", "I"]
        names = ["Male Human", "Female Human"] + [f"test-{i}" for i in range(width - 3)]
        info.rows = [[n, u32(i//2), u32(i%2)] for i, n in enumerate(names)]
        wear = Table.__new__(Table)
        wear.cols = ["item"] + names
        wear.types = ["s"] * width
        wear.rows = [["test", ":block", ":default"] + [":default"] * (width - 3)]
        assert gear({GEAR: wear, INFO: info}) == {"test": [":block", ":hide"]}
        assert wear.cols[width:] == ["Male Ewok", "Female Ewok"]
        reject(lambda: gear({GEAR: wear, INFO: info}))
    for count in (10, 14, 18):
        levels = Table.__new__(Table)
        levels.cols = "level hum_lck hum_pre hum_str hum_con hum_sta hum_agi".split()
        levels.cols.extend(f"test-{i}" for i in range((count - 1) * 6))
        levels.types = ["i"] * len(levels.cols)
        levels.rows = [[u32(level)] + [u32(i) for i in range(count * 6)] for level in range(1, 91)]
        scale = Table.__new__(Table)
        scale.cols = "SPECIES_NAME MALE_MIN MALE_MAX FEMALE_MIN FEMALE_MAX".split()
        scale.rows = []
        assert server_stats(levels, scale) == count and all(r[-6:] == r[1:7] for r in levels.rows)
        reject(lambda: server_stats(levels, scale))


def verify_template(path, raw):
    if path == SERVER[0]:
        assert raw.count(text(PLAYER + "base/base_player.iff")) == 3
        return
    sex = int(path.endswith("_female.iff"))
    if path in SHARED:
        assert raw.count(text(PLAYER + "base/shared_base_player.iff")) == 3
        assert b"species\0\x01 " + u32(22) in raw
        assert b"race\0\x01 " + u32(1) in raw
        assert b"gender\0\x01 " + u32(sex) in raw
        assert b"scale\0\x03 " + f32(.72) + f32(.82) in raw
        assert text(SAT[sex]) in raw and text("clientdata/npc/client_shared_npc_ewok_" + "mf"[sex] + ".cdf") in raw
        assert raw.count(b"CVMM") == raw.count(b"MMVC") == 3
        for key in ("index_texture_1", "index_color_1", "index_color_2"):
            assert text("/shared_owner/" + key) in raw and text("/private/" + key) in raw
    else:
        assert raw.count(text(SERVER[0])) == 3 and text(SHARED[sex]) in raw


def verify_registry(prior, final):
    old, _, pool = registry_parts(prior)
    new, names, new_pool = registry_parts(final)
    added = set(new) - set(old)
    assert len(added) == 5 and set(old) <= set(new) and new_pool.startswith(pool)
    lookup = {key: name for (key, _), name in zip(new, names)}
    assert all(lookup[code & 0xffffffff] == key for key, code in zip(SERVER + SHARED, IDS))


def verify_manager(prior, final):
    old, new = parse_manager(prior), parse_manager(final)
    for name, values in old.items():
        if name != "CIDX":
            assert new[name][:len(values)] == values
    assert set(old["CIDX"]) <= set(new["CIDX"]) and len(new["CIDX"]) == len(old["CIDX"]) + 2
    assets = dict(new["CIDX"])
    for letter, sat in zip("mf", SAT):
        index = assets[crc(sat)]
        [(start, n)] = [(s, count) for i, s, count in new["LIDX"] if i == index]
        assert n == 1 and new["LLST"][start] == (assets[crc(f"appearance/mesh/ewok_{letter}.lmg")],)
        [(start, n)] = [(s, count) for i, s, count in new["UIDX"] if i == index]
        assert n == 3
        for (ref,), key in zip(new["ULST"][start:start+n], ("index_texture_1", "index_color_1", "index_color_2")):
            var, _, default = new["UCMP"][ref - 1]
            offset, = new["VNOF"][var - 1]
            assert new["NAME"][offset:].startswith(text("/shared_owner/" + key))
            assert new["DEFV"][default - 1] == (0,)


def verify_table(key, prior, final, indices):
    """Removing the additions must recover the original table bytes."""
    old, new = Table(prior), Table(final)
    if key == GEAR:
        start = indices["male_column"]
        assert new.cols[start:] == ["Male Ewok", "Female Ewok"]
        assert len(new.rows) == len(old.rows)
        for got, row in zip(new.rows, old.rows):
            expected = [":block" if row[old.cols.index(sex + " Human")] == ":block" else ":hide"
                        for sex in ("Male", "Female")]
            assert got[start:] == expected
            del got[start:]
        del new.cols[start:], new.types[start:]
    elif key == STATS:
        start = indices["stat_block"] * 6 + 1
        assert len(new.rows) == 90 and len(new.cols) == start + 6
        for row in new.rows:
            assert row[start:] == row[1:7]
            del row[start:]
        del new.cols[start:], new.types[start:]
    elif key == PALETTE:
        for palette, count in (("npc_ewok_light", 160), ("npc_ewok_dark", 192)):
            row = new.one(palette)
            assert row[2::2] == [u32(count)] * 7
            if row not in old.rows:
                new.rows.remove(row)
    else:
        added = new.rows[len(old.rows):]
        if key == INFO:
            assert added == [["Male Ewok", u32(22), u32(0)], ["Female Ewok", u32(22), u32(1)]]
        elif key == SKILLS:
            assert len(added) == 1 and added[0][0] == "species_ewok" and added[0][18] == "ewok"
            for name in BASIC:
                r, prior_rule = new.one(name), old.one(name)[18]
                assert r[18] == (prior_rule if not prior_rule or "ewok" in prior_rule.split(",") else prior_rule + ",ewok")
                r[18] = prior_rule
        elif key == SIZES:
            assert added == [["ewok", f32(.72), f32(.82), f32(.72), f32(.82)]]
        elif key in (LIMITS, MODS):
            assert added == [[*MODELS, *old.one("human_male", "human_female")[2:]]]
        elif key == CONTROLS:
            assert [(r[0], r[3]) for r in added] == [(m, k) for m in MODELS
                                                    for k in ("height", "pattern", "color_fur", "color_markings")]
        else:
            assert [r[0] for r in added] == list(MODELS)
        del new.rows[len(old.rows):]
    assert new.dump() == prior, key


def verify(server, client, output):
    indices = json.loads((output / "indices.json").read_text())
    assert all(type(v) is int for v in indices.values())
    assert indices["female_column"] == indices["male_column"] + 1
    assert json.loads((output / "registrations.json").read_text()) == build.registration()
    audit = json.loads((output / "manifest.json").read_text())
    for side, root in (("server", server), ("client", client)):
        views = build.read_view(root.resolve(), side == "server")
        assert audit[side]["inputs"] == {k: build.sha(v) for k, v in views.items()}
        files = audit[side]["files"]
        assert len(files) == (25 if side == "server" else 20)
        for key, info in files.items():
            assert key in build.TEMPLATES or key in views
            final = (output / side / key).read_bytes()
            assert build.sha(final) == info["after"]
            if key in build.TEMPLATES:
                verify_template(key, final)
                continue
            original = views[key]
            assert build.sha(original) == info["before"]
            if key == build.REGISTRY:
                verify_registry(original, final)
            elif key == build.CUSTOM:
                verify_manager(original, final)
            elif key in PROFESSIONS:
                original_body = unwrap(original, b"PRFI", b"0000")
                body = unwrap(final, b"PRFI", b"0000")
                assert body.startswith(original_body)
                extra = list(parts(body[len(original_body):]))
                assert len(extra) == 2
                for (tag, ptmp), name in zip(extra, SHARED):
                    assert tag == b"FORM" and text(name) in ptmp
                    human = chunk(b"NAME", text(name.replace("ewok", "human")))
                    assert ptmp.replace(chunk(b"NAME", text(name)), human) in original_body
            else:
                assert key in COMMON + (SIZES, STATS)
                verify_table(key, original, final, indices)
    print("Verified five registrations, all 45 outputs, earlier records and 90 levels.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for option in ("--server", "--client", "--out"):
        parser.add_argument(option, type=Path)
    args = parser.parse_args()
    smoke()
    print("Synthetic layout, collision and compatibility checks passed.")
    if any(vars(args).values()):
        if not all(vars(args).values()):
            parser.error("Provide --server, --client and --out together")
        verify(args.server, args.client, args.out)
