// Puts CodeWalker's window, or one of its panels, inside a window of MLO
// Studio: the whole CodeWalker goes in the 3D pane (MLO Studio's fourth
// view), and its tools panel in MLO Studio's sidebar.
//
// MLO Studio passes the window handle to fill. The CodeWalker window becomes
// a child of it, without a title bar or border, and keeps filling it as it is
// resized. When MLO Studio closes, its windows go and so does this.

using System;
using System.Runtime.InteropServices;
using System.Windows.Forms;

namespace MloStudio.CodeWalker
{
    sealed class Embed
    {
        const int GWL_STYLE = -16;
        const long WS_CHILD = 0x40000000, WS_POPUP = 0x80000000, WS_CAPTION = 0x00C00000,
            WS_THICKFRAME = 0x00040000, WS_SYSMENU = 0x00080000,
            WS_MINIMIZEBOX = 0x00020000, WS_MAXIMIZEBOX = 0x00010000;

        [StructLayout(LayoutKind.Sequential)]
        struct RECT { public int Left, Top, Right, Bottom; }

        [DllImport("user32.dll", SetLastError = true)] static extern IntPtr SetParent(IntPtr child, IntPtr parent);
        [DllImport("user32.dll", EntryPoint = "GetWindowLongPtrW")] static extern IntPtr GetWindowLongPtr(IntPtr h, int index);
        [DllImport("user32.dll", EntryPoint = "SetWindowLongPtrW")] static extern IntPtr SetWindowLongPtr(IntPtr h, int index, IntPtr value);
        [DllImport("user32.dll")] static extern bool GetClientRect(IntPtr h, out RECT r);
        [DllImport("user32.dll")] static extern bool IsWindow(IntPtr h);
        [DllImport("user32.dll")] static extern bool MoveWindow(IntPtr h, int x, int y, int w, int height, bool repaint);

        readonly Control control;
        readonly IntPtr host;

        Embed(Control control, IntPtr host) { this.control = control; this.host = host; }

        // Before the window is shown: off-screen, so it doesn't flash up as a
        // separate window first. Only the position: CodeWalker has already
        // made its window and bound DirectX to it, and WinForms properties
        // like ShowInTaskbar rebuild the window, leaving DirectX drawing into
        // the old one (a blank pane). Size changes before its renderer is set
        // up crash it (Renderer.BuffersResized), so the border goes later.
        public static void PrepareHidden(Form form)
        {
            form.StartPosition = FormStartPosition.Manual;
            form.Location = new System.Drawing.Point(-32000, -32000);
        }

        // Raw window calls only, no WinForms properties (see PrepareHidden).
        public static Embed Into(Control control, IntPtr host)
        {
            if (!IsWindow(host)) throw new ArgumentException("MLO Studio's window for this has gone.");
            long style = GetWindowLongPtr(control.Handle, GWL_STYLE).ToInt64();
            style &= ~(WS_POPUP | WS_CAPTION | WS_THICKFRAME | WS_SYSMENU | WS_MINIMIZEBOX | WS_MAXIMIZEBOX);
            SetWindowLongPtr(control.Handle, GWL_STYLE, new IntPtr(style | WS_CHILD));
            if (SetParent(control.Handle, host) == IntPtr.Zero)
                throw new InvalidOperationException("Couldn't move CodeWalker into MLO Studio (error " +
                                                    Marshal.GetLastWin32Error() + ").");
            var e = new Embed(control, host);
            e.Fit();
            return e;
        }

        // Keeps it the size of MLO Studio's window. Called on a timer: it runs
        // in this process, so a busy MLO Studio never waits on CodeWalker or
        // back. Also undoes WinForms moving it (a panel follows its old
        // layout when CodeWalker's window is resized).
        public void Fit()
        {
            if (control.IsDisposed || !IsWindow(host) || !GetClientRect(host, out var r)) return;
            int w = Math.Max(r.Right - r.Left, 1), h = Math.Max(r.Bottom - r.Top, 1);
            var b = control.Bounds;
            // A Form still thinks it's top-level (its position is in screen
            // terms), so for it only the size counts.
            bool placed = control is Form || (b.X == 0 && b.Y == 0);
            if (placed && b.Width == w && b.Height == h) return;
            MoveWindow(control.Handle, 0, 0, w, h, true);
        }
    }
}
