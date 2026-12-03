// MLO Studio's CodeWalker add-on (early prototype).
//
// Starts the user's installed CodeWalker inside this process and drives it
// through its public API (WorldForm / ProjectForm). CodeWalker has no plugin
// system and no open-source licence, so we never modify or ship its files:
// they are loaded from the user's own install folder at run time.
//
// MLO Studio starts it with a command, or sends the command to the running
// copy over a named pipe (see Bridge.cs):
//   MloStudio.CodeWalker.exe --goto 376.14 329.26 104
//   MloStudio.CodeWalker.exe --view cx cy cz ex ey ez a.ytyp b_milo_.ymap
//   MloStudio.CodeWalker.exe --embed 1234567   (show inside MLO Studio's 3D pane)
// Only one copy runs: a second start hands its commands to the first and exits.

using System;
using System.Configuration;
using System.Globalization;
using System.IO;
using System.Linq;
using System.Reflection;
using System.Text.RegularExpressions;
using System.Windows.Forms;
using System.Xml.Linq;

namespace MloStudio.CodeWalker
{
    static class Program
    {
        static readonly string LogPath = Path.Combine(Path.GetTempPath(), "MLO Studio", "codewalker_addon.log");

        internal static void Log(string m)
        {
            Directory.CreateDirectory(Path.GetDirectoryName(LogPath));
            File.AppendAllText(LogPath, DateTime.Now.ToString("HH:mm:ss ") + m + Environment.NewLine);
        }

        [STAThread]
        static int Main(string[] args)
        {
            string command = CommandFromArgs(args);
            if (command != null && Pipe.TrySend(command))
                return 0;  // already running: it shows it

            // Only one copy. If another is still starting up (its pipe isn't
            // open yet), wait for it and hand over the command.
            var single = new System.Threading.Mutex(true, "MloStudio.CodeWalker.Running", out bool first);
            if (!first)
            {
                for (int i = 0; i < 60 && command != null; i++)
                {
                    if (Pipe.TrySend(command)) return 0;
                    System.Threading.Thread.Sleep(500);
                }
                return 0;
            }

            string cw = FindCodeWalker(args);
            if (cw == null)
            {
                MessageBox.Show("CodeWalker wasn't found.\n\nIn MLO Studio use Tools > Set CodeWalker folder..., " +
                                "or set the CODEWALKER_DIR environment variable.", "MLO Studio");
                return 1;
            }
            // Load CodeWalker's own files from its install folder.
            AppDomain.CurrentDomain.AssemblyResolve += (s, e) =>
            {
                var p = Path.Combine(cw, new AssemblyName(e.Name).Name + ".dll");
                if (!File.Exists(p)) p = Path.ChangeExtension(p, ".exe");
                return File.Exists(p) ? Assembly.LoadFrom(p) : null;
            };
            Directory.SetCurrentDirectory(cw);  // CodeWalker finds Shaders\ relative to here
            Log($"CodeWalker: {cw}");
            try { Run(args); }  // separate method: CodeWalker types load only after the resolver is set
            catch (Exception ex) { Log("CRASH " + ex); throw; }
            GC.KeepAlive(single);  // hold the single-copy lock until CodeWalker closes
            return 0;
        }

        // --embed hwnd  /  --goto x y z  /  --view cx cy cz ex ey ez files...
        // -> Bridge command lines, one per line; null if there are none.
        static string CommandFromArgs(string[] args)
        {
            var lines = new System.Collections.Generic.List<string>();
            foreach (var (flag, name, numbers) in new[] { ("--embed", "embed", 1), ("--goto", "goto", 3), ("--view", "view", 6) })
            {
                int i = Array.IndexOf(args, flag);
                if (i < 0 || i + numbers >= args.Length) continue;
                var rest = args.Skip(i + 1).TakeWhile(a => !a.StartsWith("--")).ToArray();
                lines.Add(name + "\t" + string.Join("\t", rest));
            }
            return lines.Count > 0 ? string.Join("\n", lines) : null;
        }

