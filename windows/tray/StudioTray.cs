// Build with the .NET Framework C# compiler as a Windows GUI application.
using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Drawing;
using System.Drawing.Drawing2D;
using System.Globalization;
using System.IO;
using System.Net;
using System.Runtime.InteropServices;
using System.Security.Cryptography;
using System.Text;
using System.Threading;
using System.Threading.Tasks;
using System.Web.Script.Serialization;
using System.Windows.Forms;

namespace LionStudioTray
{
    internal sealed class Settings
    {
        internal string Root, Workspace;
        internal int Port;

        internal static Settings Load(string path)
        {
            var values = Json.Fields(File.ReadAllText(path, Encoding.UTF8));
            string root = Json.String(values, "Root"), workspace = Json.String(values, "Workspace");
            int port = Json.Int(values, "Port");
            if (!Path.IsPathRooted(root) || !Path.IsPathRooted(workspace) || port < 1 || port > 65535)
                throw new InvalidDataException("Nieprawidłowy katalog lub port w konfiguracji ikony.");
            return new Settings { Root = Path.GetFullPath(root), Workspace = Path.GetFullPath(workspace), Port = port };
        }

        internal string InstanceName()
        {
            string id = Root.TrimEnd('\\').ToUpperInvariant() + "\n"
                      + Workspace.TrimEnd('\\').ToUpperInvariant() + "\n" + Port.ToString(CultureInfo.InvariantCulture);
            using (var sha = SHA256.Create())
                return @"Local\LionStudioTray-" + BitConverter.ToString(sha.ComputeHash(Encoding.UTF8.GetBytes(id))).Replace("-", "");
        }
    }

    internal static class Json
    {
        internal static Dictionary<string, object> Fields(string text)
        {
            var result = new JavaScriptSerializer { MaxJsonLength = 65536 }.DeserializeObject(text) as Dictionary<string, object>;
            if (result == null) throw new InvalidDataException("Oczekiwano obiektu JSON.");
            return result;
        }

        internal static string String(Dictionary<string, object> obj, string key)
        {
            object value;
            if (!obj.TryGetValue(key, out value) || !(value is string)) throw new InvalidDataException(key);
            return (string)value;
        }

        internal static int Int(Dictionary<string, object> obj, string key)
        {
            object value;
            if (!obj.TryGetValue(key, out value) || !(value is int)) throw new InvalidDataException(key);
            return (int)value;
        }

        internal static bool Bool(Dictionary<string, object> obj, string key)
        {
            object value;
            if (!obj.TryGetValue(key, out value) || !(value is bool)) throw new InvalidDataException(key);
            return (bool)value;
        }
    }

    internal sealed class Reply
    {
        internal string State, Owner, Reason, InstanceRef;
        internal int Pid;
        internal bool CanOpen, CanStart, CanStop, Refused;

        internal static Reply Read(string text, string action, int port)
        {
            var value = Json.Fields(text);
            if (Json.String(value, "schema") != "lion.studio-control/v1" ||
                Json.String(value, "action") != action || Json.Int(value, "port") != port)
                throw new InvalidDataException("Odpowiedź dotyczy innego kontrolera.");
            string state = Json.String(value, "state");
            if (Array.IndexOf(new[] {"STOPPED","RUNNING","OCCUPIED","UNVERIFIED","STARTING","STOPPING","ERROR"}, state) < 0)
                throw new InvalidDataException("Nieznany stan Studio.");
            object pid, owner, instance;
            value.TryGetValue("instance_ref", out instance);
            value.TryGetValue("pid", out pid);
            value.TryGetValue("owner", out owner);
            return new Reply { State = state, Reason = Json.String(value, "reason"), Pid = pid is int ? (int)pid : 0,
                Owner = owner as string, InstanceRef = instance as string, CanOpen = Json.Bool(value,"can_open"), CanStart = Json.Bool(value,"can_start"),
                CanStop = Json.Bool(value,"can_stop") && !String.IsNullOrEmpty(instance as string) };
        }
    }

