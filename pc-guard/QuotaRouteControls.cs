using System;
using System.Collections.Generic;
using System.ComponentModel;
using System.Diagnostics;
using System.IO;
using System.Text;
using System.Threading;
using System.Web.Script.Serialization;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Media;
using System.Windows.Threading;

namespace NenexuQuotaGuard
{
    internal sealed class QuotaRouteControls
    {
        private const string Scope = "由 Clash 接管的公网 TCP 流量会消耗共用 200G。NAS、Tailscale 和现有远程连接沿用原规则，住宅线不支持的公网 UDP 会被拦截。";
        private readonly Window window;
        private readonly Func<string> getPython;
        private readonly string panelDir;
        private readonly DispatcherTimer timer;
        private readonly TextBlock title;
        private readonly TextBlock description;
        private readonly Button enable;
        private readonly Button restore;
        private readonly object processGate = new object();
        private Process activeProcess;
        private string mode = "unavailable";
        private string message = "正在向 Clash 查询实时分流状态。";
        private bool canEnable;
        private bool checking;
        private bool changing;
        private bool dailyOperation;
        private bool refreshPending;
        private volatile bool closed;

        public event Action Updated;
        public event Action RouteChanged;
        public FrameworkElement View { get; private set; }
        public bool DailyEnabled { get { return !changing && !dailyOperation && mode == "daily"; } }
        public bool RequiresRestore { get { return mode == "quota" || mode == "mixed"; } }
        public bool IsChanging { get { return changing; } }

        public QuotaRouteControls(Window owner, string directory, Func<string> python)
        {
            window = owner;
            panelDir = directory;
            getPython = python;
            title = new TextBlock { FontSize = 14, FontWeight = FontWeights.Bold };
            description = new TextBlock {
                FontSize = 11.5, Foreground = ColorBrush("#CBD5E1"), TextWrapping = TextWrapping.Wrap,
                Margin = new Thickness(0, 4, 0, 0)
            };

            enable = MakeButton("临时全走 200G", "#B45309");
            restore = MakeButton("恢复日常分流", "#334155");
            enable.Click += EnableQuota;
            restore.Click += RestoreDaily;

            StackPanel buttons = new StackPanel { Orientation = Orientation.Horizontal, VerticalAlignment = VerticalAlignment.Center };
            buttons.Children.Add(enable);
            buttons.Children.Add(restore);
            StackPanel copy = new StackPanel { Margin = new Thickness(0, 0, 12, 0) };
            copy.Children.Add(title);
            copy.Children.Add(description);
            DockPanel content = new DockPanel();
            DockPanel.SetDock(buttons, Dock.Right);
            content.Children.Add(buttons);
            content.Children.Add(copy);
            View = new Border {
                Background = ColorBrush("#17253B"), BorderBrush = ColorBrush("#475569"),
                BorderThickness = new Thickness(1), CornerRadius = new CornerRadius(10),
                Padding = new Thickness(16, 10, 16, 10), Margin = new Thickness(0, 0, 0, 14), Child = content
            };

            timer = new DispatcherTimer(DispatcherPriority.Background, window.Dispatcher) { Interval = TimeSpan.FromSeconds(15) };
            timer.Tick += OnTick;
            window.Closing += OnClosing;
            window.Closed += OnClosed;
            UpdateView();
        }

        public void Start()
        {
            timer.Start();
            Refresh();
        }

        public void Refresh()
        {
            if (checking || changing)
            {
                refreshPending = true;
                return;
            }
            Run("status");
        }

        public void SetDailyOperationActive(bool value)
        {
            dailyOperation = value;
            UpdateView();
        }

        private void OnTick(object sender, EventArgs e)
        {
            if (!checking && !changing)
                Refresh();
        }

        private void OnClosing(object sender, CancelEventArgs e)
        {
            // Let the route command finish and verify its final state before closing the panel.
            if (changing)
                e.Cancel = true;
        }

        private void OnClosed(object sender, EventArgs e)
        {
            closed = true;
            timer.Stop();
            timer.Tick -= OnTick;
            window.Closing -= OnClosing;
            window.Closed -= OnClosed;
            enable.Click -= EnableQuota;
            restore.Click -= RestoreDaily;
            lock (processGate)
            {
                if (activeProcess != null)
                    TryKill(activeProcess);
            }
        }

        private void EnableQuota(object sender, RoutedEventArgs e)
        {
            string prompt = Scope + "\n\n已打开的部分公网连接会重连。模式会一直生效，直到你点击「恢复日常分流」。";
            if (MessageBox.Show(window, prompt, "启用临时 200G 模式", MessageBoxButton.OKCancel,
                MessageBoxImage.Warning, MessageBoxResult.Cancel) == MessageBoxResult.OK && enable.IsEnabled)
                Run("enable");
        }

        private void RestoreDaily(object sender, RoutedEventArgs e)
        {
            Run("disable");
        }

