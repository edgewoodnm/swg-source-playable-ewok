# Ewok motion, appearances and portrait

This offline builder creates the two player appearances and one character creation icon. It reads the stock male and female meshes and the original Ewok skeleton from your game. It leaves existing Ewok NPC appearances untouched. Use the parent kit for templates, table merges, registration, creation UI and server integration.

## Local inputs

- Python 3.11 or newer with NumPy and Pillow supporting DXT5 DDS writing. The full verification run used Python 3.12.14, NumPy 2.3.5 and Pillow 13.0.0. Run without `-O` so the format checks remain enabled.
- An installed SWG client directory with `sku0_client.toc` through `sku3_client.toc` and their TREs. Use a clean base without this patch already mounted.
- Your own copy of **Tamamo-no-Bae’s December 21, 2026 native client pack**. Use the client ZIP containing `swg_native_overrides/appearance/`, or a local HK-77 TRE with the same files under `appearance/`. The builder checks the combined hashes of the 35-joint HK-77 player skeleton, action table and 829 animation inputs. It never installs the pack or runs its code. No other playable species or planets need installation.

The original game alone lacks the dense HK-77 animation inputs required for this conversion. If the donor check fails, confirm the archive date and inner directory. The server source ZIP contains different files.

## Build

From the package root, replace the example paths with your own. Use a new or empty output folder outside the game, loose input and source directories. Allow at least 150 MiB free for output.

```text
python -B motion/build.py --game "GAME_DIR" --donor "SWG_native_client_2026-12-21.zip" --out "BUILD_DIR"
python -B motion/test_motion.py --game "GAME_DIR" --out "BUILD_DIR"
```

The builder verifies the motions before writing, then reopens every output to compare bytes. The second command independently rechecks the written files, including a fresh portrait render. Running `python -B motion/test_motion.py` alone exercises synthetic reader, path, output and quaternion tests without any game files. A failed disk write can leave a partial output. Use a fresh folder for a retry.

Both commands accept repeatable `--tree "ADDITIONAL.tre"` options and one `--loose "VIRTUAL_ROOT"`. Pass the same options to both. The reader applies sku0 through sku3, then additional TREs in command order, then the loose tree. A later entry wins. It ignores launcher settings and client.cfg. Additional layers are optional and must use the expected stock action and skeleton layouts. Supply only trusted local files.

```python
from pathlib import Path
from motion.archive import Game

game = Game(Path("GAME_DIR"))
data = game.read("appearance/skeleton/ewok.skt")
```

The reader uses only the Python standard library. Virtual keys are normalized to lowercase with forward slashes. A missing resource raises `KeyError`. Use `game.get(key, default)`, `key in game` or `game.keys()` for discovery. Supply `trees=[Path(...)]` and `loose=Path(...)` for opt-in overlays.

## Expected output

| Files | Client resource |
| ---: | --- |
| 829 | `appearance/animation/ofew_*.ans` |
| 4 | `appearance/mask/of_ewok_*.iff` |
| 1 | `appearance/lat/of_ewok_player.lat` |
| 2 | `appearance/of_ewok_player_m.sat` and `appearance/of_ewok_player_f.sat` |
| 1 | `texture/ui_race_ewok_male.dds`, a 64 × 64 transparent DXT5 portrait shared by both buttons |

The 837 loose files occupy 126,613,532 bytes with the tested inputs. The LAT keeps 355 original actions and adds 557, covering 904 of 911 unique humanoid labels and eight Ewok-specific actions. The conversion aligns joints in the bind pose, scales movement to the Ewok hip height, preserves messages and handles five additive clips separately. The checks cover 118,120 frames, four sampled poses, both models and all four detail levels per model.

Seven undead emotes remain unmapped. The stock rig has a right-hand attachment and lacks a dedicated left-hand attachment. Check both genders in game, especially two-handed weapons, prone punch and block, salute, kneeling, hit reactions, seats, mounts and swimming. A successful local build verifies data and pose calculations. It cannot verify gameplay.

## Credits and distribution

Old Flurry created this adaptation and the local conversion tools. Credit Tamamo-no-Bae for the supplied HK-77 player motions. Keep stock game data, donor files and generated derivatives separate from this source repository. The builder grants no rights to other parties’ materials.
