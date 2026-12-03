# Handoff: MLO Studio

Notes for the next agent (or person) working on this repo. Read this first,
then `README.md`.

## What this is

MLO Studio is a Windows desktop app for planning **FiveM MLO interiors**
(GTA V "Map Loader Object" interiors: rooms, portals, entities, entity sets).
It is written in **Python using only the standard library + tkinter**: no pip
installs. That is deliberate, because the owner is a beginner and the app
has to work with a double-click.

The owner is **new to MLO creation**. Keep the UI, messages and docs plain
and friendly, explain GTA terms, and avoid jargon in user-facing text.

## Where things stand (Dec 2026)

Built and working:

- **Planner** (`canvas.py`): top-down canvas. Tools are Select, Room, Portal
  and Entity. Rooms snap to each other's walls; portals detect their rooms
  automatically; you can drag/resize, zoom and pan, and filter by floor level.
- **Export** (`xmlgen.py`): CodeWalker-format `.ytyp.xml` (CMloArchetypeDef)
  and `.ymap.xml` (CMloInstanceDef).
- **Resource builder** (`packager.py`): `fxmanifest.lua`, `stream/`,
  `xml_source/` and `NEXT_STEPS.txt`. It copies assets from a chosen folder
  and skips duplicate file names.
- **Validation** (`validate.py`): live project checks (no portals, no
  exterior portal, overlapping rooms, bad names, entities outside rooms...)
  and a resource-folder scan (missing manifest, XML in `stream/`, oversized
  files, `.ydr` without `.ybn`, `.ytyp` missing from the manifest...).
- **CodeWalker bridge** (`cwbridge.py`): import an MLO from a CodeWalker
  `.ytyp.xml`, import placement from a `.ymap.xml`, and parse coordinates
  from the clipboard (`vector3(...)`, `vector4(...)`, `x, y, z`...).
- **World view + map underlay** (`canvas.py` + `app.py`, "Map" menu): load a
  north-up top-down PNG (a CodeWalker screenshot), calibrate it with two
  reference points of known world X/Y, then draw rooms over the real
  building. The interior is drawn rotated by its heading at its world
  position. "Paste position from CodeWalker" and "Copy position" are in the
  project panel (click empty space in the planner).
- **Docs**: `README.md`, `INSTALL.txt`, the in-app beginner guide
  `mlo_studio/GUIDE.md` (F1), and the map help text (`MAP_HELP` in `app.py`).
- **Tests**: 78 unittest tests, all passing. 3 need CodeWalker, 1 needs
  `MLO_STUDIO_VANILLA_DIR`, and `tests/test_ui.py` needs a display.

## Direction: full MLO builder (decided Dec 2 2026)

The owner looked at **SwisserAI's FiveM Interior Builder**
(https://ai.swisser.dev/fivem-mlo-builder) and an earlier proposal to turn
MLO Studio into a lean "sizing companion" for it. They chose to keep MLO
Studio a **full MLO builder** instead: keep and grow the room, portal,
entity and export features, and make the exported files correct. Don't
remove features or build SwisserAI export.

## Suggested next tasks (in priority order)

1. **Test in game**: `build/mlostudio_test/` (see "Verified" below).
2. **Measuring tape tool**: click-drag to measure a distance (and angle) in
   metres, in local and world view.
3. **"Outline building" mode**: trace a building footprint (polygon) over the
   map underlay and show its width, depth and area. Optionally turn the
   outline into rooms.
4. **Undo/redo** first. It matters most for a full builder.
5. **Document the map features** in `README.md` and `GUIDE.md`. Right now
   they are only explained in the in-app "Map > How do I get a map image?"
   text.
6. Undo/redo: see 4 (there is none yet; Delete is permanent until you reload).
7. **Commit UI smoke tests.** The earlier ones were throwaway scripts. They
   built `App()`, stubbed `messagebox`/`filedialog`, drove the canvas with
   `event_generate`, and checked the results. Turning them into
   `tests/test_ui.py` would catch regressions (skip the test if no display
   is available).

## Verified against CodeWalker and vanilla data (Dec 3 2026)

On the owner's main PC (CodeWalker 3.0 dev48 is at
`..\CodeWalker30_dev48`, GTA V at `E:\SteamLibrary\steamapps\common\Grand Theft Auto V`)
`CodeWalker.Core.dll` was loaded from PowerShell 5.1 (`UnsafeLoadFrom`) to:

- **Round-trip our XML** (`XmlMeta.GetData` -> binary -> `MetaXml.GetXml`).
  This found that portal `corners` written as `content="vector3_array"` lost
  X/Y; CodeWalker wants `<Item>x, y, z, w</Item>`. Fixed in `xmlgen.py`, and
  `cwbridge.py` now reads that text form (real CodeWalker exports use it).
