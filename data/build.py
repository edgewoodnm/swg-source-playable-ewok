"""Offline converter for the two Ewok player models. Reads two effective game views."""
import argparse
import hashlib
import json
import struct
import sys
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
from ewok_iff import crc, register, require
from ewok_models import SERVER, SHARED, customization, player_template
from ewok_tables import COMMON, PROFESSIONS, STATS, SIZES, INFO, merge

CUSTOM = "customization/asset_customization_manager.iff"
REGISTRY = "misc/object_template_crc_string_table.iff"
TEMPLATES = SERVER + SHARED
SHARED_INPUTS = (*COMMON, *PROFESSIONS, CUSTOM, REGISTRY, *(p.replace("ewok", "human") for p in SHARED))
SERVER_INPUTS = (*SHARED_INPUTS, STATS, SIZES, *(p.replace("ewok", "human") for p in SERVER))


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def registration():
    result = {}
    for path in TEMPLATES:
        code = crc(path)
        result[path] = {"crc_u32": code, "id_i32": code if code < 2**31 else code - 2**32}
    return result


def check_pair(server, client):
    server_data, layout, server_gear, _ = server
    client_data, columns, client_gear, _ = client
    require(all(layout[k] == v for k, v in columns.items()), "Client/server equipment column mismatch")
    require(server_data[INFO] == client_data[INFO], "Different client/server species or gender assignments")
    for path in SHARED:
        require(server_data[path] == client_data[path], "Shared player templates differ: " + path)
    for name in server_gear.keys() & client_gear.keys():
        require(server_gear[name] == client_gear[name], "Different equip permissions: " + name)
    return layout


def read_view(folder, is_server):
    require(folder.is_dir(), "Missing input directory")
    for key in TEMPLATES:
        path = folder / key
        require(not path.exists() and not path.is_symlink(), "Target already exists: " + key)
    result = {}
    for key in SERVER_INPUTS if is_server else SHARED_INPUTS:
        path = folder / key
        require(path.resolve() == path and path.is_file(), "Missing loose input or link: " + key)
        result[key] = path.read_bytes()
    return result


def convert(inputs, is_server):
    outputs, layout, wearables, counts = merge(inputs.__getitem__, is_server)
    outputs[CUSTOM] = customization(inputs[CUSTOM])
    outputs[REGISTRY] = register(inputs[REGISTRY], TEMPLATES)
    for path in TEMPLATES if is_server else SHARED:
        outputs[path] = player_template(inputs[path.replace("ewok", "human")], path)
    return outputs, layout, wearables, counts


def layer(key):
    if key in SERVER or key in (STATS, SIZES):
        return "sys.server"
    if key == REGISTRY:
        return "registry"
    return "sys.shared"


def manifest(side, inputs, stage):
    outputs, _, gear, defaults = stage
    return {
        "inputs": {k: sha(v) for k, v in inputs.items()},
        "files": {k: {"before": sha(inputs[k]) if k in inputs else None, "after": sha(v),
                      "layer": layer(k) if side == "server" else "client"} for k, v in outputs.items()},
        "starter_items": defaults,
        "equipment": {sex: {token: sum(row[i] == token for row in gear.values())
                            for token in (":block", ":hide")} for i, sex in enumerate(("male", "female"))}
    }


def encode(value):
    return (json.dumps(value, indent=2, sort_keys=True) + "\n").encode("utf8")


def build(server, client, dest):
    require(not dest.is_symlink(), "Output must not be a link")
    server, client, dest = (p.resolve() for p in (server, client, dest))
    for src in (server, client):
        require(src != dest and src not in dest.parents and dest not in src.parents, "Output overlaps an input")
    require(not dest.exists() or (dest.is_dir() and not any(dest.iterdir())), "Need an empty output directory")
    inputs = {"server": read_view(server, True), "client": read_view(client, False)}
    views = {name: convert(data, name == "server") for name, data in inputs.items()}
    indices = check_pair(views["server"], views["client"])
    audit = {name: manifest(name, data, views[name]) for name, data in inputs.items()}
    planned = {name + "/" + key: raw for name, stage in views.items() for key, raw in stage[0].items()}
    planned["indices.json"] = encode(indices)
    planned["registrations.json"] = encode(registration())
    planned["manifest.json"] = encode(audit)
    # Only start writing after all checks on both views have passed.
    dest.mkdir(parents=True, exist_ok=True)
    require(not any(dest.iterdir()), "Output changed during conversion")
    for key, raw in sorted(planned.items()):
        path = dest / key
        path.parent.mkdir(parents=True, exist_ok=True)
        require(path.resolve() == path, "Unexpected output link")
        with path.open("xb") as out:
            out.write(raw)
    require(all((dest / key).read_bytes() == raw for key, raw in planned.items()), "Output verification failed")
    return indices


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--server", required=True, type=Path, help="Flattened server game root")
    parser.add_argument("--client", required=True, type=Path, help="Flattened client game root")
    parser.add_argument("--out", required=True, type=Path, help="Missing or empty output directory")
    args = parser.parse_args()
    try:
        indices = build(args.server, args.client, args.out)
    except (OSError, KeyError, IndexError, ValueError, struct.error, TypeError) as exc:
        parser.exit(1, f"Conversion stopped. {exc}\n")
    print("Verified both output trees.", json.dumps(indices, sort_keys=True))


if __name__ == "__main__":
    main()
