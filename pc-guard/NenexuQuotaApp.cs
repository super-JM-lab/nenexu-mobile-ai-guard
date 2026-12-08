using System;
using System.Collections;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Text;
using System.Threading;
using System.Web.Script.Serialization;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Controls.Primitives;
using System.Windows.Media;
using System.Windows.Threading;

namespace NenexuQuotaGuard
{
    public class ProcItem
    {
        public string Name;
        public long AttBytes;
        public long SavedBytes;
        public long TotalBytes;
        public string LastLane;
    }

    public class DailyNodeOption
    {
        public string Id;
        public string Name;
        public string Display;
        public override string ToString() { return Display; }
    }

    public static class Program
    {
        private static string rootDir;
        private static string ledgerPath;
        private static string configPath;
        private static string patrolScriptPath;
        private static bool isRefreshing = false;
        private static bool isSwitching = false;
        private static QuotaRouteControls routeControls;
        private static string dailyNodeLabel = "正在读取日常节点…";

        private static TextBlock lblHeaderSub;
        private static TextBlock lblTodayAtt;
        private static TextBlock lblTotalAtt;
        private static TextBlock lblTodaySaved;
        private static TextBlock lblPoolRem;
        private static ProgressBar barPool;
        private static TextBlock lblPoolUsed;
        private static TextBlock lblPoolExp;
        private static Border cardCore;
        private static TextBlock lblCoreBadge;
        private static TextBlock lblCoreMode;
        private static TextBlock lblSysProxy;
        private static TextBlock lblConnCount;
        private static TextBlock lblDailyCurrent;
        private static ComboBox cmbDailyNodes;
        private static Button btnSwitchDaily;
        private static StackPanel pnlDailyRows;
        private static StackPanel pnlProcRows;
        private static Button btnRefresh;

        [STAThread]
        public static int Main(string[] args)
        {
            ResolvePaths();

            if (args != null)
            {
                for (int i = 0; i < args.Length; i++)
                {
                    if (args[i] == "--selftest")
                    {
                        return RunSelfTest();
                    }
                }
            }

            Application app = new Application();
            Window win = BuildMainWindow();
            app.Run(win);
            return 0;
        }

        private static void ResolvePaths()
        {
            string exeDir = AppDomain.CurrentDomain.BaseDirectory.TrimEnd('\\', '/');
            string directPatrol = Path.Combine(exeDir, "Patrol-QuotaGuard.py");
            if (File.Exists(directPatrol))
            {
                rootDir = exeDir;
            }
            else
            {
                DirectoryInfo parent = Directory.GetParent(exeDir);
                rootDir = (parent != null) ? parent.FullName : exeDir;
            }
            ledgerPath = Path.Combine(rootDir, "local_ledger.json");
            configPath = Path.Combine(rootDir, "local_config.json");
            patrolScriptPath = Path.Combine(rootDir, "Patrol-QuotaGuard.py");
        }

        private static int RunSelfTest()
        {
            try
            {
                Dictionary<string, object> d = LoadJsonDict(ledgerPath);
                if (d == null)
                {
                    Console.WriteLine("SELFTEST_ERR: local_ledger.json missing at " + ledgerPath);
                    return 2;
                }
                string updated = GetStr(d, "updated_at", "--");
                string mihomo = GetStr(d, "mihomo_status", "--");
                long totalAtt = GetLong(d, "total_att_bytes", 0L);
                long totalSaved = GetLong(d, "total_saved_bytes", 0L);
                Console.WriteLine(String.Format(
                    "SELFTEST_OK_V2_2 | updated={0} | mihomo={1} | att={2} | saved={3}",
                    updated, mihomo, FormatBytes(totalAtt), FormatBytes(totalSaved)));
                return 0;
            }
            catch (Exception ex)
            {
                Console.WriteLine("SELFTEST_EX: " + ex.Message);
                return 1;
            }
        }

        private static SolidColorBrush BrushHex(string hex)
        {
            Color c = (Color)ColorConverter.ConvertFromString(hex);
            SolidColorBrush b = new SolidColorBrush(c);
            b.Freeze();
            return b;
        }