- **Dump 91 vanilla MLOs** (read-only) and compare:
  - Rotation: confirmed. CodeWalker's `MloInstanceData.CreateYmapEntities`
    gives the same world position and heading our model predicts (instance
    quaternion stored as-is; MLO entity rotations stored inverted).
  - Portal winding: exterior portals face from `roomFrom` towards `roomTo`
    (89 of 90 decidable). Inner portals have no convention (17 vs 15).
    `Project.portal_corners` now winds automatically by this rule; the drawn
    direction no longer matters, and "Flip facing" reverses the result.
  - Every vanilla MLO uses `assetType ASSET_TYPE_ASSETLESS`, and every MLO
    entity uses `LODTYPES_DEPTH_ORPHANHD`. Both are now the defaults.
  - Kept on purpose: ymap `contentFlags=9`, because CodeWalker's own
    `CalcFlags()` leaves it unchanged (vanilla's 73 adds 64, which goes with
    `physicsDictionaries`). Also kept: our computed MLO bbox (vanilla leaves
    it zero), limbo bounds of 0, and room flags 0 (vanilla often uses
    96/111; meaning unknown).
  - Importer: all 91 vanilla MLOs import without errors. Horizontal portals
    (stairwells) were being imported silently as zero-height lines; they
    now trigger the warning.
- **Timecycles**: all six names in `TIMECYCLE_EXAMPLES` exist in the game's
  `timecycle_mods_*.xml`.

Still open: nothing has been tested **in game** yet. A test resource built
with binary files lives in `build/mlostudio_test/` (gitignored).

**Automatic conversion** (owner approved, Dec 3 2026): `cwconvert.py` runs a
small PowerShell 5.1 script that loads `CodeWalker.Core.dll` and calls
`XmlMeta.GetData`. It loads each result back with `YtypFile`/`YmapFile`
before writing it. `build_resource(p, out, codewalker=folder)` converts into
`stream/` after copying assets. On any failure it logs the failure and falls
back to the manual `NEXT_STEPS.txt`. If it doesn't convert but older binaries
are in `stream/`, it warns that they are out of date. The CodeWalker folder
and the on/off switch are saved per user in `%APPDATA%\MLO Studio\settings.json`,
not in the project. The first build auto-detects the folder
(`find_codewalker`). `tests/test_cwconvert.py` runs a real conversion only
when CodeWalker is found, or when `MLO_STUDIO_CODEWALKER` points to it.
Gotchas: PowerShell 5.1 can't call generic methods
(`GetFile[T]`), so use `ExtractFile` + `Load(bytes, entry)`. Use
`UnsafeLoadFrom`, because the DLL comes from a downloaded zip.

## Lossless editing of existing MLOs (Dec 3 2026)

The owner wants to edit existing MLOs (Rockstar's and other people's, but not
escrow-protected ones), not just create new ones. Design:

- Imported Room/Portal/Entity/EntitySet keep their original XML in `.raw` and
  their editable values at import time in `.orig`. `xmlgen.build_mlo_element`
  patches the raw element and rewrites a field only when its value differs
  from `.orig`. Unchanged float text (9 significant digits, `NaN` corner `w`,
  `3.40282347E+38` limbo boxes) is kept exactly.
- Fields that point at other items by index are always recomputed:
  room/portal `attachedObjects`, set `locations`, `portalCount` and
  `roomFrom`/`roomTo`.
- `Project.mlo_raw` holds the MLO header (its lists emptied, timecycle
  modifiers kept). `limbo_raw` holds room 0. `file_raw` holds the whole
  CMapTypes with a `MloStudioSlot` where the MLO goes, so other archetypes
  and MLOs in the file survive. `ytyp_name` keeps the source file name.
- Doors: `Portal.attached` is an ordered list of entity ids. Vanilla often
  lists them out of order (e.g. "222 221"), and those entities are in no
  room's list. `UNLISTED` marks entities in no list at all.
- Imported entity rooms are pinned (never "auto"), because vanilla room
  boxes overlap.
- Changing the heading of a tilted entity rotates the original quaternion
  about Z, so the tilt is kept.
- Validation: errors on imported items that haven't been edited become
  warnings ("already like this in the original file"), and the original MLO
  name (even `hash_...`) is accepted.
- Packager: imported projects write only the .ytyp (original name, no ymap).
- Import self-check: `import_ytyp` exports right away and compares the
  result with the source (`xml_canon`). It warns if they differ, e.g. a prop
  listed in two rooms.
- No silent edits from the UI (`tests/test_ui.py`). The properties panel
  shows full float precision and ignores focus-out when the text hasn't
  changed. Canvas drags need 4 px of movement before anything snaps.
  Geometry edits on imported portals keep their room links
  (`Project.portal_moved`); only the Auto-detect button relinks them.
  Deleting a portal sets its doors back to "auto".
- `orig` also holds the links (portal rooms; entity room and set), so a
  relinked item no longer counts as "unedited" in validation.

Gate: `tests/test_lossless.py` (hand-written fixture, exact tree equality,
plus edit tests). Optional checks run when available: CodeWalker binary
equality, and every MLO in `MLO_STUDIO_VANILLA_DIR` (a folder of CodeWalker
.ytyp.xml exports; Rockstar files are never committed). The 91 vanilla MLOs
from 60 base-game ytyps all pass, and give byte-identical binaries through
CodeWalker. CodeWalker itself is a fixed point on those files
(XML -> binary -> XML gives the same text).

