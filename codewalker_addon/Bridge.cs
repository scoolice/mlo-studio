// Receives commands from MLO Studio and applies them to CodeWalker.
//
// Commands are single lines of tab-separated fields, arriving on the named
// pipe \\.\pipe\MloStudio.CodeWalker (or from the command line at start-up):
//
//   view <tab> cx <tab> cy <tab> cz <tab> ex <tab> ey <tab> ez <tab> file1 <tab> file2 ...
//       Load binary files (.ytd/.ydr/.ybn/.ytyp/.ymap, already in load order)
//       into a CodeWalker project, replacing the last ones MLO Studio sent.
//       For a new interior (different file names) also frame it: the camera
//       orbits the world point (cx, cy, cz), with (ex, ey, ez) its half-size.
//   probe <tab> name
//       Diagnostics: log the loaded interiors and where props named like
//       `name` ended up.
//   goto <tab> x <tab> y <tab> z
//   frame <tab> cx <tab> cy <tab> cz <tab> ex <tab> ey <tab> ez
//       Point the camera at the world box (centre, half-size), as view does.
//   select <tab> room|portal|entity|none <tab> number
//       Select that item of the loaded interior in CodeWalker (its position
//       in the .ytyp; room 0 is limbo), which draws rooms' and portals' boxes.
//   say <tab> text
//       Show a note from MLO Studio over the 3D view for a few seconds.
//   embed <tab> hwnd
//       Show CodeWalker inside that window (MLO Studio's 3D pane).
//   tools <tab> hwnd
//       Show CodeWalker's tools panel inside that window (MLO Studio's sidebar).
//   watch <tab> file
//       From now on, when the user selects something in the 3D view, write
//       what it is to `file`: "entity <tab> n" (its place in the .ytyp's
//       entities), "room <tab> n" (room 0 is limbo) or "none". Selecting the
//       whole interior isn't reported: it keeps it selected (select commands
//       are ignored) until the user selects something else.
//   roomboxes <tab> 1|0
//       Outline rooms with their own boxes (1: MLO Studio's own interiors,
//       whose boxes are what the user drew) or with CodeWalker's boxes worked
//       out from their props (0: imported ones, whose stored boxes are often
//       wrong). Either way an empty room gets its own box, not none.
//   lock <tab> 1|0
//       Keep the whole interior selected (all rooms and portals outlined),
//       ignoring select commands and right-clicks, or stop.
//   pick <tab> file
//       Wait for a click in the 3D view, then write the world point under it
//       (the ground or a building) to `file` as "x y z". Without a file,
//       stop waiting.
//   ytds <tab> file
//       Write the game's texture dictionaries to `file`, one per line:
//       "name <tab> path in the game's archives" (name without .ytd).
//   textures <tab> txd <tab> folder
//       Write a small preview (.png) of each texture in that dictionary to
//       `folder`, then index.txt there, a line per texture: "name <tab>
//       width <tab> height <tab> preview file". index.txt comes last, so
//       once it's there the previews are done.
//   pickbuilding <tab> file
//       Wait for the user to right-click a building of the game's map (this
//       turns on CodeWalker's mouse select, in Entity mode). Whatever is
//       selected, the building is the smallest building-sized map model the
//       pointer's ray goes through (BuildingAround), so a tree, a prop or a
//       room of the interior in the way doesn't matter. Then write it to
//       `file`, a line each (fields tab-separated):
//         model, archetype, model file, placement file, position x y z,
//           orientation x y z w, scale x y z, box min x y z, box max x y z
//         the same as "part" for each model on it (e.g. its lit windows or
//           grime layer: entities of the same placement file inside its box;
//           never props, which the game uses all over the map)
//         collision, file (each collision file next to its model that
//           overlaps it)
//       Files are paths in the game's archives; positions, orientations and
//       boxes in world space, except the boxes (the model's own). Instead,
//       "unsupported <tab> reason" for something MLO Studio can't edit.
//       Without a file, stop waiting.
//   quit
//       Close CodeWalker without asking to save what MLO Studio loaded.
//
// quit runs straight away, embed and tools once CodeWalker's renderer is set
// up; the others wait until CodeWalker has finished loading the game files.

using System;
using System.Collections.Concurrent;
using System.Globalization;
using System.IO;
using System.IO.Pipes;
using System.Linq;
using System.Reflection;
using System.Text;
using System.Threading;
using System.Windows.Forms;
using CW = global::CodeWalker;

namespace MloStudio.CodeWalker
{
    // No CodeWalker types in here: Main uses it before CodeWalker is loaded.
    static class Pipe
    {
        public const string Name = "MloStudio.CodeWalker";

        // Sends a command to an add-on that is already running. False if none is.
        public static bool TrySend(string command)
        {
            try
            {
                using (var c = new NamedPipeClientStream(".", Name, PipeDirection.Out))
                {
                    c.Connect(300);
                    var b = Encoding.UTF8.GetBytes(command + "\n");
                    c.Write(b, 0, b.Length);
                    c.Flush();
                    return true;
                }
            }
            catch (Exception) { return false; }
        }
    }

    sealed class Bridge
    {
        readonly CW.WorldForm wf;
        readonly ConcurrentQueue<string> queue = new ConcurrentQueue<string>();
        readonly System.Windows.Forms.Timer timer = new System.Windows.Forms.Timer { Interval = 100 };
        readonly System.Collections.Generic.List<string> waiting = new System.Collections.Generic.List<string>();  // UI thread only
        volatile Embed embed;  // set while shown inside MLO Studio (read by FullSpeed's thread)
        Embed toolsEmbed;      // CodeWalker's tools panel, in MLO Studio's sidebar
        Panel toolsScroll, toolsPanel;  // the box it sits in there, and the panel
        VScrollBar toolsBar;            // the box's own scrollbar (see DockTools)
        CW.Project.ProjectFile ourProject;  // the project this add-on created
        SharpDX.Vector3? framePos, frameSize;
        string lastViewed;  // file names of the last view, to tell updates from a new interior
        int frameChecks;
        string selectReply;  // where to report the user's selections (watch command)
        string selectKnown;  // the selection MLO Studio already knows about
        bool userInterior;   // the user selected the whole interior in CodeWalker: keep it
        bool ownRoomBoxes;   // roomboxes command
        string pickReply;   // where to write the next clicked point (pick command)
        System.Drawing.Point pickDown;
        SharpDX.Ray? pickRay;  // the clicked ray, while its collision is still loading
        DateTime pickClicked;
        string buildingReply;  // where to write the next selected building (pickbuilding)
        CW.GameFiles.YmapEntityDef buildingKnown;  // the selection when it started