    internal static class Controller
    {
        // CommandLineToArgvW/CRT quoting, including trailing backslashes on drive roots.
        internal static string Quote(string value)
        {
            var result = new StringBuilder("\"");
            int slashes = 0;
            foreach (char ch in value)
            {
                if (ch == '\\') { slashes++; continue; }
                if (ch == '"') result.Append('\\', slashes * 2 + 1).Append('"');
                else result.Append('\\', slashes).Append(ch);
                slashes = 0;
            }
            return result.Append('\\', slashes * 2).Append('"').ToString();
        }

        private static readonly object Gate = new object();
        private static Task<Reply> mutation, observation;
        internal static bool MutationPending
        {
            get { lock (Gate) { return mutation != null && !mutation.IsCompleted; } }
        }

        private static void ObserveLateError(Task<Reply> task)
        {
            task.ContinueWith(t => GC.KeepAlive(t.Exception), TaskContinuationOptions.OnlyOnFaulted);
        }

        internal static async Task<Reply> Call(Settings settings, string action, string instance = null)
        {
            if (action != "status" && action != "start" && action != "stop") throw new ArgumentOutOfRangeException("action");
            if (action == "stop" && String.IsNullOrEmpty(instance)) throw new InvalidDataException("Brakuje tożsamości instancji.");
            bool reading = action == "status";
            Task<Reply> run;
            lock (Gate)
            {
                if (reading && observation != null && !observation.IsCompleted)
                    run = observation;
                else
                {
                    if (!reading && mutation != null && !mutation.IsCompleted)
                        throw new InvalidOperationException("Poprzednie polecenie kontrolera nadal trwa.");
                    run = Task.Run(() => Invoke(settings, action, instance));
                    if (reading) observation = run; else mutation = run;
                    ObserveLateError(run);
                }
            }
            if (await Task.WhenAny(run, Task.Delay(reading ? 22000 : 50000)).ConfigureAwait(false) != run)
                throw new TimeoutException("Kontroler nadal pracuje. Odśwież stan przed kolejną czynnością.");
            return await run.ConfigureAwait(false);
        }

        private static Reply Invoke(Settings settings, string action, string instance)
        {
            string executable = Path.Combine(settings.Root, @".venv\Scripts\python.exe");
            string script = Path.Combine(settings.Root, "studio_control.py");
            if (!File.Exists(executable) || !File.Exists(script))
                throw new FileNotFoundException("Brakuje interpretera projektu lub pliku studio_control.py.");
            string args = "-I -B " + Quote(script) + " --root " + Quote(settings.Root)
                        + " --workspace " + Quote(settings.Workspace) + " --port "
                        + settings.Port.ToString(CultureInfo.InvariantCulture) +
                          (action == "stop" ? " --expected-instance " + Quote(instance) : "") + " " + action;
            var info = new ProcessStartInfo(executable, args) {
                WorkingDirectory = settings.Root, UseShellExecute = false, CreateNoWindow = true,
                RedirectStandardOutput = true, RedirectStandardError = true,
                StandardOutputEncoding = Encoding.UTF8, StandardErrorEncoding = Encoding.UTF8
            };
            using (var child = new Process { StartInfo = info })
            {
                child.Start();
                Task<string> output = child.StandardOutput.ReadToEndAsync(), errors = child.StandardError.ReadToEndAsync();
                if (action == "status" && !child.WaitForExit(20000))
                {
                    // Only the read-only CLI created by this method. No PID lookup, IDE or server process.
                    try { child.Kill(); } catch (InvalidOperationException) { }
                    throw new TimeoutException("Odczyt stanu przekroczył limit czasu.");
                }
                if (action != "status") child.WaitForExit();
                if (!Task.WaitAll(new Task[] {output, errors}, 2000))
                    throw new InvalidDataException("Kontroler nie zamknął strumienia wyniku.");
                if (child.ExitCode != 0 && child.ExitCode != 1)
                    throw new InvalidDataException("Kontroler nie zwrócił prawidłowego wyniku.");
                var reply = Reply.Read(output.Result.Trim(), action, settings.Port);
                reply.Refused = child.ExitCode != 0;
                return reply;
            }
        }
    }

