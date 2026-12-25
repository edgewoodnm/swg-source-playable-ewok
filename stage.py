"""Build a private, reviewable Ewok overlay from operator-supplied inputs."""
import argparse
import importlib.util
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parent
sys.dont_write_bytecode = True
sys.path.insert(0, str(ROOT))
from motion.archive import Game


def module(name):
    spec = importlib.util.spec_from_file_location("ewok_" + name, ROOT / name / "build.py")
    component = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(component)
    return component


def collect(args, views):
    data, ui = module("data"), module("ui")
    game = Game(args.game, loose=args.client, trees=args.tree)
    for key, words in [("species", ["ewok"]), ("ui_cust", ["height", "pattern", "color_fur", "color_markings", "body"])]:
        names = ui.parse_table(game.read(f"string/en/{key}.stf"))[2]
        if not all(names.get(w, "").strip() for w in words):
            raise ValueError(f"Review required labels in {key}.stf")
    for name in data.TEMPLATES:
        if name in game or any((base / name).exists() for base in args.server):
            raise ValueError("Ewok template already present: " + name)
    for side, keys in (("client", (*data.SHARED_INPUTS, *ui.UI)), ("server", data.SERVER_INPUTS)):
        for key in (*keys, *ui.LABELS):
            if side == "client":
                content = game.read(key)
            else:
                src = next((base / key for base in reversed(args.server) if (base / key).is_file()), None)
                if src is None or src.resolve() != src:
                    raise ValueError("Missing or linked server input " + key)
                content = src.read_bytes()
            dest = views / side / key
            dest.parent.mkdir(parents=True, exist_ok=True)
            with dest.open("xb") as target:
                target.write(content)


def run(tool, *options):
    print("Running", tool, flush=True)
    subprocess.run([sys.executable, "-I", "-B", ROOT / tool, *options], check=True)


def stage(args):
    if not __debug__:
        raise ValueError("Run with Python assertions enabled")
    inputs = [args.game, args.scripts, *args.server]
    if args.client is not None:
        inputs.append(args.client)
    if not all(p.is_dir() for p in inputs):
        raise ValueError("Check the input folders")
    if not all(p.is_file() for p in (args.client_cpp, args.server_cpp, args.donor, *args.tree)):
        raise ValueError("Check source, client archive and donor filenames")
    work = args.work.absolute()
    if work.resolve() != work or work.exists() or work.is_symlink():
        raise ValueError("Choose a new work directory with a direct path")
    if any(work.is_relative_to(p.resolve()) for p in (ROOT, *inputs)):
        raise ValueError("Place the work folder outside the kit and all inputs")
    args.server = [s.resolve() for s in args.server]
    views = work / "views"
    collect(args, views)
    pair = ("--server", views / "server", "--client", views / "client")
    merged = work / "data"
    run("data/build.py", *pair, "--out", merged)
    run("data/test_data.py", *pair, "--out", merged)
    run("native/patch.py", "--indices", merged / "indices.json", "--out", work / "native",
        "--client-cpp", args.client_cpp, "--server-cpp", args.server_cpp, "--scripts", args.scripts)
    run("ui/build.py", *pair, "--out", work / "ui")
    run("ui/test_ui.py", *pair, "--out", work / "ui")
    motion = ["--game", args.game]
    for tree in args.tree:
        motion.extend(["--tree", tree])
    if args.client:
        motion.extend(["--loose", args.client])
    run("motion/build.py", *motion, "--donor", args.donor, "--out", work / "motion")
    run("assemble.py", "--data", merged, "--native", work / "native", "--ui", work / "ui",
        "--motion", work / "motion", "--out", work / "combined")
    print("Ready for local review:", work / "combined")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("game", "donor", "client-cpp", "server-cpp", "scripts", "work"):
        parser.add_argument("--" + name, required=True, type=Path)
    parser.add_argument("--server", type=Path, action="append", required=True,
                        help="Compiled game root, repeat lowest to highest priority")
    parser.add_argument("--tree", type=Path, action="append", default=[],
                        help="Additional client TRE, repeat lowest to highest priority")
    parser.add_argument("--client", type=Path, help="Highest priority loose client overrides")
    try:
        stage(parser.parse_args())
    except (KeyError, OSError, ValueError, subprocess.CalledProcessError) as exc:
        parser.exit(1, f"Staging failed. {exc}\nDo not deploy partial files.\n")