        private static Window BuildMainWindow()
        {
            Window win = new Window();
            win.Title = "NENEXU 200G 住宅流量管家 · 日常分流切换与每日对账看板 v2.3";
            win.Width = 1040;
            win.Height = 740;
            win.MinWidth = 860;
            win.MinHeight = 580;
            win.WindowStartupLocation = WindowStartupLocation.CenterScreen;
            win.Background = BrushHex("#0B1220");
            win.FontFamily = new FontFamily("Microsoft YaHei UI, Microsoft YaHei, Segoe UI");
            win.UseLayoutRounding = true;

            Grid rootGrid = new Grid();
            RowDefinition r0 = new RowDefinition();
            r0.Height = GridLength.Auto;
            RowDefinition r1 = new RowDefinition();
            r1.Height = new GridLength(1, GridUnitType.Star);
            rootGrid.RowDefinitions.Add(r0);
            rootGrid.RowDefinitions.Add(r1);

            Border headerBorder = new Border();
            headerBorder.Background = BrushHex("#111C33");
            headerBorder.BorderBrush = BrushHex("#1E293B");
            headerBorder.BorderThickness = new Thickness(0, 0, 0, 1);
            headerBorder.Padding = new Thickness(22, 14, 22, 14);

            DockPanel headerDock = new DockPanel();
            headerDock.LastChildFill = true;

            StackPanel btnPanel = new StackPanel();
            btnPanel.Orientation = Orientation.Horizontal;
            btnPanel.VerticalAlignment = VerticalAlignment.Center;
            DockPanel.SetDock(btnPanel, Dock.Right);

            btnRefresh = MakeButton("立即刷新总池与本机账单", "#0284C7", "#FFFFFF");
            btnRefresh.Margin = new Thickness(0, 0, 10, 0);
            btnRefresh.Click += delegate(object s, RoutedEventArgs e)
            {
                routeControls.Refresh();
                TriggerBackgroundCollect(win.Dispatcher, true);
            };

            Button btnOpenDir = MakeButton("打开账单目录", "#1E293B", "#E2E8F0");
            btnOpenDir.Click += delegate(object s, RoutedEventArgs e)
            {
                try { Process.Start("explorer.exe", rootDir); } catch { }
            };

            btnPanel.Children.Add(btnRefresh);
            btnPanel.Children.Add(btnOpenDir);
            headerDock.Children.Add(btnPanel);

            StackPanel titleStack = new StackPanel();
            TextBlock lblTitle = new TextBlock();
            lblTitle.Text = "NENEXU 电脑流量管家 · 200GiB 住宅对账与日常节点切换总览";
            lblTitle.FontSize = 19;
            lblTitle.FontWeight = FontWeights.Bold;
            lblTitle.Foreground = Brushes.White;

            lblHeaderSub = new TextBlock();
            lblHeaderSub.Text = "界面每 8 秒自动刷新 · 后台每 3 分钟静默巡检记账 · 正在读取实时账本...";
            lblHeaderSub.FontSize = 12;
            lblHeaderSub.Foreground = BrushHex("#94A3B8");
            lblHeaderSub.Margin = new Thickness(0, 4, 0, 0);

            titleStack.Children.Add(lblTitle);
            titleStack.Children.Add(lblHeaderSub);
            headerDock.Children.Add(titleStack);
            headerBorder.Child = headerDock;
            Grid.SetRow(headerBorder, 0);
            rootGrid.Children.Add(headerBorder);

            ScrollViewer scroll = new ScrollViewer();
            scroll.VerticalScrollBarVisibility = ScrollBarVisibility.Auto;
            scroll.HorizontalScrollBarVisibility = ScrollBarVisibility.Disabled;
            scroll.Padding = new Thickness(22, 16, 22, 20);

            StackPanel bodyStack = new StackPanel();

            UniformGrid kpiGrid = new UniformGrid();
            kpiGrid.Columns = 3;
            kpiGrid.Margin = new Thickness(0, 0, 0, 14);

            Border c1 = MakeCard("#132238", "#10B981", new Thickness(0, 0, 8, 0));
            StackPanel s1 = new StackPanel();
            s1.Children.Add(MakeLabel("[本机消耗] 今日这台电脑扣 200G 额度", 12.5, FontWeights.Bold, "#34D399"));
            lblTodayAtt = MakeLabel("0.00 MB", 27, FontWeights.Bold, "#FFFFFF");
            lblTodayAtt.Margin = new Thickness(0, 7, 0, 7);
            s1.Children.Add(lblTodayAtt);
            lblTotalAtt = MakeLabel("本台电脑累计用掉 200G: 0.00 MB", 12, FontWeights.Normal, "#CBD5E1");
            s1.Children.Add(lblTotalAtt);
            lblTodaySaved = MakeLabel("今日已自动旁路免流省下: 0.00 MB", 12, FontWeights.SemiBold, "#38BDF8");
            lblTodaySaved.Margin = new Thickness(0, 4, 0, 0);
            s1.Children.Add(lblTodaySaved);
            c1.Child = s1;

            Border c2 = MakeCard("#132238", "#38BDF8", new Thickness(4, 0, 4, 0));
            StackPanel s2 = new StackPanel();
            s2.Children.Add(MakeLabel("[共用总池] 200GiB 静态住宅剩余额度", 12.5, FontWeights.Bold, "#38BDF8"));
            lblPoolRem = MakeLabel("读取中...", 25, FontWeights.Bold, "#4ADE80");
            lblPoolRem.Margin = new Thickness(0, 7, 0, 6);
            s2.Children.Add(lblPoolRem);
            barPool = new ProgressBar();
            barPool.Height = 8;
            barPool.Minimum = 0;
            barPool.Maximum = 100;
            barPool.Value = 0;
            barPool.Foreground = BrushHex("#22C55E");
            barPool.Background = BrushHex("#0B1220");
            barPool.BorderThickness = new Thickness(0);
            barPool.Margin = new Thickness(0, 0, 0, 7);
            s2.Children.Add(barPool);
            lblPoolUsed = MakeLabel("总已用: -- GiB | 其他设备/朋友: -- GiB", 12, FontWeights.Normal, "#CBD5E1");
            s2.Children.Add(lblPoolUsed);
            lblPoolExp = MakeLabel("到期时间: --", 11.5, FontWeights.Normal, "#94A3B8");
            lblPoolExp.Margin = new Thickness(0, 3, 0, 0);
            s2.Children.Add(lblPoolExp);
            c2.Child = s2;

            cardCore = MakeCard("#132238", "#10B981", new Thickness(8, 0, 0, 0));
            StackPanel s3 = new StackPanel();
            lblCoreBadge = MakeLabel("[运行状态] 正在连接 Clash / Mihomo 内核", 12.5, FontWeights.Bold, "#34D399");
            s3.Children.Add(lblCoreBadge);
            lblCoreMode = MakeLabel("--", 13.5, FontWeights.Bold, "#FFFFFF");
            lblCoreMode.Margin = new Thickness(0, 8, 0, 5);
            lblCoreMode.TextWrapping = TextWrapping.Wrap;
            s3.Children.Add(lblCoreMode);
            lblSysProxy = MakeLabel("Windows 系统代理: --", 12, FontWeights.Normal, "#CBD5E1");
            lblSysProxy.TextWrapping = TextWrapping.Wrap;
            s3.Children.Add(lblSysProxy);
            lblConnCount = MakeLabel("活跃连接: 0 | B站/Steam/抖音强制直连", 11.5, FontWeights.Normal, "#94A3B8");
            lblConnCount.Margin = new Thickness(0, 5, 0, 0);
            lblConnCount.TextWrapping = TextWrapping.Wrap;
            s3.Children.Add(lblConnCount);
            cardCore.Child = s3;

            kpiGrid.Children.Add(c1);
            kpiGrid.Children.Add(c2);
            kpiGrid.Children.Add(cardCore);
            bodyStack.Children.Add(kpiGrid);

            // Built-in Daily Node Selector Card
            Border selectorCard = MakeCard("#16253D", "#0284C7", new Thickness(0, 0, 0, 14));
            Grid selGrid = new Grid();
            ColumnDefinition sc0 = new ColumnDefinition(); sc0.Width = new GridLength(1, GridUnitType.Star);
            ColumnDefinition sc1 = new ColumnDefinition(); sc1.Width = new GridLength(300);
            ColumnDefinition sc2 = new ColumnDefinition(); sc2.Width = new GridLength(10);
            ColumnDefinition sc3 = new ColumnDefinition(); sc3.Width = GridLength.Auto;
            selGrid.ColumnDefinitions.Add(sc0);
            selGrid.ColumnDefinitions.Add(sc1);
            selGrid.ColumnDefinitions.Add(sc2);
            selGrid.ColumnDefinitions.Add(sc3);

            StackPanel selLeft = new StackPanel();
            selLeft.VerticalAlignment = VerticalAlignment.Center;
            selLeft.Margin = new Thickness(0, 0, 14, 0);
            lblDailyCurrent = MakeLabel("当前生效日常节点：正在读取订阅节点列表...", 13.5, FontWeights.Bold, "#38BDF8");
            lblDailyCurrent.TextTrimming = TextTrimming.CharacterEllipsis;
            selLeft.Children.Add(lblDailyCurrent);
            TextBlock lblDailyHint = MakeLabel("日常模式下，Claude 相关流量走 200G，其余外网按规则分流。", 11.5, FontWeights.Normal, "#94A3B8");
            lblDailyHint.Margin = new Thickness(0, 4, 0, 0);
            lblDailyHint.TextTrimming = TextTrimming.CharacterEllipsis;
            selLeft.Children.Add(lblDailyHint);
            Grid.SetColumn(selLeft, 0);
            selGrid.Children.Add(selLeft);

            cmbDailyNodes = new ComboBox();
            cmbDailyNodes.Height = 34;
            cmbDailyNodes.FontSize = 12.5;
            cmbDailyNodes.VerticalContentAlignment = VerticalAlignment.Center;
            cmbDailyNodes.Padding = new Thickness(10, 4, 10, 4);
            Grid.SetColumn(cmbDailyNodes, 1);
            selGrid.Children.Add(cmbDailyNodes);

            btnSwitchDaily = MakeButton("切换日常节点并验真", "#0284C7", "#FFFFFF");
            btnSwitchDaily.Click += delegate(object s, RoutedEventArgs e)
            {
                TriggerSwitchDaily(win.Dispatcher);
            };
            Grid.SetColumn(btnSwitchDaily, 3);
            selGrid.Children.Add(btnSwitchDaily);

            selectorCard.Child = selGrid;
            bodyStack.Children.Add(selectorCard);
            routeControls = new QuotaRouteControls(win, rootDir, FindConsolePythonExe);
            routeControls.Updated += UpdateDailyControls;
            routeControls.RouteChanged += delegate { TriggerBackgroundCollect(win.Dispatcher, false); };
            bodyStack.Children.Insert(0, routeControls.View);

            Border dailyCard = MakeCard("#132238", "#334155", new Thickness(0, 0, 0, 14));
            StackPanel dailyStack = new StackPanel();
            dailyStack.Children.Add(MakeLabel("本台电脑【每日】消耗 200G 住宅额度 vs 自动旁路免流额度 (近 7 天可视化账单)", 14, FontWeights.Bold, "#FFFFFF"));
            TextBlock dailySub = MakeLabel("■ 绿色条 = 本机估算的 200G 住宅流量     ■ 蓝色条 = 自动旁路免流省下的流量 (0 扣 200G)", 11.5, FontWeights.Normal, "#94A3B8");
            dailySub.Margin = new Thickness(0, 4, 0, 10);
            dailyStack.Children.Add(dailySub);
            pnlDailyRows = new StackPanel();
            dailyStack.Children.Add(pnlDailyRows);
            dailyCard.Child = dailyStack;
            bodyStack.Children.Add(dailyCard);

            Border procCard = MakeCard("#132238", "#334155", new Thickness(0, 0, 0, 0));
            StackPanel procStack = new StackPanel();
            procStack.Children.Add(MakeLabel("本机各软件流量去向（估算）", 14, FontWeights.Bold, "#FFFFFF"));
            TextBlock procSub = MakeLabel("按软件总流量排序展示前 14 项；按连接采样，代理进程的流量可能与应用明细重叠", 11.5, FontWeights.Normal, "#94A3B8");
            procSub.Margin = new Thickness(0, 4, 0, 10);
            procStack.Children.Add(procSub);
            pnlProcRows = new StackPanel();
            procStack.Children.Add(pnlProcRows);
            procCard.Child = procStack;
            bodyStack.Children.Add(procCard);

            scroll.Content = bodyStack;
            Grid.SetRow(scroll, 1);
            rootGrid.Children.Add(scroll);
            win.Content = rootGrid;

            RenderFromDisk();
            TriggerBackgroundCollect(win.Dispatcher, false);

            DispatcherTimer timer = new DispatcherTimer();
            timer.Interval = TimeSpan.FromSeconds(8);
            EventHandler collectTick = delegate { TriggerBackgroundCollect(win.Dispatcher, false); };
            timer.Tick += collectTick;
            win.Closed += delegate
            {
                timer.Stop();
                timer.Tick -= collectTick;
            };
            timer.Start();
            routeControls.Start();

            return win;
        }