Not done yet: opening binary .ytyp / game RPFs directly, real names instead
of `hash_...` (needs CodeWalker's name index), editing horizontal portals,
tilt, extensions and timecycle modifiers in the UI, and a lossless ymap
round trip (placement ymaps are read, not rewritten).

## Previously unverified (kept for history)

None of the output has been loaded into **CodeWalker or the game** yet. The
owner's main PC has CodeWalker; the laptop this was built on doesn't. Treat
these as assumptions to check:

- **Rotation conventions** (`xmlgen.py`): entities inside the MLO archetype
  are written with the *conjugate* quaternion; the MLO instance in the ymap
  is written *non-inverted*. `cwbridge.py` mirrors this when importing.
  If imported or exported headings come out mirrored in CodeWalker, this is
  the place to fix, in both files.
- **Portal corner winding** (SUPERSEDED: now automatic, see "Verified" above).
  Originally corners were written top-left, top-right,
  bottom-right, bottom-left along the portal line. There is a per-portal
  "Flip facing" toggle in case the winding needs reversing. Nobody has
  checked which order the game wants.
- **Defaults** written into the XML: entity `flags=1572864`, ymap
  `contentFlags=9`, limbo room bounds of 0, `exteriorVisibiltyDepth=-1`
  (spelled the way GTA spells it), and `lodDist` defaults. All are taken
  from knowledge of community MLOs, not tested.
- **Importer format coverage**: `cwbridge.py` has only been tested on this
  app's own output plus a hand-made variant (portal corners as `<Item x y z/>`
  children). Try it on real CodeWalker exports of existing MLOs.
- The example timecycle names in `TIMECYCLE_EXAMPLES` (`app.py`) are believed
  to exist but haven't been checked.
- The app has been shown to the owner and run on the laptop (Windows 11,
  Python 3.15, Tk 9.0). It has not been run on the main PC yet.

## Code map

```
run.py                  entry point (adds repo dir to sys.path, calls app.main)
MLO Studio.bat          double-click launcher (pythonw, falls back to python)
mlo_studio/
  model.py              dataclasses: Project, Room, Portal, Entity, EntitySet;
                        JSON save/load; room lookup; portal room detection
  xmlgen.py             build_ytyp / build_ymap (CodeWalker XML)
  packager.py           build_resource: FiveM resource folder
  validate.py           validate_project, scan_resource -> list[Issue]
  cwbridge.py           read_mlo_names, import_ytyp, apply_ymap_placement,
                        parse_coords
  cwconvert.py          optional XML -> binary via CodeWalker.Core.dll;
                        per-user settings (CodeWalker folder, on/off)
  canvas.py             PlanCanvas: drawing, hit testing, mouse tools,
                        world view transforms, map underlay rendering
  app.py                App (main window, menus, file I/O, export, map,
                        CodeWalker import), PropsPanel, CoordDialog,
                        ChoiceDialog, help texts
  GUIDE.md              beginner guide shown with F1
tests/                  test_core.py, test_cwbridge.py (stdlib unittest)
```

## Conventions and gotchas

- **Coordinates**: the model stores MLO-*local* metres (X east, Y north,
  Z up). Rooms are axis-aligned boxes in local space, which is how GTA
  stores room bounds. World placement is `Project.pos_x/y/z` + `heading`
  (degrees, counter-clockwise, 0 = +Y).
- **Canvas naming**: in `canvas.py`, `w2s`/`s2w` convert between *local*
  coordinates and screen pixels (the "w" is historical). `l2d`/`d2l` convert
  local <-> display (display = world when `world_view` is on). `d2s`/`s2d`
  convert display <-> screen.
- **Map underlay**: Tk can't rotate or smoothly scale images. So the image
  is always drawn north-up in world space, and when a map is shown, zoom
  snaps to whole-number image scales (`UL_STEPS`). Only PNG/GIF are
  supported (Tk's built-in formats).
- **Rooms in the ytyp**: index 0 is always `limbo` (the outside). In the
  model, `LIMBO == ""` is the room id that means outside/limbo.
- Entities in an entity set are written under `entitySets`, not in the main
  `entities` list. Each room's `attachedObjects` indexes the main list only.
- Project files are `*.mlo.json`. New `Project` fields need defaults so
  older files still load (`Project.from_dict` passes keys straight through).
- **No third-party dependencies.** If one becomes unavoidable (e.g. Pillow
  for rotating map images), make it optional with a fallback, and ask the
  owner first.

## How to run and test

```
python run.py                              # or double-click "MLO Studio.bat"
python -m unittest discover -s tests -v    # 78 tests, should all pass
```

To try out exports: File > Open example project, then Export > Build FiveM
resource. Running Tools > Check resource folder on a fresh build shows two
expected errors (the binary `.ytyp` is missing and `stream/` is empty) until
the XML is converted in CodeWalker and assets are added.
