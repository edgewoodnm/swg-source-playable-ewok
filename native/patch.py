"""Stage two native and four Java source edits for a playable Ewok."""
import argparse
import hashlib
import json
from pathlib import Path
import re


class Conflict(ValueError):
    pass


def require(ok, message):
    if not ok:
        raise Conflict(message)


def unique(pattern, text, label):
    found = list(re.finditer(pattern, text, re.M))
    require(len(found) == 1, f"{label} expected one match, found {len(found)}")
    return found[0]


def masked(text):
    # Ignore strings and comments without changing any offsets.
    tokens = r"""//[^\r\n]*|/\*[\s\S]*?\*/|"(?:\\[\s\S]|[^"\\])*"|'(?:\\[\s\S]|[^'\\])*'"""
    return re.sub(tokens, lambda m: re.sub(r"[^\r\n]", " ", m.group()), text)


def end_block(code, start):
    depth = 0
    for m in re.finditer(r"[{}]", code[start:]):
        depth += 1 if m.group() == "{" else -1
        if depth == 0:
            return start + m.start()
    raise Conflict("Unbalanced braces")


def insert(text, edits):
    # Preserve arbitrary encoding, indentation and original bytes outside the insertions.
    nl = "\r\n" if "\r\n" in text else "\n"
    require("\r" not in text.replace(nl, "") and "\n" not in text.replace(nl, ""),
            "Mixed line endings, normalize the input first")
    for pos, content in sorted(edits, reverse=True):
        text = text[:pos] + content.replace("\n", nl) + text[pos:]
    return text


def native(text, side, male):
    client = side == "client"
    method = "isAppearanceWearable" if client else "isAppearanceEquippable"
    code = masked(text)
    start = unique(r"\bint\s+column\s*=\s*-1\s*;", code, "appearance column").start()
    funcs = list(re.finditer(r"\bCreatureObject::" + method + r"\s*\([^;{}]*\)[^;{}]*\{", code[:start]))
    require(funcs, f"Missing {method}")
    end = end_block(code, funcs[-1].end() - 1)
    require(start < end, f"Column outside {method}")
    body = code[start:end]
    sel = unique(r"\bswitch\s*\(\s*(?:species|static_cast\s*<int>\s*\(\s*species\s*\))\s*\)\s*\{",
                 body, "species selector")
    stop = end_block(body, sel.end() - 1)
    switch = body[sel.end():stop]
    require("SP_human" in switch and "SP_sullustan" in switch, "Unknown species layout")
    require(not re.search(r"\bSP_ewok\b|\bcase\s+22\s*:", body) and
            "ewok_" not in text[start:end].lower(), "Ewok route already present")
    mappings = re.findall(r"\bcolumn\s*=\s*(\d+)\s*;", switch)
    require(mappings and all(int(n) + 1 < male for n in mappings), "Appearance columns overlap")
    gender = re.match(r"\s*switch\s*\(\s*gender\s*\)\s*\{", body[stop + 1:])
    require(gender, "Expected gender switch directly after species")
    brace = stop + gender.end()
    female = body[brace:end_block(body, brace)]
    require(re.search(r"GE_female\s*:\s*\{?\s*column\s*\+=\s*1\s*;", female),
            "Unknown female column adjustment")
    line = text.find("\n", start + stop)
    require(line > 0 and not code[start + stop + 1:line].strip(), "Ambiguous switch boundary")
    prefix = "shared_" if client else ""
    edits = [(line + 1, f'''
        // Old Flurry player equipment. Preserve the original selection for NPCs.
        if (species == SharedCreatureObjectTemplate::SP_ewok)
        {{
            char const * const wearer = getObjectTemplateName();
            if (wearer && ((gender == SharedCreatureObjectTemplate::GE_male &&
                std::strcmp(wearer, "object/creature/player/{prefix}ewok_male.iff") == 0) ||
                (gender == SharedCreatureObjectTemplate::GE_female &&
                std::strcmp(wearer, "object/creature/player/{prefix}ewok_female.iff") == 0)))
                column = {male};
        }}
''')]
    if not re.search(r"^[ \t]*#include\s*<cstring>", code, re.M):
        include = unique(r'^[ \t]*#include[ \t]+"' + side + r'Game/CreatureObject\.h"[ \t]*\r?\n',
                         text, "CreatureObject header")
        require("#include" in code[include.start():include.end()] and include.end() < start,
                "Missing active CreatureObject header")
        edits.append((include.end(), "#include <cstring>\n"))
    return insert(text, edits)


SCRIPTS = {
    "library/skill.java": ("static int", "getPlayerStatForLevel", "obj_id", r"\s*,\s*int\s+\w+\s*,\s*String\s+\w+"),
    "library/utils.java": ("static String", "getPlayerSpeciesName", "int", ""),
    "player/species_innate.java": ("int", "OnAttach", "obj_id", ""),
    "player/base/base_player.java": ("int", "OnLogin", "obj_id", ""),
}

HELPERS = '''
    private static boolean oldFlurryPlayerEwok(obj_id who) throws InterruptedException
    {
        if (getSpecies(who) != 22)
            return false;
        String path = getTemplateName(who);
        return "object/creature/player/ewok_male.iff".equals(path)
            || "object/creature/player/ewok_female.iff".equals(path);
    }

    public static boolean oldFlurryEnsureEwok(obj_id who) throws InterruptedException
    {
        if (!oldFlurryPlayerEwok(who))
            return false;
        for (String key : new String[] {
            "species_ewok", "social_language_basic_speak",
            "social_language_basic_comprehend", "social_language_wookiee_comprehend"
        })
            if (!hasSkill(who, key))
                grantSkill(who, key);
        return true;
    }

'''