        private static Border MakeCard(string bgHex, string borderHex, Thickness margin)
        {
            Border b = new Border();
            b.Background = BrushHex(bgHex);
            b.BorderBrush = BrushHex(borderHex);
            b.BorderThickness = new Thickness(1);
            b.CornerRadius = new CornerRadius(12);
            b.Padding = new Thickness(16, 13, 16, 13);
            b.Margin = margin;
            return b;
        }

        private static TextBlock MakeLabel(string text, double size, FontWeight weight, string colorHex)
        {
            TextBlock tb = new TextBlock();
            tb.Text = text;
            tb.FontSize = size;
            tb.FontWeight = weight;
            tb.Foreground = BrushHex(colorHex);
            return tb;
        }

        private static Button MakeButton(string text, string bgHex, string fgHex)
        {
            Button btn = new Button();
            btn.Content = text;
            btn.FontSize = 12.5;
            btn.FontWeight = FontWeights.Bold;
            btn.Foreground = BrushHex(fgHex);
            btn.Background = BrushHex(bgHex);
            btn.BorderBrush = BrushHex("#475569");
            btn.BorderThickness = new Thickness(1);
            btn.Padding = new Thickness(14, 7, 14, 7);
            btn.Cursor = System.Windows.Input.Cursors.Hand;
            return btn;
        }

