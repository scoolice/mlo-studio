# Handoff: MLO Studio

Notes for the next agent (or person) working on this repo. Read this first,
then `README.md`. Last updated Dec 15 2026, on the laptop.

## The owner (read before anything else)

- **Beginner** at MLO creation and coding. Use plain, friendly language in
  the UI, docs and chat. Explain GTA terms. For CodeWalker, give step-by-step
  menu paths, and check them against CodeWalker's own strings rather than
  guessing.
- Develops on **two PCs** (main PC and laptop) and wants **parity**: anything
  that works on one must work on the other, from the same repo. Never
  hard-code a machine's paths. See "Setting up a PC" below.
- Wants to **edit existing MLOs** (Rockstar's and other creators', never
  escrow-protected ones) as well as create new ones. Editing must never
  silently damage files they didn't author: see "Lossless editing".
- Current goal: replace each vanilla 24/7 store with a custom copy per
  location that has a back door to the outside.

## Direction (decided Dec 3 2026)

**MLO Studio is a full MLO builder. CodeWalker is now a required dependency
and becomes its live 3D view.** The owner wanted a Hammer-style editor (the
Source engine tool with top/front/side/3D views). The plan:

- MLO Studio (Python + tkinter, no pip) stays the editor: the 2D planner,
  properties panel, validation, lossless import/export and resource building.
