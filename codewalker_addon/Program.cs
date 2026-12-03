// MLO Studio's CodeWalker add-on (early prototype).
//
// Starts the user's installed CodeWalker inside this process and drives it
// through its public API (WorldForm / ProjectForm). CodeWalker has no plugin
// system and no open-source licence, so we never modify or ship its files:
// they are loaded from the user's own install folder at run time.
//
// Today it only opens CodeWalker and flies the camera to a position:
//   MloStudio.CodeWalker.exe --goto 376.14 329.26 104
// Next: MLO Studio sends the interior it is editing, and this shows it live.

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
            return 0;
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

        static SharpDX.Vector3? ParseGoto(string[] args)
        {
            int i = Array.IndexOf(args, "--goto");
            if (i < 0 || i + 3 >= args.Length) return null;
            var c = CultureInfo.InvariantCulture;
            return new SharpDX.Vector3(float.Parse(args[i + 1], c), float.Parse(args[i + 2], c), float.Parse(args[i + 3], c));
        }

        static void Run(string[] args)
        {
            CopyCodeWalkerSettings();
            Application.EnableVisualStyles();
            var wf = new global::CodeWalker.WorldForm();
            wf.Text = "CodeWalker + MLO Studio";
            var target = ParseGoto(args);
            if (target != null)
            {
                // The world loads after the window opens and resets the camera,
                // so keep sending the camera until it stays there.
                var t = new Timer { Interval = 2000 };
                int ticks = 0;
                t.Tick += (s, e) =>
                {
                    ticks++;
                    try
                    {
                        float d = SharpDX.Vector3.Distance(wf.GetCameraPosition(), target.Value);
                        if (d > 30) wf.GoToPosition(target.Value);
                        else if (ticks > 3)
                        {
                            wf.ShowSubtitle("MLO Studio connected", 5f);
                            Log($"camera at {target.Value}");
                            t.Stop();
                        }
                        if (ticks > 60) { Log("camera never reached the target"); t.Stop(); }
                    }
                    catch (Exception ex) { Log("waiting for CodeWalker: " + ex.Message); }
                };
                wf.Shown += (s, e) => t.Start();
            }
            Application.Run(wf);
        }
    }
}