        private static string FindConsolePythonExe()
        {
            Dictionary<string, object> cfg = LoadJsonDict(configPath);
            if (cfg != null)
            {
                string py = GetStr(cfg, "python_exe", "");
                if (!String.IsNullOrEmpty(py))
                {
                    string consolePy = py.Replace("pythonw.exe", "python.exe");
                    if (File.Exists(consolePy)) return consolePy;
                    if (File.Exists(py)) return py;
                }
            }
            return "python";
        }

        private static void UpdateDailyControls()
        {
            cmbDailyNodes.IsEnabled = routeControls.DailyEnabled;
            btnSwitchDaily.IsEnabled = routeControls.DailyEnabled;
            if (!isSwitching)
                lblDailyCurrent.Text = (routeControls.RequiresRestore ? "日常节点（备用）："
                    : routeControls.DailyEnabled ? "当前日常节点：" : "已配置日常节点：") + dailyNodeLabel;
        }

        private static void TriggerSwitchDaily(Dispatcher disp)
        {
            DailyNodeOption sel = cmbDailyNodes.SelectedItem as DailyNodeOption;
            if (sel == null || !routeControls.DailyEnabled) return;
            isSwitching = true;
            routeControls.SetDailyOperationActive(true);
            btnSwitchDaily.Content = "切换验真中...";
            lblDailyCurrent.Text = "正在切换至：" + sel.Display + " 并核验内核与真实出口...";

            string targetId = sel.Id.Replace("\"", "");
            ThreadPool.QueueUserWorkItem(delegate(object state)
            {
                Dictionary<string, object> res = null;
                try
                {
                    ProcessStartInfo psi = new ProcessStartInfo();
                    psi.FileName = FindConsolePythonExe();
                    psi.Arguments = "\"" + patrolScriptPath + "\" --switch-daily \"" + targetId + "\"";
                    psi.WorkingDirectory = rootDir;
                    psi.CreateNoWindow = true;
                    psi.UseShellExecute = false;
                    psi.RedirectStandardOutput = true;
                    psi.StandardOutputEncoding = Encoding.UTF8;
                    using (Process p = Process.Start(psi))
                    {
                        string raw = p.StandardOutput.ReadToEnd();
                        p.WaitForExit(14000);
                        if (!String.IsNullOrEmpty(raw))
                        {
                            JavaScriptSerializer ser = new JavaScriptSerializer();
                            res = ser.Deserialize<Dictionary<string, object>>(raw.Trim());
                        }
                    }
                }
                catch (Exception ex)
                {
                    res = new Dictionary<string, object>();
                    res["ok"] = false;
                    res["error"] = ex.Message;
                }

                disp.BeginInvoke(new Action(delegate()
                {
                    isSwitching = false;
                    routeControls.SetDailyOperationActive(false);
                    btnSwitchDaily.Content = "切换日常节点并验真";
                    bool ok = GetBool(res, "ok", false);
                    if (ok)
                    {
                        string nm = GetStr(res, "name", "");
                        string pr = GetStr(res, "proto", "");
                        string ip = GetStr(res, "exit_ip", "");
                        string loc = GetStr(res, "loc", "");
                        dailyNodeLabel = String.Format("{0} [{1}]   |   上次核验：{2} ({3})", nm, pr, ip, loc);
                        UpdateDailyControls();
                        TriggerBackgroundCollect(disp, false);
                    }
                    else
                    {
                        string err = GetStr(res, "error", "切换日常节点失败");
                        MessageBox.Show(err, "日常节点切换拦截提示", MessageBoxButton.OK, MessageBoxImage.Warning);
                        TriggerBackgroundCollect(disp, false);
                    }
                }));
            });
        }

