"""Build player-only template aliases and customization records from existing human and NPC data."""
import struct
from ewok_iff import chunk, crc, f32, fields, form, number, parts, require, text, u32, unwrap

PLAYER = "object/creature/player/"
MODELS = ("ewok_male", "ewok_female")
SHARED = tuple(PLAYER + "shared_" + m + ".iff" for m in MODELS)
SERVER = tuple(PLAYER + m + ".iff" for m in ("ewok", *MODELS))
SAT = ("appearance/of_ewok_player_m.sat", "appearance/of_ewok_player_f.sat")
SCALE = (.72, .82)
PALETTES = {"npc_ewok_light": 160, "npc_ewok_dark": 192}
VARIABLES = {"index_texture_1": (0, 4), "index_color_1": "palette/npc_ewok_light.pal",
             "index_color_2": "palette/npc_ewok_dark.pal"}


def variable_links():
    # Each nested struct ends at an XXXX continuation, including the empty final continuation.
    out = bytearray()
    for i, name in enumerate(VARIABLES):
        header = b"customizationVariableMapping\0\0" + u32(len(VARIABLES)) if i == 0 else b""
        out += chunk(b"XXXX", header + b"\x01MMVC")
        body = chunk(b"PCNT", u32(2))
        for key, prefix in (("sourceVariable", "/shared_owner/"), ("dependentVariable", "/private/")):
            body += chunk(b"XXXX", text(key) + b"\x01" + text(prefix + name))
        out += form(b"CVMM", body)
    return bytes(out) + chunk(b"XXXX", b"")


def player_template(raw, path):
    """Use only the operator's corresponding human template and its normal parent chain."""
    require(path in SERVER + SHARED, "Unexpected player template")
    shared = path in SHARED
    unwrap(raw, b"SCOT" if shared else b"CREO")
    if path == SERVER[0]:
        require(raw.count(text(PLAYER + "base/base_player.iff")) == 3
                and b"nameGeneratorType\0\x01human\0" in raw, "Expected standard human player parent")
        return raw
    sex = int(path.endswith("_female.iff"))
    label = "mf"[sex]
    changed = set()
    replacements = {
        b"species": b"\x01 " + u32(22),
        b"race": b"\x01 " + u32(1),
        b"objectName": b"\x01\x01species\0\x01ewok\0",
        b"appearanceFilename": b"\x01" + text(SAT[sex]),
        b"clientDataFile": b"\x01" + text(f"clientdata/npc/client_shared_npc_ewok_{label}.cdf"),
        b"scale": b"\x03 " + b"".join(map(f32, SCALE)),
    }

    def rewrite(buf):
        rows = []
        for tag, value in parts(buf):
            if tag == b"FORM":
                value = value[:4] + rewrite(value[4:])
            elif tag == b"XXXX":
                field, _, old = value.partition(b"\0")
                if shared and field in replacements:
                    require(field not in changed, "Repeated shared field")
                    value = field + b"\0" + replacements[field]
                    changed.add(field)
                elif shared and field == b"gender":
                    require(old == b"\x01 " + u32(sex), "Human gender mismatch")
                    changed.add(field)
                elif shared and field == b"customizationVariableMapping":
                    require(old == b"\x01" + u32(0), "Existing human variable links need manual review")
                    rows.append(variable_links())
                    changed.add(field)
                    continue
                elif not shared and value == text(PLAYER + "human.iff"):
                    value = text(SERVER[0])
                elif not shared and field == b"sharedTemplate":
                    require(old == b"\x01" + text(SHARED[sex].replace("ewok", "human")), "Unexpected human child")
                    value = field + b"\0\x01" + text(SHARED[sex])
                    changed.add(field)
            rows.append(chunk(tag, value))
        return b"".join(rows)

    result = rewrite(raw)
    if shared:
        require(changed == set(replacements) | {b"gender", b"customizationVariableMapping"}
                and result.count(text(PLAYER + "base/shared_base_player.iff")) == 3
                and result.count(b"CVMM") == 3, "Unsupported shared player template")
    else:
        require(changed == {b"sharedTemplate"} and result.count(text(SERVER[0])) == 3, "Bad player parent")
    return result


# All references into the ACST graph are one-based except string and list offsets.
LAYOUT = {"PNOF": "H", "VNOF": "H", "DEFV": "i", "IRNG": "ii", "RTYP": "H",
          "UCMP": "HHH", "ULST": "H", "UIDX": "HHB", "LLST": "H", "LIDX": "HHB", "CIDX": "IH"}