        public Bridge(CW.WorldForm wf)
        {
            this.wf = wf;
            timer.Tick += (s, e) => Pump();
            wf.Shown += (s, e) => timer.Start();
            wf.MouseDown += (s, e) => pickDown = e.Location;
            wf.MouseUp += (s, e) => Picked(e);
            FullSpeed.Start(wf, () => embed != null);
            new Thread(ListenLoop) { IsBackground = true, Name = "MLO Studio pipe" }.Start();
        }

        public void Enqueue(string commands)
        {
            foreach (var line in commands.Split('\n'))
                if (line.Length > 0) queue.Enqueue(line);
        }

        void ListenLoop()
        {
            while (true)
            {
                try
                {
                    using (var server = new NamedPipeServerStream(Pipe.Name, PipeDirection.In, 1))
                    {
                        server.WaitForConnection();
                        using (var r = new StreamReader(server, Encoding.UTF8))
                        {
                            string line;
                            while ((line = r.ReadLine()) != null)
                                if (line.Length > 0) queue.Enqueue(line);
                        }
                    }
                }
                catch (Exception ex)
                {
                    Program.Log("pipe: " + ex.Message);
                    Thread.Sleep(1000);
                }
            }
        }

        // Runs on the UI thread.
        void Pump()
        {
            embed?.Fit();
            toolsEmbed?.Fit();
            FitToolsPanel();
            PickTick();
            ReportSelection();
            ReportBuilding();
            ApplyRoomBoxes();  // CodeWalker may work its boxes out again later
            while (queue.TryDequeue(out var c)) waiting.Add(c);
            var cache = wf.GameFileCache;
            bool loaded = cache != null && cache.IsInited;  // false while the world loads
            if (loaded) KeepFraming();
            // Keep the order, except that embed and quit don't wait for the
            // world (embed only for the renderer, see RendererReady).
            foreach (var cmd in waiting.ToArray())
            {
                var name = cmd.Split('\t')[0];
                bool ready = name == "quit" || (name == "embed" || name == "tools" ? RendererReady() : loaded);
                if (!ready) continue;
                waiting.Remove(cmd);
                try { Apply(cmd); }
                catch (Exception ex)
                {
                    Program.Log($"command failed: {cmd}\n{ex}");
                    MessageBox.Show(wf, "MLO Studio couldn't show this in CodeWalker:\n\n" + ex.Message, "MLO Studio");
                }
                if (wf.IsDisposed) return;  // quit
            }
        }

        // Resizing CodeWalker before its renderer has its shaders crashes it
        // (NullReferenceException in Renderer.BuffersResized), and embedding
        // resizes it. If this CodeWalker version names things differently,
        // fall back to waiting for the world.
        bool RendererReady()
        {
            const BindingFlags all = BindingFlags.Public | BindingFlags.NonPublic | BindingFlags.Instance;
            var rf = typeof(CW.WorldForm).GetField("Renderer", all);
            var sf = rf?.FieldType.GetField("shaders", all);
            if (sf == null)
            {
                var cache = wf.GameFileCache;
                return cache != null && cache.IsInited;
            }
            var r = rf.GetValue(wf);
            return r != null && sf.GetValue(r) != null;
        }

        static float F(string s) => float.Parse(s, CultureInfo.InvariantCulture);

        void Apply(string cmd)
        {
            var f = cmd.Split('\t');
            switch (f[0])
            {
                case "goto":
                    Frame(new SharpDX.Vector3(F(f[1]), F(f[2]), F(f[3])), null);
                    break;
                case "frame":  // like view's framing, on its own (MLO Studio's Fit view)
                    Frame(new SharpDX.Vector3(F(f[1]), F(f[2]), F(f[3])),
                          new SharpDX.Vector3(F(f[4]), F(f[5]), F(f[6])));
                    break;
                case "view":
                    var center = new SharpDX.Vector3(F(f[1]), F(f[2]), F(f[3]));
                    var size = new SharpDX.Vector3(F(f[4]), F(f[5]), F(f[6]));
                    var files = f.Skip(7).Where(x => x.Length > 0).ToArray();
                    Program.Log($"view {center} files: {string.Join(", ", files)}");
                    LoadFiles(files);
                    ApplyRoomBoxes();
                    // Frame only a new interior: on an update, leave the
                    // camera where the user flew it.
                    var key = string.Join("|", files.Select(x => Path.GetFileName(x).ToLowerInvariant()));
                    if (key != lastViewed) Frame(center, size);
                    lastViewed = key;
                    if (locked) ApplyLock();  // the reloaded interior is a new object
                    else if (userInterior && OurInterior() is CW.GameFiles.YmapEntityDef again)
                        wf.SelectObject(again, null, false);  // still the one the user chose
                    selectKnown = SelectionKey();  // reloading isn't the user selecting
                    wf.ShowSubtitle("Showing " + string.Join(", ", files.Select(Path.GetFileName)), 4f);
                    break;
                case "probe":  // diagnostics: log where CodeWalker put props named like f[1]
                    Probe(f.Length > 1 ? f[1] : "");
                    break;
                case "say":  // a note from MLO Studio, shown over the 3D view
                    wf.ShowSubtitle(f.Length > 1 ? f[1] : "", 12f);
                    break;
                case "embed":
                    Program.Log($"before embedding, WinForms says visible={wf.Visible}");
                    embed = Embed.Into(wf, new IntPtr(long.Parse(f[1], CultureInfo.InvariantCulture)));
                    MarkVisible();
                    Program.Log("shown inside MLO Studio, window " + f[1]);
                    break;
                case "select":
                    SelectInWorld(f.Length > 1 ? f[1] : "none",
                                  f.Length > 2 ? int.Parse(f[2], CultureInfo.InvariantCulture) : -1);
                    break;
                case "tools":
                    DockTools(new IntPtr(long.Parse(f[1], CultureInfo.InvariantCulture)));
                    break;
                case "lock":
                    locked = f.Length > 1 && f[1] == "1";
                    ApplyLock();
                    selectKnown = SelectionKey();
                    break;
                case "roomboxes":
                    ownRoomBoxes = f.Length > 1 && f[1] == "1";
                    ApplyRoomBoxes();
                    break;
                case "watch":
                    selectReply = f.Length > 1 && f[1].Length > 0 ? f[1] : null;
                    selectKnown = SelectionKey();
                    break;
                case "pick":
                    pickReply = f.Length > 1 && f[1].Length > 0 ? f[1] : null;
                    pickRay = null;
                    wf.ShowSubtitle(pickReply != null
                        ? "Click the spot for your interior (on the ground or a building)." : "", 30f);
                    break;
                case "pickbuilding":
                    buildingReply = f.Length > 1 && f[1].Length > 0 ? f[1] : null;
                    buildingKnown = wf.CurrentMapSelection.EntityDef;
                    if (buildingReply != null) EntityMouseSelect();
                    wf.ShowSubtitle(buildingReply != null
                        ? "Select the building for MLO Studio: right-click it." : "", 30f);
                    break;
                case "ytds":
                    WriteYtds(f[1]);
                    break;
                case "textures":
                    WriteTextures(f[1], f[2]);
                    break;
                case "props":  // every archetype the game defines (MLO Studio's prop browser)
                    WriteProps(f[1]);
                    break;
                case "propmesh":  // one's most detailed model, for its preview
                    WritePropMesh(f[1], f[2]);
                    break;
                case "quit":
                    // CodeWalker asks "Are you sure you want to quit?" while any
                    // project is open. Ours is only MLO Studio's copy, so close it
                    // quietly first; a project the user opened still asks.
                    if (ourProject != null && WfField(wf, "ProjectForm") is CW.Project.ProjectForm pf
                        && ReferenceEquals(pf.CurrentProjectFile, ourProject))
                    {
                        MarkSaved(ourProject);
                        pf.CloseProject();
                    }
                    timer.Stop();
                    wf.Close();
                    break;
                default:
                    Program.Log("unknown command: " + cmd);
                    break;
            }
        }

