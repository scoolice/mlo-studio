# Beginner guide to making an MLO

Welcome! This guide takes you from nothing to a working interior on your
FiveM server. You don't need any experience. Take it one step at a time, and
expect your first interior to take a few evenings.

## What is an MLO?

MLO stands for "Map Loader Object". It's how GTA V makes interiors: shops,
apartments, police stations. An interior isn't just a 3D model. The game also
needs to know how the space is split up, so it only draws what you can see.
Being inside a building should never cost the performance of drawing the
whole city.

An MLO is made of these parts:

Rooms - invisible boxes that cover each real room of your building. The game
checks which room you're standing in to decide what to draw, which lighting
to use and what sounds to play. Rooms must not overlap.

Portals - the openings between rooms: doors, archways, windows. The game
only draws a neighbouring room when you can see it through a portal. A portal
can also lead to the outside, for example the front door. Without portals a
room is invisible from anywhere except inside itself.

Limbo - the special room number 0. It means "outside". A portal from a room
to limbo is an exit to the street. MLO Studio shows it as "(outside / limbo)".

Entities - the models placed in the interior. Usually there's one big "shell"
model (walls, floor, ceiling) plus props like counters, chairs and lights.
Each entity is attached to the room it sits in.

Entity sets - named groups of entities that scripts can switch on and off.
They're how GTA does "upgrade" packages and "messy/clean" versions of a room.
You choose which sets are on by default.

Timecycles - a lighting and fog preset for each room. Interiors use special
interior timecycles so they aren't lit like the outdoors. If a room looks
dark, washed-out or foggy, the timecycle is the first thing to check.

Two files describe the MLO:

```
my_mlo.ytyp        the definition: rooms, portals, entities, entity sets
my_mlo_milo_.ymap  the placement: where in the world the interior sits
```

MLO Studio creates both of these for you.

## The free tools you need

Blender (blender.org) - free 3D modelling software. You build your shell here.

Sollumz (a free Blender add-on, from its GitHub page) - lets Blender export
GTA formats: .ydr (models), .ybn (collision) and .ytd (textures).

CodeWalker - a free GTA V map viewer and editor. You use it to pick the world
position, to convert XML into game files and to look at your finished
interior. MLO Studio needs it. If it isn't found, the setup check (also in
Tools > Setup check...) tells you how to get it: download the newest
CodeWalker 3.0 zip from the #releases channel of CodeWalker's Discord, then
press "Install from the zip..." and MLO Studio puts it in the right place.
Open CodeWalker once afterwards and choose your GTA V folder.

OpenIV (optional) - browses the game's files. It's handy for finding existing
prop names to use as entities.

MLO Studio (this tool) - plans rooms, portals and entities, writes the
.ytyp/.ymap XML and the FiveM resource, and checks for mistakes.

You'll also need a FiveM server to test on. A local test server on your own PC
is perfect.

## Step 1 - Plan on paper

Sketch your building from above. Mark every room and every doorway. Keep the
first one small, two or three rooms. Pick a short lowercase name with no
spaces, like "my_shop". You'll use it everywhere.

## Step 2 - Model the shell in Blender

1. Install Sollumz and enable it in Blender's preferences.
2. Build walls, floor and ceiling around the world origin (0,0,0). Keep the
   building square to the X and Y axes. MLO rooms are boxes aligned to those
   axes, and you can turn the whole interior later with the project heading.
3. Use real sizes. 1 Blender unit = 1 metre. Doors are about 1 m wide and
   2.1-2.4 m tall, and ceilings are about 3 m.
4. Make a simple collision mesh (floor, walls) as a Sollumz bound
   composite. Without collision, players fall through the floor.
5. Texture it. Keep textures at 2048px or smaller.

Write down the X/Y corners and floor/ceiling heights of each room. You'll
type these into MLO Studio.

## Step 3 - Export from Blender

Use Sollumz to export:

```
my_shop_shell.ydr   the visual model
my_shop_shell.ybn   the collision
my_shop_shell.ytd   the textures (if not embedded)
```

Your shell also needs its own small archetype definition: a .ytyp with a
normal CBaseArchetypeDef entry, so the game knows "my_shop_shell" exists.
Sollumz can create one when you export, or you can make it in CodeWalker.
This is a different file from the MLO .ytyp that MLO Studio makes. Keep both.

Put all of these in one folder, your "assets folder".

## Step 4 - Find a world position

