// JD Scorer Demo: a small Windows app that gets the local demo ready and says plainly what failed.
// It drives scripts/demo-ready.sh inside WSL and shows each step's status.
//
// Build + install (from Ubuntu):  make demo-app
// Settings: JDScorerDemo.ini next to the .exe, else in %LOCALAPPDATA%\\JDScorerDemo (distro=..., project=...).
// Command line:
//   JDScorerDemo.exe                          open the window and get the demo ready
//   JDScorerDemo.exe --check report.txt       no window: run the checks, write a report, exit 0/1/2
//   JDScorerDemo.exe --screenshot out.png     open, run, save a picture of the window, close
//   JDScorerDemo.exe --browser-command URL OUT  write the private-window command it would run
//   --distro NAME  --project PATH             override the .ini
//
// Written for the C# 5 compiler that ships with Windows (.NET Framework 4.x): no $"" strings, no ?.
using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Drawing;
using System.Drawing.Imaging;
using System.IO;
using System.Runtime.InteropServices;
using System.Text;
using System.Text.RegularExpressions;
using System.Threading;
using System.Windows.Forms;

[assembly: System.Reflection.AssemblyTitle("JD Scorer Demo")]
[assembly: System.Reflection.AssemblyProduct("JD Scorer Demo")]

namespace JDScorerDemo
{
    static class Program
    {
        [DllImport("user32.dll")]
        static extern bool SetProcessDPIAware();

        [STAThread]
        static int Main(string[] args)
        {
            Settings settings = Settings.Load(args);
            string dump = Settings.Arg(args, "--accounts-dump"); // testing: <markdown file> <output file>
            if (dump != null) { File.WriteAllText(args[args.Length - 1], AccountsForm.Dump(File.ReadAllText(dump))); return 0; }
            string browser = Settings.Arg(args, "--browser-command"); // testing: <url> <out file>; opens nothing
            if (browser != null)
            {
                string[] cmd = Browser.PrivateCommand(browser);
                File.WriteAllText(args[args.Length - 1], cmd == null ? "normal tab: " + browser : cmd[0] + " " + cmd[1]);
                return 0;
            }
            string check = Settings.Arg(args, "--check");
            if (check != null) return Headless(settings, check);

            try { SetProcessDPIAware(); } catch { }
            Application.EnableVisualStyles();
            Application.SetCompatibleTextRenderingDefault(false);
            Application.Run(new LauncherForm(settings, Settings.Arg(args, "--screenshot")));
            return 0;
        }

        // Runs the same checks without a window and writes the report: 0 ready, 1 failed, 2 ready with warnings.
        static int Headless(Settings settings, string reportPath)
        {
            Runner runner = new Runner(settings);
            string result = "fail";
            ManualResetEvent finished = new ManualResetEvent(false);
            runner.Done += delegate(string r) { result = r; finished.Set(); };
            runner.Start("ready");
            finished.WaitOne();
            File.WriteAllText(reportPath, runner.Report(), new UTF8Encoding(false));
            return result == "ok" ? 0 : result == "warn" ? 2 : 1;
        }
    }

    // ------------------------------------------------------------------ browser

    // Opens a URL in a private window of the default browser, so a demo login leaves
    // nothing behind (no saved session, no history). The sign-in link still signs in.
    static class Browser
    {
        // exe + arguments, or null when no browser with a private mode is found.
        public static string[] PrivateCommand(string url)
        {
            string exe = DefaultBrowserExe();
            string flag = exe == null ? null : PrivateFlag(exe);
            if (flag == null)
            {
                exe = EdgeExe(); // part of every Windows 10/11
                flag = exe == null ? null : "--inprivate";
            }
            if (flag == null) return null;
            return new string[] { exe, flag + " \"" + url + "\"" };
        }

        public static void Open(string url, bool privately)
        {
            string[] cmd = privately ? PrivateCommand(url) : null;
            if (cmd == null) { Process.Start(url); return; }
            Process.Start(new ProcessStartInfo(cmd[0], cmd[1]) { UseShellExecute = false });
        }

        static string PrivateFlag(string exe)
        {
            string name = Path.GetFileName(exe).ToLowerInvariant();
            if (name == "msedge.exe") return "--inprivate";
            if (name == "firefox.exe") return "-private-window";
            if (name == "chrome.exe" || name == "brave.exe" || name == "vivaldi.exe" || name == "chromium.exe") return "--incognito";
            if (name == "opera.exe" || name == "launcher.exe") return "--private";
            return null;
        }

        static string DefaultBrowserExe()
        {
            try
            {
                string progId = null;
                using (Microsoft.Win32.RegistryKey k = Microsoft.Win32.Registry.CurrentUser.OpenSubKey(
                    @"Software\Microsoft\Windows\Shell\Associations\UrlAssociations\http\UserChoice"))
                    if (k != null) progId = k.GetValue("ProgId") as string;
                if (string.IsNullOrEmpty(progId)) return null;
                string command = null;
                using (Microsoft.Win32.RegistryKey k = Microsoft.Win32.Registry.ClassesRoot.OpenSubKey(progId + @"\shell\open\command"))
                    if (k != null) command = k.GetValue("") as string;
                if (string.IsNullOrEmpty(command)) return null;
                command = command.Trim();
                string exe = command.StartsWith("\"")
                    ? command.Substring(1, command.IndexOf('"', 1) - 1)
                    : command.Split(' ')[0];
                return File.Exists(exe) ? exe : null;
            }
            catch { return null; }
        }