        // A plain left-click while MLO Studio waits for a pick: the point
        // under the pointer, found the way CodeWalker's Ctrl+click finds it
        // (its collision meshes). A drag is looking around, not a pick.
        // Collision meshes only load once something asks for them, and the
        // first ask just starts loading. So PickTick asks every tick while
        // MLO Studio waits (as Ctrl+hover does every frame), and a click
        // keeps its own ray and tries it again for a few seconds.
        void Picked(MouseEventArgs e)
        {
            if (pickReply == null || e.Button != MouseButtons.Left) return;
            if (Math.Abs(e.X - pickDown.X) > 3 || Math.Abs(e.Y - pickDown.Y) > 3) return;
            var cam = WfField(wf, "camera") as CW.World.Camera;
            if (cam == null) { Program.Log("pick: CodeWalker's camera not found"); return; }
            pickRay = new SharpDX.Ray(cam.MouseRay.Position + cam.Position, cam.MouseRay.Direction);
            pickClicked = DateTime.UtcNow;
            PickTick();
        }

        const double PickWaitSeconds = 3;

        void PickTick()
        {
            if (pickReply == null) return;
            CW.World.SpaceRayIntersectResult hit;
            var renderer = WfField(wf, "Renderer") as CW.Rendering.Renderer;
            object sync = renderer?.RenderSyncRoot;
            if (sync == null || !Monitor.TryEnter(sync, 20)) return;  // the next tick tries again
            try
            {
                hit = pickRay is SharpDX.Ray ray ? wf.Raycast(ray) : wf.GetSpaceMouseRay();
            }
            finally { Monitor.Exit(sync); }
            if (pickRay == null) return;  // only keeping the collisions under the pointer loaded
            if (!hit.Hit)
            {
                if ((DateTime.UtcNow - pickClicked).TotalSeconds < PickWaitSeconds) return;
                var space = WfField(wf, "space") as CW.World.Space;
                Program.Log($"pick: no hit for {pickRay}; space inited={space?.Inited}, " +
                            $"bounds={(space?.BoundsStore != null)}");
                pickRay = null;
                wf.ShowSubtitle("Nothing solid there. Click the ground or a building.", 8f);
                return;
            }
            pickRay = null;
            var p = hit.Position;
            string F3(float v) => v.ToString("0.###", CultureInfo.InvariantCulture);
            try
            {
                // Written whole, then renamed: MLO Studio never reads half a file.
                var tmp = pickReply + ".tmp";
                File.WriteAllText(tmp, $"{F3(p.X)} {F3(p.Y)} {F3(p.Z)}");
                if (File.Exists(pickReply)) File.Delete(pickReply);
                File.Move(tmp, pickReply);
                Program.Log($"picked {p}");
                wf.ShowSubtitle($"Sent to MLO Studio: {F3(p.X)}, {F3(p.Y)}, {F3(p.Z)}", 6f);
            }
            catch (Exception ex)
            {
                Program.Log("pick: " + ex.Message);
            }
            pickReply = null;
        }

        // Selects in CodeWalker what is selected in MLO Studio, so it's
        // highlighted in 3D. Rooms and portals are otherwise invisible:
        // selected, CodeWalker draws their box where the interior is placed.
        // Numbers are positions in the .ytyp (room 0 is limbo).
        void SelectInWorld(string kind, int i)
        {
            // The interior stays selected: by the lock, or because the user
            // selected it here, to see its rooms and portals while editing.
            if (locked || userInterior) return;
            try { SelectFromStudio(kind, i); }
            finally { selectKnown = SelectionKey(); }  // MLO Studio chose it: don't report it back
        }

        // What is selected in CodeWalker, in MLO Studio's terms: an entity or
        // room of the interior it sent (its place in the .ytyp), or "none".
        string SelectionKey()
        {
            var ms = wf.CurrentMapSelection;
            var interior = OurInterior();
            if (interior == null) return "none";
            var e = ms.EntityDef;
            if (e == interior) return "interior";
            if (e != null && e.MloParent == interior && interior.MloInstance?.Entities != null)
            {
                int i = Array.IndexOf(interior.MloInstance.Entities, e);
                if (i >= 0) return "entity\t" + i;
            }
            if (ms.MloRoomDef != null && ms.MloEntityDef == interior && interior.MloInstance?.MloArch?.rooms != null)
            {
                int i = Array.IndexOf(interior.MloInstance.MloArch.rooms, ms.MloRoomDef);
                if (i >= 0) return "room\t" + i;
            }
            return "none";
        }

        // When the user selects something in the 3D view, tells MLO Studio
        // (watch command): written whole, then renamed, like pick.
        void ReportSelection()
        {
            var key = SelectionKey();
            if (key == selectKnown) return;
            selectKnown = key;
            // Choosing the whole interior keeps it selected while MLO Studio is
            // used (SelectInWorld); choosing anything else ends that.
            userInterior = key == "interior";
            if (userInterior || selectReply == null) return;  // nothing for MLO Studio to select
            try
            {
                WriteWhole(selectReply, key);
            }
            catch (Exception ex)
            {
                Program.Log("watch: " + ex.Message);
            }
        }