def parse_manager(raw):
    body = unwrap(raw, b"ACST", b"0000")
    names, *tables = fields(body, [b"NAME", *(key.encode() for key in LAYOUT)])
    values = {"NAME": names}
    for (key, fmt), buf in zip(LAYOUT.items(), tables):
        rows = list(struct.iter_unpack("<" + fmt, buf))
        if key.endswith("IDX"):
            require(rows == sorted(rows) and len({r[0] for r in rows}) == len(rows), "Bad index: " + key)
        values[key] = rows
    return values


def customization(raw):
    blocks = parse_manager(raw)
    assets = dict(blocks["CIDX"])
    require(sorted(assets.values()) == list(range(1, len(assets) + 1)), "Unsupported customization indices")
    parents = {"U": {}, "L": {}}
    for kind, table in parents.items():
        for index, start, n in blocks[kind + "IDX"]:
            entries = blocks[kind + "LST"][start:start + n]
            require(len(entries) == n, "Invalid customization list")
            table[index] = [item for item, in entries]

    def named(section, idx):
        require(idx > 0, "Invalid string index")
        offset, = blocks[section][idx - 1]
        buf = blocks["NAME"]
        return buf[offset:buf.index(0, offset)].decode("latin1")

    def control(idx):
        require(idx > 0, "Invalid usage index")
        var, bounds, default = blocks["UCMP"][idx - 1]
        require(min(var, bounds, default) > 0, "Invalid control")
        token, = blocks["RTYP"][bounds - 1]
        require(token > 0, "Missing variable bounds")
        span = named("PNOF", token & 32767) if token & 32768 else blocks["IRNG"][token - 1]
        return named("VNOF", var), span, blocks["DEFV"][default - 1][0], bounds, default

    def add(section, row):
        if row not in blocks[section]:
            blocks[section].append(row)
        return blocks[section].index(row) + 1

    def alias(name, bounds, default):
        label = "/shared_owner/" + name
        variables = blocks["VNOF"]
        index = next((i for i in range(1, len(variables)+1) if named("VNOF", i) == label), None)
        if index is None:
            index = add("VNOF", (len(blocks["NAME"]),))
            blocks["NAME"] += text(label)
        return add("UCMP", (index, bounds, default))

    new = set()
    for letter, alias_path in zip("mf", SAT):
        source = assets[crc("appearance/ewok_" + letter + ".sat")]
        mesh = assets[crc("appearance/mesh/ewok_" + letter + ".lmg")]
        require(parents["L"].get(source) == [mesh] and not parents["U"].get(source),
                "Unexpected stock Ewok attachment graph")
        queue = [mesh]
        seen = set()
        definitions = {}
        while queue:
            asset = queue.pop()
            if asset in seen:
                continue
            seen.add(asset)
            queue.extend(parents["L"].get(asset, ()))
            for idx in parents["U"].get(asset, ()):
                key, span, start, bounds, default = control(idx)
                name = key.removeprefix("/private/")
                require(key.startswith("/private/") and name in VARIABLES and VARIABLES[name] == span
                        and start == 0, "Unexpected stock Ewok shader variable")
                definitions[name] = (bounds, default)
        require(definitions.keys() == VARIABLES.keys(), "Missing stock Ewok shader controls")
        code = crc(alias_path)
        require(code not in assets and code not in new, "Ewok appearance already registered")
        new.add(code)
        asset = len(blocks["CIDX"]) + 1
        blocks["CIDX"].append((code, asset))
        controls = [alias(k, *definitions[k]) for k in VARIABLES]
        for kind, refs in (("U", controls), ("L", [mesh])):
            items = blocks[kind + "LST"]
            blocks[kind + "IDX"].append((asset, len(items), len(refs)))
            items.extend((v,) for v in refs)
    blocks["CIDX"].sort()
    require(max(map(len, blocks.values())) < 65536, "Customization manager exceeds 16-bit limits")
    data = chunk(b"NAME", blocks["NAME"])
    for key, fmt in LAYOUT.items():
        data += chunk(key.encode(), b"".join(struct.pack("<" + fmt, *r) for r in blocks[key]))
    result = form(b"ACST", form(b"0000", data))
    require(parse_manager(result) == blocks, "Could not reopen customization output")
    return result
