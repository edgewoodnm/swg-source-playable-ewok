"""Stage a third-row Ewok selector and additive English labels. No target writes."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import struct
import xml.etree.ElementTree as ET

STRINGS = {
    "player_species": {
        "name_ewok": "Ewok",
        "desc_ewok": "(EE-wok) Ewoks build their villages high in the forests of Endor. "
                     "These small hunters learn to track prey, set traps and travel through "
                     "the treetops. Equipped clothing and armor stay hidden so your fur remains visible."
    },
    "skl_n": {"species_ewok": "Ewok Species Features"},
    "skl_d": {"species_ewok": "Ewok Abilities"},
}
LABELS = {"string/en/" + name + ".stf": items for name, items in STRINGS.items()}


def check(condition, message):
    if not condition:
        raise ValueError(message)


def parse_table(raw):
    """Return raw record boundaries, keeping existing UTF-16 text and CRCs intact."""
    magic, version, nxt, count = struct.unpack_from("<IBII", raw)
    pos = 13
    values = {}
    keys = {}
    for _ in range(count):
        number, _, length = struct.unpack_from("<III", raw, pos)
        pos += 12
        end = pos + length * 2
        check(end <= len(raw) and number not in values, "Invalid string value")
        values[number] = raw[pos:end].decode("utf-16-le")
        pos = end
    split = pos
    for _ in range(count):
        number, length = struct.unpack_from("<II", raw, pos)
        pos += 8
        key = raw[pos:pos + length].decode("latin1")
        check(key not in keys and number in values, "Invalid string key")
        keys[key] = number
        pos += length
    check(pos == len(raw) and set(keys.values()) == set(values), "Invalid string table")
    return (magic, version, nxt, count), split, {k: values[i] for k, i in keys.items()}, set(values)


def labels(raw, additions):
    (magic, version, nxt, count), split, old, indices = parse_table(raw)
    check(not (old.keys() & additions.keys()), "Ewok labels already present. Review this layer.")
    start = max(nxt, max(indices, default=0) + 1)
    vals = bytearray(raw[13:split])
    keys = bytearray(raw[split:])
    for number, (key, value) in enumerate(additions.items(), start):
        data = value.encode("utf-16-le")
        vals.extend(struct.pack("<III", number, 0xffffffff, len(data) // 2) + data)
        keys.extend(struct.pack("<II", number, len(key)) + key.encode("ascii"))
    size = len(additions)
    result = struct.pack("<IBII", magic, version, start + size, count + size) + vals + keys
    check(parse_table(result)[2] == old | additions, "String merge verification failed")
    return result


def markup(text):
    return ET.fromstring("<root>" + text + "</root>")


def only(values, what):
    matches = list(values)
    check(len(matches) == 1, f"Expected one {what}, found {len(matches)}")
    return matches[0]


def named(text, tag, name):
    """Match one SWG multiline tag at its own indentation, including nested tags."""
    pattern = (rf"(?m)^(?P<indent>[ \t]*)<{tag}\s[^<>]*?\bName='{name}'[^<>]*?"
               rf"(?:/>|>[\s\S]*?^(?P=indent)</{tag}>)\r?\n")
    return only(re.finditer(pattern, text), name)


def replace_attr(head, attr, value):
    replaced, n = re.subn(rf"(?<![\w.]){attr}='[^']*'", f"{attr}='{value}'", head)
    check(n == 1, "Missing or ambiguous attribute " + attr)
    return replaced


def styles(text):
    # Some unrelated style tags have numeric attributes, so parse only this namespace.
    check("ui_race_ewok_male" not in text, "Portrait style already present")
    source = named(text, "Namespace", "ui_race_human_male")
    block = source.group().replace("ui_race_human_male", "ui_race_ewok_male")
    tree = ET.fromstring(block)
    check(sum(e.get("Source") == "ui_race_ewok_male" for e in tree.iter()) == 5,
          "Unexpected portrait state count")
    return text[:source.end()] + block + text[source.end():]


def avatars(text):
    check("species_ewok" not in text and "npc_ewok_" not in text, "Review existing Ewok entries")
    for container, donor, names in (
        ("SpeciesSelection", "human", ("ewok",)),
        ("paletteColumnData", "wr_leather", ("npc_ewok_light", "npc_ewok_dark")),
    ):
        group = named(text, "DataSource", container)
        src = named(group.group(), "Data", donor).group()
        block = "".join(src.replace(donor, name).replace(donor.title(), name.title()) for name in names)
        if donor == "human":
            for key, value in (("maxy", "1.08"), ("maxz", "0.85"), ("y", "0.69"), ("z", "3.8")):
                block = replace_attr(block, "cameraoffset" + key, value)
            data = ET.fromstring(block)
            for sex in ("male", "female"):
                check(data.get("appearance" + sex) == f"object/creature/player/shared_ewok_{sex}.iff",
                      "Unexpected species template")
            check(data.get("skill") == "species_ewok" and data.get("Text") == "@player_species:name_ewok"
                  and data.get("description") == "@player_species:desc_ewok", "Review species references")
        else:
            check(block.count("columns='8'") == 2, "Expected eight-column palettes")
        where = text.rfind("\n", group.start(), text.rfind("</DataSource>", group.start(), group.end())) + 1
        text = text[:where] + block + text[where:]
    markup(text)
    return text


def panel(tree):
    return only((p for p in tree.iter("Composite") if any(
        c.get("Name") == "checkNewbieTutorial" for c in p)), "tutorial panel")


def selector(text):
    check("species_ewok_" not in text and "Name='ewok'" not in text, "Selector already present")
    before = panel(markup(text))
    names = [item.get("Name") for item in before]
    stock = ["species1_male", "species1_female", "species2_male", "species2_female"]
    third = names[4:5] == ["species3"]
    tail = ["speciesName", "speciesDescription", "gender", "spacer", "clothing", "spacer",
            "label", "nameBox", "spacer", "p", "spacer", "randomName", "spacer", "checkNewbieTutorial"]
    check(names == stock + (["species3"] if third else []) + tail, "Custom selector layout needs review")
    check(before.get("Size") == "311,614", "Unexpected tutorial panel size")
    bindings = []
    for sex in ("male", "female"):
        anchor = only(re.finditer(
            rf"(?m)^([ \t]+)species_human_{sex}='p\.target\.character\.c\.species1_{sex}\.human\.button'(\r?\n)",
            text), "human binding")
        bindings.append(anchor[1] + f"species_ewok_{sex}='p.target.character.c.species3.ewok.button'" + anchor[2])
    text = text[:anchor.end()] + "".join(bindings) + text[anchor.end():]
    row = named(text, "Composite", "species1_male").group()
    icon = named(row, "Page", "human").group()
    icon = icon.replace("human", "ewok").replace("Human", "Ewok").replace("ismale='false'", "ismale='true'")
    check("ui_race_ewok_male.style" in icon, "Unexpected portrait reference")
    if third:
        old = named(text, "Composite", "species3")
        slots = list(before[4])
        check(0 < len(slots) < 5 and before[4].get("Size") == "289,66", "Third row full or incompatible")
        buttons = [named(old.group(), "Page", re.escape(t.get("Name"))) for t in slots]
        a, b = buttons[0].start(), buttons[-1].end()
        check(old.group()[a:b] == "".join(v.group() for v in buttons), "Unknown controls in third row")
        pages = [v.group() for v in buttons]
        start, end = old.start() + a, old.start() + b
    else:
        pages = []
        start = end = named(text, "Composite", "species2_female").end()
    pages.append(icon)
    def position(block, index):
        opening, rest = block.split(">", 1)
        x = 117 + 57 * index - (len(pages)-1)*57//2
        return replace_attr(opening, "Location", f"{x},8") + ">" + rest
    result = "".join(position(v, i) for i, v in enumerate(pages))
    if not third:
        header = row.split(">", 1)[0].replace("species1_male", "species3")
        result = replace_attr(header, "Location", "9,132") + ">" + row.split(">", 1)[1].split("\n", 1)[0] + "\n" + result
        result += row[row.rfind("\n", 0, row.rfind("</Composite>")) + 1:]
    text = text[:start] + result + text[end:]

    # Reclaim the added 66 px from spacers only. Preserve interactive widget sizes.
    row = named(text, "Composite", "species3")
    indent = row["indent"]
    openings = list(re.finditer(rf"(?m)^{re.escape(indent)}<\w+\s[^<>]*>", text[row.end():]))
    y = 198
    gaps = iter((5, 7, 5, 5, 7))
    edits = []
    for entry, wanted in zip(openings, tail):
        head = entry.group()
        check(f"Name='{wanted}'" in head, "Review panel row " + wanted)
        x = re.search(r"\bLocation='(-?\d+),", head)[1]
        head = replace_attr(head, "Location", f"{x},{y}")
        width, height = map(int, re.search(r"\bSize='(\d+),(\d+)'", head).groups())
        if wanted == "spacer":
            height = next(gaps)
            for attr in ("Size", "ScrollExtent"):
                head = replace_attr(head, attr, f"{width},{height}")
        if wanted in ("speciesName", "speciesDescription", "label"):
            limit = f"16384,{height}"
            if "MaximumSize=" in head:
                head = replace_attr(head, "MaximumSize", limit)
            else:
                check("MinimumSize=" in head, "Expected text height constraint")
                nl = "\r\n" if "\r\n" in head else "\n"
                indent2 = re.search(r"(?m)^([ \t]*)MinimumSize=", head)[1]
                head = head.replace("MinimumSize=", f"MaximumSize='{limit}'" + nl + indent2 + "MinimumSize=", 1)
        edits.append((entry.start()+row.end(), entry.end()+row.end(), head))
        y += height
    check(y == 606 and len(edits) == len(tail), "Unexpected selector height")
    for start, end, head in reversed(edits):
        text = text[:start] + head + text[end:]
    after = panel(markup(text))
    check(after[-1].get("Location").endswith(",574") and after[-1].get("Size").endswith(",32"),
          "Tutorial checkbox outside expected bounds")
    check(after[4][-1].get("Name") == "ewok" and after[4][-1][0].get("Name") == "button",
          "Ewok button missing")
    return text


UI = {"ui/ui_styles.inc": styles, "ui/ui_avatardata.inc": avatars, "ui/ui_avatar_simple.inc": selector}


def build(client, server, out):
    sources = {"client": client.resolve(), "server": server.resolve()}
    out = out.resolve()
    check(not out.exists() or not any(out.iterdir()), "Output must be new or empty")
    files = {}
    report = {"client": {}, "server": {}, "inputs": {}}
    for side, directory in sources.items():
        check(directory.is_dir() and not out.is_relative_to(directory), "Choose separate input and output trees")
        for key in list(LABELS) + (list(UI) if side == "client" else []):
            path = directory / key
            check(path.resolve() == path and path.is_file(), f"Missing or linked {side} input {key}")
            raw = path.read_bytes()
            data = labels(raw, LABELS[key]) if key in LABELS else UI[key](raw.decode("latin1")).encode("latin1")
            report["inputs"][side + "/" + key] = hashlib.sha256(raw).hexdigest()
            report[side][key] = hashlib.sha256(data).hexdigest()
            files[out / side / key] = data
    files[out / "ui.json"] = (json.dumps(report, indent=2, sort_keys=True) + "\n").encode("utf8")
    for path, data in files.items():
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("xb") as target:
            target.write(data)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ("client", "server", "out"):
        parser.add_argument("--" + arg, required=True, type=Path)
    args = parser.parse_args()
    try:
        build(args.client, args.server, args.out)
    except (ValueError, OSError, ET.ParseError, struct.error) as exc:
        parser.exit(1, f"UI merge stopped. {exc}\n")
    print("Verified three UI files and six English string tables.")