        // pickbuilding: once the user selects a plain map model (not an
        // interior or anything in one), describes it for MLO Studio.
        void ReportBuilding()
        {
            if (buildingReply == null) return;
            var e = wf.CurrentMapSelection.EntityDef;
            if (e == null || e == buildingKnown) return;
            buildingKnown = e;
            e = BuildingAround(e);
            if (e == null) return;  // not a building: keep waiting
            var reply = buildingReply;
            buildingReply = null;
            string text;
            try { text = DescribeBuilding(e); }
            catch (Exception ex)
            {
                Program.Log("pickbuilding: " + ex);
                text = "unsupported\tCodeWalker couldn't read it: " + ex.Message;
            }
            try
            {
                WriteWhole(reply, text);
                wf.ShowSubtitle(text.StartsWith("unsupported") ? text.Split('\t')[1]
                                : "Sent to MLO Studio: " + e.Archetype.Name, 8f);
            }
            catch (Exception ex) { Program.Log("pickbuilding: " + ex.Message); }
        }

        // CodeWalker selects whatever box the pointer meets first: often a
        // tree, a weed or a prop in front of the building, or a room of the
        // interior inside it. So the building is the smallest building-sized
        // full-detail map model whose box the pointer's ray goes through.
        // (Not the biggest: roads' boxes are huge.)
        const float BuildingSize = 100f;  // m³: bigger than props, smaller than any house

        CW.GameFiles.YmapEntityDef BuildingAround(CW.GameFiles.YmapEntityDef picked)
        {
            CW.GameFiles.YmapEntityDef best = null;
            var cam = WfField(wf, "camera") as CW.World.Camera;
            var ymaps = (WfField(wf, "Renderer") as CW.Rendering.Renderer)?.VisibleYmaps;
            if (cam != null)
            {
                var ray = new SharpDX.Ray(cam.MouseRay.Position + cam.Position, cam.MouseRay.Direction);
                foreach (var y in ymaps?.ToArray() ?? new CW.GameFiles.YmapFile[0])
                    foreach (var o in y?.AllEntities ?? new CW.GameFiles.YmapEntityDef[0])
                    {
                        if (o == null || Volume(o) < BuildingSize || (best != null && Volume(o) >= Volume(best)))
                            continue;
                        var box = new SharpDX.BoundingBox(o.BBMin, o.BBMax);
                        if ((box.Contains(ray.Position) != SharpDX.ContainmentType.Disjoint ||
                             ray.Intersects(ref box)) && IsBuilding(o)) best = o;
                    }
            }
            if (best == null && IsBuilding(picked) && Volume(picked) >= BuildingSize) best = picked;
            if (best != null)
            {
                best = Host(best);
                if (best != picked)
                    Program.Log($"pickbuilding: {picked.Archetype?.Name} selected, {best.Archetype.Name} is behind it");
                return best;
            }
            if (!picked.IsMlo && picked.MloParent == null && picked.Archetype != null &&
                wf.GameFileCache.GetYdrEntry(picked.Archetype.Hash) == null)
                return picked;  // DescribeBuilding says why it can't be used
            wf.ShowSubtitle($"{picked.Archetype?.Name} isn't a building: right-click the building's wall " +
                            "(Tools in MLO Studio cancels).", 30f);
            return null;
        }

        // A model on a building (its lit windows, its grime) comes in the same
        // map file as the building, inside its box: the building is the host.
        CW.GameFiles.YmapEntityDef Host(CW.GameFiles.YmapEntityDef e)
        {
            var grow = new SharpDX.Vector3(1, 1, 1);
            var host = e;
            foreach (var o in e.Ymap?.AllEntities ?? new CW.GameFiles.YmapEntityDef[0])
                if (o != null && Volume(o) > Volume(host) && Volume(o) < 20 * Volume(e) &&
                    Inside(e, o.BBMin - grow, o.BBMax + grow) && IsBuilding(o)) host = o;
            return host;
        }

        // A full-detail map model that is one .ydr (what MLO Studio can cut).
        bool Usable(CW.GameFiles.YmapEntityDef o)
        {
            if (o.IsMlo || o.MloParent != null || o.Archetype == null) return false;
            var lod = o._CEntityDef.lodLevel;
            if (lod != CW.GameFiles.rage__eLodType.LODTYPES_DEPTH_HD &&
                lod != CW.GameFiles.rage__eLodType.LODTYPES_DEPTH_ORPHANHD) return false;
            return wf.GameFileCache.GetYdrEntry(o.Archetype.Hash) != null;
        }

        // Props and plants (trees, weeds, bins) are kept under levels\gta5\props;
        // buildings are in the map's own area folders.
        bool IsBuilding(CW.GameFiles.YmapEntityDef o) =>
            Usable(o) && wf.GameFileCache.GetYdrEntry(o.Archetype.Hash).Path.IndexOf(
                "\\props\\", StringComparison.OrdinalIgnoreCase) < 0;

        static float Volume(CW.GameFiles.YmapEntityDef o)
        {
            var d = o.BBMax - o.BBMin;
            return d.X * d.Y * d.Z;
        }

        // Right-click selects only with CodeWalker's "mouse select" on, and
        // picks whole map models only in its Entity selection mode.
        void EntityMouseSelect()
        {
            const BindingFlags all = BindingFlags.Public | BindingFlags.NonPublic | BindingFlags.Instance;
            if (WfField(wf, "MouseSelectCheckBox") is CheckBox cb) cb.Checked = true;
            else typeof(CW.WorldForm).GetMethod("SetMouseSelect", all)?.Invoke(wf, new object[] { true });
            if (WfField(wf, "SelectionModeComboBox") is ComboBox mode)
            {
                int i = mode.FindStringExact("Entity");
                if (i >= 0 && mode.SelectedIndex != i) mode.SelectedIndex = i;
            }
            else typeof(CW.WorldForm).GetMethod("SetSelectionMode", all)?.Invoke(wf, new object[] { "Entity" });
        }

        static string Fs(params float[] v) =>
            string.Join(" ", v.Select(x => x.ToString("R", CultureInfo.InvariantCulture)));

