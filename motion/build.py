"""Build local player appearances and the Ewok character creation portrait."""
import argparse
from pathlib import Path
import hashlib
import io
import json
import struct
import sys
import zipfile
import zlib

if not __debug__:
    raise SystemExit("This builder needs assertions. Run Python without -O.")
if __package__ in (None, ""):
    sys.dont_write_bytecode = True
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from PIL import Image
from motion.archive import Donor, Game, normalize
from motion.checks import verify
from motion.generate import generate
from motion.portrait import portrait

ICON = "texture/ui_race_ewok_male.dds"


def validate_destination(destination, game_root, loose):
    """Never mount the build output back into a source tree."""
    if destination.is_symlink():
        raise ValueError("Choose a separate output directory, not a symlink")
    out = destination.resolve()
    roots = [Path(game_root).resolve(), Path(__file__).resolve().parent]
    if loose is not None:
        roots.append(Path(loose).resolve())
    if any(out.is_relative_to(root) for root in roots):
        raise ValueError("Output must be outside game, loose input and motion source directories")
    if out.exists() and (not out.is_dir() or any(out.iterdir())):
        raise ValueError(f"Output must be empty: {out}")
    return out


def write_files(out, resources):
    """Write only the generated names. Refuse to overwrite any file."""
    for key in resources:
        if normalize(key) != key or not key.startswith(("appearance/", "texture/")):
            raise ValueError(f"Unexpected output path {key!r}")
    out.mkdir(exist_ok=True, parents=True)
    if any(out.iterdir()):
        raise ValueError("Output is no longer empty")
    for key, data in sorted(resources.items()):
        target = out / key
        target.parent.mkdir(exist_ok=True, parents=True)
        if target.resolve() != target:
            raise ValueError(f"Unexpected output path: {key}")
        with target.open("xb") as f:
            f.write(data)
        if target.read_bytes() != data:
            raise OSError(f"Write verification failed: {key}")


def build(game_root, donor_path, destination, *, loose=None, trees=()):
    out = validate_destination(Path(destination), game_root, loose)
    game = Game(game_root, loose=loose, trees=trees)
    if ICON in game:
        raise ValueError(f"Existing resource would be replaced: {ICON}")
    with Donor(Path(donor_path)) as donor:
        resources = generate(game, donor)
    report = verify(game, resources)
    image = portrait(game)
    with Image.open(io.BytesIO(image)) as icon:
        icon.load()
        assert icon.size == (64, 64) and icon.mode == "RGBA"
    resources[ICON] = image
    write_files(out, resources)
    report.update(files=len(resources), bytes=sum(map(len, resources.values())),
                  portraitSHA256=hashlib.sha256(image).hexdigest())
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--game", type=Path, required=True, help="Directory containing sku0..3 client TOCs and TREs")
    parser.add_argument("--donor", type=Path, required=True, help="Tamamo-no-Bae native client ZIP or HK-77 TRE")
    parser.add_argument("--out", type=Path, required=True, help="New or empty directory for loose resources")
    parser.add_argument("--tree", type=Path, action="append", default=[], help="Additional game TRE, last wins")
    parser.add_argument("--loose", type=Path, help="Optional loose resource tree, highest priority")
    args = parser.parse_args()
    try:
        result = build(args.game, args.donor, args.out, loose=args.loose, trees=args.tree)
    except (AssertionError, OSError, ValueError, KeyError, IndexError, struct.error, zipfile.BadZipFile, zlib.error) as exc:
        detail = str(exc) or "unsupported game or donor data, see motion/README.md"
        parser.exit(1, f"Build failed: {detail}\n")
    print(json.dumps(result, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