        private static void TriggerBackgroundCollect(Dispatcher disp, bool forceQuota)
        {
            if (isRefreshing || isSwitching || routeControls.IsChanging) return;
            isRefreshing = true;
            if (forceQuota && btnRefresh != null)
            {
                btnRefresh.IsEnabled = false;
                btnRefresh.Content = "正在同步账单...";
            }

            ThreadPool.QueueUserWorkItem(delegate(object state)
            {
                try
                {
                    if (File.Exists(patrolScriptPath))
                    {
                        ProcessStartInfo psi = new ProcessStartInfo();
                        psi.FileName = FindConsolePythonExe();
                        psi.Arguments = "\"" + patrolScriptPath + "\"" + (forceQuota ? " --force-quota" : "");
                        psi.WorkingDirectory = rootDir;
                        psi.CreateNoWindow = true;
                        psi.UseShellExecute = false;
                        using (Process p = Process.Start(psi))
                        {
                            if (p != null) p.WaitForExit(10000);
                        }
                    }
                }
                catch { }
                finally
                {
                    disp.BeginInvoke(new Action(delegate()
                    {
                        RenderFromDisk();
                        isRefreshing = false;
                        if (btnRefresh != null)
                        {
                            btnRefresh.IsEnabled = true;
                            btnRefresh.Content = "立即刷新总池与本机账单";
                        }
                    }));
                }
            });
        }

