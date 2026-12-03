# MLO Studio

A small desktop tool that helps you build MLO interiors for FiveM. Lay out
rooms and portals on a top-down plan, place entities, then export the
CodeWalker XML (.ytyp / .ymap) and a ready-to-use FiveM resource folder.
It also checks your work for the mistakes beginners make most often.

## Requirements

- Windows, macOS or Linux
- Python 3.10 or newer, with tkinter. The python.org installer includes
  tkinter by default.
- Nothing to install with pip

## Running

- Windows: double-click `MLO Studio.bat`
- Any OS: `python run.py` (or `python run.py myinterior.mlo.json` to open a project)

On first launch it offers to open an example project. Press F1 inside the app
for the beginner guide, which is also in `mlo_studio/GUIDE.md`.

## Features

- Room/portal planner: draw rooms as boxes and portals as lines across
  doorways. The rooms on each side of a portal are detected automatically,
  and walls snap together so rooms share edges exactly. Multi-storey
  interiors use floor levels.
- Entities and entity sets: place your shell and props, with heading, LOD
  and entity-set membership. Choose which sets are on by default.
- YTYP/YMAP generation: writes a CodeWalker-compatible `CMloArchetypeDef`
  .ytyp.xml (rooms, portals, entities, entity sets, timecycles) and a .ymap.xml
  containing the `CMloInstanceDef` that places the interior in the world.
- Resource packaging: creates `fxmanifest.lua`, `stream/`, `xml_source/` and
  a `NEXT_STEPS.txt`, and copies your .ydr/.ybn/.ytd from an assets folder.
- Automatic conversion (Windows, optional): if CodeWalker is installed, the
  build also converts the XML into the binary .ytyp/.ymap FiveM needs, using
  CodeWalker's own `CodeWalker.Core.dll`. The first build looks for a
  `CodeWalker*` folder near MLO Studio and in Desktop, Downloads, Documents
  and Program Files. You can also pick it with Tools → Set CodeWalker folder,
  or switch this off in the Tools menu. Without CodeWalker the build still
  works, and `NEXT_STEPS.txt` explains the manual step.
- Validation: checks the project live in the Problems tab (unreachable
  rooms, no exit portal, overlapping rooms, bad names, entities outside rooms
  and more). Tools → Check resource folder scans any resource for missing
  collisions, oversized assets, unconverted XML, manifest mistakes and
  duplicate files.

## Editing existing interiors

File → Import MLO from CodeWalker opens an existing interior from a CodeWalker
`.ytyp.xml`, whether it's one of Rockstar's or someone else's (not
escrow-protected ones). Exporting it without changes gives a file identical
to the original. This was checked on 91 Rockstar interiors: CodeWalker turns
the original and the export into the same bytes. When you edit, only what you
changed is rewritten. Everything MLO Studio doesn't edit is kept as it was:
tilted props, scale, prop extensions such as lights and ladders, doors
attached to portals, timecycle modifier boxes, the other archetypes in the
same file, and the exact numbers.

For imported interiors, the build writes the `.ytyp` with its original file
name and no placement `.ymap`, because the original placement already exists.
After importing, MLO Studio checks that it can reproduce the file exactly. If
it can't (unusual hand-made files), it warns you.

- Some `.ytyp` files hold several interiors. To edit a second one, import it
  from the file your first build wrote (`xml_source/`), not from the
  original, or the first edit is lost.
- A project file for an imported interior contains the original file's data.
  For Rockstar interiors that's Rockstar's data, so don't publish those
  project files.

## Project files

Projects save as `*.mlo.json`, a plain JSON file you can read and keep in git:

```
{
  "version": 1,
  "name": "example_shop", "resource_name": "example_shop",
  "pos_x": 200.0, "pos_y": -800.0, "pos_z": 30.0, "heading": 0.0,
  "lod_dist": 200.0, "assets_folder": "",
  "rooms":    [{"name": "shop", "x1": -4, "y1": -3, "x2": 4, "y2": 3,
                "z1": 0, "z2": 3.5, "timecycle": "int_GasStation",
                "flags": 0, "floor_id": 0, "id": "a1b2c3d4"}],
  "portals":  [{"x1": -1, "y1": -3, "x2": 1, "y2": -3, "z1": 0, "z2": 2.4,
                "room_from": "a1b2c3d4", "room_to": "", "flags": 0,
                "flip": false, "id": "..."}],
  "entities": [{"archetype": "example_shop_shell", "x": 0, "y": 0, "z": 0,
                "heading": 0, "lod_dist": 100, "flags": 1572864,
                "entity_set": "", "room": "auto", "id": "..."}],
  "entity_sets": [{"name": "stock_full", "default_on": true}]
}
```

Coordinates are MLO-local metres: X is east, Y is north, Z is up, and the
interior's origin is 0,0,0. A room id of `""` means outside/limbo.

## Limitations

- Rooms are axis-aligned boxes. This matches how GTA stores room bounds, but
  an angled building needs its rooms modelled square to the interior's axes.
  You can still rotate the whole interior with the project heading.
- Rotation is heading-only, around Z, for both the interior and its entities.
  Imported tilted props keep their tilt; only their heading can be edited.
- Floor and ceiling portals (stairwells) in imported interiors are kept exactly,
  but they show as flat lines and their shape can't be edited.
- FiveM streams binary files only. Without automatic conversion (no
  CodeWalker, or not on Windows), the generated XML must be imported into
  CodeWalker once and saved as .ytyp/.ymap. `NEXT_STEPS.txt` explains how.
- Portal flags and room flags are raw numbers. Leave them at 0 unless you know
  what you need. Check rotations and portal facing in CodeWalker before you
  ship.
- There's no 3D preview. Use CodeWalker to look at the result.