    internal static class Services
    {
        private static Dictionary<string, object> Read(int port, string endpoint)
        {
            var request = (HttpWebRequest)WebRequest.Create("http://127.0.0.1:" + port.ToString(CultureInfo.InvariantCulture) + endpoint);
            request.Method = "GET";
            request.Proxy = null;
            request.AllowAutoRedirect = false;
            request.UseDefaultCredentials = false;
            request.KeepAlive = false;
            request.Timeout = request.ReadWriteTimeout = 2500;
            using (var response = request.GetResponse())
            using (var stream = response.GetResponseStream())
            using (var memory = new MemoryStream())
            {
                byte[] buffer = new byte[4096];
                int count;
                var elapsed = Stopwatch.StartNew();
                while ((count = stream.Read(buffer,0,buffer.Length)) > 0)
                {
                    if (memory.Length + count > 262144 || elapsed.ElapsedMilliseconds > 3000)
                        throw new InvalidDataException("Zbyt długa odpowiedź.");
                    memory.Write(buffer,0,count);
                }
                var values = new JavaScriptSerializer {MaxJsonLength=262144}.DeserializeObject(
                    Encoding.UTF8.GetString(memory.ToArray())) as Dictionary<string, object>;
                if (values == null) throw new InvalidDataException();
                object result;
                return values.TryGetValue("result",out result) && result is Dictionary<string, object>
                    ? (Dictionary<string, object>)result : values;
            }
        }

        internal static string Local(int port)
        {
            try
            {
                var runtime = Read(port,"/api/runtime/status");
                var services = (Dictionary<string, object>)runtime["services"];
                var model = (Dictionary<string, object>)services["local_model"];
                string state = Json.String(model,"status");
                if (state == "CONNECTED") return "dostępny";
                if (state == "DISCONNECTED" || state == "UNAVAILABLE" || state == "DISABLED") return "niedostępny";
            }
            catch (Exception) { }
            return "nieodczytany";
        }

        internal static string Saas(int port)
        {
            try
            {
                var canonical = Read(port,"/api/canonical/status");
                object value; canonical.TryGetValue("readiness_phase",out value);
                string phase = value as string;
                if (phase == "LOGIN_REQUIRED") return "wymaga logowania";
                if (phase == "SESSION_STARTING") return "przygotowanie sesji";
                string state = Json.String(canonical,"status");
                if (state == "READY") return "gotowy";
                if (state == "BLOCKED") return "zablokowany";
                if (state == "UNAVAILABLE") return "niedostępny";
            }
            catch (Exception) { }
            return "nieodczytany";
        }
    }

    internal sealed class Tray : ApplicationContext
    {
        private readonly Settings settings;
        private readonly NotifyIcon icon = new NotifyIcon();
        private readonly ContextMenuStrip menu = new ContextMenuStrip();
        private readonly ToolStripMenuItem status = new ToolStripMenuItem("Sprawdzanie Studio…");
        private readonly ToolStripMenuItem detail = new ToolStripMenuItem();
        private readonly ToolStripMenuItem health = new ToolStripMenuItem("LOCAL i SaaS: nieodczytane");
        private readonly ToolStripMenuItem refresh = new ToolStripMenuItem("Odśwież stan");
        private readonly ToolStripMenuItem start = new ToolStripMenuItem("Uruchom Studio");
        private readonly ToolStripMenuItem open = new ToolStripMenuItem("Otwórz Studio");
        private readonly ToolStripMenuItem stop = new ToolStripMenuItem("Zatrzymaj Studio");
        private readonly System.Windows.Forms.Timer clock = new System.Windows.Forms.Timer();
        private readonly Icon appIcon;
        private Reply last;
        private bool busy, observing, closing, readingServices, pendingExitRefresh;
        private string pendingStop;
        private Process observedProcess;
        private string observedRef, servicesRef;
        private DateTime lastFinished = DateTime.MinValue, lastServices = DateTime.MinValue;
        private readonly Control dispatch = new Control();

        [DllImport("user32.dll")] private static extern bool DestroyIcon(IntPtr handle);

        private static Icon CreateIcon()
        {
            using (var bitmap = new Bitmap(32,32))
            using (var g = Graphics.FromImage(bitmap))
            using (var dark = new SolidBrush(Color.FromArgb(33,46,67)))
            using (var bright = new Pen(Color.FromArgb(118,230,208),3))
            {
                g.SmoothingMode = SmoothingMode.AntiAlias;
                g.FillEllipse(dark,1,1,30,30);
                g.DrawEllipse(bright,6,9,9,14);
                g.DrawLine(bright,19,23,19,12);
                g.DrawArc(bright,19,12,7,9,180,180);
                g.DrawLine(bright,26,16,26,23);
                IntPtr handle = bitmap.GetHicon();
                try { using (var borrowed = Icon.FromHandle(handle)) return (Icon)borrowed.Clone(); }
                finally { DestroyIcon(handle); }
            }
        }