        string ModelLine(string kind, CW.GameFiles.YmapEntityDef e, CW.GameFiles.RpfFileEntry ydr)
        {
            var a = e.Archetype;
            var p = e.Position; var q = e.Orientation; var s = e.Scale;
            return string.Join("\t", kind, a.Name, ydr.Path, e.Ymap?.RpfFileEntry?.Path ?? "",
                               Fs(p.X, p.Y, p.Z), Fs(q.X, q.Y, q.Z, q.W), Fs(s.X, s.Y, s.Z),
                               Fs(a.BBMin.X, a.BBMin.Y, a.BBMin.Z), Fs(a.BBMax.X, a.BBMax.Y, a.BBMax.Z));
        }

        static bool Inside(CW.GameFiles.YmapEntityDef o, SharpDX.Vector3 min, SharpDX.Vector3 max) =>
            o.BBMin.X >= min.X && o.BBMin.Y >= min.Y && o.BBMin.Z >= min.Z &&
            o.BBMax.X <= max.X && o.BBMax.Y <= max.Y && o.BBMax.Z <= max.Z;

        string DescribeBuilding(CW.GameFiles.YmapEntityDef e)
        {
            var cache = wf.GameFileCache;
            var ydr = cache.GetYdrEntry(e.Archetype.Hash);
            if (ydr == null)
                return "unsupported\t" + e.Archetype.Name + " isn't a single model (.ydr) file, " +
                       "so MLO Studio can't cut it yet.";
            var lines = new System.Collections.Generic.List<string> { ModelLine("model", e, ydr) };
            var grow = new SharpDX.Vector3(1, 1, 1);
            foreach (var o in e.Ymap?.AllEntities ?? new CW.GameFiles.YmapEntityDef[0])
            {
                // Shared props (fences, bins) are used all over the map: never parts.
                if (o == null || o == e || !IsBuilding(o)) continue;
                if (!Inside(o, e.BBMin - grow, e.BBMax + grow)) continue;
                var oy = cache.GetYdrEntry(o.Archetype.Hash);
                if (oy != null) lines.Add(ModelLine("part", o, oy));
            }
            foreach (var f in ydr.Parent?.Files ?? new System.Collections.Generic.List<CW.GameFiles.RpfFileEntry>())
            {
                if (!f.NameLower.EndsWith(".ybn")) continue;
                var ybn = cache.RpfMan.GetFile<CW.GameFiles.YbnFile>(f);
                var b = ybn?.Bounds;
                if (b == null) continue;
                if (b.BoxMax.X < e.BBMin.X || b.BoxMin.X > e.BBMax.X || b.BoxMax.Y < e.BBMin.Y ||
                    b.BoxMin.Y > e.BBMax.Y || b.BoxMax.Z < e.BBMin.Z || b.BoxMin.Z > e.BBMax.Z) continue;
                lines.Add("collision\t" + f.Path);
            }
            Program.Log("pickbuilding:\n" + string.Join("\n", lines));
            return string.Join("\n", lines) + "\n";
        }

        // Written to a temporary file, then renamed: MLO Studio never reads half.
        static void WriteWhole(string file, string text)
        {
            Directory.CreateDirectory(Path.GetDirectoryName(file));
            var tmp = file + ".tmp";
            File.WriteAllText(tmp, text);
            if (File.Exists(file)) File.Delete(file);
            File.Move(tmp, file);
        }

        // For MLO Studio's texture picker.
        void WriteYtds(string file)
        {
            var sb = new StringBuilder();
            foreach (var e in wf.GameFileCache.YtdDict.Values)
                sb.Append(Path.GetFileNameWithoutExtension(e.Name)).Append('\t').Append(e.Path).Append('\n');
            WriteWhole(file, sb.ToString());
        }

        // name, its .ytyp, its box (min x y z, max x y z), and "time" for those
        // shown at some hours only. MLO archetypes (whole interiors) left out.
        void WriteProps(string file)
        {
            var dict = typeof(CW.GameFiles.GameFileCache)
                .GetField("archetypeDict", BindingFlags.NonPublic | BindingFlags.Instance)
                ?.GetValue(wf.GameFileCache) as System.Collections.Generic.Dictionary<uint, CW.GameFiles.Archetype>;
            var sb = new StringBuilder();
            var ci = CultureInfo.InvariantCulture;
            foreach (var a in dict?.Values ?? Enumerable.Empty<CW.GameFiles.Archetype>())
            {
                if (a == null || a is CW.GameFiles.MloArchetype || string.IsNullOrEmpty(a.Name)) continue;
                var where = a.Ytyp?.RpfFileEntry?.Path ?? a.Ytyp?.FilePath ?? "";
                sb.Append(a.Name).Append('\t').Append(where).Append('\t')
                  .Append(string.Format(ci, "{0:0.###} {1:0.###} {2:0.###}\t{3:0.###} {4:0.###} {5:0.###}",
                          a.BBMin.X, a.BBMin.Y, a.BBMin.Z, a.BBMax.X, a.BBMax.Y, a.BBMax.Z))
                  .Append('\t').Append(a is CW.GameFiles.TimeArchetype ? "time" : "")
                  .Append('\n');
            }
            WriteWhole(file, sb.ToString());
        }

        const int MeshLimit = 30000;  // triangles: enough for a preview

        // "v x y z" corners and "f a b c" triangles of the archetype's most
        // detailed model. Nothing written while CodeWalker is still loading it:
        // MLO Studio asks again.
        void WritePropMesh(string name, string file)
        {
            var cache = wf.GameFileCache;
            var arch = cache.GetArchetype(CW.GameFiles.JenkHash.GenHash(name.ToLowerInvariant()));
            if (arch == null)
            {
                WriteWhole(file, "missing\n");
                return;
            }
            var drawable = cache.TryGetDrawable(arch);
            if (drawable == null) return;  // loading
            var models = drawable.DrawableModels?.High ?? drawable.AllModels;
            var sb = new StringBuilder();
            var ci = CultureInfo.InvariantCulture;
            int baseIndex = 0, tris = 0;
            foreach (var model in models ?? new CW.GameFiles.DrawableModel[0])
            {
                foreach (var g in model?.Geometries ?? new CW.GameFiles.DrawableGeometry[0])
                {
                    var vd = g?.VertexData;
                    var idx = g?.IndexBuffer?.Indices;
                    if (vd?.VertexBytes == null || idx == null || vd.VertexStride < 12) continue;
                    for (int i = 0; i < vd.VertexCount; i++)
                    {
                        int o = i * vd.VertexStride;
                        sb.Append(string.Format(ci, "v {0:0.####} {1:0.####} {2:0.####}\n",
                            BitConverter.ToSingle(vd.VertexBytes, o), BitConverter.ToSingle(vd.VertexBytes, o + 4),
                            BitConverter.ToSingle(vd.VertexBytes, o + 8)));
                    }
                    for (int t = 0; t + 2 < idx.Length && tris < MeshLimit; t += 3, tris++)
                        sb.Append("f ").Append(baseIndex + idx[t]).Append(' ').Append(baseIndex + idx[t + 1])
                          .Append(' ').Append(baseIndex + idx[t + 2]).Append('\n');
                    baseIndex += vd.VertexCount;
                }
            }
            WriteWhole(file, sb.ToString());
        }

