"""Bounded readers for the four client TOCs, optional TRE overlays and a local donor."""
from __future__ import annotations

from collections.abc import Iterable
from pathlib import Path
import re
import struct
import zipfile
import zlib


HEADER = struct.Struct("<8s7I")
TOC_RECORD = struct.Struct("<HH5I")
TRE_RECORD = struct.Struct("<6I")
MAX_RESOURCE = 128 << 20
MAX_INDEX = 64 << 20
MAX_DONOR_FILE = 4 << 20
REF = re.compile(rb"(?:object|appearance|shader|clientdata|palette|effect|texture)/[a-z0-9_./-]+\.[a-z0-9]{3}")


def refs(data: bytes) -> set[str]:
    return {s.decode("ascii") for s in REF.findall(data.lower().replace(b"\\", b"/"))}


def crc(key: str) -> int:
    """Sort names in the order used by the game."""
    value = 0xFFFFFFFF
    for c in key.encode("ascii"):
        value ^= c << 24
        for _ in range(8):
            value = ((value << 1) ^ (0x04C11DB7 if value & 0x80000000 else 0)) & 0xFFFFFFFF
    return value ^ 0xFFFFFFFF


def normalize(key: str) -> str:
    key = key.replace("\\", "/").lower()
    if ":" in key or "\0" in key or any(p in {"", ".", ".."} for p in key.split("/")):
        raise ValueError(f"Invalid virtual path {key!r}")
    return key


def bounded(path: Path, root: Path) -> Path:
    result = path.resolve()
    if not result.is_relative_to(root):
        raise ValueError(f"Reference outside resource root: {path.name!r}")
    return result


def _bytes(stream, length, limit):
    if not 0 <= length <= limit:
        raise ValueError("Resource exceeds size limit")
    data = stream.read(length)
    if len(data) != length:
        raise ValueError("Truncated resource")
    return data


def _decode(data, codec, size):
    if codec == 0:
        result = data
    elif codec == 2:
        decoder = zlib.decompressobj()
        result = decoder.decompress(data, size + 1)
        if not decoder.eof or decoder.unused_data:
            raise ValueError("Invalid compressed resource size")
    else:
        raise ValueError(f"Unsupported archive codec {codec}")
    if len(result) != size:
        raise ValueError("Expanded resource size mismatch")
    return result


def _resource(record, limit=MAX_RESOURCE):
    file, offset, size, packed, codec = record
    if not 0 < size <= limit:
        raise ValueError("Invalid resource size")
    with file.open("rb") as src:
        src.seek(offset)
        return _decode(_bytes(src, packed or size, limit), codec, size)


def _toc(path: Path):
    with path.open("rb") as src:
        magic, compression, count, length, names_len, _, nfiles, pool = HEADER.unpack(
            _bytes(src, HEADER.size, HEADER.size)
        )
        if magic != b" COT1000" or compression or length != count * TOC_RECORD.size:
            raise ValueError(f"Unsupported TOC format in {path.name}")
        raw_files = _bytes(src, pool, MAX_INDEX).rstrip(b"\0").split(b"\0")
        rows = _bytes(src, length, MAX_INDEX)
        names = _bytes(src, names_len, MAX_INDEX).split(b"\0")
        if src.read(1) or len(raw_files) != nfiles or len(names) != count + 1 or names[-1]:
            raise ValueError(f"Corrupt TOC index in {path.name}")
    files = []
    for raw in raw_files:
        name = raw.decode("latin1")
        if "/" in normalize(name):
            raise ValueError("Expected a TRE basename")
        files.append(bounded(path.parent / name, path.parent))
    for raw, row in zip(names[:-1], TOC_RECORD.iter_unpack(rows), strict=True):
        codec, file_id, _, _, offset, size, packed = row
        if size and file_id >= nfiles:
            raise ValueError("Invalid TRE reference")
        yield normalize(raw.decode("latin1")), ((files[file_id], offset, size, packed, codec) if size else None)