def java(text, file, block):
    code = masked(text)
    package, name = file[:-5].rsplit("/", 1)
    unique(r"\bpackage\s+script\." + re.escape(package.replace("/", ".")) + r"\s*;", code, "package")
    unique(r"\bclass\s+" + name + r"\s+extends\b", code, "class")
    require("oldFlurryEnsureEwok" not in code and "oldFlurryPlayerEwok" not in code,
            "Already contains playable Ewok helpers")
    result, method, kind, tail = SCRIPTS[file]
    signature = (r"^[ \t]*public\s+" + result.replace(" ", r"\s+") + r"\s+" + method +
                 r"\s*\(\s*" + kind + r"\s+(\w+)" + tail +
                 r"\s*\)\s*throws\s+InterruptedException\s*\{")
    found = unique(signature, code, method)
    var = found.group(1)
    start = found.end()
    stop = end_block(code, start - 1)
    body = code[start:stop]
    require("ewok" not in text[start:stop].lower() and not re.search(r"(?:\bcase\s+|==\s*)22\b", body),
            "Review a potential existing Ewok mapping")
    ensure = f"script.library.skill.oldFlurryEnsureEwok({var})"
    if name == "base_player":
        return insert(text, [(start, f"\n        {ensure};")])
    if name == "skill":
        unique(r"\bNUM_STATS\s*=\s*6\s*;", code, "six-stat layout")
        ident = unique(r"\bint\s+(\w+)\s*=\s*getSpecies\s*\(\s*" + var + r"\s*\)\s*;",
                       body, "player race").group(1)
        guard = unique(r"\bif\s*\(\s*" + ident + r"\s*>\s*7\s*\)\s*\{", body, "race guard")
        after = end_block(body, guard.end() - 1)
        require(re.search(r"\b" + ident + r"\s*\*\s*NUM_STATS\b", body[after:]), "Unknown stat offset")
        used = re.findall(r"\b" + ident + r"\s*=\s*(\d+)\s*;", body[:after])
        require(used and all(int(n) < block for n in used), "Stat blocks overlap")
        new = f"if (oldFlurryPlayerEwok({var}))\n            {ident} = {block};\n        else "
        return insert(text, [(found.start(), HELPERS), (start + guard.start(), new)])
    selector = var
    if name == "species_innate":
        selector = unique(r"\bint\s+(\w+)\s*=\s*getSpecies\s*\(\s*" + var + r"\s*\)\s*;",
                          body, "attach species").group(1)
    switch = unique(r"\bswitch\s*\(\s*" + selector + r"\s*\)\s*\{", body, "species switch")
    finish = end_block(body, switch.end() - 1)
    branches = body[switch.end():finish]
    default = unique(r"\bdefault\s*:", branches, "default branch")
    require("case " in branches and not re.search(r"\bcase\b", branches[default.end():]),
            "Expected a final default branch")
    if name == "utils":
        return insert(text, [(start + switch.end(), '\n            case 22: return "ewok";')])
    require(re.search(r"\bbreak\s*;\s*$", branches[:default.start()]) and
            re.search(r"\bdetachScript\s*\(", branches[default.end():]), "Unknown attach fallback")
    # Non-player Ewoks still take the original default path.
    branch = f"case 22:\n                if ({ensure}) break;\n                // Fall through for NPCs.\n            "
    return insert(text, [(start + switch.end() + default.start(), branch)])


def read_indices(path):
    def unique_keys(entries):
        require(len(entries) == len(dict(entries)), "Duplicate keys in indices")
        return dict(entries)
    index = json.loads(path.read_bytes(), object_pairs_hook=unique_keys)
    keys = ("male_column", "female_column", "stat_block")
    require(type(index) is dict and all(type(index.get(k)) is int for k in keys), "Expected integer indices")
    male, female, block = (index[k] for k in keys)
    require(21 <= male < 65535 and female == male + 1 and 10 <= block < 65536,
            "Expected adjacent appearance columns and an appended stat block")
    return {k: index[k] for k in keys}


def stage(client_cpp, server_cpp, scripts, indices, out):
    require(not out.is_symlink() and (not out.exists() or (out.is_dir() and not any(out.iterdir()))),
            "Output must be a new or empty directory")
    index = read_indices(indices)
    overlay = {}
    log = {}

    def add(key, source, change):
        try:
            raw = source.read_bytes()
            require(b"\0" not in raw, "Expected text")
            new = change(raw.decode("latin1")).encode("latin1")
        except Conflict as exc:
            raise Conflict(f"{key} - {exc}") from exc
        require(new != raw, "No change to " + key)
        overlay[key] = new
        log[key] = {"before": hashlib.sha256(raw).hexdigest(), "after": hashlib.sha256(new).hexdigest()}

    for side, source in [("client", client_cpp), ("server", server_cpp)]:
        key = f"src/engine/{side}/library/{side}Game/src/shared/object/CreatureObject.cpp"
        add(key, source, lambda text: native(text, side, index["male_column"]))
    for file in SCRIPTS:
        add("script/" + file, scripts / file, lambda text: java(text, file, index["stat_block"]))
    overlay["audit.json"] = (json.dumps({"indices": index, "files": log}, indent=2) + "\n").encode()
    # No writes until every input passes. Exclusive creation never replaces a file.
    for key, data in overlay.items():
        dest = out / key
        dest.parent.mkdir(parents=True, exist_ok=True)
        with dest.open("xb") as stream:
            stream.write(data)
    return log


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for option in ("client-cpp", "server-cpp", "scripts", "indices", "out"):
        parser.add_argument("--" + option, type=Path, required=True)
    try:
        print("Staged", len(stage(**vars(parser.parse_args()))), "source files and audit.json")
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
