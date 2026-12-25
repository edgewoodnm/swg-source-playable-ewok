"""Append only Ewok records to the operator's existing tables and profession defaults."""
from pathlib import PurePosixPath
from ewok_iff import Table, chunk, form, parts, text, u32, f32, number, unwrap, require
from ewok_models import MODELS, SHARED, PALETTES, SCALE

GEAR = "datatables/appearance/appearance_table.iff"
INFO = "datatables/appearance/appearance_info_table.iff"
LIMITS = "datatables/creation/attribute_limits.iff"
MODS = "datatables/creation/racial_mods.iff"
BALD = "datatables/customization/allow_bald.iff"
CONTROLS = "datatables/customization/customization_data.iff"
GROUPS = "datatables/customization/customization_group_instance.iff"
PALETTE = "datatables/customization/palette_columns.iff"
SKILLS = "datatables/skill/skills.iff"
STATS = "datatables/skill/racial_stats.iff"
SIZES = "datatables/player/racial_scale.iff"
COMMON = (INFO, GEAR, LIMITS, MODS, BALD, CONTROLS, GROUPS, PALETTE, SKILLS)
PROFESSIONS = tuple(f"creation/profession_defaults_{name}.iff" for name in (
    "combat_brawler", "combat_marksman", "crafting_artisan", "jedi",
    "outdoors_scout", "science_medic", "social_entertainer"))
LABELS = ["Male Ewok", "Female Ewok"]
BASIC = ("social_language_basic", "social_language_basic_speak")


def gear(tables):
    info, equipment = tables[INFO], tables[GEAR]
    require(info.types == ["s", "I", "I"] and all(number(r[1]) != 22 for r in info.rows),
            "Species 22 is already assigned or the appearance schema changed")
    require(equipment.cols[1:] == [r[0] for r in info.rows] and not set(LABELS) & set(equipment.cols)
            and len(equipment.cols) >= 21 and set(equipment.types) == {"s"}, "Appearance tables disagree")
    require(len(equipment.rows) == len({r[0] for r in equipment.rows}), "Duplicate equipment template")
    humans = [equipment.cols.index(label) for label in ("Male Human", "Female Human")]
    require([info.rows[i - 1][1:] for i in humans] == [[u32(0), u32(0)], [u32(0), u32(1)]],
            "Unexpected human gear columns")
    for sex, label in enumerate(LABELS):
        info.rows.append([label, u32(22), u32(sex)])
    equipment.cols.extend(LABELS)
    equipment.types.extend(["s", "s"])
    for row in equipment.rows:
        row.extend(":block" if row[i] == ":block" else ":hide" for i in humans)
    return {r[0]: r[-2:] for r in equipment.rows}


def skills(table):
    require(table.cols[18] == "SPECIES_REQUIRED" and table.cols[21] == "COMMANDS", "Unexpected skills schema")
    require(not any(r[0] == "species_ewok" for r in table.rows), "Ewok skill already present")
    for name in BASIC:
        row = table.one(name)
        if row[18]:
            allowed = [v.strip().lower() for v in row[18].split(",")]
            require("human" in allowed, "Basic language eligibility needs review")
            if "ewok" not in allowed:
                row[18] += ",ewok"
    for name in ("social_language_basic_comprehend", "social_language_wookiee_comprehend"):
        allowed = table.one(name)[18]
        require(not allowed or "ewok" in allowed.split(","), "Comprehension restrictions need review")
    duplicate = table.one("species_human").copy()
    require(duplicate[18] == "human", "Unknown racial skill restriction")
    duplicate[0] = "species_ewok"
    duplicate[18] = "ewok"
    duplicate[21] = duplicate[21].replace("stopMustic", "stopMusic")
    table.rows.append(duplicate)


