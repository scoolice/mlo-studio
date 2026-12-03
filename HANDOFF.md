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
- **Tests**: 43 unittest tests for the non-UI modules, all passing.

## The open question: which direction?

The owner found **SwisserAI's FiveM Interior Builder**
(https://ai.swisser.dev/fivem-mlo-builder). That web tool already does room
layout, about 3,000 real GTA props, a first-person walkthrough, and paid
builds of a streamed interior. It does **not** show the real map, so it
can't tell you whether an interior fits inside a given building.

What the owner actually wants is a tool to run **next to CodeWalker, to work
out how big the building is** that an interior will go into. The map
underlay / world view was built for exactly that.

Proposed direction, **not yet confirmed by the owner**: make MLO Studio a
lean **sizing companion**. You trace a building's footprint over the map,
read off the dimensions and world position, then design and build in
SwisserAI (or keep using the existing export). **Ask the owner before
removing any existing features.**

## Suggested next tasks (in priority order)

1. **Confirm the direction** above with the owner.
2. **Measuring tape tool**: click-drag to measure a distance (and angle) in
   metres, in local and world view.
3. **"Outline building" mode**: trace a building footprint (polygon) over the
   map underlay and show its width, depth and area. Optionally turn the
   outline into rooms.
4. **Export to SwisserAI's builder JSON**: the web tool has "Download/Load
   project (builder JSON)". The format is undocumented. Ask the owner to
   download a sample project file from the site and add it to the repo
   (e.g. `samples/`) before writing an exporter. Don't guess the format.
5. **Document the map features** in `README.md` and `GUIDE.md`. Right now
   they are only explained in the in-app "Map > How do I get a map image?"
   text.
6. **Undo/redo** (there is none yet; Delete is permanent until you reload).
7. **Commit UI smoke tests.** The earlier ones were throwaway scripts. They
   built `App()`, stubbed `messagebox`/`filedialog`, drove the canvas with
   `event_generate`, and checked the results. Turning them into
   `tests/test_ui.py` would catch regressions (skip the test if no display
   is available).

## Not yet verified in the real world (important)

None of the output has been loaded into **CodeWalker or the game** yet. The
owner's main PC has CodeWalker; the laptop this was built on doesn't. Treat
these as assumptions to check:

- **Rotation conventions** (`xmlgen.py`): entities inside the MLO archetype
  are written with the *conjugate* quaternion; the MLO instance in the ymap
  is written *non-inverted*. `cwbridge.py` mirrors this when importing.
  If imported or exported headings come out mirrored in CodeWalker, this is
  the place to fix, in both files.
- **Portal corner winding**: corners are written top-left, top-right,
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
python -m unittest discover -s tests -v    # 43 tests, should all pass
```

To try out exports: File > Open example project, then Export > Build FiveM
resource. Running Tools > Check resource folder on a fresh build shows two
expected errors (the binary `.ytyp` is missing and `stream/` is empty) until
the XML is converted in CodeWalker and assets are added.
