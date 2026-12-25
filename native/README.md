# Playable Ewok equipment and server scripts

Run this step after generating the matching appearance and stat tables. Use Python 3.10 or later, your own client and server source trees and the `indices.json` from that data build. From the package root run this command with your paths.

```sh
python native/patch.py --client-cpp CLIENT/src/engine/client/library/clientGame/src/shared/object/CreatureObject.cpp --server-cpp SERVER/src/engine/server/library/serverGame/src/shared/object/CreatureObject.cpp --scripts SERVER/dsrc/sku.0/sys.server/compiled/game/script --indices DATA/indices.json --out STAGE
```

Use a new or empty directory for `STAGE`. Keep it private because it contains copies of your source files. The tool checks all six inputs before writing. It records relative paths and before/after SHA-256 hashes in `audit.json`. If a check fails, review the reported method in your fork and reconcile any existing edits before retrying. Discard an incomplete output directory if a write fails.

## Build and install

1. Diff both files under `STAGE/src` against your client and server trees. Merge the corresponding files into **separate build checkouts**. Rebuild the client game library and client executable, then the server game library and game server with your usual toolchains.
2. Diff the four files under `STAGE/script` against your server's `script` directory. Merge and compile them together using your script build. Check the compiled `library/skill`, `library/utils`, `player/species_innate` and `player/base/base_player` classes in the active server layer and any startup overrides.
3. Stage both binaries, scripts, player templates, registrations, character creation, movement and generated tables together on a test server. The three integer indices are zero based. Rebuild this step whenever table positions change. Keep the previous matched set for rollback. After saving new characters, retain their template registrations and back up their records before any rollback.

## What changes

The existing Ewok species ID is 22. Equipment routing checks both gender and the exact player template path. Client templates use the `shared_` prefix. The two columns must be adjacent because the existing gender adjustment adds one for female characters. Other creatures retain their previous routing.

The integer-only species-name lookup returns `ewok` for 22. Stat routing and skill grants check the full server player template. Attachment and login grant missing `species_ewok`, Basic speech and comprehension, and Wookiee comprehension. The login check also covers returning players. Other characters keep their existing branches.

## Test

Run `python native/test_patch.py`. The suite creates disposable synthetic inputs. With a JDK 11 or later and a C++ compiler on PATH, it compiles and exercises both routes. Use `c++` on Unix or a Visual Studio Developer shell with `cl` on Windows. Check for skipped tests if either toolchain is missing.

In game, try both player models, a returning character, an existing non-Ewok character and an NPC Ewok. Check level stats, speech, permitted hidden clothing, blocked gear, armor bonuses after relogging and visible hand weapons. Confirm the NPC keeps its outfit and the original login behavior still runs.