        static bool IsCodeWalker(string d) => !string.IsNullOrEmpty(d) && File.Exists(Path.Combine(d, "CodeWalker.exe"));

        // Same order as tools\cwenv.ps1: --codewalker, CODEWALKER_DIR,
        // MLO Studio's setting, then the folder this was built against.
        static string FindCodeWalker(string[] args)
        {
            int i = Array.IndexOf(args, "--codewalker");
            if (i >= 0 && i + 1 < args.Length && IsCodeWalker(args[i + 1])) return args[i + 1];
            var env = Environment.GetEnvironmentVariable("CODEWALKER_DIR");
            if (IsCodeWalker(env)) return env;
            var settings = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.ApplicationData), "MLO Studio", "settings.json");
            if (File.Exists(settings))
            {
                var m = Regex.Match(File.ReadAllText(settings), "\"codewalker_folder\"\\s*:\\s*\"((?:[^\"\\\\]|\\\\.)*)\"");
                if (m.Success)
                {
                    var d = Regex.Unescape(m.Groups[1].Value);
                    if (IsCodeWalker(d)) return d;
                }
            }
            var built = typeof(Program).Assembly.GetCustomAttributes<AssemblyMetadataAttribute>()
                .FirstOrDefault(a => a.Key == "CodeWalkerDir")?.Value;
            return IsCodeWalker(built) ? built : null;
        }

        // CodeWalker keeps its settings (GTA folder, key, ...) per program file,
        // so started from here it would ask for the game folder again. Copy them
        // from CodeWalker.exe's own settings.
        static void CopyCodeWalkerSettings()
        {
            var root = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "dexyfex_software");
            var cfg = Directory.Exists(root) ? Directory.GetDirectories(root, "CodeWalker.exe_*")
                .SelectMany(d => Directory.GetFiles(d, "user.config", SearchOption.AllDirectories))
                .OrderByDescending(File.GetLastWriteTime).FirstOrDefault() : null;
            if (cfg == null) { Log("no CodeWalker settings found; CodeWalker will ask for the game folder"); return; }
            var t = typeof(global::CodeWalker.WorldForm).Assembly.GetType("CodeWalker.Properties.Settings");
            var settings = (ApplicationSettingsBase)t.GetProperty("Default").GetValue(null);
            _ = settings["GTAFolder"];  // forces the settings to load
            int n = 0;
            foreach (var el in XDocument.Load(cfg).Descendants("setting"))
            {
                var pv = settings.PropertyValues[(string)el.Attribute("name")];
                if (pv == null) continue;
                pv.SerializedValue = (string)el.Element("value") ?? "";
                pv.Deserialized = false;
                n++;
            }
            Log($"copied {n} CodeWalker settings; GTAFolder={settings["GTAFolder"]}");
        }

        static void Run(string[] args)
        {
            CopyCodeWalkerSettings();
            // CodeWalker's own windows sometimes fail when MLO Studio swaps its
            // project (e.g. its entity panel reusing a tab strip from a closed
            // project, on a right-click select). Log it and carry on instead of
            // .NET's crash dialog. Must come before any window is made.
            global::CodeWalker.WorldForm wf = null;
            Application.SetUnhandledExceptionMode(UnhandledExceptionMode.CatchException);
            Application.ThreadException += (s, e) =>
            {
                Log("CodeWalker error, carried on: " + e.Exception);
                try { wf?.ShowSubtitle("CodeWalker hit an error and carried on (see the add-on log).", 6f); }
                catch (Exception) { }
            };
            Application.EnableVisualStyles();
            wf = new global::CodeWalker.WorldForm();
            wf.Text = "CodeWalker + MLO Studio";
            if (Array.IndexOf(args, "--embed") >= 0) Embed.PrepareHidden(wf);
            var bridge = new Bridge(wf);
            var command = CommandFromArgs(args);
            if (command != null) bridge.Enqueue(command);
            Application.Run(wf);
        }
    }
}
