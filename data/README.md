# Playable Ewok data converter

Build the Ewok templates and table changes against your own SWG Source files. This offline tool uses Python 3.10 or later and the standard library. It requires no other added species. It writes a candidate into a new or empty folder and leaves both inputs untouched. No server connection, install, SQL execution or restart is built in.

## Prepare the inputs

Use a working copy of the current game. Resolve the search order and extract each **effective compiled file** into a loose server view and a separate loose client view. Use the virtual game path below the compiled game root. For example, the server view contains `object/creature/player/human.iff` directly under its root. Omit the outer `data/sku.0/sys.server/compiled/game` prefix. Do the same for shared data, built files and any higher-priority overrides. Select the active CRC table separately for each side.

Both views need these 20 files. Expand each brace group into separate names.

```text
object/creature/player/shared_human_{male,female}.iff
misc/object_template_crc_string_table.iff
customization/asset_customization_manager.iff
creation/profession_defaults_{combat_brawler,combat_marksman,crafting_artisan,jedi,outdoors_scout,science_medic,social_entertainer}.iff
datatables/appearance/{appearance_info_table,appearance_table}.iff
datatables/creation/{attribute_limits,racial_mods}.iff
datatables/customization/{allow_bald,customization_data,customization_group_instance,palette_columns}.iff
datatables/skill/skills.iff
```

The server view also needs these five files.

```text
object/creature/player/{human,human_male,human_female}.iff
datatables/player/racial_scale.iff
datatables/skill/racial_stats.iff
```

Use ordinary loose files in the input folders. A TRE archive or a folder of source TAB files must be extracted or compiled first. This converter targets the 90-level, six-stat schema with seven profession defaults. For a fork with extra professions, extend the profession list and verify starter items for each. Reconcile partial Ewok installs, occupied CRCs or conflicting species assignments before proceeding.

## Build and check

Run from the package root. Place the output outside both inputs.

```sh
python -I -B data/test_data.py
python -I -B data/build.py --server work/server --client work/client --out work/ewok
python -I -B data/test_data.py --server work/server --client work/client --out work/ewok
```

The first command runs synthetic compatibility and collision tests. The last one reopens the 45 output files and compares them with your inputs. It checks template links, CRC entries, the customization graph, gear permissions, starter items and each level's six stat cells. It also removes the new table rows and columns in memory to verify that prior table bytes are recoverable. If any command fails, keep the output out of your install and rebuild into a fresh folder after addressing the reported input. Use your own release packaging process for the final overlays.

| Output | How to use it |
| --- | --- |
| `server/` | 25 loose files. The three server templates, racial scale and racial stats go to the server game layer. The two shared templates and shared tables go to the shared layer. Merge the CRC table into the appropriate registry layer. |
| `client/` | 20 loose files for the matching client, including two shared templates and a registry with all five names. |
| `indices.json` | Pass the generated zero-based `male_column`, `female_column` and `stat_block` to the paired native and Java integration. |
| `registrations.json` | Five virtual paths with unsigned CRCs and signed 32-bit IDs for the server operator. |
| `manifest.json` | Input and candidate SHA-256 values, layer guidance, equipment counts and starter-item counts. A null prior hash means the destination should be absent. |

These indices follow the current tables. For example, a 21-column gear table (including the item name) and ten six-stat groups produce 21, 22 and 10. The converter preserves existing columns, derives the two new equipment rules from the corresponding human columns and appends human-equivalent stats. A blocked item stays blocked. Other mapped wearables use `:hide`, which controls appearance. The engine still decides whether an item may be equipped and what bonus it gives.

The shared templates use species 22, race 1 and scales 0.72–0.82. They reference `appearance/of_ewok_player_m.sat` and `appearance/of_ewok_player_f.sat`. The stock NPC models, client data, mesh links and palettes must remain available. The aliases add a pattern slider and two fur controls through shared-to-private variable mappings. The palette sizes are 160 light and 192 dark entries. Check the height slider, all four pattern values and both palette endpoints.

## Register and stage

Use the server's established registration process. The server and client CRC tables resolve all five names, including the non-shared names required for returning characters. The client overlay only contains the two shared template files. Keep each registry's other entries. If an independently maintained registry has different prior contents, prepare a separate candidate for it.

```sh
python -I -B data/merge_registry.py --input work/extra/misc/object_template_crc_string_table.iff --out work/extra-candidate/misc/object_template_crc_string_table.iff
```

The helper accepts an unmodified registry and a new output filename. It checks for collisions, preserves existing CRC and offset bindings, and prints both hashes. Check the input and output against your expected layer before installing. Keep source-generated registries consistent so a rebuild preserves the entries.

For a database-backed server, use `registrations.json` in your normal template import or registration step. Compare the full normalized name and both numeric representations before applying. If an unrelated name or ID occupies an entry, stop. Keep a receipt of the exact pairs added. Verify all five lookups before allowing character creation.

| Name under `object/creature/player/` | Signed ID | Unsigned CRC |
| --- | ---: | ---: |
| `ewok.iff` | 2059211422 | 2059211422 |
| `ewok_male.iff` | -183431488 | 4111535808 |
| `ewok_female.iff` | 2118060687 | 2118060687 |
| `shared_ewok_male.iff` | 1262071165 | 1262071165 |
| `shared_ewok_female.iff` | -1102456690 | 3192510606 |

Pair the data with both native changes, the Java skill and login changes, the motion aliases, the character creation UI and the localized strings. Recheck every original hash, including overrides restored at startup. Retain backups of the original files and database before maintenance. Verify all effective paths after the next test boot. Keep local generated files private because they contain your existing game content.

Create both models with ordinary accounts on a test server. Try tutorial and eligible skip, a full logout and reconnect, Basic speech and Wookiee comprehension, armor bonuses before and after removal, restricted items, weapon visibility and a second observer. Check existing species and NPC Ewoks separately because they share species ID 22. If you need to revert before first use, undo only your verified additions and restore your own backups. Once any character depends on a new template, preserve the records and its template dependencies while preparing a compatible fix.