        internal Tray(Settings config)
        {
            settings = config;
            appIcon = CreateIcon();
            status.Enabled = detail.Enabled = health.Enabled = false;
            dispatch.CreateControl();
            menu.Opening += delegate {
                if ((DateTime.UtcNow - lastFinished).TotalSeconds >= 3) UpdateState("status", false);
                else if (!busy) ReadServices(true);
            };
            menu.Opened += delegate { clock.Interval = 15000; };
            menu.Closed += delegate { clock.Interval = 300000; };
            refresh.Click += delegate { UpdateState("status", true); };
            start.Click += delegate { if (!busy && last != null && last.CanStart) UpdateState("start", true); };
            stop.Click += delegate {
                if (!stop.Enabled || last == null || !last.CanStop) return;
                if (observing)
                {
                    pendingStop = last.InstanceRef;
                    status.Text = "Sprawdzanie instancji przed zatrzymaniem…";
                    ApplyControls();
                }
                else UpdateState("stop", true, false, last.InstanceRef);
            };
            open.Click += delegate { OpenStudio(); };
            var quit = new ToolStripMenuItem("Zamknij tylko ikonę");
            quit.Click += delegate { ExitThread(); };
            menu.Items.AddRange(new ToolStripItem[] { status, detail, health, new ToolStripSeparator(), open,
                start, stop, refresh, new ToolStripSeparator(), quit });
            icon.Icon = appIcon;
            icon.Text = "Studio 0!n · sprawdzanie stanu";
            icon.ContextMenuStrip = menu;
            icon.DoubleClick += delegate { OpenStudio(); };
            detail.Text = "Port " + settings.Port;
            ApplyControls();
            icon.Visible = true;
            clock.Interval = 250;
            clock.Tick += delegate {
                clock.Interval = menu.Visible ? 15000 : 300000;
                UpdateState("status", false);
            };
            clock.Start();
        }

        private void ApplyControls()
        {
            open.Enabled = !busy && last != null && last.CanOpen;
            start.Enabled = !busy && last != null && last.CanStart && !Controller.MutationPending;
            stop.Enabled = (!busy || observing) && pendingStop == null && last != null && last.CanStop && !Controller.MutationPending;
            refresh.Enabled = !busy;
        }

        private static string Label(string state)
        {
            switch (state) {
                case "RUNNING": return "Studio działa";
                case "STOPPED": return "Studio zatrzymane";
                case "STARTING": return "Studio uruchamia się";
                case "STOPPING": return "Studio kończy pracę";
                case "OCCUPIED": return "Port zajmuje inny proces";
                case "UNVERIFIED": return "Nie potwierdzono właściciela Studio";
                default: return "Kontroler zgłasza błąd";
            }
        }

