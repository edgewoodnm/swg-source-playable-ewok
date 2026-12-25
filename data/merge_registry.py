"""Produce a separate candidate for an additional CRC registry with its own existing entries."""
import argparse
from pathlib import Path
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
from build import TEMPLATES, sha
from ewok_iff import register, require, registry_parts


def merge(source, output):
    require(source.is_file() and not source.is_symlink(), "Expected a regular input registry")
    require(not output.exists() and not output.is_symlink(), "Output file must be new")
    raw = source.read_bytes()
    result = register(raw, TEMPLATES)
    prior = registry_parts(raw)[0]
    after = registry_parts(result)[0]
    require(len(after) == len(prior) + 5 and set(prior) <= set(after), "Registry verification failed")
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("xb") as stream:
        stream.write(result)
    require(output.read_bytes() == result, "Output verification failed")
    print("Original SHA-256", sha(raw))
    print("Candidate SHA-256", sha(result))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()
    merge(args.input, args.out)