        private void UpdateView()
        {
            string heading;
            string color;
            switch (mode)
            {
                case "daily":
                    heading = "当前模式 · 日常分流";
                    color = "#7DD3FC";
                    break;
                case "quota":
                    heading = "当前模式 · 临时 200G";
                    color = "#FBBF24";
                    break;
                case "mixed":
                    heading = "当前模式 · 分流状态不一致";
                    color = "#FBBF24";
                    break;
                default:
                    heading = "当前模式 · 待确认";
                    color = "#E2E8F0";
                    break;
            }
            if (changing)
            {
                heading = "正在切换并核验分流";
                color = "#E2E8F0";
            }
            if (title.Text != heading)
            {
                title.Text = heading;
                title.Foreground = ColorBrush(color);
            }
            description.Text = message;
            description.ToolTip = Scope;
            enable.IsEnabled = DailyEnabled && !checking && canEnable;
            restore.IsEnabled = !changing && !checking && !dailyOperation && RequiresRestore;
            if (Updated != null)
                Updated();
        }

        private void Run(string action)
        {
            if (closed || checking || changing)
                return;
            checking = action == "status";
            changing = !checking;
            if (changing)
                message = "正在等待 Clash 确认结果。";
            UpdateView();
            ThreadPool.QueueUserWorkItem(delegate
            {
                RouteResult result = ReadMode(action);
                if (closed || window.Dispatcher.HasShutdownStarted)
                    return;
                window.Dispatcher.BeginInvoke(new Action(delegate
                {
                    if (closed)
                        return;
                    checking = false;
                    changing = false;
                    mode = result.Mode;
                    canEnable = result.CanEnable;
                    message = result.Message;
                    UpdateView();
                    if (action != "status")
                    {
                        if (RouteChanged != null)
                            RouteChanged();
                        if (!result.Ok)
                            MessageBox.Show(window, result.Message, "分流切换结果", MessageBoxButton.OK, MessageBoxImage.Warning);
                    }
                    if (refreshPending)
                    {
                        refreshPending = false;
                        Refresh();
                    }
                }));
            });
        }

        private RouteResult ReadMode(string action)
        {
            string script = Path.Combine(panelDir, "quota_route.py");
            if (!File.Exists(script))
                return new RouteResult { Message = "此面板缺少分流组件，请重新安装流量面板。" };
            var info = new ProcessStartInfo(getPython(), "\"" + script + "\" " + action) {
                WorkingDirectory = panelDir, UseShellExecute = false, CreateNoWindow = true,
                RedirectStandardOutput = true, StandardOutputEncoding = Encoding.UTF8
            };
            info.EnvironmentVariables["PYTHONIOENCODING"] = "utf-8";
            try
            {
                using (var process = new Process { StartInfo = info })
                {
                    lock (processGate)
                    {
                        if (closed)
                            return new RouteResult();
                        process.Start();
                        activeProcess = process;
                    }
                    try
                    {
                        var output = process.StandardOutput.ReadToEndAsync();
                        if (!process.WaitForExit(action == "status" ? 5500 : 28000) || !output.Wait(500))
                        {
                            TryKill(process);
                            return new RouteResult { Message = "分流核验超时。请刷新面板查看实际模式。" };
                        }
                        var fields = new JavaScriptSerializer { MaxJsonLength = 8192 }
                            .Deserialize<Dictionary<string, object>>(output.Result);
                        return ParseResult(fields, process.ExitCode);
                    }
                    finally
                    {
                        lock (processGate)
                            activeProcess = null;
                    }
                }
            }
            catch
            {
                return new RouteResult();
            }
        }

        private static RouteResult ParseResult(Dictionary<string, object> fields, int exitCode)
        {
            object ok, observed, canEnable, message;
            var result = new RouteResult();
            if (fields == null)
                return result;
            result.Ok = exitCode == 0 && fields.TryGetValue("ok", out ok) && Object.Equals(ok, true);
            if (fields.TryGetValue("mode", out observed))
            {
                string value = observed as string;
                if (value == "daily" || value == "quota" || value == "mixed")
                    result.Mode = value;
            }
            result.CanEnable = result.Ok && fields.TryGetValue("can_enable", out canEnable) && Object.Equals(canEnable, true);
            if (fields.TryGetValue("message", out message) && message is string && !String.IsNullOrWhiteSpace((string)message))
                result.Message = (string)message;
            return result;
        }

        private static void TryKill(Process process)
        {
            try
            {
                if (!process.HasExited)
                    process.Kill();
            }
            catch (InvalidOperationException) { }
            catch (Win32Exception) { }
        }

        private static SolidColorBrush ColorBrush(string hex)
        {
            var brush = new SolidColorBrush((Color)ColorConverter.ConvertFromString(hex));
            brush.Freeze();
            return brush;
        }

        private static Button MakeButton(string text, string color)
        {
            return new Button {
                Content = text, Background = ColorBrush(color), Foreground = Brushes.White,
                FontWeight = FontWeights.Bold, FontSize = 12.5, Padding = new Thickness(14, 8, 14, 8),
                Margin = new Thickness(8, 0, 0, 0), BorderThickness = new Thickness(0),
                MinHeight = 34, Cursor = System.Windows.Input.Cursors.Hand
            };
        }

        private sealed class RouteResult
        {
            public string Mode = "unavailable";
            public string Message = "暂时无法核验 Clash 分流状态，请刷新后再试。";
            public bool CanEnable;
            public bool Ok;
        }
    }
}
