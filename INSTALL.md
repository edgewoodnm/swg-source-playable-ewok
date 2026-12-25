# Test server installation and recovery

Start with the [local build](README.md). Keep the original game, generated files, local paths, database receipts and account details outside any public repository. The staged files include data from your server. Review and distribute only material you are allowed to use.

## 1. Check the build

Run these tests from the repository root in the same virtual environment. The native tests use a JDK and a C++ compiler when available. Check the test output for skipped probes.

```sh
python -I -B data/test_data.py
python -I -B native/test_patch.py
python -I -B ui/test_ui.py
python -I -B motion/test_motion.py
python -I -B test_assemble.py
```

The [stage script](stage.py) also reads back the paired data tables and selector, then verifies the assembled set. For a second motion check, replace the following example paths and include the same optional `--tree` overlays and `--loose` override root you used in the original build.

```sh
python -I -B motion/test_motion.py --game /work/client-game --out /work/ewok-test/motion
```

Review `combined/audit/` against the effective files in your source tree and the copies loaded on startup. Confirm your stock NPCs use ID 22 for Ewoks. The player templates reuse it. Equipment columns and the racial stat block depend on your fork. Use the assignments in `indices.json`. Rebuild the candidate if any input changed, a merge is ambiguous, or a new override was added.

## 2. Prepare a matched release

Keep character creation closed on the test server while installing. Back up the database, active files, binaries, client feed, template registry and all persistent overrides. Keep a list of the paths you add.

1. **Source.** Diff the two `combined/source/src/engine/` files against their original client and server trees. Merge each change into its corresponding tree. Diff `combined/source/script/` against the server’s Java script root. Keep existing branches in your fork. Rebuild the native client, server and changed Java classes with your own build system. See the [source guide](native/README.md).
2. **Game data.** Route `combined/server/` by `audit/data.json` and your active search order. Preserve the virtual path inside each game root. Merge the three English tables into their effective server string layers. If your server regenerates data on startup or builds, update the persistent source for each changed path. Recheck the loaded bytes after a test boot.
3. **Registrations.** Use the [five name and CRC pairs](data/README.md) from `audit/registrations.json`. Check for both name and number collisions. Register all five through your normal server template workflow, including the database if applicable. Check every registry layer. Keep both server and shared template names in the client CRC table. A character can appear to work at creation and then fail to reconnect when a lookup is missing.
4. **Client.** Package only the contents of `combined/client/` as virtual paths alongside the separately built client executable. For example, the creation menu should resolve as `ui/ui_avatar_simple.inc`. Use your normal TRE packer and split archives if needed to fit your launcher. Merge with the latest client content and mount higher than the replaced stock files. Preserve other customization, UI and string changes. Keep server and audit files private.
5. **Readback.** Confirm the server and an ordinary fresh client resolve each staged resource to the SHA-256 value in `inventory.json`. Also check an upgrade from the previous client. A loose override can mask an old archive on a developer machine. Open testing only after the two native builds, Java, tables and template lookups agree.

## 3. Test before release

- [ ] Use ordinary accounts. Create male and female Ewoks. Test the portrait, fur, markings, pattern, height limits, naming, starter inventory and default profession choices.
- [ ] Verify both tutorial choices on eligible accounts. Check that a returning character receives no repeated skill or equipment awards.
- [ ] Fully disconnect, restart the client and reconnect to both characters. Repeat after a saved server restart. Log in on an existing character as a control.
- [ ] Verify Basic speech and comprehension, Wookiee comprehension, stat progression and permission checks. Measure permitted armor bonuses before equipping, after equipping, after reconnecting and after removal. Check a blocked item.
- [ ] Verify visible weapons, idle and movement states, hits, combat, emotes, swimming, chairs and mounts. Watch each animation from another client. Pay particular attention to two-handed grips and foot placement.
- [ ] Confirm NPC Ewoks keep their appearance and normal behavior. Check an unrelated player and verify that pre-existing custom species remain selectable.

## 4. Recover safely

If a check fails, stop new character creation and preserve a snapshot. Before any Ewoks are saved, restore the prior matched client, server and registry set as a unit and verify a clean login. Once Ewoks exist, keep their template data and registrations available. Removing those entries can strand characters. Rehearse a forward fix or migration on a database copy before changing the live set. Retain backups and verify players can reconnect without losing progression.