        private static void RenderFromDisk()
        {
            Dictionary<string, object> d = LoadJsonDict(ledgerPath);
            if (d == null) return;

            string updated = GetStr(d, "updated_at", "--");
            lblHeaderSub.Text = "界面每 8 秒自动刷新 · 后台每 3 分钟静默巡检 · 最后同步: " + updated;

            long totalAtt = GetLong(d, "total_att_bytes", 0L);
            long totalSaved = GetLong(d, "total_saved_bytes", 0L);

            string todayKey = DateTime.Now.ToString("yyyy-MM-dd");
            long todayAtt = 0L;
            long todaySaved = 0L;

            Dictionary<string, object> daily = GetDict(d, "daily_history");
            if (daily != null)
            {
                Dictionary<string, object> td = GetDict(daily, todayKey);
                if (td != null)
                {
                    todayAtt = GetLong(td, "att_bytes", 0L);
                    todaySaved = GetLong(td, "saved_bytes", 0L);
                }
            }

            lblTodayAtt.Text = FormatBytes(todayAtt);
            lblTotalAtt.Text = "本台电脑累计用掉 200G: " + FormatBytes(totalAtt) + "  |  累计免流省下: " + FormatBytes(totalSaved);
            lblTodaySaved.Text = "今日已为您自动旁路免流省下: " + FormatBytes(todaySaved) + " (0 扣 200G)";

            Dictionary<string, object> ds = GetDict(d, "daily_selector");
            if (ds != null)
            {
                string actId = GetStr(ds, "active_id", "");
                string actName = GetStr(ds, "active_name", "");
                string actProto = GetStr(ds, "active_proto", "");
                string eIp = GetStr(ds, "exit_ip", "--");
                string eLoc = GetStr(ds, "exit_loc", "");
                if (!String.IsNullOrEmpty(actName))
                {
                    dailyNodeLabel = String.Format("{0}{1}   |   上次核验：{2}{3}",
                        actName,
                        String.IsNullOrEmpty(actProto) ? "" : (" [" + actProto + "]"),
                        eIp,
                        String.IsNullOrEmpty(eLoc) ? "" : (" (" + eLoc + ")"));
                }
                else
                {
                    dailyNodeLabel = "请选择日常节点";
                }

                UpdateDailyControls();
                if (!cmbDailyNodes.IsDropDownOpen)
                {
                    object rawNodesObj;
                    if (ds.TryGetValue("nodes", out rawNodesObj))
                    {
                        ArrayList arr = rawNodesObj as ArrayList;
                        if (arr != null && arr.Count > 0)
                        {
                            cmbDailyNodes.Items.Clear();
                            int selIdx = -1;
                            int idx = 0;
                            foreach (object itemObj in arr)
                            {
                                Dictionary<string, object> nd = itemObj as Dictionary<string, object>;
                                if (nd == null) continue;
                                DailyNodeOption opt = new DailyNodeOption();
                                opt.Id = GetStr(nd, "id", "");
                                opt.Name = GetStr(nd, "name", "");
                                opt.Display = GetStr(nd, "display", opt.Name);
                                cmbDailyNodes.Items.Add(opt);
                                if (opt.Id == actId || opt.Name == actName) selIdx = idx;
                                idx++;
                            }
                            if (selIdx >= 0) cmbDailyNodes.SelectedIndex = selIdx;
                        }
                    }
                }
            }

            Dictionary<string, object> qc = GetDict(d, "quota_cache");
            if (qc != null)
            {
                double remGib = GetDouble(qc, "remain_gib", 0.0);
                double totGib = GetDouble(qc, "total_gib", 200.0);
                double usedGib = GetDouble(qc, "used_gib", 0.0);
                double remPct = GetDouble(qc, "remain_pct", 0.0);
                long subUsedBytes = GetLong(qc, "used_bytes", 0L);
                long otherBytes = Math.Max(0L, subUsedBytes - totalAtt);
                string expStr = GetStr(qc, "expire_str", "--");
                long daysLeft = GetLong(qc, "days_left", 0L);

                lblPoolRem.Text = String.Format("{0:F2} GiB ({1:F1}%)", remGib, remPct);
                barPool.Value = Math.Max(0.0, Math.Min(100.0, remPct));
                lblPoolUsed.Text = String.Format("总已用: {0:F2} / {1:F0} GiB  |  其他设备/朋友消耗: {2}",
                    usedGib, totGib, FormatBytes(otherBytes));
                lblPoolExp.Text = String.Format("到期: {0} (剩 {1} 天，运营商每 5~15 分钟结算)", expStr, daysLeft);
            }
            else
            {
                lblPoolRem.Text = "未绑定订阅链接";
                barPool.Value = 0;
                lblPoolUsed.Text = "暂时无法读取运营商的总池余额";
                lblPoolExp.Text = "本机明细按连接采样估算";
            }

            bool online = GetBool(d, "mihomo_online", false);
            string mStatus = GetStr(d, "mihomo_status", "--");
            string sysProxy = GetStr(d, "sys_proxy", "--");
            long connCnt = GetLong(d, "active_connections", 0L);

            cardCore.BorderBrush = BrushHex(online ? "#10B981" : "#EF4444");
            lblCoreBadge.Foreground = BrushHex(online ? "#34D399" : "#F87171");
            lblCoreBadge.Text = online ? "已连接 Clash 内核" : "待检查 · 未检测到 Clash 内核";
            lblCoreMode.Text = "控制通道: " + mStatus;
            lblSysProxy.Text = "系统代理: " + sysProxy;
            lblConnCount.Text = String.Format("当前活跃连接 {0} 个", connCnt);

            pnlDailyRows.Children.Clear();
            if (daily != null && daily.Count > 0)
            {
                List<string> keys = new List<string>(daily.Keys);
                keys.Sort();
                keys.Reverse();
                int limit = Math.Min(7, keys.Count);
                long maxDayBytes = 1024L * 1024L;
                for (int i = 0; i < limit; i++)
                {
                    Dictionary<string, object> item = GetDict(daily, keys[i]);
                    if (item != null)
                    {
                        long sum = GetLong(item, "att_bytes", 0L) + GetLong(item, "saved_bytes", 0L);
                        if (sum > maxDayBytes) maxDayBytes = sum;
                    }
                }

                for (int i = 0; i < limit; i++)
                {
                    string k = keys[i];
                    Dictionary<string, object> item = GetDict(daily, k);
                    long aB = (item != null) ? GetLong(item, "att_bytes", 0L) : 0L;
                    long sB = (item != null) ? GetLong(item, "saved_bytes", 0L) : 0L;

                    Grid row = new Grid();
                    row.Margin = new Thickness(0, 4, 0, 4);
                    ColumnDefinition dc0 = new ColumnDefinition(); dc0.Width = new GridLength(140);
                    ColumnDefinition dc1 = new ColumnDefinition(); dc1.Width = new GridLength(1, GridUnitType.Star);
                    ColumnDefinition dc2 = new ColumnDefinition(); dc2.Width = new GridLength(290);
                    row.ColumnDefinitions.Add(dc0);
                    row.ColumnDefinitions.Add(dc1);
                    row.ColumnDefinitions.Add(dc2);

                    string dayLabel = (k == todayKey) ? (k + " (今天)") : k;
                    TextBlock tbDate = MakeLabel(dayLabel, 12, FontWeights.SemiBold, "#E2E8F0");
                    tbDate.VerticalAlignment = VerticalAlignment.Center;
                    Grid.SetColumn(tbDate, 0);
                    row.Children.Add(tbDate);

                    StackPanel barWrap = new StackPanel();
                    barWrap.Orientation = Orientation.Horizontal;
                    barWrap.VerticalAlignment = VerticalAlignment.Center;
                    barWrap.Margin = new Thickness(8, 0, 12, 0);

                    double wAtt = Math.Max(aB > 0 ? 6.0 : 0.0, (aB * 320.0) / maxDayBytes);
                    double wSav = Math.Max(sB > 0 ? 6.0 : 0.0, (sB * 320.0) / maxDayBytes);
                    if (wAtt > 0)
                    {
                        Border bA = new Border();
                        bA.Width = wAtt; bA.Height = 10;
                        bA.Background = BrushHex("#22C55E");
                        bA.CornerRadius = new CornerRadius(3);
                        bA.Margin = new Thickness(0, 0, 3, 0);
                        barWrap.Children.Add(bA);
                    }
                    if (wSav > 0)
                    {
                        Border bS = new Border();
                        bS.Width = wSav; bS.Height = 10;
                        bS.Background = BrushHex("#38BDF8");
                        bS.CornerRadius = new CornerRadius(3);
                        barWrap.Children.Add(bS);
                    }
                    if (wAtt == 0 && wSav == 0)
                    {
                        Border bZ = new Border();
                        bZ.Width = 12; bZ.Height = 6;
                        bZ.Background = BrushHex("#334155");
                        bZ.CornerRadius = new CornerRadius(3);
                        barWrap.Children.Add(bZ);
                    }
                    Grid.SetColumn(barWrap, 1);
                    row.Children.Add(barWrap);

                    TextBlock tbNums = MakeLabel(
                        "扣200G: " + FormatBytes(aB) + "   |   免流省下: " + FormatBytes(sB),
                        12, FontWeights.Normal, "#CBD5E1");
                    tbNums.TextAlignment = TextAlignment.Right;
                    tbNums.VerticalAlignment = VerticalAlignment.Center;
                    Grid.SetColumn(tbNums, 2);
                    row.Children.Add(tbNums);

                    pnlDailyRows.Children.Add(row);
                }
            }

            pnlProcRows.Children.Clear();
            Dictionary<string, object> procs = GetDict(d, "procs");
            List<ProcItem> list = new List<ProcItem>();
            if (procs != null)
            {
                foreach (KeyValuePair<string, object> kv in procs)
                {
                    Dictionary<string, object> pd = kv.Value as Dictionary<string, object>;
                    if (pd == null) continue;
                    ProcItem pi = new ProcItem();
                    pi.Name = kv.Key;
                    pi.AttBytes = GetLong(pd, "att_bytes", 0L);
                    pi.SavedBytes = GetLong(pd, "saved_bytes", 0L);
                    pi.TotalBytes = pi.AttBytes + pi.SavedBytes;
                    pi.LastLane = GetStr(pd, "last_lane", "");
                    if (pi.TotalBytes > 0) list.Add(pi);
                }
            }
            list.Sort(delegate(ProcItem x, ProcItem y) { return y.TotalBytes.CompareTo(x.TotalBytes); });

            if (list.Count == 0)
            {
                pnlProcRows.Children.Add(MakeLabel("暂无流量记录（当浏览器或 AI 软件发起请求后将自动显示各进程明细）", 12, FontWeights.Normal, "#94A3B8"));
            }
            else
            {
                int pLimit = Math.Min(14, list.Count);
                for (int i = 0; i < pLimit; i++)
                {
                    ProcItem p = list[i];
                    Border rowBg = new Border();
                    rowBg.Background = BrushHex((i % 2 == 0) ? "#0F1B2E" : "#132238");
                    rowBg.CornerRadius = new CornerRadius(6);
                    rowBg.Padding = new Thickness(12, 7, 12, 7);
                    rowBg.Margin = new Thickness(0, 2, 0, 2);

                    Grid pg = new Grid();
                    ColumnDefinition pc0 = new ColumnDefinition(); pc0.Width = new GridLength(1, GridUnitType.Star);
                    ColumnDefinition pc1 = new ColumnDefinition(); pc1.Width = new GridLength(220);
                    ColumnDefinition pc2 = new ColumnDefinition(); pc2.Width = new GridLength(210);
                    pg.ColumnDefinitions.Add(pc0);
                    pg.ColumnDefinitions.Add(pc1);
                    pg.ColumnDefinitions.Add(pc2);

                    TextBlock tbName = MakeLabel(p.Name, 12.5, FontWeights.SemiBold, "#F8FAFC");
                    tbName.TextTrimming = TextTrimming.CharacterEllipsis;
                    tbName.VerticalAlignment = VerticalAlignment.Center;
                    Grid.SetColumn(tbName, 0);
                    pg.Children.Add(tbName);

                    string detailNum = (p.AttBytes > 0 && p.SavedBytes > 0)
                        ? ("住宅 " + FormatBytes(p.AttBytes) + " / 免流 " + FormatBytes(p.SavedBytes))
                        : FormatBytes(p.TotalBytes);
                    TextBlock tbSize = MakeLabel(detailNum, 12, FontWeights.Normal, "#CBD5E1");
                    tbSize.TextAlignment = TextAlignment.Right;
                    tbSize.VerticalAlignment = VerticalAlignment.Center;
                    tbSize.Margin = new Thickness(8, 0, 14, 0);
                    Grid.SetColumn(tbSize, 1);
                    pg.Children.Add(tbSize);

                    bool usesResi = p.AttBytes > 0;
                    string badgeTxt = usesResi ? "● 扣 200G 美国住宅额度" : "● 免流旁路 · 0 扣 200G";
                    string badgeCol = usesResi ? "#34D399" : "#38BDF8";
                    TextBlock tbBadge = MakeLabel(badgeTxt, 12, FontWeights.Bold, badgeCol);
                    tbBadge.TextAlignment = TextAlignment.Right;
                    tbBadge.VerticalAlignment = VerticalAlignment.Center;
                    Grid.SetColumn(tbBadge, 2);
                    pg.Children.Add(tbBadge);

                    rowBg.Child = pg;
                    pnlProcRows.Children.Add(rowBg);
                }
            }
        }