The easy way, in MLO Studio's 3D view (CodeWalker inside MLO Studio):

1. Click in the 3D view, then fly to where the building should go: W, A, S
   and D move, hold the left mouse button and drag to look around, and hold
   Shift to go faster.
2. Find an empty spot (or an existing building with a hollow inside).
3. Use Tools > Pick position in the 3D view (or the "Pick position in the
   3D view" button in the project settings: click empty space in the
   planner to see them).
4. Click the spot on the ground. The interior moves there: that point
   becomes its origin (0, 0, 0), so the floor sits at that height. Set its
   Heading in the project settings to turn it.

Or by hand: in CodeWalker, note the X, Y, Z coordinates, then type them into
World X, Y and Z in the project settings. Z is the height of the floor.

Away from busy areas is easiest for a first try, so the interior doesn't
clash with existing map objects.

## Step 5 - Lay out the MLO in MLO Studio

1. File > New. Click empty space on the plan to open Project settings.
2. Set MLO name (for example "my_shop"), resource name and the World X/Y/Z
   from step 4. Point "Assets folder" at your export folder.
3. Draw rooms with the Room tool (R). Then type the exact corners and
   floor/ceiling heights from your Blender notes into Properties and press
   Enter. Rooms snap to each other's walls so they share edges exactly.
4. Give each room a timecycle. "int_GasStation" is a safe neutral start.
5. Draw portals with the Portal tool (P). Drag a line across each doorway,
   right on the shared wall. Draw one across the front door on the outside
   wall too. Orange lines lead outside and blue lines connect rooms. Check
   that "From room" and "To room" are what you expect.
6. Place entities with the Entity tool (E). Put your shell at 0,0,0 with model
   name "my_shop_shell", then add any props. Set each entity's Z to the height
   it sits at.
   To find one of the game's props, press **B** (or "Props..." on the
   toolbar): type part of its name (chair, plant, fridge), click one to see
   it (drag the picture to turn it), then **Place it** and click where it
   goes. It stands on the floor; clicked near one of your room's walls, it
   backs onto the wall facing into the room. The 3D view must be open the
   first time, to list the game's props. The "..." next to a selected
   entity's Model swaps it for another prop.
7. Watch the Problems tab. Fix every red error. Read the warnings.
8. Save (Ctrl+S).

Stuck? File > Open example project shows a finished two-room shop.

### The four views

MLO Studio shows your interior four ways at once, like the Hammer editor:

- Top left, **Top**: seen from above. This is where you draw rooms, portals
  and props.
- Top right, **Front**: seen from the front (the south), with height going
  up. X goes left to right.
- Bottom left, **Right side**: seen from the right (the east), with height
  going up. Y goes left to right.
- Bottom right, **3D**: CodeWalker, showing your interior in the real game
  world.

To change what a square shows, use the menu at its top right: Top, Front,
Back, Left side or Right side. Back and Left side are Front and Right side
seen from the other side, so left and right swap. Picking a view another
square already shows swaps the two squares. MLO Studio remembers your
choice.

In every view: click to select, drag to move, use the mouse wheel to zoom,
and drag with the right mouse button to move the view. In the front, back
and side views, dragging also moves things up and down. A simple click never changes
anything. Press F (or "Fit view") to fit the interior into all views.

Under Properties on the right is **CodeWalker tools**: CodeWalker's own
settings panel (view mode, markers, selection, options).

View > "Top view only" goes back to one big top view. View > "Start the 3D
view when MLO Studio opens" turns off starting CodeWalker by itself.

### See it in 3D with CodeWalker

CodeWalker starts by itself in the 3D view when MLO Studio opens. It takes a
few seconds to a minute to load the map. As soon as it's ready, your interior
appears and the camera flies to it.

Your changes show up in the 3D view by themselves: about half a second after
you stop editing (moving a room, typing a value...), the new version replaces
the old one. You can turn this off with View > "Update the 3D view as I edit"
and press F5 (or click "View in CodeWalker") when you want to see changes.

Whatever you select in MLO Studio is selected in CodeWalker too. A selected
room or doorway is outlined with a green box, drawn through the walls so you
can see where it is. View > Fit view also moves the 3D camera to the interior. To fly around, click in the 3D view
and use the mouse and the W, A, S, D keys. Click one of the other views
before using MLO Studio's keys again (F5, Ctrl+S, the tool keys): while the 3D
view has the keyboard, keys go to CodeWalker.