- A **CodeWalker add-on** (`codewalker_addon/`, C# .NET Framework 4.8) runs the
  user's own CodeWalker inside its process and drives it through CodeWalker's
  public API. MLO Studio sends it the interior being edited, and CodeWalker
  shows it live: real walls and props, rooms, portals, and a free camera.
- **Not a fork.** CodeWalker has no plugin system, and its repo has **no
  open-source licence** (`Notice.txt`: "Copyright dexyfex"; the MIT text in it
  only covers bundled Neodymium code). Modifying and redistributing CodeWalker
  is legally unclear, so never copy, patch or ship CodeWalker files. Build
  against the user's install and load it at run time.
- The owner first said "a new project", then decided the add-on lives **in
  this repo**: "this is what MLO Studio will become".

**Later on Dec 3 the owner widened it to a one-stop shop:** MLO Studio should
also do the smaller Blender jobs: rooms with real walls, floors and ceilings,
door openings, choosing a texture per surface, and placing props. Blender stays
for anything bigger (curved walls, trim, custom models). Agreed plan, in order:

1. ~~**Spike:**~~ **done Dec 3 on the laptop**, seen in the 3D view: a wall with a
   door-sized hole, its collision, and the collision following the wall when
   it moves. See "Walls MLO Studio makes" below. Nothing tested in game.
2. ~~**Rooms with real walls**~~: **done Dec 3** (see "Walls MLO Studio makes").
   The owner decided that holes come from **openings**, which are separate from
   portals and never linked to them.
3. **Textures per surface:** ~~from the game's own texture dictionaries~~
   **done Dec 15** (see "Textures per surface" under "Walls MLO Studio
   makes"). Parts of a surface with their own texture: **texture areas**,
   built Dec 17. Later: the owner's own images.
4. **Prop placement:** searchable prop browser, click to drop, snap to floor
   or wall.
5. **Doors in existing interiors** (cutting Rockstar's own wall mesh): last,
   flat walls only. Until then the 24/7 back door goes through Blender.

Earlier, on Dec 2, the owner rejected a pivot to a "sizing companion" for
SwisserAI's builder. Don't remove builder features.

## Setting up a PC (main PC and laptop must match)

| Need | For | Notes |
|---|---|---|
| Python 3.10+ with tkinter | the app and tests | main PC has 3.14, laptop had 3.15 |
| CodeWalker 3.0 (dev48 tested) | conversion, add-on, tools | the zip is only on CodeWalker's Discord (#releases): GitHub has no releases or CI builds, and gta5-mods.com only has dev46. Install it with the app's setup check ("Install from the zip...", `setup_check.py`), which unzips it to `..\<zip name>`. Never bundle or commit it (no licence). Open it once and pick the GTA V folder. |
| GTA V (legal copy) | tools that read game files, the vanilla gate, the add-on's 3D view | the laptop may not have it; see "Without GTA V" |
| .NET SDK 8+ | building the add-on | `winget install Microsoft.DotNet.SDK.8`. No separate 4.8 Developer Pack is needed: the SDK gets the net48 reference assemblies from NuGet (checked on the laptop Dec 3). Main PC has SDK 8.0 and 10.0 plus VS 2022/18 Community. |
| Windows PowerShell 5.1 | conversion and tools | built into Windows |

How each machine finds things (nothing is hard-coded):

- **CodeWalker folder**, first match wins: `--codewalker`/`-CodeWalker`
  argument; `CODEWALKER_DIR` env var; MLO Studio's setting
  (`%APPDATA%\MLO Studio\settings.json` → `codewalker_folder`, set in the app
  with Tools > Set CodeWalker folder...); a `CodeWalker*` folder next to the
  repo folder. On the main PC it is `..\CodeWalker30_dev48`.
- **GTA V folder**: `-Gta` argument, `GTA5_DIR` env var, then the folder
  CodeWalker was set up with. That is read from CodeWalker's
  `%LOCALAPPDATA%\dexyfex_software\CodeWalker.exe_*\*\user.config`, setting
  `GTAFolder`.
- Recommended once per PC: `setx CODEWALKER_DIR "C:\path\to\CodeWalker"`.
  The add-on's build needs it (or `-p:CodeWalkerDir=...`).

Files that don't travel through git (copy them by hand, or regenerate):

- `imports/` (gitignored): the owner's imported Rockstar interiors, e.g.
  `imports/vinewood 247.mlo.json`, `v_int_66.ytyp.xml` and
  `hw1_02_interior_v_shop_247_milo_.ymap.xml`. Project files contain Rockstar
  XML, so they must never be committed to this repo. Regenerate with
  `tools/exportxml.ps1`.
- **The owner's saves** live in a separate **private** repo,
  `..\mlo-studio-saves` (created Dec 3), synced between both PCs. Because it
  stays private, imported Rockstar/other creators' projects and their source
  XML may go there too (the owner's decision). Keep saves out of this repo.
- The vanilla test set for `MLO_STUDIO_VANILLA_DIR`: regenerate with
  `tools/dumpvanilla.ps1 -Out <dir>`, then set `MLO_STUDIO_VANILLA_DIR=<dir>\ytyp`.
- `build/` (gitignored): built resources.

Laptop status (Dec 3): fully set up. Python 3.15, .NET SDK 8, GTA V **Legacy**
(not Enhanced: FiveM and CodeWalker dev48 need Legacy) in Steam's default
folder, CodeWalker dev48 in `..\CodeWalker30_dev48` (installed from the Discord
zip with the setup check). The four-view layout works there: CodeWalker in
the 3D pane at about 120 fps, tools panel docked. The display is 1920x1080 at
100% scaling, so the DPI worry below doesn't apply to this laptop.

Gotcha: when GTA V is in CodeWalker's default folder (Steam's), .NET writes no
`GTAFolder` to `user.config`, because settings at their default aren't saved.
`setup_check.codewalker_gta_folder` and `cwenv.ps1`'s `Resolve-Gta` then read
the default from `CodeWalker.exe.config`. The add-on is unaffected, because
CodeWalker's compiled-in default stays in place.

**Setup check** (`setup_check.py`, `app.SetupDialog`): it opens at launch when
something required (Python, CodeWalker) is missing, and any time from
Tools > Setup check.... It also shows GTA V and the .NET SDK as optional.
Building CodeWalker from its GitHub source was considered, because the source
includes the compiled shaders, but it wasn't adopted: that's an unreleased
build, and running its build was blocked here.

Without GTA V: the app, the 2D editor, import/export from
XML files and most tests work. CodeWalker can still convert XML to binary.
The tools in `tools/`, the vanilla gate and the add-on's world view need the
game.

## How to run and test

```
python run.py                                  # or double-click "MLO Studio.bat"
python -m unittest discover -s tests -v        # 242 tests
set MLO_STUDIO_VANILLA_DIR=C:\mlo_vanilla\ytyp # optional: 91 Rockstar interiors
dotnet build codewalker_addon -c Release       # needs CODEWALKER_DIR
codewalker_addon\bin\Release\net48\MloStudio.CodeWalker.exe --goto 376.14 329.26 104
```

Test notes: 3 tests need CodeWalker, 1 needs `MLO_STUDIO_VANILLA_DIR`, and
`tests/test_ui.py` needs a display. On Dec 3, with all of them available on
the main PC, all 81 passed. The add-on logs to
`%TEMP%\MLO Studio\codewalker_addon.log`.

## Where things stand

Branch `lossless-mlo-editing` (on top of `codewalker-verification-and-autoconvert`,
both ahead of `main`, no PRs yet) holds all of the work below.

Built and working:

- **Planner** (`canvas.py`): top-down editing with the Select, Room, Portal
  and Entity tools; snapping; floor-level filter; world view with a map
  underlay that you calibrate with two known points.
- **Export** (`xmlgen.py`): CodeWalker XML `.ytyp.xml` and `.ymap.xml`.
- **Resource builder** (`packager.py`), with **automatic XML → binary
  conversion** through CodeWalker (`cwconvert.py`).
- **Validation** (`validate.py`), for the project and a resource folder.
- **Lossless import/edit of existing MLOs** (`cwbridge.py` + `xmlgen.py`):
  see below.
- **Rooms drawn where their walls are** (Dec 3): Rockstar's stored room boxes
  are unreliable. Across 91 vanilla MLOs, 300 of 316 rooms disagree with
  their wall models, often by more than 10 m, and many contain none of their
  own props. The game doesn't use them to find the room. On import,
  `_rooms_from_walls` unions the bounding boxes of entities in that room
  whose archetype is defined in the same file (walls and floors). If that
  differs from the stored box by more than 0.5 m, the room is shown there.
  The stored box is kept in `Room.file_box` and is rewritten only if the room
  is edited (`xmlgen._room_el`). The result is still a box: real wall
  outlines need the models (see next tasks).
- **View in CodeWalker** (Dec 3; F5, the toolbar button, or Tools menu),
  verified on the main PC with the Vinewood 24/7:
  - `cwview.write_xml` writes the `.ytyp.xml` and `.ymap.xml` on the Tk
    thread. A worker thread then converts them to binary (CodeWalker's
    Project Window only opens binary files) and sends them to the add-on.
    `app._view_poll` collects the result, because Tk must not be called
    from the worker.
  - The ymap keeps the placement's own file name, so CodeWalker's project
    copy replaces the game's ymap instead of adding a second instance.
    Imports therefore need their placement imported first; new projects
    need a world position (`check_project`).
  - The add-on (`codewalker_addon/`: `Program.cs` + `Bridge.cs`) listens on
    the named pipe `\\.\pipe\MloStudio.CodeWalker` for tab-separated lines:
    `view cx cy cz ex ey ez file...`, `goto x y z`, and `probe <name>`. The
    `probe` command is diagnostic: it logs where CodeWalker placed matching
    props. Only one copy runs: a second start forwards its `--view`/`--goto`
    over the pipe and exits. Commands wait for `GameFileCache.IsInited`.
  - `view` opens the Project Window (the private `ShowProjectForm`, via
    reflection), closes the previous project it made without save prompts
    (it clears `HasChanged`; a project the user opened goes through
    CodeWalker's normal prompts), opens the files `.ytyp` first, and frames
    the camera with `GoToPosition(centre, halfSize)`.
  - Checked: pressing it again while CodeWalker is open swaps in the new
    version in about 1 s. `probe` showed a prop raised by 1.5 m in MLO Studio
    moving by exactly 1.5 m in CodeWalker, at the world position MLO Studio
    computes.
  - Also checked: a new project (the example shop) loads and is placed; a
    per-location copy of the 24/7 shows as `v_shop_247_vinewood` with all
    104 props; two launches 0.3 s apart leave one add-on (a named mutex,
    with the second forwarding over the pipe). After the first view, the
    camera is only framed again for a different interior.
  - New interiors: their own models aren't in the game, so `asset_files`
    also sends the Assets folder's `.ytd/.ydr/.ydd/.yft/.ybn` and any
    other `.ytyp` (e.g. the shell's archetypes), in load order. Not yet
    tested with a real shell.
  - If the add-on is missing or older than its source (`addon_is_current`:
    build output isn't in git, so after a pull it can be stale), MLO Studio
    rebuilds it with
    `dotnet build -p:CodeWalkerDir=<folder>`. Without that property, the
    csproj also finds a `CodeWalker*` folder next to the repo.
- **Four views, with CodeWalker as the 3D one** (Dec 3; the default layout;
  View > "Top view only" switches it off), verified live on the main PC with
  the 24/7:
  - Top (`canvas.PlanCanvas`, unchanged), Front (X/Z) and Side (Y/Z)
    (`elevation.ElevationCanvas`: select, drag to move including Z, zoom,
    pan; a click never edits, same `DRAG_START` rule), and a 3D pane.
    `App.redraw_views` / `fit_views` keep them in step.
  - **A view menu per 2D square** (Dec 15, owner's request): Top, Front,
    Back, Left side, Right side (`app.VIEW_NAMES`; default
    `DEFAULT_SQUARES` = top, front, right, saved per user as the `views`
    setting). There is one top view (tools, snap, level and the underlay
    live on `App.canvas`), so picking a view another square shows **swaps**
    the two; the top view can also be hidden. Each square has its own
    `ElevationCanvas` (`App.elevations`; `app.front`/`app.side` are squares
    2 and 3), set with `set_view`. Back and Left are mirrored (`sign` -1
    in `elevation.VIEWS`): `h()`, resizing (the screen's left edge is the
    high one), moving and the status readout all use it. The menus are
    `ttk.Combobox`es `place`d in each square's top right; the views' own
    labels move down (`label_top`). After a pick the focus goes back to
    the view, or the menu would keep the keys.
  - The 3D pane: on start (`_auto_start_3d`, setting `start_3d`), a worker
    thread runs `cwview.open_3d_view(cw, hwnd)`, which starts the add-on
    with `--embed <hwnd>` (or sends `embed <hwnd>` to a running one). The
    add-on makes CodeWalker's window a child of the Tk frame `cw_host`
    (`Embed.cs`, raw `SetParent`/styles) and keeps it sized (timer in the
    add-on, so neither process waits on the other). `_watch_3d` polls
    `GetWindow(host, GW_CHILD)` twice a second. When CodeWalker arrives it
    sends `tools <hwnd>` and the open project (quietly; problems go to a
    `say` note over the 3D view). Opening a project while it's up sends it
    too. `on_close` sends `quit` and waits up to 5 s. CodeWalker asks "Are
    you sure you want to quit?" while any project is open
    (`DXManager` → `WorldForm.ConfirmQuit`), so `quit` first closes the
    add-on's own project quietly. `MarkSaved` also clears the `.ybn` files'
    `HasChanged` flag, or swapping in a new version would ask to save them.
  - `tools <hwnd>` moves CodeWalker's `ToolsPanel` (the `<<` panel) into the
    sidebar frame `tools_host` under the notebook. It sits in a `Panel`
    (`Bridge.toolsScroll`) with its own `VScrollBar`, and that panel is what
    gets embedded. `FitToolsPanel` keeps the tools panel at the sidebar's
    width but never below its designer size (218x665, dev48), and places it
    by the scrollbar's value. The `WheelScroll` message filter makes the wheel
    scroll the box instead of the slider under the pointer. Not WinForms'
    `AutoScroll`: it scrolls the focused control "into view", which made the
    Options tab jump back to the top.
  - Hard-won facts (each was a bug):
    - CodeWalker crashes (`Renderer.BuffersResized`) if its window is
      resized before the renderer has its shaders, so `embed`/`tools` wait for
      `RendererReady()` and `PrepareHidden` only moves the window off-screen.
    - Never set WinForms properties that recreate the handle
      (`ShowInTaskbar`, ...) on `WorldForm`: DirectX stays bound to the old
      window and the pane shows a flat colour.
    - CodeWalker's `DXManager.RenderLoop` sleeps 100 ms per frame when
      `Form.ActiveForm` is null, which inside MLO Studio is always (10 fps,
      and slow map loading). `FullSpeed.cs` draws the skipped frames: the same
      steps as `RenderLoop`, under its `syncroot` lock, about 60 fps, with the
      lock left free between frames. Holding it continuously starved
      CodeWalker's UI thread.
    - After `SetParent`, WinForms thinks `WorldForm` is hidden, so panels
      shown later stay empty. `MarkVisible` sets the visible state flag back
      (reflection `Control.SetState`).
    - CodeWalker's Project window is hidden after loading while embedded.
- **Live 3D updates and selection** (Dec 3, verified live: a room moved 2 m
  in MLO Studio moved in CodeWalker about a second later):
  - `App.changed()` debounces (`LIVE_DELAY`, 500 ms) and resends the project
    quietly (setting `live_3d`, View > "Update the 3D view as I edit").
  - `App.select()` and each successful view send `select <kind> <n>`
    (`cwview.selection_fields`; rooms count from 1, limbo is 0). Fit view
    sends `frame cx cy cz ex ey ez`.
  - Hard-won facts: CodeWalker's own box for a selected room is `BBMin_CW`
    (worked out from the room's contents, so it doesn't move with the room);
    `SelectInWorld` sets the selection's `AABB` to the room's own box.
    Selection boxes are depth-tested except in a few selection modes, and a
    room's box sits on its walls, so it was hidden. While a room or portal is
    selected the add-on switches CodeWalker to its "Mlo Instance" mode
    (draws through walls) and puts the user's mode back after.
  - **Keys after the 3D pane** (bug seen Dec 15, fixed Dec 15): a click in
    the 3D pane gives the keyboard focus to CodeWalker (its hidden `<<`
    button), so Delete and the tool keys went there, not to `App._on_key`.
    `App._take_keys_back` (bound to `<Enter>` and `<ButtonPress>` with
    `bind_all`) does `focus -force` back to MLO Studio when Tk has no focus.
    It does nothing when another program is in front
    (`cwview.window_in_front`), and for `<Enter>` only when the pointer is
    really over one of MLO Studio's own windows
    (`cwview.pointer_over_own_window`). Inside the 3D pane Tk gets no events,
    so WASD still goes to CodeWalker. Checked live: click in 3D, hold W
    (camera moves, Tk sees no key), click the side panel, Delete reaches
    `_on_key`.
  - Testing gotcha: under computer-use full-screen control, a Chrome overlay
    covers the screen. Tk gets no hover events, and every ttk button click
    gets a Leave between press and release, so the button never acts, even
    when Tk has the focus. The "next button click does nothing" part of the
    Dec 15 report (Delete (Del), Build resource, the texture "...") was only
    ever seen this way, never by a person with a real mouse, so it was the
    overlay, not a bug in MLO Studio. Menus, tabs, Treeview rows and widgets
    that act on press still work under the overlay. Test ttk buttons with
    `invoke()` or by hand, not by full-screen clicks.
  - Not checked yet: the `quit` path's log, the
    taskbar button that flashes for about 1 s at start, and the laptop's
    display scaling (cross-process child windows can misbehave when the two
    processes' DPI awareness differs).
- **Moving around in the 3D pane** (fixed Dec 3 on the laptop): CodeWalker
  reads WASD through `KeyPreview`, so a control inside it must have the
  keyboard focus. Each click in the 3D view gives the focus to
  `ToolsPanelShowButton`, but docking the tools had hidden that button, and a
  hidden control can't take the focus. `DockTools` now keeps it "visible" at
  1x1 px off-view. `LogInput` logs the first 3 clicks and 5 keys, with where
  the focus went.
- **Pick position in the 3D view** (Dec 3; Tools menu, and a button in the
  project settings): this is how to place a new interior where there is none.
  `cwview.start_pick` sends `pick <file>`. The add-on's `Picked` takes the
  next plain left-click (a drag of more than 3 px is looking around), calls
  CodeWalker's public `WorldForm.GetSpaceMouseRay()` (collision meshes, the
  same as Ctrl+click), and writes "x y z" to the file (write, then rename).
  `App._pick_poll` reads it every 200 ms, for up to 2 minutes; picking again
  cancels. Only the position is set: the point becomes the interior's origin,
  and the heading is kept. This is the first data going from CodeWalker back to
  MLO Studio (a file, because the pipe only goes one way). Selection sync back
  (task 3) could use the same approach. Gotcha: collision meshes load only
  when something asks for them, and the first ask just starts loading. So
  while a pick is waiting, `PickTick` raycasts under the pointer every tick
  (as Ctrl+hover does each frame), and a click keeps its own ray, retrying it
  for 3 s under `Renderer.RenderSyncRoot`.
- **Resizing in the front and side views** (Dec 3): a selected room's corners
  drag its sideways edge and floor/ceiling (`ElevationCanvas._handles` /
  `_resize`). A portal seen face-on (running along the view's axis) gets
  four corners; edge-on it gets only top and bottom, for its height. Handles
  snap to the grid at absolute positions, like the top view's.
- **Walls MLO Studio makes** (Dec 3, the one-stop shop's spike; verified in
  the 3D view on the laptop):
  - `meshgen.py`: `Wall` (width, height, thickness, optional door) gives
    `solid_boxes()` (3 with a door) and `mesh()` (flat-shaded quads, UVs 1 per
    metre, counter-clockwise as seen from the normal, as in Rockstar's
    models). `ydr_xml` writes a drawable with `default.sps` and an embedded
    64x64 A8R8G8B8 `.dds` (`plaster_dds`); `ybn_xml` writes a Composite with
    one GeometryBVH of `Box` polygons, whose vertices are offsets from
    `GeometryCenter`. A box is 4 vertices: (x1,y1,z1) (x2,y1,z2) (x1,y2,z2)
    (x2,y2,z1), as Rockstar's. CodeWalker builds the BVH when converting.
    `archetype_ytyp_xml` writes the `CBaseArchetypeDef`s. The references were
    `v_66_duct.ydr` and `v_shop_247.ybn`, exported with `tools/exportxml.ps1`
    (which now does `.ydr` and `.ybn` too). `cwconvert` converts `.ydr` and
    `.ybn` as well.
  - `walls.py`: `Project.walls` (name -> `Wall` settings) are wall types; an
    entity with that archetype places one. `write_xml` writes the models,
    `<interior>.ybn` (every placed wall's boxes, so collision follows the
    walls), `<interior>_walls.ytyp`, and for the 3D view only
    `<interior>_preview.ybn` in world space. `cwview.write_xml` sends them
    first; `build_resource` puts them in `stream/` (no preview) and adds a
    `DLC_ITYP_REQUEST` line for the walls' `.ytyp`.
  - Interior collision is linked as Rockstar's is: the MLO's
    `physicsDictionary` is the `.ybn` name (`walls.collision_name`:
    `Project.collision`, or the interior's name when it has walls).
  - Why the preview copy: **CodeWalker only draws collision for interiors
    already in the game.** `RenderWorldCollisionMeshes` lists visible MLOs
    whose ybn is in the game files, and `ProjectForm.GetVisibleYbns` can only
    replace those entries, never add one. A project `.ybn` named like a
    visible MLO is also kept out of the world list. So a new interior's
    collision never shows; the world-space copy under another name does.
  - **Later on Dec 3: UI, room walls and openings**, used by the owner in the
    3D view. Decisions the owner made along the way:
    - **Openings** (`model.Opening`, tool O, `Project.openings`) are the
      only kind of door or window. They cut room walls and placed walls
      (`walls.openings_on`, `_openings_through`). `depth` deeper than the
      wall gives a boxed frame `meshgen.FRAME` (0.1 m) wide, sticking out
      both sides (`Slab.frames`/`frame_boxes`; for a garage door's roller).
      A raised `bottom` makes a window, framed underneath too. Openings
      that are on no wall get a warning (`walls.stray_openings`).
    - **Portals are never linked to openings.** There are one-off helpers
      instead: "Fit to the opening here" on a portal
      (`walls.opening_under`) and "Add a portal over this opening".
    - **Wall types are plain walls** (`Project.walls`; width, height,
      thickness). A placed wall is an entity in MLO Studio only: it's built
      into the room shells (`placed_pieces`) and left out of the `.ytyp`
      (`xmlgen.build_mlo_element`). Older types had a door of their own;
      `walls.doors_to_openings` turns those into openings when the project
      opens (`App._set_project`).
    - **Slanted placed walls** (Dec 17, the owner: "rotate them on all
      axis"): `Entity.rot_x` / `rot_y` (degrees; walls only, props ignore
      them: xmlgen writes only the heading). `walls.wall_place(e)` turns
      a wall's own space by `rotate3` (X, then Y, then the heading Z) about
      its base corner; `wall_local` undoes it. Mesh, collision boxes (any
      orientation: four corners), texture areas follow. Things that assumed
      upright: `shell_parts` now tells a slab's top/bottom by its own
      (unturned) normal; `_openings_through` finds openings on the wall in
      its own space (the hole is the opening's box as the wall's face sees
      it); `footprints` gives each part's 8 corners too (top view: their
      hull; side views: `_wall_shapes`, hulls in (h, z), also for hits).
      Panel: "Lean, around its length" and "Tip, around its width" for
      walls. On Dec 17 the owner saw the 3D view stop updating after
      setting a lean, then found it "working now". Not reproduced: the
      panel, mesh, view files and conversion were all checked fine. If it
      comes back, look for an exception in a Tk callback (pythonw shows
      none) in `App.changed` / `view_in_codewalker`.
  - **Rooms that build their own walls** (`Room.make_walls`,
    `Project.wall_thickness`): `room_pieces` groups the walled rooms' edges
    by line, cuts each line where coverage or height changes, merges
    joined runs, and sticks the free ends of runs along X out by half the
    thickness, which fills the outside corners. Walls are centred on the
    edges, so neighbours share one wall. `shell_meshes` gives every face to
    the room it faces, or to `LIMBO` (`<interior>_exterior`), by probing
    2 cm out from its centre (`_room_at`, any room). Walled rooms add a
    floor and ceiling, plus an underside and roof outside unless another
    walled room is stacked there. Wall tops and bottoms that land inside a
    walled room are dropped (they'd z-fight with its floor). Each shell is
    one generated entity at the origin, in its room
    (`walls.shell_entities`, added in `xmlgen`). Faces are flat-shaded
    quads (`meshgen._face`), counter-clockwise from the normal.
  - `meshgen.Slab` is a wall piece with any number of rectangular holes,
    split into solid rectangles (`rects`). Its faces are front and back,
    hole reveals, and its ends, top and bottom where solid.
  - **Editing**: front and side views resize rooms, portals and openings by
    handles (`ElevationCanvas._handles`). Portals and openings have
    Width/Height/Bottom properties (`model._Upright`). A placed wall's
    properties include its type's size (`wt_*` fields in `PropsPanel`) and
    a "Make this wall its own type" button. When a portal sits on an
    opening, a second plain click on it switches between them
    (`PlanCanvas._line_hits`). View > "Lock the 3D view on the interior"
    keeps the whole interior selected in CodeWalker (add-on `lock`
    command), so every room and portal box shows.
  - The add-on catches CodeWalker's own UI exceptions
    (`Application.ThreadException` in `Program.Run`). Right-clicking the
    interior used to crash `EditYmapEntityPanel` with a disposed TabControl
    left over from a project the add-on had closed.
  - **Shaped rooms** (Dec 3, main PC; the owner checked it in the 3D view):
    `Room.outline` is the room's corners as **fractions of its box**
    ([u, v], u from x1 to x2), so every existing move/resize of x1..y2 moves
    or stretches the shape and the two can never disagree; `normalize`
    mirrors the fractions when it swaps ends. `corners()` (always
    counter-clockwise), `set_corners()` (box = bounds), `shaped` (False for
    None or a plain rectangle outline, which then goes through exactly the
    old code: DinerBase's output was checked byte-identical), and
    `contains_xy` is point-in-polygon, so `walls._room_at` (which room a
    wall face belongs to), `room_at` and click hit-testing all use the
    shape. That was the reason for the feature: a box covering an outside
    corner filed the angled wall's outer face under the room, so it
    vanished from the street.
    - `walls._edges` gives angled edges as ("a", (dx, dy, c)) lines; they
      group and merge like X/Y lines. `_line_frame` places all three kinds.
    - Corners at other angles are **mitred**: `_joints` makes a `Joint`
      (a 4-corner piece filling the outside of the turn) and both runs stop
      short by `cut` = half thickness x tan(turn/2). Square corners keep the
      old rule (X runs stick out by half the thickness).
    - Floors, ceilings, roofs and undersides of shaped rooms are
      triangulated (`meshgen.triangulate`, ear clipping; `Mesh.tri`), the
      roof inset by `offset_outline`. Collision for them and the joints is
      triangles (`collision_triangles`, `meshgen.prism_triangles`;
      `ybn_xml(triangles=...)`). Boxes and triangles share one GeometryBVH,
      as in Rockstar's `v_shop_247.ybn` (f1-f3 = 0); read back after
      conversion: 7 boxes, 56 triangles.
    - UI: room property "Change its shape" / "Make it a plain box again";
      top view corner squares and side-midpoint dots (drag adds a corner),
      double-click a corner removes it; `polygon_problem` (crossing sides,
      corners on top of each other, under 3) puts a bad drag back and is a
      validation error. Front/side views still show and resize the box,
      which stretches the shape.
    - Not done: a click-the-corners drawing tool (shapes start from a
      rectangle), placed walls meeting room walls at angles (no joints).
  - **Collision room numbers (to fix before testing in game):** every
    collision polygon MLO Studio writes has `RoomID 0` (outside). Rockstar's
    `v_shop_247.ybn` uses 1 and 2 on some materials, and as far as we know
    the game uses the room number of the surface you stand on to decide
    which room you are in. Give each room's floor its room's number (a
    material per room in `ybn_xml`).
  - **Textures per surface** (built Dec 8, checked in the app on the
    laptop Dec 15 with the 24/7's `v_66_247_txd`):
    - `Room.walls_tex` / `floor_tex` / `ceiling_tex` and
      `Project.exterior_tex` (the outside): `{"txd", "name", "size"}` or
      None for MLO Studio's plaster. `size` is metres per repeat.
      `walls.surface()` turns one into `(txd, texture, size)`.
    - Nothing of the game's is copied: the shell model only names the
      texture, and its archetype names the dictionary. An archetype can
      only name one dictionary, so `walls.shell_models` gives a shell
      that uses two a second model (`<shell>_2`) for the other's surfaces
      (`shell_parts`: room -> {surface: Mesh}).
    - The picker (`texpicker.py`, the "..." next to each texture in the
      properties panel): a searchable list of the game's `.ytd` files
      ("Interiors only" keeps likely interior ones) and a grid of previews.
      The add-on makes both (`ytds` and `textures` pipe commands,
      `Bridge.WriteYtds` / `WriteTextures`, 96 px PNGs), so the 3D view
      must be running the first time. They're kept in
      `%LOCALAPPDATA%\MLO Studio\textures` (`cwview.texture_cache`).
      High-detail copies (`name+hidr`) are left out of the list.
    - Checked Dec 15: walls, floor, the right way round (text on a logo
      texture reads correctly on both walls), 1 m and 2 m repeats, and the
      live update (about a second). Not checked by eye: ceiling, outside,
      and shaped rooms (unit tests cover them).
    - Seen once, not confirmed: a "..." button right after the picker
      closed needed a second click (Space on it always worked). The mouse
      may have been in use at the same time. Also, the status bar keeps
      "Starting CodeWalker... the interior shows once the world has
      loaded." (`cwview.py`) after it has loaded.
  - **Texture areas** (the owner's "split tool", built Dec 17, unit and UI
    tests, **checked working in the 3D view by the owner**). The owner chose
    boxes that repaint over split lines per face, then asked for "Paints"
    as checkboxes, so one area can paint e.g. walls and ceilings:
    - `model.TextureArea`: a box (x1..z2), `targets`, a list of
      `AREA_TARGETS` (walls, floor, ceiling, exterior; saves from before
      the checkboxes had one `target`: `_area_dict`), `tex` as
      `Room.walls_tex`.
      `Project.texture_areas`, in drawing order: the last one wins.
    - `walls.painted(p, key, kind, face)`: every face `shell_parts` adds
      (quads, triangles of shaped floors, joints) goes through it. Faces
      are convex `[(pos, uv)]`; `_clip_box` cuts one with the box's six
      planes (`_split`, Sutherland-Hodgman keeping both sides, UVs
      interpolated so the texture carries on across the cut). Uncut faces
      come out exactly as before (a quad stays a quad), so projects without
      areas build byte-identical files. A face's target is its kind, or
      "exterior" for anything in LIMBO, so an outside area also reaches the
      roof and the underside if its box does.
    - Areas aren't tied to rooms: one box over two rooms paints both.
    - UI: tool "Draw texture area (T)" (`newarea` in `canvas.py`), drawn
      dashed green with "T<n> <target>". Selected by **their edge** in the
      top, front and side views (inside, they're usually over a whole room,
      which must stay clickable). Corner handles and moving as rooms; Z
      handles in the front/side views. Panel: Name, Locked, Paints (the
      "checks" field kind: a checkbox per target, at least one), Texture,
      the box. In the outline under "Texture areas".
    - **Painting the game's building** (Dec 17, the owner chose "texture
      areas paint it too"): target "building" ("Game building" box).
      `buildings.painting` gives the areas reaching a building's main
      model; `paint_model_xml` splits its triangles at the box
      (`_divide`), keeps the rest in the original geometry, moves the
      inside pieces to a new geometry per texture with a new plain
      shader (`meshgen._shader`) and planar UVs (`_planar_uv`, as MLO
      Studio's walls), and embeds the texture. `_paint_textures` gets the
      .dds: the picker now saves the ytd path in `tex["ytd"]` (older
      choices: looked up in `ytds.txt`), the ytd is exported
      (`gamefiles.export`; CodeWalker writes its .dds into a folder named
      after the file) and the .dds copied next to the model. Checked: the
      diner's wall painted with `mh_v_fh_brickwall_d` converts; **not yet
      seen in the 3D view or game**.
  - **Move boxes** (Dec 17, the owner: "move the backdoors because they
    don't line up with the height of the other doors" in the diner's own
    model): `model.BuildingMove` (a `BoxArea`, like `TextureArea` now, plus
    dx/dy/dz in MLO-local directions), `Project.building_moves`.
    `buildings.moving` gives (world box, world offset, band width).
    First version only moved corners inside the box, so big faces reaching
    out of it stretched; the owner: "this is doing more of a stretch than a
    move". Now `_reshape` cuts faces at the box's sides and at the outer
    edge of a band round it (`blend`, default 0.25 m, at least 1.5 x the
    move so the side it moves into can't fold over); `_offset_at` moves
    the inside rigidly, the band by a share falling to 0 at its edge, and
    moves add up. `move_model_xml` / `move_collision_xml` (boxes a band
    reaches become triangles, round shapes move with their corners) rewrite
    only the position numbers of old corners, redo each changed geometry's
    BoundingBoxMin/Max and grow the drawable's box and sphere (collision:
    the part's and the file's BoxMin/Max).
    `write_xml` moves first, then cuts, then paints. Collision is
    written for moves too. UI: tool "Move part of a building (M)"
    (`newmove`), orange dashed boxes "M<n> up 0.13 m"
    (`canvas.box_areas` draws/hits areas and moves alike), panel Move X/Y/Z
    Edge blend and the box, outline group "Building moves". Checked: the diner's whole
    north door raised 0.13 m (432 corners in the model, 233 in the decals,
    234 in collision) converts, in about 3 s. **Not yet seen in the 3D
    view or game.** The 2D views still draw the building's walls from the
    unmoved model (`wall_lines`).
  - **The building in the side views** (Dec 17, the owner: "I can easily
    add the box to the door if I had more detail in the side views"):
    `buildings.model_edges` gives the main model's high-detail edges in
    MLO-local space (`feature_edges`: boundary and crease edges, no
    diagonals across flat faces; the diner is ~2,500 edges), drawn by
    `ElevationCanvas._draw_building_edges`. As the front and back overlap
    from the side, with a texture area, move box or opening selected only
    the edges within its depth (+-0.3 m) are bright (`_slice`).
  - Not done: any test in game.
- **Prop browser** (Dec 17, the owner's pick; `propbrowser.py`): B key,
  "Props..." on the toolbar, Tools menu, and "..." by an entity's Model.
  The add-on's `props <file>` writes every archetype in CodeWalker's
  `GameFileCache.archetypeDict` (private: reflection), MLO archetypes left
  out: name, .ytyp path, BB min/max, "time" (`cwview.read_props`, cached in
  `textures\props.txt`, `find_prop`). `propmesh <name> <file>` writes the
  most detailed model's corners and triangles (positions are the first 12
  bytes of each vertex) or "missing"; nothing while CodeWalker is still
  loading it, so the dialog asks again every second (`_wait(again=)`).
  The preview is drawn in Tk (`shaded`: painter's order, flat shading,
  at most 6000 largest triangles), drag to turn. "Props only" keeps names
  with "prop" or .ytyps under props. Placing (`canvas` entity tool, props
  only, not wall types): Z so its box bottom is on the floor
  (`floor_z`); within 0.6 m of a walled room's wall face it backs onto it,
  facing into the room (`snap_to_wall`; a prop's front is +Y).
  **Not yet tried live** (unit and UI tests only).
- **Game-file tools** (`tools/`, PowerShell + CodeWalker.Core):
  - `findnear.ps1` lists the plain map models (entities in placement ymaps)
    near a position: what already stands where you want to build;
  - `findmlo.ps1` finds which `.ytyp` defines an interior and which placement
    ymaps put interiors near a position;
  - `exportxml.ps1` is the same as RPF Explorer's Export XML (`.ytyp`,
    `.ymap`, `.ydr` with its textures, `.ybn`);
  - `dumpmesh.ps1` dumps an archive's `.ydr` models as JSON (vertices and
    triangles);
  - `dumpvanilla.ps1` builds the vanilla test set;
  - `render4.py` is a dev-only 4-view PNG renderer and needs Pillow and
    numpy.

## Suggested next tasks (in order)

1. ~~"View in CodeWalker"~~ and ~~four views with CodeWalker embedded~~: done
   (see above). Check the open items listed there (keyboard focus, quit,
   laptop display scaling). Possible polish: show rooms and portals in
   CodeWalker, and draw wall outlines in the front and side views.
2. ~~Automatic live updates~~ and ~~selection MLO Studio -> CodeWalker~~:
   done (see "Live 3D updates and selection" above). Patching the loaded
   `MloInstanceData` in place would only be needed for instant drags.
3. ~~**Selection the other way**~~: built Dec 3. The add-on's `watch <file>`
   command has `ReportSelection` (each tick) write what the user selected in
   CodeWalker (right-click, CodeWalker's mouse select): `entity n` (the place
   in `xmlgen.mlo_entities`), `room n`, or `none`. `selectKnown` stops
   echoes: selections MLO Studio makes (`SelectInWorld`), reloads and the
   lock aren't reported. `App._poll_3d_selection` reads the file every
   250 ms, maps it with `cwview.selected_object` (a room shell gives its
   room), and selects without sending it back (`select(..., to_3d=False)`).
   Fixed along the way: `selection_fields` counted entities in
   `p.entities`, but the `.ytyp` leaves out placed walls and entity-set
   props, so both directions now use `xmlgen.mlo_entities`. Entity-set props
   can't be selected across (CodeWalker keeps them apart).
   Also built Dec 3, **not yet checked in the app**: selecting the MLO
   instance in CodeWalker keeps it selected while you edit in MLO Studio
   (`userInterior`), and `ApplyRoomBoxes` (the `roomboxes` command) outlines
   every room, including empty ones, from the room's own box. First thing on
   the desktop: select the DinerBase instance and check both rooms are
   outlined and stay selected.
3b. **The one-stop-shop plan** under "Direction" above: walls, doors,
   windows and textures per surface are done (see "Walls MLO Studio
   makes"). Next, as the owner asked on Dec 15:
   - ~~**Split tool for faces**~~: built Dec 17 as **texture areas** (see
     "Texture areas" under "Walls MLO Studio makes"); to check in the 3D
     view.
   - **Rooms that aren't rectangles, e.g. 45-degree corners:** shaped rooms
     with mitred angled walls already exist (see "Shaped rooms"), but you
     start from a rectangle and drag corners. On Dec 15 the owner decided
     that's **fine for now**; later maybe a click-the-corners drawing tool
     and 45-degree snapping.
   The **prop browser** (search the game's props, click to drop, snap to
   floor/wall) is a good idea the owner wants **later**.
   - ~~Locking and undo~~: done Dec 3. **Undo** (`history.History`):
     snapshots of `Project.to_dict()` as JSON after every `App.changed()`,
     100 steps, the selection kept by id, the "unsaved" star from
     `History.dirty`. Ctrl+Z, Ctrl+Y / Ctrl+Shift+Z, toolbar buttons and the
     Edit menu. **Locked** (`locked` on Room/Portal/Opening/Entity, MLO
     Studio only, not written to XML): the owner decided it **only stops
     movement**. A locked object still selects with a click and can be
     deleted (undo covers that), but drags and handles do nothing. Edit >
     "Lock all rooms" / "Unlock everything".
4. **Separate copy per location** (the owner's 24/7 goal): **built Dec 3,
   not tested in game.** File > Make a copy for this location... renames the
   imported MLO. `Project.is_copy` (imported and the name differs, ignoring
   case) makes the build write `<new name>.ytyp`, without the file's other
   MLOs, and with its plain archetypes kept. `apply_ymap_placement` now keeps
   the whole placement ymap for imports (`placement_raw/_name/_orig`).
   `build_ymap` patches it losslessly: only the archetype name for a copy,
   plus position, heading or default sets if edited. `writes_ymap` decides
   whether a build writes it. Importing a placement no longer copies the
   instance's lodDist into an imported MLO, which used to edit the `.ytyp`
   silently.
   - Open question: the game has several copies of each 24/7 placement ymap
     (the base one in `x64j.rpf`, a `hei_` copy in mpheist, and patchday
     copies). Which one FiveM actually loads must be tested in game, or the
     store could appear twice.
   - Open question: the copy's `.ytyp` repeats the original's plain
     archetypes (`v_66_*`), which are then defined twice. That's kept on
     purpose so the copy can't miss them. Check in game that it's harmless.
5. The back door itself needs the wall and collision cut in Blender (Sollumz),
   plus the building's exterior model. MLO Studio can add the portal and the
   door prop. Guide the owner through the Blender part.
6. Older ideas: undo/redo, a measuring tape, an "outline building" mode,
   documenting the map features in README/GUIDE.

Not tested **in game** yet: everything. That includes whether a same-named
`.ytyp` streamed by a resource overrides Rockstar's. A test resource can be
built into `build/`.

## Editing the game's building around an interior (asked Dec 15)

The owner wants MLO Studio to edit the existing map model the interior sits
in: **cut doorways/windows** in it, **retexture** parts of it, and
**move/reshape** its parts. Start with the DinerBase spot. Planned in four
steps; the owner said "start steps 1 and 2" on Dec 15:

1. **Bring the building in** (built Dec 15, checked in the app on the
   diner). Tools > "Add the game's building (select it in the 3D view)" sends
   the add-on's `pickbuilding` command; the user right-clicks the building.
   - The add-on turns on CodeWalker's mouse select (Entity mode) itself.
   - CodeWalker selects the first box the pointer meets: on the diner that
     was a weed, a ficus, a roof electrical box, a road, or the interior's
     own room. So `BuildingAround` ignores what was selected and takes the
     **smallest building-sized (100 m³+) full-detail map model the pointer's
     ray goes through**, then `Host` steps up from a part (lit windows) to
     the model it sits on. Not the biggest: roads' boxes hold everything.
     Props are never buildings or parts: their `.ydr` is under
     `levels\gta5\props\`, and a cut copy would replace that prop all over
     the map (`buildings.shared` refuses them in MLO Studio too).
   - `buildings.parse_pick` makes a `Building` (saved in the project:
     `GameModel`s, the main one first, and the collision files). On the
     diner: `id2_19_diner`, `id2_19_emissive_01`, `id2_19_diner_decal`, and
     `id2_19_0.ybn` with its `hi@` and `ma@` copies.
   - `gamefiles.export` reads the files from the user's own game (via
     CodeWalker.Core, `tools/cwenv.ps1`'s way) into
     `%LOCALAPPDATA%\MLO Studio\game\<file>_<hash>\` as XML, about 8 s the
     first time. Nothing of the game's goes into the project or this repo.
   - The views draw it: wall lines from its upright triangles
     (`buildings.wall_lines`) and a dashed box, in tan; it selects with a
     click (top view) and can't move. Delete removes it from the project.
2. **Cut doorways and windows** (built Dec 15, checked in the 3D view and a
   built resource, **not in game**). Any opening whose box reaches a model of
   the building cuts it, so draw it on the building's wall and give it a
   Depth that goes through (1.2 m on the diner, where the room's edge is
   inside the diner's wall).
   - `cut_model_xml`: triangles minus the box (split by its 6 side planes,
     outside pieces kept, new corners blended). Parts it misses keep their
     XML text exactly.
   - `cut_collision_xml`: the same for collision triangles, per part
     (`GeometryCenter`), with corner colours. **Boxes** the opening reaches
     become their 12 triangles first (`box_triangles`: the game stores 4
     corners, no two on an edge; each missing one is half their sum minus
     the stored one opposite). Checked on 285 of the diner block's boxes.
     The diner's walking collision has a thin box slab along the wall: kept
     as a box, you couldn't walk through. Capsules and spheres are still
     only warned about.
   - The build (`packager`) and the 3D view (`cwview.building_xml`, models
     only) write cut copies **under the game's file names**, and only the
     files that changed. Result on the diner: `id2_19_diner.ydr`,
     `id2_19_diner_decal.ydr`, `id2_19_0.ybn`, `hi@id2_19_0.ybn`; nothing of
     either collision left in the doorway; CodeWalker converted them all.
   - The 3D view shows the project's `id2_19_diner.ydr` in place of the
     game's (checked: you see into the interior through the hole).
   - Not handled: the far-away LOD models (`id2_19.ymap`) aren't cut; a
     part with a moved `CompositeTransform` isn't cut.
   - An opening that reaches a game building gets **no frame** (decided by
     the owner Dec 15): a frame deeper than the room's wall stuck out past
     the diner's wall. It's a plain hole in MLO Studio's wall
     (`buildings.on_buildings`, used by `walls.room_pieces` and
     `_openings_through`).
3. **Retexture** parts of it: not started.
4. **Move/reshape** its parts: not started.

Still to check **in game**: that a resource's same-named `id2_19_diner.ydr`
and `id2_19_0.ybn` replace the game's, and that you can walk through.

Facts found Dec 15 (`tools/findnear.ps1 -X 794.127 -Y -742.441 -Z 28.947`):

- The building is Casey's Diner in La Mesa: `id2_19_diner` (HD,
  lodDist 63), placed by `id2_19_strm_0.ymap` with `id2_19_emissive_01` (lit
  windows/signs) and `id2_19_diner_decal` (grime layer) at the same spot.
  Its far-away LOD models are in `id2_19.ymap`. Each placement ymap also has
  `hei_` (mpheist) and patchday1ng/2ng copies (same question as the 24/7:
  which one FiveM loads).
- Files: `x64j.rpf\levels\gta5\_citye\indust_02\id2_19.rpf\`
  `id2_19_diner.ydr` (650 KB; one drawable, High detail only, about
  18 x 38 x 10 m; vertex layout Position/Normal/Colour0/TexCoord0; shaders
  normal_spec, spec, default, emissivenight_alpha...; 15 embedded
  textures) and `id2_19_diner+hidr.ytd`. Its collision is in
  `id2_19_0.ybn`, **shared by the whole id2_19 block**, so a cut there must
  leave the rest of the file exactly as it was.
- Export it with `tools/exportxml.ps1` into the private saves repo or a
  temp folder, never into this repo.

## The 24/7 the owner is working on (facts found Dec 3–4)

- Interior `v_shop_247`, defined in
  `x64h.rpf\levels\gta5\interiors\v_int_66.rpf\v_int_66.ytyp`, which holds only
  this MLO.
- **One shared interior used at 9 locations.** Editing `v_int_66.ytyp`
  changes all of them. The owner's store (Vinewood, Clinton Ave) is placed by
  `x64j.rpf\levels\gta5\_citye\hollywood_01\hollywood_metadata.rpf\hw1_02_interior_v_shop_247_milo_.ymap`
  at 376.1398, 329.2645, 102.5663, quaternion z -0.1229 w 0.9924
  (heading -14.11°).
- Rooms: `V_66_ShopRm` (shop floor) and `V_66_BackRm` (stockroom, behind it at
  local Y 1.8–5.6). The shop front is at local Y -5.58, where the door and
  three windows are. Portal 2 is a flat portal over the whole shop floor.
- Its models are in the same `v_int_66.rpf` (`v_66_*.ydr`, collision
  `v_shop_247.ybn` / `hi@v_shop_247.ybn`).

## Lossless editing of existing MLOs

Hard requirement: an unedited import exports **identical** to the source,
and an edit rewrites only what changed.

- Imported Room/Portal/Entity/EntitySet keep their original XML in `.raw` and
  their editable values in `.orig`. `xmlgen.build_mlo_element` patches the
  raw element and rewrites a field only when its value differs from `.orig`.
- Index fields are always recomputed: `attachedObjects`, set `locations`,
  `portalCount`, `roomFrom`/`roomTo`.
- `Project.mlo_raw` holds the MLO header, `limbo_raw` holds room 0, and
  `file_raw` holds the whole file with a `MloStudioSlot`, so other archetypes
  survive. `ytyp_name` keeps the source file name.
- Doors use the ordered `Portal.attached`. `UNLISTED` marks entities in no
  room's list. Imported entity rooms are pinned. Tilted entities keep their
  tilt when only the heading is edited.
- Validation turns errors on unedited imported items into warnings. Imported
  projects build only the `.ytyp` (original name, no ymap).
- The import self-check exports right away, compares the result and warns if
  it differs. The UI never edits silently (`tests/test_ui.py`).
- **Gate**: `tests/test_lossless.py`. It always runs the fixture tests, plus
  CodeWalker binary equality when CodeWalker is found, plus every MLO in
  `MLO_STUDIO_VANILLA_DIR`. All 91 vanilla MLOs pass, and CodeWalker turns
  the source and the export into identical bytes. Keep it green.

Not done: opening binary files directly; editing horizontal portals, tilt,
extensions and timecycle modifiers in the UI. (A lossless ymap round trip now
exists for placement ymaps of imported MLOs.)

## Verified facts about the formats (Dec 3 2026, CodeWalker + game data)

- Portal corners: CodeWalker reads `<Item>x, y, z, w</Item>` (the
  `vector3_array` form lost X/Y).
- Rotation: the MLO instance quaternion is stored as-is, and entities inside
  the MLO are stored inverted (conjugate). Confirmed with
  `MloInstanceData.CreateYmapEntities`.
- Portal winding: the normal points from roomFrom to roomTo, and exterior
  portals are written room → limbo. Winding is automatic; "Flip facing"
  reverses it.
- Defaults: vanilla uses `ASSET_TYPE_ASSETLESS` for MLOs and
  `LODTYPES_DEPTH_ORPHANHD` for MLO entities. Timecycle examples exist in the
  game.
- Names: an RPF Explorer export shows real names because CodeWalker learns
  them from file names. `tools/cwenv.ps1` does the same with
  `JenkIndex.Ensure`. A few names (timecycles, extensions) still come out as
  `hash_...`, because CodeWalker loads those from other game data. That's
  harmless: hash and name give the same binary.

## Code map

```
run.py, MLO Studio.bat      entry points
mlo_studio/
  model.py                  Project, Room, Portal, Entity, EntitySet; JSON save/load
  xmlgen.py                 build_ytyp / build_ymap (lossless patching of raw XML)
  cwbridge.py               import_ytyp (+ _rooms_from_walls), apply_ymap_placement, parse_coords
  cwconvert.py              XML -> binary via CodeWalker.Core; per-user settings
  cwview.py                 View in CodeWalker: build, convert, send to the add-on; 3D-pane start/embed/quit; texture lists and previews
  texpicker.py              the texture picker window
  setup_check.py            launch requirements check; installs CodeWalker from its zip
  gamefiles.py              export the game's own files as XML into a cache (via CodeWalker.Core)
  buildings.py              the game's building around the interior: pick, transforms, cutting openings into its .ydr/.ybn XML
  packager.py               build_resource (FiveM resource folder)
  validate.py               validate_project, scan_resource
  canvas.py                 PlanCanvas (top view)
  elevation.py              ElevationCanvas (front, back and side views; move and resize)
  meshgen.py                wall shape -> model (.ydr.xml + .dds) and collision (.ybn.xml) XML
  walls.py                  wall types, room walls and openings -> generated models and collision
  history.py                undo / redo (project snapshots)
  app.py                    main window, four-view layout, 3D pane, menus, PropsPanel, dialogs
  GUIDE.md                  beginner guide (F1); has "Editing an interior that already exists"
codewalker_addon/           C# net48 add-on that drives the user's CodeWalker:
                            Program.cs (start), Bridge.cs (pipe commands), Embed.cs (into MLO Studio),
                            FullSpeed.cs (render while not the active window)
tools/                      PowerShell + Python helpers for game files (cwenv.ps1 is shared)
tests/                      test_buildings, test_core, test_cwbridge, test_cwconvert, test_cwview, test_lossless, test_history, test_setup_check, test_ui, test_walls
```

## Conventions and gotchas

- Coordinates: the model stores MLO-local metres (X east, Y north, Z up).
  World placement is `pos_x/y/z` + `heading` (degrees, counter-clockwise,
  0 = +Y). Room index 0 in a ytyp is always `limbo`; in the model `LIMBO == ""`.
- New dataclass fields need defaults, so older `*.mlo.json` files still load.
- **No third-party dependencies in the app.** Pillow and numpy are fine in
  dev-only tools. Ask the owner before adding one to the app.
- **PowerShell 5.1**:
  - it can't call generic methods, so use `ExtractFile` + `Load(bytes, entry)`;
  - load DLLs with `UnsafeLoadFrom`;
  - return byte arrays as `return ,($bytes)`;
  - **variable names ignore case**, so `$rpf` overwrites a `[string]$Rpf`
    parameter.
- **CodeWalker settings are stored per program file.** Started from the
  add-on, CodeWalker wouldn't find its GTA folder or key, so the add-on copies
  them from CodeWalker.exe's `user.config` into
  `CodeWalker.Properties.Settings` (via reflection) before opening the world.
- CodeWalker dev48 targets .NET Framework **4.8** (its `.exe.config` says
  4.7.2, but its assemblies need 4.8).
- The add-on must set `AssemblyResolve` and the working directory (so
  CodeWalker finds `Shaders\`) **before** any CodeWalker type is touched. Keep
  CodeWalker types out of `Main`.
- `WorldForm.GoToPosition` called before the world finishes loading gets
  reset. The add-on retries until the camera stays.
- Rockstar room boxes (`bbMin`/`bbMax`) are unreliable, so don't use them for
  geometry decisions. Use wall models or portals.