        const int PreviewSize = 96;

        void WriteTextures(string txd, string folder)
        {
            var cache = wf.GameFileCache;
            var entry = cache.GetYtdEntry(CW.GameFiles.JenkHash.GenHash(txd.ToLowerInvariant()));
            var ytd = entry != null ? cache.RpfMan.GetFile<CW.GameFiles.YtdFile>(entry) : null;
            var sb = new StringBuilder();
            Directory.CreateDirectory(folder);
            int n = 0;
            foreach (var tex in ytd?.TextureDict?.Textures?.data_items ?? new CW.GameFiles.Texture[0])
            {
                if (tex?.Name == null) continue;
                var png = $"{n++}.png";  // texture names needn't be valid file names
                try
                {
                    SavePreview(tex, Path.Combine(folder, png));
                }
                catch (Exception ex)
                {
                    Program.Log($"preview of {txd}/{tex.Name}: {ex.Message}");
                    png = "";
                }
                sb.Append($"{tex.Name}\t{tex.Width}\t{tex.Height}\t{png}\n");
            }
            WriteWhole(Path.Combine(folder, "index.txt"), sb.ToString());
        }

        // The texture at most PreviewSize across, from its smallest mip that's
        // still bigger. Alpha left out: in GTA it's often not see-through-ness.
        static void SavePreview(CW.GameFiles.Texture tex, string path)
        {
            int mip = 0;
            while (mip < tex.Levels - 1 && Math.Max(tex.Width >> (mip + 1), tex.Height >> (mip + 1)) >= PreviewSize) mip++;
            int w = Math.Max(1, tex.Width >> mip), h = Math.Max(1, tex.Height >> mip);
            var px = CW.Utils.DDSIO.GetPixels(tex, mip);
            var fmt = System.Drawing.Imaging.PixelFormat.Format32bppRgb;
            using (var full = new System.Drawing.Bitmap(w, h, fmt))
            {
                var data = full.LockBits(new System.Drawing.Rectangle(0, 0, w, h),
                                         System.Drawing.Imaging.ImageLockMode.WriteOnly, fmt);
                System.Runtime.InteropServices.Marshal.Copy(px, 0, data.Scan0, Math.Min(px.Length, data.Stride * h));
                full.UnlockBits(data);
                float s = Math.Min(1f, PreviewSize / (float)Math.Max(w, h));
                int tw = Math.Max(1, (int)Math.Round(w * s)), th = Math.Max(1, (int)Math.Round(h * s));
                using (var thumb = new System.Drawing.Bitmap(tw, th, fmt))
                using (var g = System.Drawing.Graphics.FromImage(thumb))
                {
                    g.InterpolationMode = System.Drawing.Drawing2D.InterpolationMode.HighQualityBicubic;
                    g.DrawImage(full, 0, 0, tw, th);
                    thumb.Save(path, System.Drawing.Imaging.ImageFormat.Png);
                }
            }
        }

        void SelectFromStudio(string kind, int i)
        {
            var inst = OurInterior()?.MloInstance;
            var arch = inst?.MloArch;
            object obj = null, parent = null;
            switch (kind)
            {
                case "room": obj = At(arch?.rooms, i); parent = inst; break;
                case "portal": obj = At(arch?.portals, i); parent = inst; break;
                case "entity": obj = At(inst?.Entities, i); break;
            }
            if (obj == null && kind != "none")
                Program.Log($"select: no {kind} {i} in what's loaded");
            // Room and portal boxes sit on the walls, so the walls hide them.
            // CodeWalker's "Mlo Instance" mode draws boxes through walls:
            // use it while one is selected, then put the user's mode back.
            SetMode(kind == "room" || kind == "portal");
            if (obj is CW.GameFiles.MCMloRoomDef room)
            {
                // CodeWalker outlines a selected room with a box it works out
                // from the room's contents (BBMin_CW), which doesn't move
                // when the room does. Draw the room's own box instead.
                var ms = CW.MapSelection.FromProjectObject(wf, room, parent);
                ms.AABB = new SharpDX.BoundingBox(room.BBMin, room.BBMax);
                wf.SelectItem(ms, false, true, false);
            }
            else
                wf.SelectObject(obj, parent, false);
        }

        // CodeWalker outlines a selected interior's rooms with boxes it works
        // out from the props in each (BBMin_CW): a room without props gets no
        // box, so it isn't drawn at all. Give those, or with roomboxes 1 every
        // room, the room's own box from the .ytyp.
        void ApplyRoomBoxes()
        {
            var rooms = OurInterior()?.MloInstance?.MloArch?.rooms;
            if (rooms == null) return;
            for (int j = 1; j < rooms.Length; j++)  // 0 is limbo
            {
                var r = rooms[j];
                if (r == null) continue;
                var a = r.BBMin_CW; var b = r.BBMax_CW;
                bool none = a.X >= b.X || a.Y >= b.Y || a.Z >= b.Z;
                if (ownRoomBoxes || none)
                {
                    r.BBMin_CW = r._Data.bbMin;
                    r.BBMax_CW = r._Data.bbMax;
                }
            }
        }

        // The interior MLO Studio sent: the placement's entity with an MLO instance.
        CW.GameFiles.YmapEntityDef OurInterior()
        {
            foreach (var y in ourProject?.YmapFiles ?? new System.Collections.Generic.List<CW.GameFiles.YmapFile>())
                foreach (var e in y?.AllEntities ?? new CW.GameFiles.YmapEntityDef[0])
                    if (e?.MloInstance != null) return e;
            return null;
        }

        // The lock (MLO Studio's View > Lock the 3D view on the interior): the
        // whole interior stays selected in "Mlo Instance" mode, which draws
        // every room's and portal's box, and right-click selecting is off, so
        // the outlines stay while things are moved. Re-applied after each view.
        bool locked;
        bool? mouseSelectBefore;