        private static Dictionary<string, object> LoadJsonDict(string path)
        {
            if (!File.Exists(path)) return null;
            try
            {
                string raw = File.ReadAllText(path, Encoding.UTF8);
                JavaScriptSerializer ser = new JavaScriptSerializer();
                ser.MaxJsonLength = 16 * 1024 * 1024;
                return ser.Deserialize<Dictionary<string, object>>(raw);
            }
            catch
            {
                return null;
            }
        }

        private static Dictionary<string, object> GetDict(Dictionary<string, object> d, string key)
        {
            if (d == null) return null;
            object v;
            if (d.TryGetValue(key, out v))
            {
                return v as Dictionary<string, object>;
            }
            return null;
        }

        private static string GetStr(Dictionary<string, object> d, string key, string defVal)
        {
            if (d == null) return defVal;
            object v;
            if (d.TryGetValue(key, out v) && v != null)
            {
                return v.ToString();
            }
            return defVal;
        }

        private static long GetLong(Dictionary<string, object> d, string key, long defVal)
        {
            if (d == null) return defVal;
            object v;
            if (d.TryGetValue(key, out v) && v != null)
            {
                try { return Convert.ToInt64(v); } catch { }
            }
            return defVal;
        }

        private static double GetDouble(Dictionary<string, object> d, string key, double defVal)
        {
            if (d == null) return defVal;
            object v;
            if (d.TryGetValue(key, out v) && v != null)
            {
                try { return Convert.ToDouble(v); } catch { }
            }
            return defVal;
        }

        private static bool GetBool(Dictionary<string, object> d, string key, bool defVal)
        {
            if (d == null) return defVal;
            object v;
            if (d.TryGetValue(key, out v) && v != null)
            {
                try { return Convert.ToBoolean(v); } catch { }
            }
            return defVal;
        }

        private static string FormatBytes(long b)
        {
            if (b >= 1024L * 1024L * 1024L)
            {
                return String.Format("{0:F2} GiB", b / (1024.0 * 1024.0 * 1024.0));
            }
            if (b >= 1024L * 1024L)
            {
                return String.Format("{0:F2} MB", b / (1024.0 * 1024.0));
            }
            if (b >= 1024L)
            {
                return String.Format("{0:F1} KB", b / 1024.0);
            }
            return b.ToString() + " B";
        }
    }
}