        static string EdgeExe()
        {
            foreach (string root in new string[] {
                Environment.GetEnvironmentVariable("ProgramFiles(x86)"), Environment.GetEnvironmentVariable("ProgramFiles") })
            {
                if (string.IsNullOrEmpty(root)) continue;
                string exe = Path.Combine(root, @"Microsoft\Edge\Application\msedge.exe");
                if (File.Exists(exe)) return exe;
            }
            return null;
        }
    }

    // ------------------------------------------------------------------ settings

    class Settings
    {
        public string Distro = "";                 // empty: Ubuntu-24.04 if present, else the first Ubuntu
        public string Project = "~/code/jd-scorer"; // path inside WSL
        public string AppUrl = "http://localhost:5173";

        public static string Arg(string[] args, string name)
        {
            for (int i = 0; i < args.Length - 1; i++)
                if (args[i] == name) return args[i + 1];
            return null;
        }

        public static Settings Load(string[] args)
        {
            Settings s = new Settings();
            // Next to the .exe, else the installed copy's (so the .exe can sit on the Desktop on its own).
            string ini = Path.Combine(AppDomain.CurrentDomain.BaseDirectory, "JDScorerDemo.ini");
            if (!File.Exists(ini))
                ini = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),
                                   "JDScorerDemo\\JDScorerDemo.ini");
            if (File.Exists(ini))
            {
                foreach (string raw in File.ReadAllLines(ini))
                {
                    string line = raw.Trim();
                    int eq = line.IndexOf('=');
                    if (line.StartsWith("#") || eq < 1) continue;
                    string key = line.Substring(0, eq).Trim().ToLowerInvariant();
                    string val = line.Substring(eq + 1).Trim();
                    if (key == "distro") s.Distro = val;
                    else if (key == "project") s.Project = val;
                    else if (key == "app_url") s.AppUrl = val;
                }
            }
            string d = Arg(args, "--distro"); if (d != null) s.Distro = d;
            string p = Arg(args, "--project"); if (p != null) s.Project = p;
            return s;
        }

        // The project path as a bash expression ("~/x" -> "$HOME/x"), safe inside double quotes.
        public string ProjectExpr()
        {
            string p = Project.Replace("\"", "");
            if (p == "~") return "$HOME";
            if (p.StartsWith("~/")) return "$HOME/" + p.Substring(2);
            return p;
        }
    }

    // ------------------------------------------------------------------ runner

    class Runner
    {
        public static readonly string[][] Steps = new string[][] {
            new string[] { "wsl", "Windows and Ubuntu (WSL)" },
            new string[] { "tools", "Tools" },
            new string[] { "deps", "Settings and packages" },
            new string[] { "docker", "Docker" },
            new string[] { "postgres", "Postgres" },
            new string[] { "migrate", "Database" },
            new string[] { "derive", "Openings' skills" },
            new string[] { "api", "API" },
            new string[] { "web", "Web app" },
            new string[] { "accounts", "Demo sign-ins" },
            new string[] { "llm", "LLM" },
        };

        public event Action<string> Line;                  // a log line
        public event Action<string, string, string> Step;  // id, state (run/ok/warn/fail), message
        public event Action<string> Hint;                  // what to do
        public event Action<string> Info;                  // one line to show under the result
        public event Action<string[]> Login;               // key, label, email, password, url
        public event Action<string> Done;                  // ok / warn / fail

        readonly Settings settings;
        public string Distro = "";
        readonly StringBuilder log = new StringBuilder();
        readonly Dictionary<string, string[]> states = new Dictionary<string, string[]>();
        readonly List<string> hints = new List<string>();
        string mode = "";
        string result = "";
        Process proc;
        static readonly Regex Ansi = new Regex(@"\x1B\[[0-9;?]*[ -/]*[@-~]");

        public Runner(Settings s) { settings = s; }

        public bool Busy { get { return proc != null; } }

        public static string WslExe()
        {
            string win = Environment.GetFolderPath(Environment.SpecialFolder.Windows);
            string[] candidates = {
                Path.Combine(win, "System32\\wsl.exe"),
                Path.Combine(win, "Sysnative\\wsl.exe"), // when running as a 32-bit process
            };
            foreach (string c in candidates) if (File.Exists(c)) return c;
            return null;
        }

        // mode: ready / stop / rebuild, or "cat:<file>" to read a project file.
        public void Start(string m)
        {
            mode = m;
            result = "";
            hints.Clear();
            states.Clear();
            lock (log) log.Length = 0;
            Thread t = new Thread(Work);
            t.IsBackground = true;
            t.Start();
        }

        public void Cancel()
        {
            Process p = proc;
            if (p != null) { try { p.Kill(); } catch { } }
        }

        void Emit(string line) { lock (log) log.AppendLine(line); if (Line != null) Line(line); }
        void SetStep(string id, string state, string msg)
        {
            states[id] = new string[] { state, msg };
            if (Step != null) Step(id, state, msg);
        }
        void SetHint(string h) { hints.Add(h); if (Hint != null) Hint(h); }
        void Finish(string r) { result = r; if (Done != null) Done(r); }

        void Work()
        {
            try
            {
                if (!PreCheck()) { Finish("fail"); return; }
                RunScript();
            }
            catch (Exception ex)
            {
                Emit("Unexpected error: " + ex);
                SetHint("The app hit an unexpected error. Copy the report and paste it to Claude.");
                Finish("fail");
            }
        }

        // WSL is installed, the distro exists and the project is there.
        bool PreCheck()
        {
            bool ready = mode == "ready";
            if (ready) SetStep("wsl", "run", "Checking WSL and Ubuntu");
            string wsl = WslExe();
            if (wsl == null)
            {
                SetStep("wsl", "fail", "WSL is not installed");
                SetHint("Run scripts\\setup-windows.ps1 once in an Administrator PowerShell, restart, then retry (see README).");
                return false;
            }

            string list;
            int code = Capture(wsl, "-l -q", 30000, out list);
            List<string> distros = new List<string>();
            foreach (string l in list.Split('\n'))
            {
                string n = l.Trim();
                if (n.Length > 0) distros.Add(n);
            }
            if (code != 0 || distros.Count == 0)
            {
                Emit(list);
                SetStep("wsl", "fail", "No Linux distro is installed in WSL");
                SetHint("Run scripts\\setup-windows.ps1 once in an Administrator PowerShell, restart, then retry (see README).");
                return false;
            }

            Distro = settings.Distro;
            if (Distro == "")
            {
                if (distros.Contains("Ubuntu-24.04")) Distro = "Ubuntu-24.04";
                else foreach (string d in distros) if (d.StartsWith("Ubuntu")) { Distro = d; break; }
            }
            if (Distro == "" || !distros.Contains(Distro))
            {
                SetStep("wsl", "fail", "Ubuntu not found in WSL (found: " + string.Join(", ", distros.ToArray()) + ")");
                SetHint("Install it with scripts\\setup-windows.ps1, or set distro= in JDScorerDemo.ini next to this app.");
                return false;
            }

            string outText;
            code = Capture(wsl, BashArgs("test -f \"" + settings.ProjectExpr() + "/scripts/demo-ready.sh\" && echo found"),
                           120000, out outText);
            if (!outText.Contains("found"))
            {
                Emit(outText);
                if (code == -1)
                {
                    SetStep("wsl", "fail", Distro + " did not respond within 2 minutes");
                    SetHint("Restart WSL: open PowerShell and run  wsl --shutdown , then retry.");
                }
                else
                {
                    SetStep("wsl", "fail", "Project not found at " + settings.Project + " in " + Distro);
                    SetHint("Run the one-time setup in Ubuntu (bash scripts/setup-wsl.sh), or set project= in JDScorerDemo.ini next to this app.");
                }
                return false;
            }
            if (ready) SetStep("wsl", "ok", Distro + ", project at " + settings.Project);
            return true;
        }

        void RunScript()
        {
            string cmd;
            if (mode.StartsWith("cat:"))
                cmd = "cd \"" + settings.ProjectExpr() + "\" && cat " + mode.Substring(4);
            else
                cmd = "export NO_COLOR=1 FORCE_COLOR=0 TERM=dumb; cd \"" + settings.ProjectExpr() +
                      "\" && bash scripts/demo-ready.sh " + mode;

            ProcessStartInfo psi = NewPsi(WslExe(), BashArgs(cmd));
            Process p = Process.Start(psi);
            proc = p;
            p.ErrorDataReceived += delegate(object s, DataReceivedEventArgs e) { if (e.Data != null) Handle(e.Data); };
            p.BeginErrorReadLine();
            string line;
            while ((line = p.StandardOutput.ReadLine()) != null)
            {
                Handle(line);
                if (result != "") break; // @@done seen: don't wait on anything the script left running
            }
            int code = p.WaitForExit(5000) ? p.ExitCode : 0;
            proc = null;

            if (mode.StartsWith("cat:")) { Finish(code == 0 ? "ok" : "fail"); return; }
            if (result == "")
            {
                SetHint("The setup script stopped unexpectedly (exit code " + code + "). Copy the report and paste it to Claude.");
                Finish(code == 0 ? "warn" : "fail");
            }
        }

        void Handle(string raw)
        {
            string line = Ansi.Replace(raw.Replace("\0", ""), "").TrimEnd('\r');
            if (line.StartsWith("@@step|"))
            {
                string[] parts = line.Split(new char[] { '|' }, 4);
                if (parts.Length == 4)
                {
                    SetStep(parts[1], parts[2], parts[3]);
                    string mark = parts[2] == "ok" ? "OK  " : parts[2] == "warn" ? "!!  " : parts[2] == "fail" ? "XX  " : "->  ";
                    Emit(mark + parts[3]);
                }
            }
            else if (line.StartsWith("@@hint|")) { SetHint(line.Substring(7)); Emit("hint: " + line.Substring(7)); }
            else if (line.StartsWith("@@info|")) { if (Info != null) Info(line.Substring(7)); }
            else if (line.StartsWith("@@login|"))
            {
                string[] parts = line.Substring(8).Split('|');
                if (parts.Length == 5 && Login != null) Login(parts);
            }
            else if (line.StartsWith("@@done|")) Finish(line.Substring(7).Trim());
            else Emit(line);
        }

        public string BashArgs(string cmd)
        {
            return "-d " + Distro + " -e bash -c \"" + cmd.Replace("\"", "\\\"") + "\"";
        }

        static ProcessStartInfo NewPsi(string exe, string args)
        {
            ProcessStartInfo psi = new ProcessStartInfo(exe, args);
            psi.UseShellExecute = false;
            psi.CreateNoWindow = true;
            psi.RedirectStandardOutput = true;
            psi.RedirectStandardError = true;
            psi.StandardOutputEncoding = Encoding.UTF8;
            psi.StandardErrorEncoding = Encoding.UTF8;
            psi.EnvironmentVariables["WSL_UTF8"] = "1"; // wsl.exe's own messages in UTF-8, not UTF-16
            return psi;
        }

        // Run and collect all output; -1 on timeout.
        static int Capture(string exe, string args, int timeoutMs, out string output)
        {
            Process p = Process.Start(NewPsi(exe, args));
            StringBuilder sb = new StringBuilder();
            p.OutputDataReceived += delegate(object s, DataReceivedEventArgs e) { if (e.Data != null) lock (sb) sb.AppendLine(e.Data); };
            p.ErrorDataReceived += delegate(object s, DataReceivedEventArgs e) { if (e.Data != null) lock (sb) sb.AppendLine(e.Data); };
            p.BeginOutputReadLine();
            p.BeginErrorReadLine();
            if (!p.WaitForExit(timeoutMs))
            {
                try { p.Kill(); } catch { }
                lock (sb) output = sb.ToString().Replace("\0", "");
                return -1;
            }
            p.WaitForExit();
            lock (sb) output = sb.ToString().Replace("\0", "");
            return p.ExitCode;
        }

        // Keeps Ubuntu running while the window is open (WSL can shut down once no Windows program uses it).
        public Process StartKeepAlive()
        {
            if (WslExe() == null || Distro == "") return null;
            ProcessStartInfo psi = new ProcessStartInfo(WslExe(), "-d " + Distro + " -e sleep infinity");
            psi.UseShellExecute = false;
            psi.CreateNoWindow = true;
            return Process.Start(psi);
        }

        static string WindowsVersion()
        {
            try
            {
                const string key = "HKEY_LOCAL_MACHINE\\SOFTWARE\\Microsoft\\Windows NT\\CurrentVersion";
                return Microsoft.Win32.Registry.GetValue(key, "ProductName", "Windows") + " (build " +
                       Microsoft.Win32.Registry.GetValue(key, "CurrentBuild", "?") + ")";
            }
            catch { return Environment.OSVersion.VersionString; }
        }

        public string LogText() { lock (log) return log.ToString(); }

        public string Report()
        {
            StringBuilder sb = new StringBuilder();
            sb.AppendLine("JD Scorer demo report  " + DateTime.Now.ToString("yyyy-MM-dd HH:mm:ss"));
            sb.AppendLine("Result: " + (result == "" ? "unfinished" : result) + "   action: " + mode);
            sb.AppendLine("Windows: " + WindowsVersion() + "   WSL distro: " + Distro +
                          "   project: " + settings.Project);
            sb.AppendLine();
            foreach (string[] s in Steps)
            {
                string[] st;
                if (states.TryGetValue(s[0], out st))
                    sb.AppendLine(string.Format("  {0,-6} {1,-26} {2}", st[0].ToUpperInvariant(), s[1], st[1]));
            }
            foreach (KeyValuePair<string, string[]> kv in states)
            {
                bool known = false;
                foreach (string[] s in Steps) if (s[0] == kv.Key) known = true;
                if (!known) sb.AppendLine(string.Format("  {0,-6} {1,-26} {2}", kv.Value[0].ToUpperInvariant(), kv.Key, kv.Value[1]));
            }
            if (hints.Count > 0)
            {
                sb.AppendLine();
                foreach (string h in hints) sb.AppendLine("What to do: " + h);
            }
            sb.AppendLine();
            sb.AppendLine("---- log ----");
            sb.Append(LogText());
            return sb.ToString();
        }
    }

    // ------------------------------------------------------------------ window

    class LauncherForm : Form
    {
        // "Paper & Ink" (docs/design-system.md), light tokens converted to RGB.
        static readonly Color Paper = Color.FromArgb(251, 250, 248);
        static readonly Color Ink = Color.FromArgb(27, 23, 21);
        static readonly Color Muted = Color.FromArgb(109, 104, 99);
        static readonly Color Primary = Color.FromArgb(61, 76, 184);
        static readonly Color Border = Color.FromArgb(229, 227, 223);
        static readonly Color Good = Color.FromArgb(26, 138, 81);
        static readonly Color Amber = Color.FromArgb(200, 128, 13);
        static readonly Color Bad = Color.FromArgb(208, 44, 42);

        readonly Settings settings;
        readonly Runner runner;
        readonly string screenshotPath;
        Process keepAlive;

        Label headline, hintLabel, infoLabel;
        FlowLayoutPanel loginPanel;
        CheckBox privateBox;
        readonly ToolTip tips = new ToolTip();
        Panel hintPanel;
        ListView list;
        TextBox logBox;
        CheckBox showLog;
        SplitContainer split;
        Button btnReady, btnOpen, btnAccounts, btnRebuild, btnStop, btnCopy;
        readonly Dictionary<string, ListViewItem> rows = new Dictionary<string, ListViewItem>();
        string currentMode = "";
        string failedStep = null;
        float scale = 1f;

        int Px(int v) { return (int)(v * scale); }

        public LauncherForm(Settings s, string screenshot)
        {
            settings = s;
            screenshotPath = screenshot;
            runner = new Runner(s);
            runner.Line += delegate(string l) { Ui(delegate { AppendLog(l); }); };
            runner.Step += delegate(string id, string st, string msg) { Ui(delegate { ShowStep(id, st, msg); }); };
            runner.Hint += delegate(string h) { Ui(delegate { ShowHint(h); }); };
            runner.Info += delegate(string i) { Ui(delegate { infoLabel.Text = i; infoLabel.Visible = true; }); };
            runner.Login += delegate(string[] l) { Ui(delegate { AddLogin(l); }); };
            runner.Done += delegate(string r) { Ui(delegate { Finished(r); }); };

            Text = "JD Scorer Demo";
            Font = new Font("Segoe UI", 10f);
            BackColor = Paper;
            ForeColor = Ink;
            AutoScaleMode = AutoScaleMode.Dpi;
            using (Graphics g = CreateGraphics()) scale = g.DpiX / 96f;
            ClientSize = new Size(Px(920), Px(660));
            MinimumSize = new Size(Px(760), Px(520));
            StartPosition = FormStartPosition.CenterScreen;
            try { Icon = Icon.ExtractAssociatedIcon(Application.ExecutablePath); } catch { }

            Build();
            Load += delegate { Run("ready"); };
            FormClosing += OnClosing;
        }

        void Ui(MethodInvoker a)
        {
            if (IsDisposed) return;
            try { BeginInvoke(a); } catch (InvalidOperationException) { }
        }

        void Build()
        {
            // Header
            Panel header = new Panel { Dock = DockStyle.Top, Height = Px(56), Padding = new Padding(20, 14, 20, 6) };
            headline = new Label { Dock = DockStyle.Fill, Font = new Font("Segoe UI Semibold", 15f), Text = "Starting…" };
            header.Controls.Add(headline);

            // Sign-in line (from the script once the stack is up)
            Panel infoPanel = new Panel { Dock = DockStyle.Top, Height = Px(28), Padding = new Padding(22, 0, 20, 4) };
            infoLabel = new Label { Dock = DockStyle.Fill, Font = new Font("Segoe UI Semibold", 10.5f), ForeColor = Primary, Visible = false, Cursor = Cursors.Hand };
            infoLabel.Click += delegate { Run("cat:docs/demo-accounts.md"); };
            infoPanel.Controls.Add(infoLabel);

            // "Open as": one button per demo login (from the script), each in a new tab on its
            // own host (ops.localhost, ...), so they stay signed in side by side.
            loginPanel = new FlowLayoutPanel { Dock = DockStyle.Top, Height = Px(48), Padding = new Padding(16, 2, 16, 6), WrapContents = false, Visible = false };

            // What to do
            hintPanel = new Panel { Dock = DockStyle.Top, Padding = new Padding(20, 10, 20, 10), Visible = false, Height = Px(52) };
            hintLabel = new Label { Dock = DockStyle.Fill, Font = new Font("Segoe UI", 10f) };
            hintPanel.Controls.Add(hintLabel);

            // Steps + log
            list = new ListView
            {
                View = View.Details, FullRowSelect = true, HeaderStyle = ColumnHeaderStyle.None,
                BorderStyle = BorderStyle.None, BackColor = Color.White, Dock = DockStyle.Fill,
                MultiSelect = false,
            };
            list.SmallImageList = new ImageList { ImageSize = new Size(1, Px(28)) }; // row height
            list.Columns.Add("Step", Px(220));
            list.Columns.Add("State", Px(100));
            list.Columns.Add("Details", Px(440));
            foreach (string[] st in Runner.Steps) AddRow(st[0], st[1]);
            list.Resize += delegate { FitColumns(); };

            logBox = new TextBox
            {
                Multiline = true, ReadOnly = true, ScrollBars = ScrollBars.Both, WordWrap = false,
                Dock = DockStyle.Fill, Font = new Font("Consolas", 9f), BackColor = Color.White, BorderStyle = BorderStyle.None,
            };

            split = new SplitContainer { Dock = DockStyle.Fill, Orientation = Orientation.Horizontal, Panel2Collapsed = true, BackColor = Border };
            split.Panel1.Controls.Add(list);
            split.Panel2.Controls.Add(logBox);
            Panel body = new Panel { Dock = DockStyle.Fill, Padding = new Padding(20, 4, 20, 8) };
            body.Controls.Add(split);

            // Buttons
            FlowLayoutPanel bar = new FlowLayoutPanel { Dock = DockStyle.Bottom, Height = Px(56), Padding = new Padding(16, 8, 16, 8), WrapContents = false };
            btnReady = MakeButton("Get demo ready", true, delegate { Run("ready"); });
            btnOpen = MakeButton("Open app", false, delegate { OpenApp(); });
            btnAccounts = MakeButton("Accounts", false, delegate { Run("cat:docs/demo-accounts.md"); });
            btnRebuild = MakeButton("Rebuild demo data", false, delegate { Rebuild(); });
            btnStop = MakeButton("Stop", false, delegate { Run("stop"); });
            btnCopy = MakeButton("Copy report", false, delegate { CopyReport(); });
            showLog = new CheckBox { Text = "Show log", AutoSize = true, Margin = new Padding(12, 10, 0, 0) };
            showLog.CheckedChanged += delegate { SetLogVisible(showLog.Checked); };
            bar.Controls.AddRange(new Control[] { btnReady, btnOpen, btnAccounts, btnRebuild, btnStop, btnCopy, showLog });

            Controls.Add(body);
            Controls.Add(hintPanel);
            Controls.Add(loginPanel);
            Controls.Add(infoPanel);
            Controls.Add(header);
            Controls.Add(bar);
        }

        void FitColumns()
        {
            int rest = list.ClientSize.Width - list.Columns[0].Width - list.Columns[1].Width - 4;
            list.Columns[2].Width = Math.Max(Px(160), rest);
        }

        Button MakeButton(string text, bool primary, EventHandler onClick)
        {
            Button b = new Button
            {
                Text = text, AutoSize = true, Height = Px(34), FlatStyle = FlatStyle.Flat,
                Margin = new Padding(4), Padding = new Padding(8, 2, 8, 2), Cursor = Cursors.Hand,
                BackColor = primary ? Primary : Color.White, ForeColor = primary ? Color.White : Ink,
            };
            b.FlatAppearance.BorderColor = primary ? Primary : Border;
            b.Click += onClick;
            return b;
        }

        void AddRow(string id, string title)
        {
            ListViewItem it = new ListViewItem(title) { UseItemStyleForSubItems = false };
            it.SubItems.Add("");
            it.SubItems.Add("");
            it.SubItems[2].ForeColor = Muted;
            list.Items.Add(it);
            rows[id] = it;
        }

        void ResetRows()
        {
            foreach (ListViewItem it in rows.Values) { it.SubItems[1].Text = ""; it.SubItems[2].Text = ""; }
        }

        void ShowStep(string id, string state, string msg)
        {
            ListViewItem it;
            if (!rows.TryGetValue(id, out it))
            {
                AddRow(id, id == "stop" ? "Stop" : id == "rebuild" ? "Demo data" : id);
                it = rows[id];
            }
            string label; Color c;
            switch (state)
            {
                case "ok": label = "✓  OK"; c = Good; break;
                case "warn": label = "!  Check"; c = Amber; break;
                case "fail": label = "✗  Failed"; c = Bad; break;
                default: label = "…  Working"; c = Primary; break;
            }
            it.SubItems[1].Text = label;
            it.SubItems[1].ForeColor = c;
            it.SubItems[2].Text = msg;
            if (state == "fail") failedStep = id;
            it.EnsureVisible();
        }

        void ShowHint(string h)
        {
            hintLabel.Text = "What to do:  " + h;
            hintPanel.Visible = true;
        }

        void AppendLog(string line)
        {
            logBox.AppendText(line + Environment.NewLine);
        }

        void SetLogVisible(bool on)
        {
            split.Panel2Collapsed = !on;
            if (on)
            {
                int rowsHeight = list.Items.Count * Px(28) + Px(8); // all steps stay visible above the log
                split.SplitterDistance = Math.Max(Px(120), Math.Min(rowsHeight, split.Height - Px(120)));
            }
            if (showLog.Checked != on) showLog.Checked = on;
            if (failedStep != null && rows.ContainsKey(failedStep)) rows[failedStep].EnsureVisible();
        }

        void SetBusy(bool busy)
        {
            foreach (Button b in new Button[] { btnReady, btnAccounts, btnRebuild, btnStop }) b.Enabled = !busy;
            UseWaitCursor = false;
        }

        void Run(string mode)
        {
            if (runner.Busy) return;
            currentMode = mode;
            hintPanel.Visible = false;
            logBox.Clear();
            if (mode == "ready") { ResetRows(); ClearLogins(); }
            failedStep = null;
            headline.ForeColor = Ink;
            headline.Text = mode == "ready" ? "Getting the demo ready…" :
                            mode == "stop" ? "Stopping…" :
                            mode == "rebuild" ? "Rebuilding demo data… (can take a few minutes)" : "Loading…";
            SetBusy(true);
            runner.Start(mode);
        }

        void Finished(string result)
        {
            SetBusy(false);
            if (currentMode.StartsWith("cat:"))
            {
                headline.Text = result == "ok" ? "Ready" : "Could not read the accounts list";
                if (result == "ok") new AccountsForm(runner.LogText(), Font, scale).ShowDialog(this);
                else SetLogVisible(true);
                return;
            }

            if (result == "ok")
            {
                headline.ForeColor = Good;
                headline.Text = currentMode == "stop" ? "Stopped. Data is kept." :
                                currentMode == "rebuild" ? "Demo data rebuilt." : "✓  Ready for the demo";
            }
            else if (result == "warn")
            {
                headline.ForeColor = Amber;
                headline.Text = currentMode == "ready" ? "!  Running, but check the note below" : "!  Done, check the note below";
            }
            else
            {
                headline.ForeColor = Bad;
                headline.Text = "✗  Something failed. See what to do below.";
                SetLogVisible(true);
            }

            if (currentMode == "stop") StopKeepAlive();
            if (currentMode == "ready" && result != "fail")
            {
                if (keepAlive == null || keepAlive.HasExited) keepAlive = runner.StartKeepAlive();
                if (screenshotPath == null) OpenApp();
            }

            if (screenshotPath != null)
            {
                System.Windows.Forms.Timer t = new System.Windows.Forms.Timer { Interval = 600 };
                t.Tick += delegate { t.Stop(); SaveScreenshot(); };
                t.Start();
            }
        }

        void SaveScreenshot()
        {
            using (Bitmap bmp = new Bitmap(Width, Height))
            {
                DrawToBitmap(bmp, new Rectangle(0, 0, Width, Height));
                bmp.Save(screenshotPath, ImageFormat.Png);
            }
            File.WriteAllText(Path.ChangeExtension(screenshotPath, ".txt"), runner.Report(), new UTF8Encoding(false));
            StopKeepAlive();
            FormClosing -= OnClosing;
            Close();
        }

        void ClearLogins()
        {
            loginPanel.Controls.Clear();
            loginPanel.Visible = false;
        }

        // parts: key, label, email, password, url (the url signs in and opens the app)
        void AddLogin(string[] parts)
        {
            if (loginPanel.Controls.Count == 0)
            {
                loginPanel.Controls.Add(new Label { Text = "Open as", AutoSize = true, ForeColor = Muted, Margin = new Padding(6, 12, 6, 0) });
                // After the buttons (re-added below): private by default, so nothing is left signed in.
                if (privateBox == null)
                {
                    privateBox = new CheckBox { Text = "Private window", Checked = true, AutoSize = true, Margin = new Padding(12, 11, 0, 0) };
                    tips.SetToolTip(privateBox, "Incognito / InPrivate: signed in for this window only, nothing saved");
                }
            }
            string url = parts[4];
            Button b = MakeButton(parts[1], false, delegate
            {
                try { Browser.Open(url, privateBox.Checked); }
                catch (Exception ex) { MessageBox.Show(this, "Could not open the browser: " + ex.Message, Text); }
            });
            tips.SetToolTip(b, parts[2] + "  /  " + parts[3] + "\nOpens signed in");
            loginPanel.Controls.Remove(privateBox);
            loginPanel.Controls.Add(b);
            loginPanel.Controls.Add(privateBox);
            loginPanel.Visible = true;
        }

        void OpenApp()
        {
            try { Process.Start(settings.AppUrl); }
            catch (Exception ex) { MessageBox.Show(this, "Could not open the browser: " + ex.Message, Text); }
        }

        void Rebuild()
        {
            DialogResult r = MessageBox.Show(this,
                "Rebuild the demo data?\n\nThis runs make demo, make demo-candidates and make demo-plans (institutes, students on their own plans, the admin console). In manual LLM mode, new scoring waits until Claude Code answers the pending prompts.",
                "Rebuild demo data", MessageBoxButtons.OKCancel, MessageBoxIcon.Question);
            if (r == DialogResult.OK) Run("rebuild");
        }

        void CopyReport()
        {
            try
            {
                Clipboard.SetText(runner.Report());
                headline.ForeColor = Ink;
                headline.Text = "Report copied. Paste it to Claude.";
            }
            catch (Exception ex) { MessageBox.Show(this, "Could not copy: " + ex.Message, Text); }
        }

        void StopKeepAlive()
        {
            if (keepAlive != null) { try { if (!keepAlive.HasExited) keepAlive.Kill(); } catch { } keepAlive = null; }
        }

        void OnClosing(object sender, FormClosingEventArgs e)
        {
            if (keepAlive != null && !keepAlive.HasExited)
            {
                DialogResult r = MessageBox.Show(this,
                    "Keep this window open (minimised) during the demo: it keeps Ubuntu running.\n\nClose anyway? The app keeps running until Windows shuts Ubuntu down.",
                    Text, MessageBoxButtons.YesNo, MessageBoxIcon.Question);
                if (r != DialogResult.Yes) { e.Cancel = true; return; }
            }
            runner.Cancel();
            StopKeepAlive();
        }
    }

    // ------------------------------------------------------------------ accounts

    // Every demo sign-in, read from docs/demo-accounts.md (its tables), with copy buttons.
    class AccountsForm : Form
    {
        class Account { public string Group, Email, Password, About; }

        static readonly Regex Backticked = new Regex("`([^`]+)`");
        static readonly Regex SectionPassword = new Regex(@"(?:passwords? (?:are|is)|uses the password) `([^`]+)`", RegexOptions.IgnoreCase);

        static List<Account> Parse(string md)
        {
            List<Account> list = new List<Account>();
            string group = "", sectionPassword = "";
            foreach (string raw in md.Replace("\r", "").Split('\n'))
            {
                string line = raw.Trim();
                if (line.StartsWith("## ")) { group = line.Substring(3).Trim(); sectionPassword = ""; continue; }
                Match m = SectionPassword.Match(line);
                if (m.Success) sectionPassword = m.Groups[1].Value;
                if (!line.StartsWith("|") || group == "Where to look") continue;
                string[] cells = line.Trim('|').Split('|');
                Account a = new Account { Group = group };
                List<string> about = new List<string>();
                foreach (string c in cells)
                {
                    string cell = c.Trim();
                    string plain = Backticked.Replace(cell, "$1").Replace("**", "");
                    if (a.Email == null && plain.Contains("@") && !plain.Contains("…") && !plain.Contains(" ")) a.Email = plain;
                    else if (a.Password == null && cell.StartsWith("`") && cell.EndsWith("`")) a.Password = plain;
                    else if (plain.Length > 0) about.Add(plain);
                }
                if (a.Email == null) continue;
                if (a.Password == null) a.Password = sectionPassword;
                a.About = string.Join(" · ", about.ToArray());
                list.Add(a);
            }
            return list;
        }

        readonly ListView view;
        List<Account> accounts;
        readonly Label status;

        public AccountsForm(string markdown, Font font, float scale)
        {
            Text = "Demo accounts";
            Font = font;
            BackColor = Color.FromArgb(251, 250, 248);
            ClientSize = new Size((int)(1000 * scale), (int)(560 * scale));
            StartPosition = FormStartPosition.CenterParent;

            view = new ListView
            {
                View = View.Details, FullRowSelect = true, MultiSelect = false, Dock = DockStyle.Fill,
                BorderStyle = BorderStyle.None, BackColor = Color.White, ShowGroups = true,
            };
            view.SmallImageList = new ImageList { ImageSize = new Size(1, (int)(26 * scale)) };
            view.Columns.Add("Email", (int)(330 * scale));
            view.Columns.Add("Password", (int)(110 * scale));
            view.Columns.Add("What it shows", (int)(520 * scale));

            Dictionary<string, ListViewGroup> groups = new Dictionary<string, ListViewGroup>();
            foreach (Account a in Parse(markdown))
            {
                ListViewGroup g;
                if (!groups.TryGetValue(a.Group, out g)) { g = new ListViewGroup(a.Group); groups[a.Group] = g; view.Groups.Add(g); }
                ListViewItem it = new ListViewItem(new string[] { a.Email, a.Password, a.About }, g);
                it.Tag = a;
                view.Items.Add(it);
            }
            if (view.Items.Count > 0) view.Items[0].Selected = true;
            view.DoubleClick += delegate { Copy(true); };

            FlowLayoutPanel bar = new FlowLayoutPanel { Dock = DockStyle.Bottom, Height = (int)(54 * scale), Padding = new Padding(12, 8, 12, 8) };
            bar.Controls.Add(MakeButton("Copy email", delegate { Copy(true); }));
            bar.Controls.Add(MakeButton("Copy password", delegate { Copy(false); }));
            bar.Controls.Add(MakeButton("Open sign-in page", delegate { try { Process.Start("http://localhost:5173/login"); } catch { } }));
            bar.Controls.Add(MakeButton("Copy all", delegate { CopyAll(); }));
            bar.Controls.Add(MakeButton("Where to look", delegate { ShowPlain("Where to look", WhereToLook(markdown)); }));
            status = new Label { AutoSize = true, Margin = new Padding(12, 10, 0, 0), ForeColor = Color.FromArgb(109, 104, 99) };
            bar.Controls.Add(status);
            status.Text = view.Items.Count + " accounts. Double-click a row to copy its email.";
            accounts = Parse(markdown);

            Panel body = new Panel { Dock = DockStyle.Fill, Padding = new Padding(16, 12, 16, 4) };
            body.Controls.Add(view);
            Controls.Add(body);
            Controls.Add(bar);
        }

        Button MakeButton(string text, EventHandler click)
        {
            Button b = new Button { Text = text, AutoSize = true, FlatStyle = FlatStyle.Flat, BackColor = Color.White, Margin = new Padding(4), Padding = new Padding(8, 2, 8, 2) };
            b.FlatAppearance.BorderColor = Color.FromArgb(229, 227, 223);
            b.Click += click;
            return b;
        }

        void Copy(bool email)
        {
            if (view.SelectedItems.Count == 0) return;
            Account a = (Account)view.SelectedItems[0].Tag;
            string v = email ? a.Email : a.Password;
            if (string.IsNullOrEmpty(v)) { status.Text = "No password recorded for this account."; return; }
            try { Clipboard.SetText(v); status.Text = "Copied: " + v; } catch (Exception ex) { status.Text = ex.Message; }
        }

        // Aligned plain text, grouped, ready to paste into a chat or a note.
        static string PlainText(List<Account> list)
        {
            int w = 0, pw = 0;
            foreach (Account a in list) { w = Math.Max(w, a.Email.Length); pw = Math.Max(pw, (a.Password ?? "").Length); }
            StringBuilder sb = new StringBuilder();
            sb.AppendLine("JD Scorer demo accounts    sign in at http://localhost:5173");
            string group = null;
            foreach (Account a in list)
            {
                if (a.Group != group)
                {
                    group = a.Group;
                    sb.AppendLine();
                    sb.AppendLine(group.ToUpperInvariant());
                }
                sb.AppendLine("  " + a.Email.PadRight(w + 3) + (a.Password ?? "").PadRight(pw + 3) + a.About);
            }
            return sb.ToString();
        }

        // The "Where to look" table as plain sentences.
        static string WhereToLook(string md)
        {
            List<Account> known = Parse(md);
            StringBuilder sb = new StringBuilder();
            bool inSection = false;
            foreach (string raw in md.Replace("\r", "").Split('\n'))
            {
                string line = raw.Trim();
                if (line.StartsWith("## ")) { inSection = line == "## Where to look"; continue; }
                if (!inSection || !line.StartsWith("|") || line.Contains("---")) continue;
                string[] c = Backticked.Replace(line, "$1").Replace("**", "").Trim('|').Split('|');
                if (c.Length < 3 || c[0].Trim() == "To see") continue;
                sb.AppendLine(c[0].Trim());
                string who = c[1].Trim();
                if (who.EndsWith("@…")) // docs shorten emails: show the full one so it can be pasted
                    foreach (Account a in known)
                        if (a.Email.StartsWith(who.Substring(0, who.Length - 1))) { who = a.Email; break; }
                sb.AppendLine("    Sign in as:  " + who);
                sb.AppendLine("    Go to:       " + c[2].Trim());
                sb.AppendLine();
            }
            return sb.Length > 0 ? sb.ToString() : "No 'Where to look' section in docs/demo-accounts.md.";
        }

        void CopyAll()
        {
            try { Clipboard.SetText(PlainText(accounts)); status.Text = "Copied all " + accounts.Count + " accounts as plain text."; }
            catch (Exception ex) { status.Text = ex.Message; }
        }

        void ShowPlain(string title, string text)
        {
            Form f = new Form { Text = title, Font = Font, ClientSize = ClientSize, StartPosition = FormStartPosition.CenterParent, BackColor = Color.White };
            TextBox tb = new TextBox
            {
                Multiline = true, ReadOnly = true, ScrollBars = ScrollBars.Vertical, WordWrap = true, Dock = DockStyle.Fill,
                Font = new Font("Segoe UI", 10.5f), BackColor = Color.White, BorderStyle = BorderStyle.None,
                Text = text.Replace("\r\n", "\n").Replace("\n", "\r\n"),
            };
            Panel pad = new Panel { Dock = DockStyle.Fill, Padding = new Padding(16) };
            pad.Controls.Add(tb);
            f.Controls.Add(pad);
            f.Shown += delegate { tb.SelectionLength = 0; };
            f.ShowDialog(this);
        }

        // For testing: the parsed accounts as text.
        public static string Dump(string markdown)
        {
            StringBuilder sb = new StringBuilder();
            sb.Append(PlainText(Parse(markdown)));
            sb.AppendLine("=====");
            sb.Append(WhereToLook(markdown));
            return sb.ToString();
        }
    }
}
