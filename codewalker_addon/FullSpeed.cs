// Keeps CodeWalker drawing at full speed while it sits inside MLO Studio.
//
// CodeWalker's render loop (DXManager.RenderLoop) sleeps 100 ms before each
// frame whenever Form.ActiveForm is null, i.e. whenever the foreground window
// isn't one of its own. Inside MLO Studio that is always the case (the
// foreground window is MLO Studio's), so it would crawl at 10 frames a second,
// and load the map slowly too, since it streams what each frame asks for.
//
// This thread draws the frames the throttled loop skips. It does exactly what
// one pass of RenderLoop does, under the same lock, so the two never draw at
// the same time. It only runs while embedded and while CodeWalker isn't the
// active window (when it is, CodeWalker's own loop runs at full speed).

using System;
using System.Reflection;
using System.Threading;
using System.Windows.Forms;
using CW = global::CodeWalker;

namespace MloStudio.CodeWalker
{
    sealed class FullSpeed
    {
        readonly CW.WorldForm wf;
        readonly Func<bool> embedded;

        FullSpeed(CW.WorldForm wf, Func<bool> embedded) { this.wf = wf; this.embedded = embedded; }

        public static void Start(CW.WorldForm wf, Func<bool> embedded)
        {
            var fs = new FullSpeed(wf, embedded);
            new Thread(fs.Loop) { IsBackground = true, Name = "MLO Studio full-speed render" }.Start();
        }

        static object Field(object o, string name) =>
            o?.GetType().GetField(name, BindingFlags.Public | BindingFlags.NonPublic | BindingFlags.Instance)?.GetValue(o);

        void Loop()
        {
            try
            {
                // Wait for CodeWalker's renderer and its DirectX manager.
                CW.Rendering.DXManager dx = null;
                object sync = null;
                while (dx == null || sync == null || !(Field(dx, "Running") is bool r && r))
                {
                    if (wf.IsDisposed) return;
                    Thread.Sleep(200);
                    dx = Field(Field(wf, "Renderer"), "dxman") as CW.Rendering.DXManager;
                    sync = Field(dx, "syncroot");
                }
                Program.Log($"full-speed rendering ready; DirectX draws to window {dx.swapchain.Description.OutputHandle}, CodeWalker's window is {wf.Handle}");
                var form = (CW.Rendering.DXForm)wf;
                var clock = System.Diagnostics.Stopwatch.StartNew();
                while (!wf.IsDisposed && Field(dx, "Running") is bool running && running)
                {
                    if (!embedded() || Form.ActiveForm != null || wf.WindowState == FormWindowState.Minimized)
                    {
                        Thread.Sleep(50);
                        continue;
                    }
                    long start = clock.ElapsedMilliseconds;
                    if (!Monitor.TryEnter(sync, 50)) { Thread.Sleep(10); continue; }
                    try
                    {
                        if (wf.IsDisposed || dx.context == null || dx.context.IsDisposed) continue;
                        var size = wf.ClientSize;
                        dx.context.OutputMerger.SetRenderTargets(dx.depthview, dx.targetview);
                        dx.context.Rasterizer.SetViewport(0f, 0f, size.Width, size.Height, 0f, 1f);
                        form.RenderScene(dx.context);
                        dx.swapchain.Present(0, SharpDX.DXGI.PresentFlags.None);
                    }
                    finally { Monitor.Exit(sync); }
                    // Leave the lock free between frames: CodeWalker's window
                    // and loading threads need it too. About 60 frames a second.
                    Thread.Sleep((int)Math.Max(2, 16 - (clock.ElapsedMilliseconds - start)));
                }
            }
            catch (Exception ex)
            {
                // Not fatal: CodeWalker keeps drawing, only slower.
                Program.Log("full-speed rendering stopped: " + ex);
            }
        }
    }
}