        private async void UpdateState(string action, bool requested, bool openAfterStatus = false, string stopInstance = null)
        {
            if (busy || closing) return;
            busy = true;
            observing = action == "status";
            ApplyControls();
            if (action != "status") status.Text = action == "start" ? "Uruchamianie Studio…" : "Zatrzymywanie Studio…";
            try
            {
                var reply = await Controller.Call(settings, action, stopInstance);
                if (closing) return;
                last = reply;
                WatchExit(reply);
                if (!reply.CanOpen || servicesRef != reply.InstanceRef)
                    health.Text = "LOCAL i SaaS: nieodczytane";
                status.Text = Label(reply.State);
                string owner = reply.Owner == "SCHEDULED" ? " · Harmonogram zadań"
                             : reply.Owner == "DIRECT" ? " · uruchomienie bezpośrednie" : "";
                detail.Text = "Port " + settings.Port + owner + (reply.Pid > 0 ? " · PID " + reply.Pid : "");
                if (reply.Reason == "SCHEDULED_COOPERATIVE_STOP_UNAVAILABLE")
                    detail.Text += " · Zatrzymywanie z ikony wymaga jednorazowego restartu Studio";
                detail.ToolTipText = reply.Reason;
                lastFinished = DateTime.UtcNow;
                if (menu.Visible || requested) ReadServices(requested);
                icon.Text = "Studio 0!n · " + status.Text;
                if (requested && action != "status")
                    Notify(reply.Refused ? "Kontroler odmówił wykonania polecenia" : status.Text,
                           reply.Refused ? reply.Reason : detail.Text);
                if (openAfterStatus && pendingStop == null)
                {
                    if (reply.CanOpen && !reply.Refused)
                        Process.Start(new ProcessStartInfo("http://127.0.0.1:" +
                            settings.Port.ToString(CultureInfo.InvariantCulture) + "/") { UseShellExecute = true });
                    else Notify(status.Text, "Nie potwierdzono działającej instancji pod tym adresem.");
                }
            }
            catch (Exception error)
            {
                if (closing) return;
                last = null;
                health.Text = "LOCAL i SaaS: nieodczytane";
                status.Text = "Nie udało się sprawdzić Studio";
                detail.Text = "Port " + settings.Port + " · sprawdź konfigurację";
                detail.ToolTipText = error.Message;
                icon.Text = "Studio 0!n · brak odpowiedzi kontrolera";
                if (requested) Notify(status.Text, error.Message);
            }
            finally
            {
                if (!closing)
                {
                    busy = false;
                    observing = false;
                    var target = pendingStop;
                    pendingStop = null;
                    ApplyControls();
                    if (target != null)
                    {
                        if (last != null && !last.Refused && last.CanStop && last.InstanceRef == target)
                        {
                            UpdateState("stop", true, false, target);
                        }
                        else
                        {
                            detail.Text += " · Nie potwierdzono instancji wybranej do zatrzymania";
                            Notify("Studio nie zostało zatrzymane", "Nie potwierdzono wybranej instancji. Sprawdź bieżący stan.");
                        }
                    }
                    if (!busy && pendingExitRefresh)
                    {
                        pendingExitRefresh = false;
                        dispatch.BeginInvoke((MethodInvoker)delegate { UpdateState("status", false); });
                    }
                }
            }
        }

        private void WatchExit(Reply reply)
        {
            if (observedProcess != null && reply.CanOpen && observedRef == reply.InstanceRef) return;
            if (observedProcess != null) { observedProcess.Dispose(); observedProcess = null; }
            observedRef = null;
            if (!reply.CanOpen || reply.Pid <= 0 || String.IsNullOrEmpty(reply.InstanceRef)) return;
            try
            {
                var observed = Process.GetProcessById(reply.Pid);
                observedProcess = observed;
                observedRef = reply.InstanceRef;
                observed.Exited += delegate {
                    try { dispatch.BeginInvoke((MethodInvoker)delegate {
                        if (closing || !Object.ReferenceEquals(observedProcess, observed)) return;
                        if (busy) pendingExitRefresh = true;
                        else UpdateState("status", false);
                    }); } catch (InvalidOperationException) { }
                };
                observed.EnableRaisingEvents = true;
            }
            catch (Exception)
            {
                if (observedProcess != null) observedProcess.Dispose();
                observedProcess = null;
                observedRef = null;
            }
        }

        private async void ReadServices(bool explicitRefresh)
        {
            if (readingServices || last == null || !last.CanOpen || String.IsNullOrEmpty(last.InstanceRef)) return;
            string identity = last.InstanceRef;
            if (!explicitRefresh && identity == servicesRef && (DateTime.UtcNow - lastServices).TotalSeconds < 15) return;
            readingServices = true;
            try
            {
                string[] states = await Task.WhenAll(Task.Run(() => Services.Local(settings.Port)),
                                                     Task.Run(() => Services.Saas(settings.Port)));
                if (!closing && last != null && last.CanOpen && last.InstanceRef == identity)
                {
                    servicesRef = identity;
                    lastServices = DateTime.UtcNow;
                    health.Text = "LOCAL: " + states[0] + " · SaaS: " + states[1];
                }
            }
            finally { readingServices = false; }
        }

        private void OpenStudio()
        {
            if (busy || closing || last == null || !last.CanOpen) return;
            UpdateState("status", true, true);
        }