It needs CodeWalker (see Tools > Setup check...) and a world position. For
a new interior, set the Assets folder in Project settings: that's where
CodeWalker gets your own models and textures from. For an interior you
imported, also import its placement file (File > Import placement from
CodeWalker), so CodeWalker knows where it goes, and then save. If something
is missing, a note explaining it appears over the 3D view.

If the 3D view shows a message instead of CodeWalker, use its Start button,
or View > "Restart the 3D view".

### Walls, doors and windows without Blender

For simple rooms, MLO Studio can build the shell itself:

- Select a room and tick "Build walls, floor and ceiling". Walls sit on the
  room's edges, so two rooms side by side share one wall. Set the walls'
  thickness in the project settings (click empty space).
- Rooms don't have to be rectangles. Select a room and click "Change its
  shape". Then drag its corners in the top view, drag the dot in the middle
  of a side to add a corner there (e.g. to cut a corner off at an angle),
  and double-click a corner to remove it. Walls, floor and ceiling follow
  the shape, and doors and windows work on angled walls too. "Make it a
  plain box again" undoes the shape. (The game itself only stores a box
  around each room; MLO Studio uses the shape to decide what is inside, so
  keep the shape to the inside of your walls.)
- For a free-standing wall, add a wall type under Walls in the project
  settings and place it like a prop. Turn it with its Heading. To slant
  it, set **Lean** (degrees around its length: the top tips over) and
  **Tip** (degrees around its width: one end rises); it turns about the
  corner you placed it by. The side views show the slant.
- Doors and windows are openings: pick "Draw opening" (O) and drag along a
  wall. Select one to type its Width, Height and Bottom Z (raise the bottom
  for a window), or drag its ends and handles. A Depth deeper than the wall
  adds a frame that sticks out both sides, e.g. room for a garage door's
  roller.
- An opening is only a hole. To see through it in game, it needs a portal
  as well: select the opening and click "Add a portal over this opening".
  The two stay separate, so you can make the portal any size. A portal's
  "Fit to the opening here" snaps it back to the opening.
- If a portal sits right on an opening, click it again to switch between
  the two.
- View > "Lock the 3D view on the interior" keeps every room and portal
  outlined in the 3D view while you work.

Textures: the walls start as plain plaster. To change it, select a room
and click "..." next to Walls texture, Floor texture or Ceiling texture
(for the outside of the building: click empty space, then Outside
texture). Search for a texture file (try the shop's name, e.g. "247"),
click it to see its textures, pick one, and set how many metres it
covers before it repeats. The 3D view must be running the first time.
Your interior only names the game's texture, so nothing of the game's is
copied into your files. "Use MLO Studio plaster" puts the plaster back.

Part of a surface with its own texture (tiles on the lower half of a
wall, a different floor in one corner): use **Draw texture area (T)**.
Drag a rectangle in the top view; it's as high as the room you drew it
in. Then, on the right, tick what it **Paints** (walls, floors, ceilings,
the outside walls, the game's building: as many as you like), its **Texture**, and if you like its
**Bottom Z / Top Z**. Whatever it paints inside its box gets its
texture, so for tiles up to 1.2 m: draw it over the room, Paints: Walls,
Top Z 1.2 m above the floor. Select an area by clicking its dashed edge
(clicking inside it still picks the room), and move or resize it like a
room, in any view. Where areas overlap, the one drawn later wins.
Ticking **Game building** repaints whatever of the game's building (its
main model) is inside the box too: handy for patching a wall where you
cut or moved something.

### Cutting a door into the game's building

Often the interior sits inside one of the game's own buildings, and you
want a way in. MLO Studio can cut doorways and windows into it:

1. Start the 3D view and look at the building from outside.
2. Tools > "Add the game's building (select it in the 3D view)", then
   right-click the building's wall. Trees, signs or your own rooms in the
   way don't matter: MLO Studio takes the building behind them. It appears
   in tan in the views, under "Game buildings" in the Outline. It can't be
   moved. The first time, reading its files from your game takes a few
   seconds.
3. Draw an opening (O) on its wall, as for your own walls, and give it a
   Depth deep enough to go right through the building's wall (try 1.2 m).
   The 3D view shows the hole. (On a game building an opening never gets a
   door frame, however deep it is.)
4. Build the resource. It includes copies of the building's model and
   collision with the hole cut, under the game's own file names, so they
   replace the game's. Only files with a hole in them (or something moved
   or painted) are included.