        void ApplyLock()
        {
            var mouse = WfField(wf, "MouseSelectCheckBox") as CheckBox;
            if (locked)
            {
                SetMode(true);
                if (mouse != null)
                {
                    if (mouseSelectBefore == null) mouseSelectBefore = mouse.Checked;
                    mouse.Checked = false;
                }
                var interior = OurInterior();
                if (interior != null) wf.SelectObject(interior, null, false);
            }
            else
            {
                if (mouse != null && mouseSelectBefore != null) mouse.Checked = mouseSelectBefore.Value;
                mouseSelectBefore = null;
                SetMode(false);
                wf.SelectObject(null);
            }
        }

        const string MloMode = "Mlo Instance";
        string modeBefore;  // the user's selection mode, while we use MloMode

        void SetMode(bool mlo)
        {
            if (!(WfField(wf, "SelectionModeComboBox") is ComboBox box)) return;
            if (mlo && box.Text != MloMode)
            {
                modeBefore = box.Text;
                box.Text = MloMode;  // CodeWalker switches mode when this changes
            }
            else if (!mlo && modeBefore != null)
            {
                if (box.Text == MloMode) box.Text = modeBefore;
                modeBefore = null;
            }
        }

        static object At<T>(T[] items, int i) => items != null && i >= 0 && i < items.Length ? (object)items[i] : null;

        static object WfField(CW.WorldForm wf, string name) =>
            typeof(CW.WorldForm).GetField(name, BindingFlags.NonPublic | BindingFlags.Public | BindingFlags.Instance)?.GetValue(wf);

        // Moves CodeWalker's tools panel (the one behind its "<<" button)
        // into MLO Studio's sidebar.
        void DockTools(IntPtr host)
        {
            var panel = WfField(wf, "ToolsPanel") as Panel
                ?? throw new MissingFieldException("WorldForm.ToolsPanel not found in this CodeWalker version");
            // Its own show/hide/expand/drag controls make no sense in the sidebar.
            foreach (var name in new[] { "ToolsPanelHideButton", "ToolsPanelExpandButton", "ToolsDragPanel" })
                if (WfField(wf, name) is Control c) c.Visible = false;
            // Except that every click in the 3D view gives the show button the
            // keyboard focus (so no text box keeps it), and CodeWalker reads
            // WASD from whatever has the focus. Hidden, it can't take it, and
            // the keys went nowhere. So it stays "visible", out of sight.
            if (WfField(wf, "ToolsPanelShowButton") is Control show)
            {
                show.Visible = true;
                show.Bounds = new System.Drawing.Rectangle(-50, -50, 1, 1);
            }
            LogInput();
            panel.Anchor = AnchorStyles.Top | AnchorStyles.Left;  // don't follow CodeWalker's window around
            MarkVisible();
            panel.Visible = true;
            CreateAll(panel);
            Program.Log("tools panel: " + Describe(panel, 0));
            // The sidebar is usually shorter than the panel was designed for,
            // which cut off the bottom of each tab. It goes in a box with a
            // scrollbar instead, and FitToolsPanel keeps it at least its
            // designed height. Not WinForms' AutoScroll: that scrolls whatever
            // gets focus "into view" (clicking a tab jumped back to the top),
            // so here only the scrollbar and the wheel move it.
            toolsScroll = new Panel { Location = System.Drawing.Point.Empty };
            toolsBar = new VScrollBar { Dock = DockStyle.Right, SmallChange = 20 };
            toolsBar.ValueChanged += (s, e) => FitToolsPanel();
            wf.Controls.Add(toolsScroll);  // made like the panel was: a child of CodeWalker's window
            toolsScroll.BringToFront();
            toolsScroll.Controls.Add(toolsBar);
            toolsScroll.Controls.Add(panel);
            toolsPanel = panel;
            CreateAll(toolsScroll);
            Application.AddMessageFilter(new WheelScroll(this));
            toolsEmbed = Embed.Into(toolsScroll, host);
            FitToolsPanel();
            Program.Log("tools panel shown in MLO Studio's sidebar, window " + host);
        }

        // Logs the first few clicks and keys in the 3D view, with where the
        // keyboard focus ended up: moving around needs CodeWalker to have it.
        void LogInput()
        {
            int clicks = 0, keys = 0;
            string Focus() => $"focus in CodeWalker={wf.ContainsFocus}, on {wf.ActiveControl?.Name ?? "nothing"}";
            wf.MouseDown += (s, e) => { if (clicks++ < 3) Program.Log($"3D view click {e.Button}: {Focus()}"); };
            wf.KeyDown += (s, e) => { if (keys++ < 5) Program.Log($"3D view key {e.KeyCode}: {Focus()}"); };
        }

        // ToolsPanel's size in CodeWalker's WorldForm designer (dev48): every
        // tab's controls fit at this size, so it never gets smaller.
        const int ToolsDesignWidth = 218, ToolsDesignHeight = 665;

        // The panel takes the sidebar's width (less the scrollbar) and its
        // height, but no less than its designed size; the scrollbar moves it.
        void FitToolsPanel()
        {
            if (toolsScroll == null || toolsScroll.IsDisposed || toolsPanel.IsDisposed) return;
            var c = toolsScroll.ClientSize;
            bool scroll = c.Height < ToolsDesignHeight;
            if (toolsBar.Visible != scroll) toolsBar.Visible = scroll;
            int w = Math.Max(c.Width - (scroll ? toolsBar.Width : 0), ToolsDesignWidth);
            int h = Math.Max(c.Height, ToolsDesignHeight);
            if (scroll)
            {
                toolsBar.Maximum = h - 1;
                toolsBar.LargeChange = Math.Max(c.Height, 1);
                int max = Math.Max(h - c.Height, 0);
                if (toolsBar.Value > max) toolsBar.Value = max;  // runs FitToolsPanel again
            }
            var bounds = new System.Drawing.Rectangle(0, scroll ? -toolsBar.Value : 0, w, h);
            if (toolsPanel.Bounds != bounds) toolsPanel.Bounds = bounds;
        }

        // Turns the mouse wheel anywhere over the docked panel into scrolling
        // it, rather than changing the slider or list under the pointer.
        // A list that has the keyboard focus keeps the wheel, so it can still
        // be scrolled through on purpose.
        sealed class WheelScroll : IMessageFilter
        {
            const int WM_MOUSEWHEEL = 0x020A;
            readonly Bridge b;
            public WheelScroll(Bridge b) { this.b = b; }

