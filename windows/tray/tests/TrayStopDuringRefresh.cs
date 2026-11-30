using System;
using System.Diagnostics;
using System.IO;
using System.Linq;
using System.Net;
using System.Net.Sockets;
using System.Reflection;
using System.Threading;
using System.Windows.Forms;
using System.Web.Script.Serialization;
using LionStudioTray;

// Compile alongside StudioTray.cs, selecting TrayStopDuringRefresh as Main.
// A second copy of this executable serves the fixture controller's command line.
internal static class TrayStopDuringRefresh
{
    static int ControllerFixture(string[] args)
    {
        string root = args[Array.IndexOf(args, "--root") + 1];
        string current = Path.Combine(root, "current");
        string gate = Path.Combine(root, "hold-status");
        string action = args[args.Length - 1];
        int port = int.Parse(args[Array.IndexOf(args, "--port") + 1]);
        if (action == "status" && File.Exists(gate))
        {
            File.WriteAllText(Path.Combine(root, "entered"), "status");
            if (!SpinWait.SpinUntil(() => !File.Exists(gate), 10000)) return 3;
        }
        string instance = File.ReadAllText(current);
        if (action == "stop")
        {
            int expected = Array.IndexOf(args, "--expected-instance");
            if (expected < 0 || args[expected + 1] != instance) return 4;
            File.AppendAllText(Path.Combine(root, "mutations"), instance + "\n");
            File.WriteAllText(current, instance = "stopped");
        }
        bool running = instance != "stopped";
        Console.WriteLine(new JavaScriptSerializer().Serialize(new {
            schema = "lion.studio-control/v1", action = action, port = port,
            state = running ? "RUNNING" : "STOPPED", owner = "SCHEDULED", pid = 0,
            reason = instance == "legacy" ? "SCHEDULED_COOPERATIVE_STOP_UNAVAILABLE" : "",
            instance_ref = running ? instance : null, can_start = !running,
            can_stop = running && instance != "legacy", can_open = running
        }));
        return 0;
    }

    static T Field<T>(Tray tray, string key)
    {
        return (T)typeof(Tray).GetField(key, BindingFlags.NonPublic | BindingFlags.Instance).GetValue(tray);
    }
    static void Check(bool value, string failure)
    {
        if (!value) throw new InvalidOperationException(failure);
    }
    static void Until(Func<bool> done, string description)
    {
        var timer = Stopwatch.StartNew();
        do {
            Application.DoEvents();
            if (done()) return;
            Thread.Sleep(20);
        } while (timer.Elapsed.TotalSeconds < 15);
        throw new TimeoutException(description);
    }

    static void Run(string root, int port)
    {
        string current = Path.Combine(root, "current"), gate = Path.Combine(root, "hold-status");
        string entered = Path.Combine(root, "entered"), mutations = Path.Combine(root, "mutations");
        string python = Path.Combine(root, @".venv\Scripts\python.exe");
        Directory.CreateDirectory(Path.GetDirectoryName(python));
        File.Copy(Assembly.GetExecutingAssembly().Location, python);
        File.WriteAllText(Path.Combine(root, "studio_control.py"), "");
        File.WriteAllText(current, "generation-a");
        var tray = new Tray(new Settings { Root = root, Workspace = root, Port = port });
        try {
            var menu = Field<ContextMenuStrip>(tray, "menu");
            var stop = Field<ToolStripMenuItem>(tray, "stop");
            var refresh = Field<ToolStripMenuItem>(tray, "refresh");
            var start = Field<ToolStripMenuItem>(tray, "start");
            var status = Field<ToolStripMenuItem>(tray, "status");
            var detail = Field<ToolStripMenuItem>(tray, "detail");
            Until(() => stop.Enabled, "initial RUNNING");
            foreach (bool changeTarget in new[] {true, false}) {
                string pinned = Field<Reply>(tray, "last").InstanceRef;
                File.WriteAllText(gate, "hold");
                // Force the usual refresh on opening the real WinForms menu.
                typeof(Tray).GetField("lastFinished", BindingFlags.NonPublic | BindingFlags.Instance).SetValue(tray, DateTime.MinValue);
                menu.Show(8, 8);
                Until(() => File.Exists(entered), "menu did not refresh");
                Check(stop.Enabled, "Stop disabled while refreshing");
                stop.PerformClick();
                Check(!stop.Enabled, "duplicate Stop available");
                stop.PerformClick();
                if (changeTarget) File.WriteAllText(current, "generation-b");
                File.Delete(gate);
                if (changeTarget) {
                    Until(() => stop.Enabled && Field<Reply>(tray, "last").InstanceRef == "generation-b", "target change not reflected");
                    Check(!File.Exists(mutations), "replacement process was stopped");
                    Check(detail.Text.Contains("Nie potwierdzono instancji"), "target change missing from menu");
                    Console.WriteLine("PASS stale target preserved");
                } else {
                    Until(() => start.Enabled && status.Text == "Studio zatrzymane", "queued stop did not complete");
                    Check(File.ReadAllLines(mutations).SequenceEqual(new[]{pinned}), "exactly one stop required for clicked instance");
                    Console.WriteLine("PASS stop while opening menu reached the clicked generation exactly once");
                }
                menu.Close(); File.Delete(entered);
            }
            File.WriteAllText(current, "legacy");
            refresh.PerformClick();
            Until(() => detail.Text.Contains("jednorazowego restartu Studio"), "missing visible legacy explanation");
            Check(!stop.Enabled, "legacy Stop incorrectly enabled");
            Console.WriteLine("PASS legacy reason visible");
        } finally { File.Delete(gate); tray.ExitThread(); }
    }

    [STAThread] public static int Main(string[] args)
    {
        if (args.Length != 0 && args[0] == "-I") return ControllerFixture(args);
        try {
            Application.EnableVisualStyles();
            string root = Path.Combine(Path.GetDirectoryName(Assembly.GetExecutingAssembly().Location), "tray-stop-test-" + Guid.NewGuid().ToString("N"));
            Directory.CreateDirectory(root);
            var socket = new TcpListener(IPAddress.Loopback, 0);
            try {
                socket.Start();
                int port = ((IPEndPoint)socket.LocalEndpoint).Port;
                Run(root, port);
            } finally {
                socket.Stop();
                for (int attempt = 1; ; attempt++) {
                    try { Directory.Delete(root, true); break; }
                    catch (UnauthorizedAccessException) { if (attempt >= 50) throw; }
                    catch (IOException) { if (attempt >= 50) throw; }
                    Thread.Sleep(100);
                }
            }
            return 0;
        } catch (Exception ex) { Console.Error.WriteLine(ex); return 1; }
    }
}