### Moving part of the game's building

When a part of the building is in the wrong place (a back door lower than
the others, a frame you want wider), use **Move part of a building (M)**:

1. Drag a box in the top view round the part, e.g. the whole door and its
   frame. In a side view (or on the right), set **Bottom Z / Top Z** so
   the box holds what should move and nothing else (not the floor).
2. On the right, set **Move X / Y / Z** (metres; Z up). The box's label
   says how far it moves: "M1 up 0.13 m".

Whatever of the building's models and collision is inside the box moves
as one piece: the faces are cut at the box's edges, so the door keeps its
shape. Round the box, a band **Edge blend** wide (0.25 m, and always a bit
more than the move) stretches a little so the wall meets the moved part
with no gap; past the band nothing changes. Keep other things you don't
want touched out of that band too. The 3D view shows the result. Moves happen first, then openings cut and texture areas
paint, so draw those where things ended up. A move box that moves nothing
(all zeros) changes nothing.

The game's props (fences, bins, plants) are never cut: they're used all
over the map. Seen from far away the game shows a simpler model of the
building, which keeps its wall.

## Step 6 - Build the resource

Click Build resource (Ctrl+B) and pick a folder. You get:

```
my_shop/
  fxmanifest.lua
  stream/            your models, collisions, textures
  xml_source/        my_shop.ytyp.xml and my_shop_milo_.ymap.xml
  NEXT_STEPS.txt
```

## Step 7 - Convert the XML with CodeWalker

FiveM can only load the binary versions of .ytyp and .ymap.

If CodeWalker is on this PC, MLO Studio does steps 1-3 for you when it
builds. The message after the build says "already converted", and the files
are in stream/. If it can't find CodeWalker, use Tools > Set CodeWalker
folder... and pick the folder that has CodeWalker.exe in it. Then skip to
step 4.

To do it by hand:

1. Open CodeWalker > Tools > RPF Explorer.
2. Use Import XML and choose xml_source/my_shop.ytyp.xml. Save the result
   as stream/my_shop.ytyp.
3. Do the same for my_shop_milo_.ymap.xml, saving it as
   stream/my_shop_milo_.ymap.
4. Copy your shell's own archetype .ytyp into stream/ too. Add a line for it
   in fxmanifest.lua:

```
data_file 'DLC_ITYP_REQUEST' 'stream/my_shop_shell.ytyp'
```

5. Open the converted files in CodeWalker and look at them. Fly inside and
   check that the rooms and portals line up with your model.

Then run Tools > Check resource folder in MLO Studio on the resource.

## Step 8 - Test on your server

1. Copy the my_shop folder into your server's resources folder.
2. Add this line to server.cfg:

```
ensure my_shop
```

3. Start (or restart) the server, join, and teleport to your coordinates.
4. Walk in and out. Look through every doorway from both sides.

Change something? Edit in Blender or MLO Studio, rebuild, convert again, and
restart the resource (type "restart my_shop" in the server console). A full
client restart is sometimes needed for interior changes to show.

## Editing an interior that already exists

You can also open someone else's interior, or one of Rockstar's, and change it.
You can't do this with escrow-protected (encrypted) interiors, which CodeWalker
can't open.

What you edit is the interior's .ytyp file. It holds the rooms, portals and
props. The walls themselves are in .ydr model files, and MLO Studio doesn't
change those.

### A. Get the .ytyp as XML

For an interior from another creator (a resource on your server):

1. Make a backup copy of their whole resource folder first.
2. Open CodeWalker > Tools > RPF Explorer.
3. Use File > Open Folder... and pick their resource's stream folder.
4. Find the .ytyp file. Right-click it and choose Export XML...
   Save it somewhere easy to find, for example your Desktop.

For one of Rockstar's interiors:

1. Open CodeWalker > Tools > RPF Explorer. It shows the game's files.
2. Type part of the file name into the search box to find the .ytyp. Most of
   Rockstar's interior files start with v_int_.
3. Right-click the .ytyp, choose Export XML... and save it.

### B. Edit it in MLO Studio

1. Use File > Import MLO from CodeWalker and pick the .ytyp.xml you saved.
   If the file holds several interiors, choose one.
2. Read the list of warnings it shows. They tell you about things MLO Studio
   keeps but can't edit, such as tilted props or floor portals.