            public bool PreFilterMessage(ref Message m)
            {
                if (m.Msg != WM_MOUSEWHEEL || b.toolsBar == null || !b.toolsBar.Visible) return false;
                var target = Control.FromChildHandle(m.HWnd);
                if (target == null || target.Focused && target is ComboBox) return false;
                for (var c = target; c != null; c = c.Parent)
                {
                    if (c != b.toolsScroll) continue;
                    int delta = (short)((m.WParam.ToInt64() >> 16) & 0xFFFF);
                    var bar = b.toolsBar;
                    int max = Math.Max(bar.Maximum - bar.LargeChange + 1, 0);
                    // 120 per notch (touchpads send less): 3 small steps a notch.
                    bar.Value = Math.Max(0, Math.Min(max, bar.Value - delta * 3 * bar.SmallChange / 120));
                    return true;
                }
                return false;
            }
        }

        // WinForms makes the windows of controls inside a hidden panel only
        // when it's shown, and it may wrongly think CodeWalker is hidden (see
        // MarkVisible); make sure they all exist before the panel moves.
        static readonly MethodInfo CreateControlCore = typeof(Control).GetMethod(
            "CreateControl", BindingFlags.NonPublic | BindingFlags.Instance, null, new[] { typeof(bool) }, null);

        static void CreateAll(Control c)
        {
            if (CreateControlCore != null) CreateControlCore.Invoke(c, new object[] { true });  // even if "hidden"
            else c.CreateControl();
            foreach (Control child in c.Controls) CreateAll(child);
        }

        // After moving into MLO Studio, WinForms believes CodeWalker's window
        // is hidden (its own "visible" flag is off), so panels shown later
        // (like the tools panel) stay empty: it never makes their contents.
        // The window is on screen, so put the flag back.
        static readonly MethodInfo SetState = typeof(Control).GetMethod(
            "SetState", BindingFlags.NonPublic | BindingFlags.Instance, null, new[] { typeof(int), typeof(bool) }, null);

        void MarkVisible()
        {
            const int STATE_VISIBLE = 0x2;
            if (wf.Visible || SetState == null) return;
            SetState.Invoke(wf, new object[] { STATE_VISIBLE, true });
            Program.Log($"CodeWalker marked visible again: {wf.Visible}");
        }

        static string Describe(Control c, int depth)
        {
            var s = $"{c.Name}({c.GetType().Name}, visible={c.Visible}, window={c.IsHandleCreated}, {c.Width}x{c.Height})";
            if (depth >= 1 || c.Controls.Count == 0) return s + (c.Controls.Count > 0 ? $"[{c.Controls.Count} inside]" : "");
            var parts = new System.Collections.Generic.List<string>();
            foreach (Control child in c.Controls) parts.Add(Describe(child, depth + 1));
            return s + " { " + string.Join("; ", parts) + " }";
        }

        CW.Project.ProjectForm ShowProjectForm()
        {
            const BindingFlags np = BindingFlags.NonPublic | BindingFlags.Instance;
            var show = typeof(CW.WorldForm).GetMethod("ShowProjectForm", np)
                ?? throw new MissingMethodException("WorldForm.ShowProjectForm not found in this CodeWalker version");
            show.Invoke(wf, null);
            var field = typeof(CW.WorldForm).GetField("ProjectForm", np)
                ?? throw new MissingFieldException("WorldForm.ProjectForm not found in this CodeWalker version");
            return (CW.Project.ProjectForm)field.GetValue(wf);
        }

        void LoadFiles(string[] files)
        {
            var missing = files.Where(x => !File.Exists(x)).ToArray();
            if (missing.Length > 0) throw new FileNotFoundException("Missing: " + string.Join(", ", missing));
            var pf = ShowProjectForm();

            // Replace what we loaded last time. Our own files never ask to be
            // saved (they're rebuilt from MLO Studio each time). A project the
            // user opened themselves goes through CodeWalker's normal close,
            // which asks before losing their work.
            var current = pf.CurrentProjectFile;
            if (current != null)
            {
                if (ReferenceEquals(current, ourProject)) MarkSaved(current);
                pf.CloseProject();
                if (pf.CurrentProjectFile != null) return;  // the user cancelled
            }

            // MLO Studio sends them in load order: textures and models, then
            // archetypes (.ytyp), then the placement (.ymap) that uses them.
            pf.OpenFiles(files);
            ourProject = pf.CurrentProjectFile;
            if (ourProject != null) MarkSaved(ourProject);
            // Inside MLO Studio, CodeWalker's project window would float over
            // it; MLO Studio is the editor, so keep it out of the way.
            if (embed != null) pf.Hide();
        }

        void Probe(string name)
        {
            var p = ourProject;
            if (p == null) { Program.Log("probe: nothing loaded"); return; }
            foreach (var ymap in p.YmapFiles)
                foreach (var inst in ymap?.AllEntities ?? new CW.GameFiles.YmapEntityDef[0])
                {
                    if (inst.MloInstance != null)
                        Program.Log($"probe: {ymap.Name} places interior {inst._CEntityDef.archetypeName} " +
                                    $"at {inst.Position} with {inst.MloInstance.Entities?.Length ?? 0} props");
                    foreach (var e in inst.MloInstance?.Entities ?? new CW.GameFiles.YmapEntityDef[0])
                        if (e != null && e._CEntityDef.archetypeName.ToString().IndexOf(name, StringComparison.OrdinalIgnoreCase) >= 0)
                            Program.Log($"probe: {e._CEntityDef.archetypeName} world {e.Position} local {e._CEntityDef.position}");
                }
        }

        static void MarkSaved(CW.Project.ProjectFile p)
        {
            p.HasChanged = false;
            foreach (var y in p.YtypFiles) if (y != null) y.HasChanged = false;
            foreach (var y in p.YmapFiles) if (y != null) y.HasChanged = false;
            foreach (var y in p.YbnFiles) if (y != null) y.HasChanged = false;  // collisions (walls.py)
        }

        void Frame(SharpDX.Vector3 pos, SharpDX.Vector3? size)
        {
            framePos = pos; frameSize = size; frameChecks = 0;
            Go();
        }

        void Go()
        {
            if (frameSize != null) wf.GoToPosition(framePos.Value, frameSize.Value);
            else wf.GoToPosition(framePos.Value);
        }

        // CodeWalker can move the camera again right after loading, so check a
        // few times that it stayed where we sent it.
        void KeepFraming()
        {
            if (framePos == null || frameChecks > 10) return;
            frameChecks++;
            var d = SharpDX.Vector3.Distance(wf.GetCameraPosition(), framePos.Value);
            float reach = (frameSize?.Length() ?? 0f) * 3f + 30f;
            if (d > reach) Go();
        }
    }
}