def _tree(path: Path):
    with path.open("rb") as src:
        magic, count, offset, codec, length, nc, nl, expanded = HEADER.unpack(
            _bytes(src, HEADER.size, HEADER.size)
        )
        if magic != b"EERT5000" or count * TRE_RECORD.size > MAX_INDEX or expanded > MAX_INDEX:
            raise ValueError(f"Unsupported TRE index in {path.name}")
        src.seek(offset)
        rows = _decode(_bytes(src, length, MAX_INDEX), codec, count * TRE_RECORD.size)
        names = _decode(_bytes(src, nl, MAX_INDEX), nc, expanded)
    seen = set()
    for _, size, start, compression, packed, pos in TRE_RECORD.iter_unpack(rows):
        name = normalize(names[pos:names.index(0, pos)].decode("latin1"))
        if name in seen or (size and not (HEADER.size <= start < start + (packed or size) <= offset)):
            raise ValueError(f"Invalid TRE entry {name!r}")
        seen.add(name)
        yield name, ((path, start, size, packed, compression) if size else None)


class Game:
    """Virtual resources ordered by sku0 through sku3, additional trees, then loose files."""

    def __init__(self, game_root: Path, *, loose: Path | None = None, trees: Iterable[Path] = ()):
        self.root = Path(game_root).resolve(strict=True)
        self.loose = Path(loose).resolve(strict=True) if loose is not None else None
        self._index = {}
        if self.loose is not None and not self.loose.is_dir():
            raise NotADirectoryError(self.loose)
        for sku in range(4):
            self._mount(_toc(bounded(self.root / f"sku{sku}_client.toc", self.root)))
        for path in trees:
            self._mount(_tree(Path(path).resolve(strict=True)))
        if self.loose:
            seen = set()
            for path in self.loose.rglob("*"):
                if path.is_file():
                    key = normalize(path.relative_to(self.loose).as_posix())
                    if key in seen:
                        raise ValueError(f"Duplicate loose entry {key!r}")
                    seen.add(key)
                    physical = bounded(path, self.loose)
                    self._index[key] = physical, 0, physical.stat().st_size, 0, 0

    def _mount(self, index):
        for key, record in index:
            if record is None:
                self._index.pop(key, None)
            else:
                self._index[key] = record

    def keys(self):
        return self._index.keys()

    def __contains__(self, key):
        return normalize(key) in self._index

    def read(self, key: str) -> bytes:
        key = normalize(key)
        if key not in self._index:
            raise KeyError(f"Missing game resource {key}")
        return _resource(self._index[key])

    def get(self, key: str, default=None):
        return self.read(key) if key in self else default


class Donor:
    """Read only named motion inputs. Never extract, import or execute ZIP members."""

    def __init__(self, path: Path):
        self.path = Path(path).resolve(strict=True)
        self.zip = None
        self._index = {}
        if self.path.suffix.lower() == ".tre":
            self._index.update(_tree(self.path))
        else:
            self.zip = zipfile.ZipFile(self.path)
            try:
                prefix = "swg_native_overrides/appearance/"
                for item in self.zip.infolist():
                    if item.is_dir() or not item.filename.lower().startswith(prefix):
                        continue
                    key = normalize(item.filename.split("/", 1)[1])
                    if key in self._index:
                        raise ValueError(f"Duplicate donor entry {key!r}")
                    self._index[key] = item
            except BaseException:
                self.zip.close()
                raise

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        if self.zip is not None:
            self.zip.close()

    def read(self, key: str) -> bytes:
        key = normalize(key)
        if not (key in {"appearance/lat/hk77_player.lat", "appearance/skeleton/hk77_player.skt"}
                or re.fullmatch(r"appearance/animation/hkp_[a-z0-9_]+\.ans", key)):
            raise ValueError(f"Not a motion input: {key}")
        item = self._index.get(key)
        if item is None:
            raise KeyError(f"Missing HK-77 donor resource {key}")
        if self.zip is None:
            return _resource(item, MAX_DONOR_FILE)
        if item.file_size > MAX_DONOR_FILE:
            raise ValueError("Unexpected donor file size")
        return self.zip.read(item)
