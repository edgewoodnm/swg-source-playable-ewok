# Playable Ewok for SWG Source

Old Flurry’s free, noncommercial fan project for server operators. This kit adds male and female Ewoks to character creation. Players can choose height, fur, markings and pattern. Permitted clothing and armor stay hidden so the fur shows, while the server still handles equipment, stats and restrictions. The original NPC models keep their equipment routing.

**You need a source build on both sides.** The kit generates files locally from your game, your source checkout and a separately obtained animation pack. You can use the Ewok without adding other playable species or planets. It does not connect to a server, run SQL, update a launcher or modify your game installation.

## Before you start

- Use a test copy of a compatible SWG Source client and server. This targets the level 90, six-stat layout, seven profession defaults, two stock character selector rows and existing Ewok species ID 22. A compatible third row with space for one more button also works.
- Supply your own installed client with the four SKU TOCs and referenced TREs, effective compiled server files, both native source trees and Java scripts. You need your usual C++, Java and game build tools for deployment.
- Obtain **Tamamo-no-Bae’s December 21, 2026 native client pack** separately and check your permissions. The builder needs the HK-77 animation inputs in that ZIP, or a matching local TRE. The [motion guide](motion/README.md) identifies the inputs. The server ZIP alone is insufficient.
- Use Python 3.11 or later with NumPy and Pillow. The reference run used Python 3.12. Use a virtual environment, enable assertions and leave at least 1 GiB free for the private staging folder, plus your usual build space.

## Build a local candidate

From this repository, install the [Python dependencies](requirements.txt). Run the following example in a POSIX shell or use the same arguments on one line in Windows. Substitute your actual paths. Supply a new absolute work path outside the kit, game and source directories.

```sh
python -m pip install -r requirements.txt
python -I -B stage.py \
  --game /work/client-game \
  --client /work/active-client-overrides \
  --server /work/compiled-shared-game \
  --server /work/compiled-server-game \
  --server /work/active-server-overrides \
  --donor /work/SWG_native_client_2026-12-21.zip \
  --client-cpp /work/client/src/engine/client/library/clientGame/src/shared/object/CreatureObject.cpp \
  --server-cpp /work/server/src/engine/server/library/serverGame/src/shared/object/CreatureObject.cpp \
  --scripts /work/server/dsrc/sku.0/sys.server/compiled/game/script \
  --work /work/ewok-test
```

Each server root starts at virtual paths such as `object/`, `datatables/` and `string/en/`. Supply one flattened root or repeat `--server` from lowest to highest priority. For client overrides, repeat `--tree /path/to/update.tre` in increasing priority before the optional highest-priority `--client` loose root. Omit paths that do not apply. The tool reads the four TOCs automatically. It cannot infer a fork’s overrides from configuration files. Include every effective layer for files you change.

A successful run prints **Ready for local review**. If it stops, inspect the named input, check layer priority and compare your schema against the component guide. Use a fresh work directory for each attempt. Never install a partial run.

| Under `WORK/combined/` | What to review |
| --- | --- |
| `client/` | 863 loose resources including templates, creation UI, motion, portrait, tables and English text |
| `server/` | 28 loose files for the compiled server and shared game layers |
| `source/` | Two patched C++ sources and four Java sources to diff, merge and compile |
| `audit/` | Five reports with inputs, deltas, registration IDs and calculated column assignments |
| `inventory.json` | SHA-256 values for the 902 staged files |

Follow the **[installation, test and rollback checklist](INSTALL.md)** before letting players create a character. A successful file build alone cannot verify a working server or client.

## Component guides

- [Templates, starter items, skills, equipment, stats and registry](data/README.md)
- [Native and Java source integration](native/README.md)
- [Character creation, labels and tutorial checkbox](ui/README.md)
- [Animations, appearances and portrait](motion/README.md)

## Verification and limitations

The reference build checked both genders, five template registrations, 90 levels and 837 appearance and motion files. It preserved 355 existing Ewok action mappings and added 557. Seven undead emotes remain unmapped. The rig lacks a dedicated left-hand attachment. Check two-handed weapons, vehicles, seats and swimming on your client.

The initial portable build used the matching local HK-77 TRE. A separate test used a ZIP fixture with the same resources. We compiled the edited client translation unit and four Java sources and checked the client and server equipment branches. The portable kit still needs a complete build and in-game testing on each fork.

## Sharing and credit

Created by **Old Flurry**. Credit **Tamamo-no-Bae** for the HK-77 player animation work used as input. You may share, trade and modify Old Flurry’s contributions free of charge under the [Old Flurry Noncommercial Fan Art License](LICENSE). **No selling, paid access or real-world monetization.** Keep the credit and license with copies and identify your changes.

Only original tooling, tests and documentation belong in this repository. Keep your inputs, generated game content and private server files outside it. Third-party rights remain with their owners. This is an unofficial fan project.