3. Make your changes. Names that look like hash_1A2B3C4D are normal. They are
   Rockstar names that CodeWalker couldn't turn back into words.
4. Build as usual (Step 6). If CodeWalker is set up (Step 7), the .ytyp in
   stream/ is already converted.

### C. Put it on your server

For another creator's interior, copy your new .ytyp from stream/ into their
resource's stream folder. It replaces the old file, which has the same name.
Restart their resource. If something goes wrong, put your backup back.

For a Rockstar interior, add your built resource to server.cfg like in
Step 8. It streams a file with the same name as Rockstar's, which should
replace it. This hasn't been tested in game yet, so check the interior
carefully.

Anything you don't touch is kept exactly as it was. MLO Studio only rewrites
what you change. A few things show as warnings rather than errors, because
they were already like that in the original file.

If the file holds several interiors and you want to edit a second one, import
it from the xml_source/ file your first build wrote. Importing it from the
original file would lose your first edit.

The build writes the .ytyp with its original file name, so it replaces the
original when your resource is loaded. It doesn't write a placement .ymap,
because the original one already places the interior.

### D. Change one location only (make a copy)

Rockstar often uses one interior in many places. For example, the same 24/7
store interior (v_shop_247) is used at 9 locations, so editing it changes all
of them. To change just one store, make a copy:

1. Import the interior's .ytyp as in A and B.
2. Find the placement file for your location. It's a .ymap whose name ends in
   _milo_ and contains the interior's name. In RPF Explorer, search for the
   interior name, for example v_shop_247. The Vinewood 24/7's file is
   hw1_02_interior_v_shop_247_milo_.ymap. Export it as XML.
3. In MLO Studio, use File > Make a copy for this location... and give the
   copy a new name, such as v_shop_247_vinewood. When it asks, import the
   placement .ymap.xml from step 2.
4. Edit the copy and build as usual.

The build writes two files:

- the copy's .ytyp, under its new name. Rockstar's original file isn't
  touched, so the other locations stay as they were;
- the placement .ymap, under the same name as the original placement file,
  so it replaces it. The only change is that it now places your copy.

Check in game that only your copy shows at that location. Rockstar sometimes
has more than one copy of a placement file (for example a hei_ version from
a DLC), and the other one would still place the original there. This hasn't
been tested in game yet.

## Troubleshooting

The interior is invisible, or rooms vanish when I look away
- A room has no portal, or a portal is missing on a doorway. Every room
  needs a path of portals that leads outside.
- A portal isn't exactly on the wall, so it detected the wrong rooms. Select
  it and check From/To room, or press "Auto-detect rooms from position".

Things flicker, or the lighting jumps as I walk around
- Two rooms overlap. Look for the overlap warning in Problems.
- A portal is facing the wrong way. Select it and tick "Flip facing", then
  rebuild and test again.

I fall through the floor
- There's no collision. Make sure the .ybn is in stream/ and has the same
  name as the model. Check that the collision covers the floor.

It's too dark, too bright or foggy inside
- Change the room's timecycle and try a few. Check that every room has
  one.

An entity (prop) doesn't show up
- It's outside every room (Problems warns about this). Check its X/Y
  and especially its Z: it must be between the room's floor and ceiling.
- The model name is wrong, or the model's .ydr and archetype .ytyp aren't
  streamed.
- It's in an entity set that's switched off.

The resource won't start, or FiveM says it couldn't find files
- The XML wasn't converted yet. Tools > Check resource folder will
  say so.
- File names have capitals or spaces. Use lowercase_with_underscores.

Textures are missing or blurry, or there are "oversized asset" warnings
- Textures are too big. Shrink them to 2048px or smaller and use DXT
  compression.

## A note on accuracy

MLO Studio writes the standard CodeWalker XML layout, but some details are
tricky even for experienced creators. Rotation conventions (heading,
quaternion direction), portal facing and the meaning of portal and room flag
bits are among them. Leave flags at 0 unless you know what you need. Always
open the result in CodeWalker and check it there before you rely on it. If
something looks rotated or mirrored, fix it in CodeWalker or adjust the
heading here.

## Words you'll see

archetype - a model definition (name, size, textures). Placed copies are
entities.
ydr / ybn / ytd - model / collision / texture dictionary files.
ytyp - archetype definitions, including the MLO itself.
ymap - placements of things in the world.
LOD distance - how far away something is still drawn.
stream folder - files FiveM sends to players' games.

Good luck, and have fun building!