def appearance_controls(tables):
    bald, group, options = (tables[k] for k in (BALD, GROUPS, CONTROLS))
    require(bald.cols == ["SPECIES_GENDER", "ALLOW_BALD"] and group.cols == [
        "SPECIES_GENDER", "CUSTOMIZATION_GROUP", "IS_COLOR_LINKED_TO_HAIR",
        "IS_COLOR_LINKED_TO_BODY", "LOOK_AT_BONE", "ZOOM_FACTOR"], "Unknown body group schema")
    expected = ("SPECIES_GENDER CUSTOMIZATION_GROUP TYPE CUSTOMIZATION_NAME VARIABLES IS_SCALE REVERSE "
                "COLOR_LINKED COLOR_LINKED_TO_SELF_0 COLOR_LINKED_TO_SELF_1 CAMERA_YAW DISCRETE "
                "RAMDOMIZABLE RANDOMIZABLE_GROUP IS_VAR_HAIR_COLOR IMAGEDESIGN_SKILLMOD "
                "SKILLMOD_VALUE MODIFICATION_TYPE").split()
    require([name.replace("RAMDOMIZABLE", "RANDOMIZABLE") for name in options.cols] ==
            [name.replace("RAMDOMIZABLE", "RANDOMIZABLE") for name in expected],
            "Unknown customization controls schema")
    for model in MODELS:
        bald.rows.append([model, u32(1)])
        group.rows.append([model, "body", u32(0), u32(0), "root", f32(1)])
        for kind, label, var, cost in (
                ("hslider", "height", "", 5),
                ("hslider", "pattern", "index_texture_1", 2),
                ("color", "color_fur", "index_color_1", 1),
                ("color", "color_markings", "index_color_2", 1)):
            options.rows.append([model, "body", kind, label, var, u32(int(not var)), u32(0), "", "", "",
                                 f32(0), u32(int(label == "pattern")), u32(1), u32(0), u32(0), "body",
                                 u32(cost), "cosmetic" if var else "physical"])
    palettes = tables[PALETTE]
    require(len(palettes.cols) == 15 and palettes.cols[0] == "PALETTE", "Unknown palette schema")
    require(palettes.rows == sorted(palettes.rows, key=lambda row: row[0]), "Expected sorted palette rows")
    for key, count in PALETTES.items():
        entry = [key, u32(8), u32(count)] + [u32(16), u32(count)] * 6
        if any(r[0] == key for r in palettes.rows):
            require(palettes.one(key) == entry, "Conflicting palette limits")
        else:
            palettes.rows.append(entry)
    palettes.rows.sort(key=lambda row: row[0])


def server_stats(stats, scale):
    require(scale.cols == ["SPECIES_NAME", "MALE_MIN", "MALE_MAX", "FEMALE_MIN", "FEMALE_MAX"]
            and not any(r[0] == "ewok" for r in scale.rows), "Unsupported scale table or existing Ewok")
    scale.rows.append(["ewok", *map(f32, SCALE * 2)])
    block, remainder = divmod(len(stats.cols) - 1, 6)
    require(not remainder and block >= 10 and not any(name.startswith("ewk_") for name in stats.cols)
            and stats.cols[1:7] == "hum_lck hum_pre hum_str hum_con hum_sta hum_agi".split()
            and [number(r[0]) for r in stats.rows] == list(range(1, 91)), "Expected 90 levels of six racial stats")
    stats.cols.extend("ewk_" + col[4:] for col in stats.cols[1:7])
    stats.types.extend(stats.types[1:7])
    for r in stats.rows:
        r.extend(r[1:7])
    return block


def profession(raw, wearables):
    body = unwrap(raw, b"PRFI", b"0000")
    entries = [(t, v) for t, v in parts(body)]
    count = 0
    for i, target in enumerate(SHARED):
        require(text(target) not in raw, "Profession already has an Ewok starter set")
        source = text(target.replace("ewok", "human"))
        (human,) = [v for t, v in entries if t == b"FORM" and v.startswith(b"PTMP") and source in v]
        name, *items = parts(human[4:])
        require(name == (b"NAME", source), "Unexpected starter template name")
        for tag, value in items:
            require(tag == b"ITEM" and b"\0" in value[4:], "Unexpected starter field")
            key = PurePosixPath(value[4:].split(b"\0")[0].decode("ascii")).stem
            require(key in wearables and wearables[key][i] == ":hide", "Missing or blocked starter: " + key)
            count += 1
        body += form(b"PTMP", chunk(b"NAME", text(target)) + b"".join(chunk(*item) for item in items))
    result = form(b"PRFI", form(b"0000", body))
    require(list(parts(unwrap(result, b"PRFI", b"0000")))[:-2] == entries, "Profession data changed")
    return result, count


def merge(read, is_server):
    tables = {path: Table(read(path)) for path in COMMON + ((STATS, SIZES) if is_server else ())}
    for key in (BALD, CONTROLS, GROUPS, LIMITS, MODS):
        require(not any(r[0] in MODELS for r in tables[key].rows), "Ewok row exists in " + key)
    for key in (LIMITS, MODS):
        table = tables[key]
        require(table.cols[:2] == ["male_template", "female_template"]
                and not any(r[1] in MODELS for r in table.rows), "Unexpected creation table")
        table.rows.append([*MODELS, *table.one("human_male", "human_female")[2:]])
    column = len(tables[GEAR].cols)
    wearables = gear(tables)
    appearance_controls(tables)
    skills(tables[SKILLS])
    indices = dict(male_column=column, female_column=column + 1)
    if is_server:
        indices["stat_block"] = server_stats(tables[STATS], tables[SIZES])
    changed = {k: v.dump() for k, v in tables.items()}
    for k, raw in changed.items():
        require(Table(raw).rows == tables[k].rows, "Table verification failed for " + k)
    counts = {}
    for name in PROFESSIONS:
        changed[name], counts[name] = profession(read(name), wearables)
    return changed, indices, wearables, counts