        private void Notify(string title, string text)
        {
            icon.ShowBalloonTip(2500, title, text, ToolTipIcon.Info);
        }

        protected override void ExitThreadCore()
        {
            closing = true;
            clock.Stop();
            clock.Dispose();
            if (observedProcess != null) observedProcess.Dispose();
            dispatch.Dispose();
            icon.Visible = false;
            icon.Dispose();
            menu.Dispose();
            appIcon.Dispose();
            base.ExitThreadCore();
        }
    }

    // WScript.Shell can discard characters outside its ANSI code page. The W interface retains UTF-16 paths.
    [ComImport, Guid("00021401-0000-0000-C000-000000000046")]
    internal class ShellLink { }

    [ComImport, Guid("000214F9-0000-0000-C000-000000000046"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
    internal interface IShellLinkW
    {
        void GetPath([Out,MarshalAs(UnmanagedType.LPWStr)] StringBuilder file, int size, IntPtr data, uint flags);
        void GetIDList(out IntPtr id);
        void SetIDList(IntPtr id);
        void GetDescription([Out,MarshalAs(UnmanagedType.LPWStr)] StringBuilder text, int size);
        void SetDescription([MarshalAs(UnmanagedType.LPWStr)] string text);
        void GetWorkingDirectory([Out,MarshalAs(UnmanagedType.LPWStr)] StringBuilder dir, int size);
        void SetWorkingDirectory([MarshalAs(UnmanagedType.LPWStr)] string dir);
        void GetArguments([Out,MarshalAs(UnmanagedType.LPWStr)] StringBuilder args, int size);
        void SetArguments([MarshalAs(UnmanagedType.LPWStr)] string args);
        void GetHotkey(out short hotkey);
        void SetHotkey(short hotkey);
        void GetShowCmd(out int command);
        void SetShowCmd(int command);
        void GetIconLocation([Out,MarshalAs(UnmanagedType.LPWStr)] StringBuilder path, int size, out int index);
        void SetIconLocation([MarshalAs(UnmanagedType.LPWStr)] string path, int index);
        void SetRelativePath([MarshalAs(UnmanagedType.LPWStr)] string path, uint reserved);
        void Resolve(IntPtr window, uint flags);
        void SetPath([MarshalAs(UnmanagedType.LPWStr)] string path);
    }

    internal static class Shortcut
    {
        internal static void Create(string configPath, string destination)
        {
            if (!String.Equals(Path.GetExtension(destination), ".lnk", StringComparison.OrdinalIgnoreCase))
                throw new InvalidDataException("Oczekiwano skrótu Windows.");
            var config = Settings.Load(configPath);
            var link = (IShellLinkW)new ShellLink();
            try
            {
                link.SetPath(Application.ExecutablePath);
                link.SetWorkingDirectory(config.Root);
                link.SetArguments(Controller.Quote(Path.GetFullPath(configPath)));
                link.SetDescription("Studio 0!n · monitor portu " + config.Port);
                ((System.Runtime.InteropServices.ComTypes.IPersistFile)link).Save(destination, true);
            }
            finally { Marshal.FinalReleaseComObject(link); }
        }
    }

    internal static class Program
    {
        [STAThread]
        private static int Main(string[] args)
        {
            if (args.Length == 3 && args[0] == "--write-shortcut")
            {
                try { Shortcut.Create(args[1], args[2]); return 0; }
                catch (Exception) { return 1; }
            }
            Application.EnableVisualStyles();
            Application.SetCompatibleTextRenderingDefault(false);
            try
            {
                if (args.Length != 1) throw new ArgumentException("Użyj skrótu utworzonego przez instalator Studio.");
                var settings = Settings.Load(args[0]);
                bool created;
                using (var mutex = new Mutex(true, settings.InstanceName(), out created))
                {
                    if (!created) return 0;
                    try { Application.Run(new Tray(settings)); }
                    finally { mutex.ReleaseMutex(); }
                }
                return 0;
            }
            catch (Exception e)
            {
                MessageBox.Show(e.Message, "Studio 0!n · zasobnik", MessageBoxButtons.OK, MessageBoxIcon.Warning);
                return 1;
            }
        }
    }
}
