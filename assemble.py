"""Verify four local Ewok builds and assemble a private loose staging tree."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import struct
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).absolute().parent / "data"))
import build as data_tool
from ewok_iff import Table, require, u32
from ewok_tables import GEAR, INFO, STATS

SIDES = ("client", "server")
STRINGS = {f"string/en/{key}.stf" for key in ("player_species", "skl_n", "skl_d")}
UI = {"server": STRINGS, "client": STRINGS | {f"ui/ui_{k}.inc" for k in ("avatar_simple", "styles", "avatardata")}}
NATIVE = {f"src/engine/{s}/library/{s}Game/src/shared/object/CreatureObject.cpp" for s in SIDES} | {
    "script/library/skill.java", "script/library/utils.java", "script/player/species_innate.java",
    "script/player/base/base_player.java"}
# SHA-256 of the sorted 837 virtual names, one per line. Motion emits no on-disk manifest.
MOTION_NAMES = "fffa56748f1baed7923e8fb63f6c28b39b10592d939b61e0373e914719eeb83a"
sha = data_tool.sha


def kind(path):
    try:
        info = path.lstat()
    except FileNotFoundError:
        return None
    require(not stat.S_ISLNK(info.st_mode) and not getattr(info, "st_file_attributes", 0) & 0x400,
            f"Link or reparse point rejected at {path}")
    if stat.S_ISDIR(info.st_mode):
        return "dir"
    require(stat.S_ISREG(info.st_mode), f"Special file rejected at {path}")
    return "file"


def directory(path, create=False):
    for part in (*reversed(path.parents), path):
        state = kind(part)
        if state is None:
            if not create:
                return False
            part.mkdir()
            state = kind(part)
        require(state == "dir", f"Expected directory at {part}")
    return True


def walk(root):
    todo, files = [root], {}
    while todo:
        current = todo.pop()
        for path in current.iterdir():
            require(re.fullmatch(r"[a-zA-Z0-9._-]+", path.name) and not path.name.endswith("."),
                    f"Unsafe resource name {path.name}")
            if kind(path) == "dir":
                todo.append(path)
            else:
                files[path.relative_to(root).as_posix()] = path
    return files


def decode(raw):
    def unique(pairs):
        require(len(dict(pairs)) == len(pairs), "Duplicate manifest key")
        return dict(pairs)
    return json.loads(raw, object_pairs_hook=unique)


def snapshot(root, keys):
    actual = walk(root)
    if keys is None:
        encoded = ("\n".join(sorted(actual)) + "\n").encode()
        require(sha(encoded) == MOTION_NAMES, "Motion file list does not match this kit")
    else:
        require(set(actual) == keys, f"Missing or unexpected inputs under {root}: {sorted(keys ^ set(actual))[:4]}")
    result = {}
    for key, path in actual.items():
        require(kind(path) == "file", "Source file vanished")
        result[key] = path.read_bytes()
        require(result[key], "Empty input " + key)
    return result


def validate_data(data, indices):
    report = decode(data["manifest.json"])
    require(decode(data["registrations.json"]) == data_tool.registration(), "Incorrect registration records")
    require(set(report) == set(SIDES), "Expected client and server data manifests")
    for side in SIDES:
        sources = data_tool.SERVER_INPUTS if side == "server" else data_tool.SHARED_INPUTS
        before, files = report[side]["inputs"], report[side]["files"]
        require(set(before) == set(sources) and all(re.fullmatch("[0-9a-f]{64}", h) for h in before.values()),
                "Unexpected input hashes")
        tree = {k.split("/", 1)[1]: v for k, v in data.items() if k.startswith(side + "/")}
        require(set(tree) == set(files), "Data manifest and output names differ")
        for k, value in tree.items():
            layer = data_tool.layer(k) if side == "server" else "client"
            require(files[k] == {"before": before.get(k), "after": sha(value), "layer": layer},
                    "Data mismatch in " + side + "/" + k)
        gear, info = Table(tree[GEAR]), Table(tree[INFO])
        require(gear.cols[1:] == [r[0] for r in info.rows] and
                info.rows[-2:] == [["Male Ewok", u32(22), u32(0)], ["Female Ewok", u32(22), u32(1)]] and
                len(gear.cols) == indices["male_column"] + 2, "Incorrect equipment columns")
    for key in (*data_tool.SHARED, INFO):
        require(data["server/" + key] == data["client/" + key], "Mismatched shared file " + key)
    cols = Table(data["server/" + STATS]).cols
    require(len(cols) == 1 + 6 * (indices["stat_block"] + 1) and
            cols[-6:] == "ewk_lck ewk_pre ewk_str ewk_con ewk_sta ewk_agi".split(), "Incorrect stat block")


def plan(data, native, motion, ui):
    common = {*data_tool.COMMON, *data_tool.PROFESSIONS, data_tool.CUSTOM, data_tool.REGISTRY, *data_tool.SHARED}
    data = snapshot(data, {"manifest.json", "indices.json", "registrations.json"} |
                    {"client/" + k for k in common} |
                    {"server/" + k for k in common | {STATS, data_tool.SIZES, *data_tool.SERVER}})
    native = snapshot(native, NATIVE | {"audit.json"})
    ui = snapshot(ui, {"ui.json"} | {side + "/" + k for side in SIDES for k in UI[side]})
    indices = decode(data["indices.json"])
    audit = decode(native["audit.json"])
    for i in (indices, audit["indices"]):
        require(set(i) == {"male_column", "female_column", "stat_block"} and all(type(x) is int for x in i.values())
                and i["female_column"] == i["male_column"] + 1 and i["male_column"] >= 21
                and i["stat_block"] >= 10 and i == indices, "Incompatible indices")
    validate_data(data, indices)
    require(set(audit["files"]) == NATIVE, "Unexpected native file list")
    for key, hashes in audit["files"].items():
        require(re.fullmatch("[0-9a-f]{64}", hashes["before"]) and
                hashes["after"] == sha(native[key]) != hashes["before"], "Native mismatch in " + key)
    report = decode(ui["ui.json"])
    for side in SIDES:
        require(report[side] == {k: sha(ui[side + "/" + k]) for k in UI[side]}, "UI mismatch on " + side)
    motion = snapshot(motion, None)
    for key, raw in motion.items():
        if key.endswith(".dds"):
            require(raw[:4] == b"DDS " and raw[12:20] == u32(64) * 2 and raw[84:88] == b"DXT5"
                    and len(raw) >= 4224, "Invalid portrait")
        else:
            tag = {".ans": b"KFAT", ".sat": b"SMAT", ".iff": b"XFMS", ".lat": b"LATT"}[Path(key).suffix]
            require(raw[:12] == b"FORM" + struct.pack(">I", len(raw) - 8) + tag, "Invalid motion file " + key)
    result = {"audit/data.json": data.pop("manifest.json"), "audit/indices.json": data.pop("indices.json"),
              "audit/registrations.json": data.pop("registrations.json"), "audit/native.json": native.pop("audit.json"),
              "audit/ui.json": ui.pop("ui.json")}
    for prefix, files in (("", data), ("", ui), ("client/", motion), ("source/", native)):
        for key, raw in files.items():
            name = prefix + key
            require(name not in result, "Destination conflict " + name)
            result[name] = raw
    require(len(result) == len({n.casefold() for n in result}), "Case-insensitive name collision")
    return result


def assemble(data, native, motion, ui, out):
    roots = [Path(p).absolute() for p in (data, native, motion, ui, out)]
    for i, path in enumerate(roots):
        require(".." not in path.parts and all(not path.is_relative_to(other) and not other.is_relative_to(path)
                for other in roots[:i]), "Use separate absolute paths or sibling folders without '..'")
        exists = directory(path)
        require(exists if i < 4 else not exists or not any(path.iterdir()), f"Missing input or nonempty output {path}")
    result = plan(*roots[:4])
    inventory = {name: sha(raw) for name, raw in result.items()}
    result["inventory.json"] = data_tool.encode(inventory)
    dest = roots[-1]
    directory(dest, True)
    require(not any(dest.iterdir()), "Output directory changed")
    for name, raw in result.items():
        path = dest / name
        directory(path.parent, True)
        require(kind(path) is None, "Destination occupied " + name)
        with path.open("xb") as stream:
            stream.write(raw)
        require(kind(path) == "file" and path.read_bytes() == raw, "Output verification failed " + name)
    require(set(walk(dest)) == set(result), "Output tree changed")
    return inventory


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for label in ("data", "native", "motion", "ui", "out"):
        parser.add_argument("--" + label, type=Path, required=True)
    try:
        print("Verified", len(assemble(**vars(parser.parse_args()))), "files plus inventory.json.")
    except (OSError, ValueError, KeyError, IndexError, TypeError, AttributeError, struct.error) as exc:
        parser.exit(1, f"Assembly stopped. {exc}\n")
