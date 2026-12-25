"""Small, strict readers for the compiled SWG formats used by the Ewok converter."""
import struct


def require(condition, message):
    if not condition:
        raise ValueError(message)


def u32(n):
    return struct.pack("<I", n)


def f32(x):
    return struct.pack("<f", x)


def number(buf):
    return struct.unpack("<I", buf)[0]


def text(s):
    require("\0" not in s, "NUL in string")
    return s.encode("latin1") + b"\0"


def chunk(tag, body):
    return tag + struct.pack(">I", len(body)) + body


def form(kind, body):
    return chunk(b"FORM", kind + body)


def parts(raw):
    cursor = 0
    while cursor < len(raw):
        tag, length = struct.unpack_from(">4sI", raw, cursor)
        cursor += 8
        require(cursor + length <= len(raw), "Truncated IFF chunk")
        yield tag, raw[cursor:cursor + length]
        cursor += length


def unwrap(raw, *kinds):
    for kind in kinds:
        (entry,) = parts(raw)
        require(entry[0] == b"FORM" and entry[1][:4] == kind, "Expected FORM " + kind.decode())
        raw = entry[1][4:]
    return raw


def fields(raw, tags):
    entries = list(parts(raw))
    require([k for k, _ in entries] == list(tags), "Unexpected chunk order or schema")
    return [v for _, v in entries]


def crc(name):
    value = 0xffffffff
    for ch in name.encode("ascii"):
        value ^= ch << 24
        for _ in range(8):
            value = ((value << 1) & 0xffffffff) ^ (0x04c11db7 if value & 0x80000000 else 0)
    return value ^ 0xffffffff


class Table:
    """Numeric cells retain their exact bytes, including booleans, enums and floats."""
    def __init__(self, raw):
        names, types, cells = fields(unwrap(raw, b"DTII", b"0001"), (b"COLS", b"TYPE", b"ROWS"))
        self.cols = names[4:-1].decode("latin1").split("\0")
        self.types = types[:-1].decode("latin1").split("\0")
        require(len(set(self.cols)) == len(self.cols) == len(self.types) == number(names[:4]),
                "Ambiguous table columns")
        self.rows = []
        pos = 4
        for _ in range(number(cells[:4])):
            row = []
            for kind in self.types:
                if kind[0] in "sS":
                    end = cells.index(0, pos)
                    row.append(cells[pos:end].decode("latin1"))
                    pos = end + 1
                else:
                    row.append(cells[pos:pos + 4])
                    pos += 4
            self.rows.append(row)
        require(pos == len(cells) and self.dump() == raw, "Unsupported datatable encoding")

    def dump(self):
        def encode(kind, value):
            if kind[0] in "sS":
                return text(value)
            require(type(value) is bytes and len(value) == 4, "Expected a 4-byte cell")
            return value
        names = u32(len(self.cols)) + b"".join(map(text, self.cols))
        types = b"".join(map(text, self.types))
        rows = u32(len(self.rows)) + b"".join(encode(t, value) for row in self.rows
                                                for t, value in zip(self.types, row, strict=True))
        return form(b"DTII", form(b"0001", chunk(b"COLS", names) + chunk(b"TYPE", types) + chunk(b"ROWS", rows)))

    def one(self, *prefix):
        matches = [r for r in self.rows if r[:len(prefix)] == list(prefix)]
        require(len(matches) == 1, "Expected one table row for " + str(prefix))
        return matches[0]


def registry_parts(raw):
    count, codes, offsets, pool = fields(unwrap(raw, b"CSTB", b"0000"),
                                         (b"DATA", b"CRCT", b"STRT", b"STNG"))
    n = number(count)
    require(len(codes) == len(offsets) == 4*n and n > 0 and pool.endswith(b"\0"), "Invalid CRC registry")
    index = list(zip(struct.unpack(f"<{n}I", codes), struct.unpack(f"<{n}I", offsets)))
    require(index == sorted(index) and len({k for k, _ in index}) == n, "Invalid CRC index")
    names = [pool[o:pool.index(0, o)].decode("latin1") for _, o in index]
    return index, names, pool


def register(raw, paths):
    """Append to the string pool and retain all prior CRC-to-offset bindings."""
    index, names, pool = registry_parts(raw)
    occupied = {k for k, _ in index}
    used = {s.replace("\\", "/").strip().lower() for s in names}
    for path in paths:
        code = crc(path)
        require(path not in used and code not in occupied, "Template name or CRC occupied: " + path)
        index.append((code, len(pool)))
        pool += text(path)
        used.add(path)
        occupied.add(code)
    index.sort()
    payload = (chunk(b"DATA", u32(len(index))) +
               chunk(b"CRCT", b"".join(u32(k) for k, _ in index)) +
               chunk(b"STRT", b"".join(u32(o) for _, o in index)) +
               chunk(b"STNG", pool))
    result = form(b"CSTB", form(b"0000", payload))
    actual, decoded, contents = registry_parts(result)
    require(index == actual and pool == contents, "CRC offsets changed")
    lookup = dict(zip((k for k, _ in actual), decoded))
    require(all(lookup[crc(path)] == path for path in paths), "Registry lookup failed")
    return result
