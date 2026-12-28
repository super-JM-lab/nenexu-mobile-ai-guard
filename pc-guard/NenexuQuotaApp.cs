using System;
using System.Collections;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Runtime.InteropServices;
using System.Text;
using System.Threading;
using System.Web.Script.Serialization;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Markup;
using System.Windows.Media;
using System.Windows.Media.Imaging;
using System.Windows.Threading;
using NenexuReleaseBus;

namespace NenexuWpfDashboard
{
    public class NodeOption
    {
        public string Id { get; set; }
        public string Name { get; set; }
        public string Display { get; set; }
        public override string ToString() { return Display; }
    }

    public class Program
    {
        private static string ResolvePanelDir()
        {
            string baseDir = AppDomain.CurrentDomain.BaseDirectory;
            if (File.Exists(Path.Combine(baseDir, "Patrol-QuotaGuard.py")))
                return baseDir.TrimEnd('\\', '/');
            string parentDir = Path.GetFullPath(Path.Combine(baseDir, ".."));
            if (File.Exists(Path.Combine(parentDir, "Patrol-QuotaGuard.py")))
                return parentDir.TrimEnd('\\', '/');
            return Environment.CurrentDirectory.TrimEnd('\\', '/');
        }

        private static string ResolvePythonExe()
        {
            string pDir = ResolvePanelDir();
            try
            {
                string cfgPath = Path.Combine(pDir, "local_config.json");
                if (File.Exists(cfgPath))
                {
                    var cfgObj = new JavaScriptSerializer().Deserialize<Dictionary<string, object>>(File.ReadAllText(cfgPath, Encoding.UTF8));
                    if (cfgObj != null && cfgObj.ContainsKey("python_exe"))
                    {
                        string cfgPy = Convert.ToString(cfgObj["python_exe"] ?? "").Trim();
                        if (!string.IsNullOrEmpty(cfgPy) && File.Exists(cfgPy)) return cfgPy;
                    }
                }
            }
            catch { }
            string localApp = Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData);
            string[] candidates = new string[]
            {
                Path.Combine(localApp, @"Programs\Python\Python314\python.exe"),
                Path.Combine(localApp, @"Programs\Python\Python313\python.exe"),
                Path.Combine(localApp, @"Programs\Python\Python312\python.exe"),
                Path.Combine(localApp, @"Programs\Python\Python311\python.exe"),
                Path.Combine(localApp, @"Programs\Python\Python310\python.exe"),
                Path.Combine(localApp, @"Python\bin\python.exe"),
                @"C:\Python313\python.exe",
                @"C:\Python312\python.exe",
                @"C:\Python311\python.exe",
                @"C:\Python310\python.exe"
            };
            foreach (string c in candidates)
            {
                if (!string.IsNullOrEmpty(c) && File.Exists(c)) return c;
            }
            return "python";
        }

        private static readonly string PanelDir = ResolvePanelDir();
        private static readonly string PythonExe = ResolvePythonExe();
        private static readonly string LocalIp = "127." + "0.0.1";
        private static Window win;
        private static TextBlock txtSub, txtTodayAtt, txtTodayAttSub, txtTodaySaved, txtTodaySavedSub, txtPoolRemain, txtPoolSub, txtFooterStatus, txtDailyCurrent;
        private static TextBlock txtLaneClaude, txtLaneDaily, txtLaneDomestic;
        private static Border bannerExpiryAlert;
        private static TextBlock txtExpiryBanner;
        private static ComboBox cmbDailyNodes;
        private static ProgressBar barPool;
        private static StackPanel listDaily, listProcs;
        private static Button btnRefresh, btnOtaUpdate, btnSwitchDaily, btnDouyin, btnOnceHuman, btnClaudeWeb, btnClaudeCli, btnNetLog, btnRepair;
        private static TextBlock txtTitle;
        private static DesktopReleaseBusUpdater otaUpdater;
        private static readonly string AppVersion = DesktopReleaseBusUpdater.ReadVersionFile(PanelDir, "2.5.4");
        private static string lastAckExpiryUid = "";
        private static bool expiryPopupShowing = false;
        private static bool isBusy = false;
        private static bool isSwitching = false;
        private static bool isTogglingOh = false;
        private static bool isTogglingDy = false;
        private static bool repairRunning = false;
        private static bool suppressComboEvent = false;
        private static bool userSelectionDirty = false;
        private static Mutex singleInstanceMutex;

        [DllImport("user32.dll")]
        private static extern bool SetForegroundWindow(IntPtr hWnd);
        [DllImport("user32.dll")]
        private static extern bool ShowWindow(IntPtr hWnd, int nCmdShow);

        private const string XamlUi = @"
<Window xmlns='http://schemas.microsoft.com/winfx/2006/xaml/presentation'
        xmlns:x='http://schemas.microsoft.com/winfx/2006/xaml'
        Title='NENEXU 200G 流量管家 · 全链防漏与断连自愈版 (Ctrl+Alt+Q)'
        Width='1100' Height='805' MinWidth='960' MinHeight='650'
        WindowStartupLocation='CenterScreen'
        Background='#0F172A' Foreground='#F8FAFC'
        FontFamily='Microsoft YaHei UI' TextOptions.TextFormattingMode='Display' UseLayoutRounding='True'>
    <Grid Margin='24,18,24,18'>
        <Grid.RowDefinitions>
            <RowDefinition Height='Auto'/>
            <RowDefinition Height='Auto'/>
            <RowDefinition Height='Auto'/>
            <RowDefinition Height='Auto'/>
            <RowDefinition Height='*'/>
            <RowDefinition Height='Auto'/>
        </Grid.RowDefinitions>

        <!-- Row 0: Header + Tiered Expiry Alert Banner -->
        <StackPanel Grid.Row='0' Margin='0,0,0,12'>
            <Grid>
                <Grid.ColumnDefinitions>
                    <ColumnDefinition Width='*'/>
                    <ColumnDefinition Width='Auto'/>
                </Grid.ColumnDefinitions>
                <StackPanel>
                    <TextBlock Name='TxtTitle' Text='NENEXU 200G 流量管家 · 精准去重对账与美区容灾池' FontSize='20.5' FontWeight='Bold' Foreground='#F8FAFC'/>
                    <TextBlock Name='TxtSub' Text='正在读取三车道实时出口与账单数据...' FontSize='12.5' Foreground='#94A3B8' Margin='0,4,0,0'/>
                </StackPanel>
                <StackPanel Grid.Column='1' Orientation='Horizontal' VerticalAlignment='Center'>
                    <Button Name='BtnOtaUpdate' Content='🔄 重启更新' Padding='14,9' Margin='0,0,8,0' Visibility='Collapsed'
                            Background='#059669' Foreground='White' FontSize='13' FontWeight='Bold' BorderThickness='0' Cursor='Hand'/>
                    <Button Name='BtnRefresh' Content='立即刷新并验真' Padding='18,9'
                            Background='#0284C7' Foreground='White' FontSize='13' FontWeight='Bold' BorderThickness='0' Cursor='Hand'/>
                </StackPanel>
            </Grid>
            <Border Name='BannerExpiryAlert' Visibility='Collapsed' Background='#7F1D1D' BorderBrush='#EF4444' BorderThickness='1.2' CornerRadius='8' Padding='14,9' Margin='0,10,0,0'>
                <TextBlock Name='TxtExpiryBanner' Text='' FontSize='12.5' FontWeight='Bold' Foreground='#FEE2E2' TextWrapping='Wrap'/>
            </Border>
        </StackPanel>

        <!-- Row 1: 3-Lane Live Egress Shield Bar -->
        <Border Grid.Row='1' Background='#132033' BorderBrush='#1E3A5F' BorderThickness='1' CornerRadius='10' Padding='14,10' Margin='0,0,0,12'>
            <Grid>
                <Grid.ColumnDefinitions>
                    <ColumnDefinition Width='1.05*'/>
                    <ColumnDefinition Width='12'/>
                    <ColumnDefinition Width='1.2*'/>
                    <ColumnDefinition Width='12'/>
                    <ColumnDefinition Width='1.05*'/>
                </Grid.ColumnDefinitions>
                <StackPanel Grid.Column='0'>
                    <TextBlock Text='🔒 车道1 · 静态住宅防封舱 (:7898 / Claude 宁断勿污 · Muse 同源沙箱)' FontSize='11.5' Foreground='#34D399' FontWeight='Bold'/>
                    <TextBlock Name='TxtLaneClaude' Text='正在核验美国静态住宅专线...' FontSize='12' Foreground='#E2E8F0' Margin='0,3,0,0' TextTrimming='CharacterEllipsis'/>
                </StackPanel>
                <StackPanel Grid.Column='2'>
                    <TextBlock Text='🤖 车道2 · 日常 AI 高速美区池 (Muse 静态媒体CDN / Gemini / GPT)' FontSize='11.5' Foreground='#38BDF8' FontWeight='Bold'/>
                    <TextBlock Name='TxtLaneDaily' Text='正在核验美区原生出口...' FontSize='12' Foreground='#E2E8F0' Margin='0,3,0,0' TextTrimming='CharacterEllipsis'/>
                </StackPanel>
                <StackPanel Grid.Column='4'>
                    <TextBlock Text='🏠 车道3 · 国内与局域网直连 (0扣200G)' FontSize='11.5' Foreground='#A78BFA' FontWeight='Bold'/>
                    <TextBlock Name='TxtLaneDomestic' Text='本地宽带直连 (国内与局域网 · 0扣200G)' FontSize='12' Foreground='#E2E8F0' Margin='0,3,0,0' TextTrimming='CharacterEllipsis'/>
                </StackPanel>
            </Grid>
        </Border>

        <!-- Row 2: 3 Summary KPI Cards -->
        <Grid Grid.Row='2' Margin='0,0,0,12'>
            <Grid.ColumnDefinitions>
                <ColumnDefinition Width='*'/>
                <ColumnDefinition Width='14'/>
                <ColumnDefinition Width='*'/>
                <ColumnDefinition Width='14'/>
                <ColumnDefinition Width='1.15*'/>
            </Grid.ColumnDefinitions>

            <Border Grid.Column='0' Background='#1E293B' BorderBrush='#10B981' BorderThickness='1.2' CornerRadius='10' Padding='16,12'>
                <StackPanel>
                    <TextBlock Text='今日这台电脑消耗 200G 住宅额度' FontSize='12.5' Foreground='#94A3B8'/>
                    <TextBlock Name='TxtTodayAtt' Text='0.00 MB' FontSize='26' FontWeight='Bold' Foreground='#34D399' Margin='0,5,0,4'/>
                    <TextBlock Name='TxtTodayAttSub' Text='仅 :7898 专窗 / Claude / Muse 走此线' FontSize='11.5' Foreground='#CBD5E1' TextTrimming='CharacterEllipsis'/>
                </StackPanel>
            </Border>

            <Border Grid.Column='2' Background='#1E293B' BorderBrush='#334155' BorderThickness='1' CornerRadius='10' Padding='16,12'>
                <StackPanel>
                    <TextBlock Text='今日美区日常池分担免扣流量' FontSize='12.5' Foreground='#94A3B8'/>
                    <TextBlock Name='TxtTodaySaved' Text='0.00 MB' FontSize='26' FontWeight='Bold' Foreground='#38BDF8' Margin='0,5,0,4'/>
                    <TextBlock Name='TxtTodaySavedSub' Text='国内与内网直连另计：0.00 MB（隧道已去重 · 均0扣200G）' FontSize='11.5' Foreground='#CBD5E1' TextTrimming='CharacterEllipsis'/>
                </StackPanel>
            </Border>

            <Border Grid.Column='4' Background='#1E293B' BorderBrush='#334155' BorderThickness='1' CornerRadius='10' Padding='16,12'>
                <StackPanel>
                    <TextBlock Text='200GiB 共用总池实时剩余（含朋友设备）' FontSize='12.5' Foreground='#94A3B8'/>
                    <TextBlock Name='TxtPoolRemain' Text='读取中…' FontSize='23.5' FontWeight='Bold' Foreground='#F8FAFC' Margin='0,4,0,6'/>
                    <ProgressBar Name='BarPool' Height='7' Minimum='0' Maximum='100' Value='0' Foreground='#10B981' Background='#0F172A' BorderThickness='0' Margin='0,0,0,5'/>
                    <TextBlock Name='TxtPoolSub' Text='等待运营商实时账单回报' FontSize='11.5' Foreground='#CBD5E1' TextTrimming='CharacterEllipsis'/>
                </StackPanel>
            </Border>
        </Grid>

        <!-- Row 3: Smart Curated US-AI Pool Selector -->
        <Border Grid.Row='3' Background='#17253B' BorderBrush='#0284C7' BorderThickness='1' CornerRadius='10' Padding='16,10' Margin='0,0,0,12'>
            <Grid>
                <Grid.ColumnDefinitions>
                    <ColumnDefinition Width='*'/>
                    <ColumnDefinition Width='350'/>
                    <ColumnDefinition Width='10'/>
                    <ColumnDefinition Width='Auto'/>
                </Grid.ColumnDefinitions>
                <StackPanel Grid.Column='0' VerticalAlignment='Center' Margin='0,0,14,0'>
                    <TextBlock Name='TxtDailyCurrent' Text='当前日常美区承载：正在读取智能推荐池...' FontSize='13' FontWeight='Bold' Foreground='#38BDF8' TextTrimming='CharacterEllipsis'/>
                    <TextBlock Text='已自动过滤全部死节点、非美区节点与高倍率陷阱；默认锁定美区原生池，断线自动秒切热备不断联。' FontSize='11.5' Foreground='#94A3B8' Margin='0,3,0,0' TextTrimming='CharacterEllipsis'/>
                </StackPanel>
                <ComboBox Name='CmbDailyNodes' Grid.Column='1' Height='34' VerticalContentAlignment='Center' FontSize='12.5' FontWeight='SemiBold' Foreground='#0F172A' Background='#F8FAFC' Padding='10,4'/>
                <Button Name='BtnSwitchDaily' Grid.Column='3' Content='应用所选方案并验真' Padding='15,7' VerticalAlignment='Center'
                        Background='#0284C7' Foreground='White' FontSize='12.5' FontWeight='Bold' BorderThickness='0' Cursor='Hand'/>
            </Grid>
        </Border>

        <!-- Row 4: Traffic Tables -->
        <Grid Grid.Row='4'>
            <Grid.ColumnDefinitions>
                <ColumnDefinition Width='1.05*'/>
                <ColumnDefinition Width='14'/>
                <ColumnDefinition Width='1.2*'/>
            </Grid.ColumnDefinitions>

            <Border Grid.Column='0' Background='#1E293B' BorderBrush='#334155' BorderThickness='1' CornerRadius='10' Padding='18,13'>
                <Grid>
                    <Grid.RowDefinitions>
                        <RowDefinition Height='Auto'/>
                        <RowDefinition Height='Auto'/>
                        <RowDefinition Height='*'/>
                    </Grid.RowDefinitions>
                    <TextBlock Grid.Row='0' Text='本机每日流量对账单（按日累计）' FontSize='14' FontWeight='Bold' Foreground='#F8FAFC' Margin='0,0,0,9'/>
                    <Border Grid.Row='1' BorderBrush='#334155' BorderThickness='0,0,0,1' Padding='0,0,0,7' Margin='0,0,0,4'>
                        <Grid>
                            <Grid.ColumnDefinitions>
                                <ColumnDefinition Width='125'/>
                                <ColumnDefinition Width='*'/>
                                <ColumnDefinition Width='*'/>
                                <ColumnDefinition Width='85'/>
                            </Grid.ColumnDefinitions>
                            <TextBlock Grid.Row='0' Grid.Column='0' Text='日期' FontSize='12' Foreground='#94A3B8'/>
                            <TextBlock Grid.Row='0' Grid.Column='1' Text='扣 200G 额度' FontSize='12' Foreground='#94A3B8' HorizontalAlignment='Right'/>
                            <TextBlock Grid.Row='0' Grid.Column='2' Text='美区日常 (0扣)' FontSize='12' Foreground='#94A3B8' HorizontalAlignment='Right'/>
                            <TextBlock Grid.Row='0' Grid.Column='3' Text='国内/局域网' FontSize='12' Foreground='#94A3B8' HorizontalAlignment='Right'/>
                        </Grid>
                    </Border>
                    <ScrollViewer Grid.Row='2' VerticalScrollBarVisibility='Auto'>
                        <StackPanel Name='ListDaily'/>
                    </ScrollViewer>
                </Grid>
            </Border>

            <Border Grid.Column='2' Background='#1E293B' BorderBrush='#334155' BorderThickness='1' CornerRadius='10' Padding='18,13'>
                <Grid>
                    <Grid.RowDefinitions>
                        <RowDefinition Height='Auto'/>
                        <RowDefinition Height='Auto'/>
                        <RowDefinition Height='*'/>
                    </Grid.RowDefinitions>
                    <TextBlock Grid.Row='0' Text='今日各软件分流明细' FontSize='14' FontWeight='Bold' Foreground='#F8FAFC' Margin='0,0,0,9'/>
                    <Border Grid.Row='1' BorderBrush='#334155' BorderThickness='0,0,0,1' Padding='0,0,0,7' Margin='0,0,0,4'>
                        <Grid>
                            <Grid.ColumnDefinitions>
                                <ColumnDefinition Width='1.3*'/>
                                <ColumnDefinition Width='95'/>
                                <ColumnDefinition Width='1.2*'/>
                            </Grid.ColumnDefinitions>
                            <TextBlock Grid.Column='0' Text='软件进程' FontSize='12' Foreground='#94A3B8'/>
                            <TextBlock Grid.Column='1' Text='今日流量' FontSize='12' Foreground='#94A3B8' HorizontalAlignment='Right'/>
                            <TextBlock Grid.Column='2' Text='归属防封通道' FontSize='12' Foreground='#94A3B8' HorizontalAlignment='Right'/>
                        </Grid>
                    </Border>
                    <ScrollViewer Grid.Row='2' VerticalScrollBarVisibility='Auto'>
                        <StackPanel Name='ListProcs'/>
                    </ScrollViewer>
                </Grid>
            </Border>
        </Grid>

        <!-- Row 5: Footer (2-Row Balanced Layout: Full-Width Status + Left Route Toggles / Right Actions) -->
        <StackPanel Grid.Row='5' Margin='0,12,0,0'>
            <TextBlock Name='TxtFooterStatus' FontSize='12' Foreground='#94A3B8' Margin='0,0,0,8' TextTrimming='CharacterEllipsis'
                       Text='正在核验双端口状态…'/>
            <Grid>
                <Grid.ColumnDefinitions>
                    <ColumnDefinition Width='*'/>
                    <ColumnDefinition Width='Auto'/>
                </Grid.ColumnDefinitions>
                <StackPanel Grid.Column='0' Orientation='Horizontal' HorizontalAlignment='Left'>
                    <Button Name='BtnDouyin' Content='🎵 抖音：广州专线 (防卡顿)' Padding='13,8' Margin='0,0,10,0' Visibility='Collapsed'
                            Background='#E11D48' Foreground='White' FontSize='12.5' FontWeight='Bold' BorderThickness='0' Cursor='Hand'/>
                    <Button Name='BtnOnceHuman' Content='🎮 七日世界：国际服 (香港直连)' Padding='13,8' Margin='0,0,10,0' Visibility='Collapsed'
                            Background='#0D9488' Foreground='White' FontSize='12.5' FontWeight='Bold' BorderThickness='0' Cursor='Hand'/>
                </StackPanel>
                <StackPanel Grid.Column='1' Orientation='Horizontal' HorizontalAlignment='Right'>
                    <Button Name='BtnNetLog' Content='📜 断连与修复日志' Padding='11,8' Margin='0,0,8,0'
                            Background='#475569' Foreground='#F8FAFC' FontSize='12' FontWeight='Bold' BorderThickness='0' Cursor='Hand'
                            ToolTip='查看断网前快照、断网锁 IP 记录、恢复后自检及全链路自愈黑匣子日志'/>
                    <Button Name='BtnClaudeWeb' Content='打开 Claude 专窗' Padding='12,8' Margin='0,0,8,0'
                            Background='#059669' Foreground='White' FontSize='12' FontWeight='Bold' BorderThickness='0' Cursor='Hand'/>
                    <Button Name='BtnClaudeCli' Content='Claude 终端' Padding='12,8' Margin='0,0,8,0'
                            Background='#2563EB' Foreground='White' FontSize='12' FontWeight='Bold' BorderThickness='0' Cursor='Hand'/>
                    <Button Name='BtnRepair' Content='🛠️ 一键自检修复' Padding='13,8'
                            Background='#334155' Foreground='#F8FAFC' FontSize='12.5' FontWeight='Bold' BorderThickness='0' Cursor='Hand'/>
                </StackPanel>
            </Grid>
        </StackPanel>
    </Grid>
</Window>";

        private static Brush BrushHex(string hex)
        {
            return (SolidColorBrush)(new BrushConverter().ConvertFrom(hex));
        }

        private static string FmtMB(double mb)
        {
            if (mb >= 1024.0) return (mb / 1024.0).ToString("0.00") + " GiB";
            return mb.ToString("0.00") + " MB";
        }

        private static double GetDbl(Dictionary<string, object> d, string k, double defVal = 0.0)
        {
            if (d != null && d.ContainsKey(k) && d[k] != null)
            {
                double v;
                if (double.TryParse(Convert.ToString(d[k]), out v)) return v;
            }
            return defVal;
        }

        private static string GetStr(Dictionary<string, object> d, string k, string defVal = "")
        {
            if (d != null && d.ContainsKey(k) && d[k] != null) return Convert.ToString(d[k]);
            return defVal;
        }

        private static Dictionary<string, object> RunPythonJson(string pyArgs, int timeoutMs)
        {
            ProcessStartInfo psi = new ProcessStartInfo(PythonExe,
                "\"" + Path.Combine(PanelDir, "Patrol-QuotaGuard.py") + "\" " + pyArgs);
            psi.WorkingDirectory = PanelDir;
            psi.UseShellExecute = false;
            psi.CreateNoWindow = true;
            psi.RedirectStandardOutput = true;
            psi.StandardOutputEncoding = Encoding.UTF8;
            using (Process p = Process.Start(psi))
            {
                StringBuilder sb = new StringBuilder();
                p.OutputDataReceived += (s, ev) => { if (ev.Data != null) sb.AppendLine(ev.Data); };
                p.BeginOutputReadLine();
                if (!p.WaitForExit(timeoutMs))
                {
                    try { p.Kill(); } catch { }
                    return null;
                }
                p.WaitForExit();
                string raw = sb.ToString().Trim();
                if (string.IsNullOrWhiteSpace(raw)) return null;
                JavaScriptSerializer ser = new JavaScriptSerializer();
                ser.MaxJsonLength = 16 * 1024 * 1024;
                return ser.Deserialize<Dictionary<string, object>>(raw);
            }
        }

        private static void TriggerRefresh(bool verifyPorts)
        {
            if (isBusy || isSwitching || repairRunning) return;
            isBusy = true;
            if (verifyPorts) btnRefresh.Content = "核验刷新中...";
            ThreadPool.QueueUserWorkItem(_ =>
            {
                Dictionary<string, object> parsed = null;
                try
                {
                    string flag = verifyPorts ? "--full --verify-ports" : "--ui-fast";
                    parsed = RunPythonJson(flag, verifyPorts ? 18000 : 6000);
                }
                catch { }

                win.Dispatcher.BeginInvoke(new Action(() =>
                {
                    isBusy = false;
                    btnRefresh.Content = "立即刷新并验真";
                    if (parsed != null) RenderData(parsed);
                }));
            });
        }

        private static void ApplyDouyinUi(Dictionary<string, object> dy)
        {
            if (btnDouyin == null) return;
            bool avail = dy != null && dy.ContainsKey("available") && Convert.ToBoolean(dy["available"]);
            if (!avail)
            {
                btnDouyin.Visibility = Visibility.Collapsed;
                return;
            }
            btnDouyin.Visibility = Visibility.Visible;
            if (isTogglingDy) return;
            string mode = GetStr(dy, "mode", "direct");
            string lbl = GetStr(dy, "label", mode == "gz" ? "🎵 抖音：广州专线 (防卡顿)" : "🎵 抖音：本地直连");
            string tip = GetStr(dy, "tooltip", "");
            btnDouyin.Content = lbl;
            if (mode == "gz") btnDouyin.Background = BrushHex("#E11D48");
            else if (mode == "gz_fallback") btnDouyin.Background = BrushHex("#B45309");
            else btnDouyin.Background = BrushHex("#4F46E5");
            if (!string.IsNullOrEmpty(tip)) btnDouyin.ToolTip = tip;
        }

        private static void ToggleDouyinRegion()
        {
            if (isTogglingDy || repairRunning) return;
            isTogglingDy = true;
            btnDouyin.IsEnabled = false;
            btnDouyin.Content = "🎵 正在秒切抖音线路...";

            ThreadPool.QueueUserWorkItem(_ =>
            {
                Dictionary<string, object> res = null;
                try
                {
                    res = RunPythonJson("--toggle-douyin", 8000);
                }
                catch (Exception ex)
                {
                    res = new Dictionary<string, object>();
                    res["ok"] = false;
                    res["error"] = ex.Message;
                }

                win.Dispatcher.BeginInvoke(new Action(() =>
                {
                    isTogglingDy = false;
                    btnDouyin.IsEnabled = true;
                    bool ok = res != null && res.ContainsKey("ok") && Convert.ToBoolean(res["ok"]);
                    if (ok)
                    {
                        ApplyDouyinUi(res);
                        string mode = GetStr(res, "mode", "direct");
                        int closed = (int)GetDbl(res, "closed_conns", 0);
                        txtFooterStatus.Text = (mode == "gz" || mode == "gz_fallback")
                            ? string.Format("🎵 抖音已秒切至【广州移动纯净网 · 断线自动兜底直连】（已重置 {0} 条旧连接 · 网盘/千牛/AI零影响）", closed)
                            : string.Format("🎵 抖音已秒切至【本地宽带直连】（已重置 {0} 条旧连接 · 适合内地出差 · AI零影响）", closed);
                        txtFooterStatus.Foreground = BrushHex((mode == "gz" || mode == "gz_fallback") ? "#FB7185" : "#818CF8");
                    }
                    else
                    {
                        string err = GetStr(res, "error", "切换抖音线路失败，请点击右下角『一键自检修复』。");
                        MessageBox.Show(err, "抖音线路切换提示", MessageBoxButton.OK, MessageBoxImage.Warning);
                        TriggerRefresh(false);
                    }
                }));
            });
        }

        private static void ApplyOnceHumanUi(Dictionary<string, object> oh)
        {
            if (btnOnceHuman == null) return;
            bool avail = oh != null && oh.ContainsKey("available") && Convert.ToBoolean(oh["available"]);
            if (!avail)
            {
                btnOnceHuman.Visibility = Visibility.Collapsed;
                return;
            }
            btnOnceHuman.Visibility = Visibility.Visible;
            if (isTogglingOh) return;
            string mode = GetStr(oh, "mode", "global");
            string lbl = GetStr(oh, "label", mode == "cn" ? "🎮 七日世界：国服 (广州专线)" : "🎮 七日世界：国际服 (香港直连)");
            string tip = GetStr(oh, "tooltip", "");
            btnOnceHuman.Content = lbl;
            btnOnceHuman.Background = BrushHex(mode == "cn" ? "#D97706" : "#0D9488");
            if (!string.IsNullOrEmpty(tip)) btnOnceHuman.ToolTip = tip;
        }

        private static void ToggleOnceHumanRegion()
        {
            if (isTogglingOh || repairRunning) return;
            isTogglingOh = true;
            btnOnceHuman.IsEnabled = false;
            btnOnceHuman.Content = "🎮 正在秒切区服...";

            ThreadPool.QueueUserWorkItem(_ =>
            {
                Dictionary<string, object> res = null;
                try
                {
                    res = RunPythonJson("--toggle-oncehuman", 8000);
                }
                catch (Exception ex)
                {
                    res = new Dictionary<string, object>();
                    res["ok"] = false;
                    res["error"] = ex.Message;
                }

                win.Dispatcher.BeginInvoke(new Action(() =>
                {
                    isTogglingOh = false;
                    btnOnceHuman.IsEnabled = true;
                    bool ok = res != null && res.ContainsKey("ok") && Convert.ToBoolean(res["ok"]);
                    if (ok)
                    {
                        ApplyOnceHumanUi(res);
                        string mode = GetStr(res, "mode", "global");
                        txtFooterStatus.Text = mode == "cn"
                            ? "🎮 七日世界已秒切至【中国大陆国服 · 广州专线】（重开游戏生效 · AI零影响）"
                            : "🎮 七日世界已秒切至【国际服/港澳台服 · 香港直连】（重开游戏生效 · AI零影响）";
                        txtFooterStatus.Foreground = BrushHex(mode == "cn" ? "#FBBF24" : "#34D399");
                    }
                    else
                    {
                        string err = GetStr(res, "error", "切换七日世界区服失败，请点击右下角『一键自检修复』。");
                        MessageBox.Show(err, "七日世界双服切换提示", MessageBoxButton.OK, MessageBoxImage.Warning);
                        TriggerRefresh(false);
                    }
                }));
            });
        }

        private static void SwitchDailyNodeSelected()
        {
            NodeOption sel = cmbDailyNodes.SelectedItem as NodeOption;
            if (sel == null || isSwitching || repairRunning) return;
            isSwitching = true;
            cmbDailyNodes.IsEnabled = false;
            btnSwitchDaily.IsEnabled = false;
            btnSwitchDaily.Content = "正在验真切换...";
            txtDailyCurrent.Text = "正在切换并核验美区真实出口：" + sel.Display;

            string targetId = sel.Id;
            ThreadPool.QueueUserWorkItem(_ =>
            {
                Dictionary<string, object> res = null;
                try
                {
                    res = RunPythonJson("--switch-daily \"" + targetId.Replace("\"", "") + "\"", 20000);
                }
                catch (Exception ex)
                {
                    res = new Dictionary<string, object>();
                    res["ok"] = false;
                    res["error"] = ex.Message;
                }

                win.Dispatcher.BeginInvoke(new Action(() =>
                {
                    isSwitching = false;
                    userSelectionDirty = false;
                    cmbDailyNodes.IsEnabled = true;
                    btnSwitchDaily.IsEnabled = true;
                    btnSwitchDaily.Content = "应用所选方案并验真";
                    bool ok = res != null && res.ContainsKey("ok") && Convert.ToBoolean(res["ok"]);
                    if (ok)
                    {
                        string nm = GetStr(res, "name");
                        string pr = GetStr(res, "proto");
                        string ip = GetStr(res, "exit_ip");
                        string loc = GetStr(res, "loc");
                        txtDailyCurrent.Text = string.Format("当前日常承载：{0} [{1}]   |   实测出口：{2} ({3})", nm, pr, ip, loc);
                        TriggerRefresh(false);
                    }
                    else
                    {
                        string err = GetStr(res, "error", "切换日常节点未通过美区验真");
                        MessageBox.Show(err, "美区纯净度门禁提示", MessageBoxButton.OK, MessageBoxImage.Warning);
                        TriggerRefresh(false);
                    }
                }));
            });
        }

        private static void RenderData(Dictionary<string, object> d)
        {
            double todayAtt = GetDbl(d, "today_att_mb");
            double todayWh = GetDbl(d, "today_workhorse_mb");
            double todayDir = GetDbl(d, "today_direct_mb");
            double totalAtt = GetDbl(d, "total_att_mb");

            var q = (d.ContainsKey("quota") && d["quota"] is Dictionary<string, object>)
                ? (Dictionary<string, object>)d["quota"] : null;
            var badges = (d.ContainsKey("lane_badges") && d["lane_badges"] is Dictionary<string, object>)
                ? (Dictionary<string, object>)d["lane_badges"] : null;

            bool sysOk = d.ContainsKey("sys_proxy_ok") && Convert.ToBoolean(d["sys_proxy_ok"]);
            string sysProxy = GetStr(d, "sys_proxy", "未核验");
            string p7898 = GetStr(d, "port7898_ip", "--");
            string p7897 = GetStr(d, "port7897_ip", "未核验");

            txtSub.Text = string.Format("最后同步：{0}   |   系统代理：{1}   |   全局 200G 误烧穿开关已永久移除",
                GetStr(d, "updated_at", DateTime.Now.ToString("yyyy-MM-dd HH:mm:ss")),
                sysOk ? "已锁定 " + sysProxy + " + Meta TUN" : "待修复");

            if (badges != null)
            {
                txtLaneClaude.Text = GetStr(badges, "claude", p7898 + " (美国静态住宅)");
                txtLaneDaily.Text = GetStr(badges, "daily", p7897 + " (US 原生池)");
                txtLaneDomestic.Text = GetStr(badges, "domestic", "本地宽带直连 (国内与局域网 · 0扣200G)");
            }

            txtTodayAtt.Text = FmtMB(todayAtt);
            txtTodayAttSub.Text = string.Format("本机累计扣额：{0}（仅 :7898 专窗 / Claude / Muse）", FmtMB(totalAtt));
            txtTodaySaved.Text = FmtMB(todayWh);
            if (txtTodaySavedSub != null)
            {
                txtTodaySavedSub.Text = string.Format("国内/内网直连另计 {0}（隧道已去重 · 均0扣200G）", FmtMB(todayDir));
            }

            if (q != null && q.ContainsKey("remain_gib") && q.ContainsKey("remain_pct"))
            {
                double remG = GetDbl(q, "remain_gib");
                double remPct = GetDbl(q, "remain_pct");
                double usedG = GetDbl(q, "used_gib");
                double safeG = GetDbl(q, "daily_safe_gib");
                int daysLeft = (int)GetDbl(q, "days_left", 1);
                string expStr = GetStr(q, "expire_str", "未回报");
                bool isExpired = q.ContainsKey("is_expired") && Convert.ToBoolean(q["is_expired"]);
                string tier = GetStr(q, "alert_tier", "ok");
                string alertTitle = GetStr(q, "alert_title", "");
                string alertBanner = GetStr(q, "alert_banner", "");
                string alertUid = GetStr(q, "alert_uid", "");

                if (isExpired)
                {
                    txtPoolRemain.Text = "已到期 (待续费)";
                    txtPoolRemain.Foreground = BrushHex("#F87171");
                    barPool.Value = 0;
                    barPool.Foreground = BrushHex("#EF4444");
                    txtPoolSub.Text = string.Format("到期前已用 {0:0.00} GiB · 到期 {1} · 日常与Muse已切备线", usedG, expStr.Split(' ')[0]);
                }
                else
                {
                    txtPoolRemain.Text = string.Format("{0:0.00} GiB ({1:0.0}%)", remG, remPct);
                    txtPoolRemain.Foreground = (tier == "24h" || tier == "3d") ? BrushHex("#FB923C") : (tier == "7d" ? BrushHex("#FBBF24") : BrushHex("#F8FAFC"));
                    barPool.Value = Math.Max(0, Math.Min(100, remPct));
                    barPool.Foreground = (tier == "24h" || tier == "3d") ? BrushHex("#F97316") : BrushHex("#10B981");
                    txtPoolSub.Text = string.Format("已用 {0:0.00} GiB · 到期 {1} (剩{2}天) · 日均安全线 {3:0.00} GiB", usedG, expStr.Split(' ')[0], daysLeft, safeG);
                }

                if (bannerExpiryAlert != null && txtExpiryBanner != null)
                {
                    if (!string.IsNullOrEmpty(alertBanner) && tier != "ok")
                    {
                        txtExpiryBanner.Text = alertBanner;
                        if (tier == "expired" || tier == "24h")
                        {
                            bannerExpiryAlert.Background = BrushHex("#7F1D1D");
                            bannerExpiryAlert.BorderBrush = BrushHex("#EF4444");
                            txtExpiryBanner.Foreground = BrushHex("#FEE2E2");
                        }
                        else if (tier == "3d")
                        {
                            bannerExpiryAlert.Background = BrushHex("#7C2D12");
                            bannerExpiryAlert.BorderBrush = BrushHex("#FB923C");
                            txtExpiryBanner.Foreground = BrushHex("#FFEDD5");
                        }
                        else
                        {
                            bannerExpiryAlert.Background = BrushHex("#451A03");
                            bannerExpiryAlert.BorderBrush = BrushHex("#F59E0B");
                            txtExpiryBanner.Foreground = BrushHex("#FEF3C7");
                        }
                        bannerExpiryAlert.Visibility = Visibility.Visible;
                    }
                    else
                    {
                        bannerExpiryAlert.Visibility = Visibility.Collapsed;
                    }
                }

                if (!string.IsNullOrEmpty(alertUid) && tier != "ok" && !expiryPopupShowing && !string.Equals(alertUid, lastAckExpiryUid, StringComparison.Ordinal))
                {
                    lastAckExpiryUid = alertUid;
                    try { File.WriteAllText(Path.Combine(PanelDir, ".last_ack_expiry_alert"), alertUid, Encoding.UTF8); } catch { }
                    expiryPopupShowing = true;
                    string popTitle = string.IsNullOrEmpty(alertTitle) ? "静态住宅包到期提醒" : alertTitle;
                    string popBody = alertBanner + "\n\n（本提醒在 7天 / 3天 / 24小时 / 已到期 关键节点自动弹出，续费并点击『立即刷新并验真』后自动解除）";
                    win.Dispatcher.BeginInvoke(new Action(delegate
                    {
                        try
                        {
                            if (win.WindowState == WindowState.Minimized) win.WindowState = WindowState.Normal;
                            win.Activate();
                            win.Topmost = true;
                            win.Topmost = false;
                            MessageBox.Show(win, popBody, "NENEXU 流量管家 · " + popTitle, MessageBoxButton.OK, MessageBoxImage.Warning);
                        }
                        catch { }
                        finally { expiryPopupShowing = false; }
                    }));
                }
            }

            var ds = (d.ContainsKey("daily_selector") && d["daily_selector"] is Dictionary<string, object>)
                ? (Dictionary<string, object>)d["daily_selector"] : null;
            if (ds != null)
            {
                string actId = GetStr(ds, "active_id", "");
                string actName = GetStr(ds, "active_name", "--");
                string actProto = GetStr(ds, "active_proto", "Top-6容灾");
                string eIp = GetStr(ds, "exit_ip", "--");
                string eLoc = GetStr(ds, "exit_loc", "US");
                if (!isSwitching)
                {
                    txtDailyCurrent.Text = string.Format("当前日常承载：{0} [{1}]   |   实测出口：{2} ({3})", actName, actProto, eIp, eLoc);
                }

                if (!cmbDailyNodes.IsDropDownOpen && (!userSelectionDirty || cmbDailyNodes.Items.Count == 0))
                {
                    var nodesArr = ds.ContainsKey("nodes") ? (ds["nodes"] as ArrayList) : null;
                    if (nodesArr != null && nodesArr.Count > 0)
                    {
                        suppressComboEvent = true;
                        cmbDailyNodes.Items.Clear();
                        int selIdx = 0;
                        int idx = 0;
                        foreach (object no in nodesArr)
                        {
                            var nd = no as Dictionary<string, object>;
                            if (nd == null) continue;
                            NodeOption opt = new NodeOption
                            {
                                Id = GetStr(nd, "id"),
                                Name = GetStr(nd, "name"),
                                Display = GetStr(nd, "display")
                            };
                            cmbDailyNodes.Items.Add(opt);
                            if (opt.Id == actId || opt.Name == actName) selIdx = idx;
                            idx++;
                        }
                        if (cmbDailyNodes.Items.Count > 0) cmbDailyNodes.SelectedIndex = selIdx;
                        suppressComboEvent = false;
                    }
                }
            }

            var oh = (d.ContainsKey("once_human") && d["once_human"] is Dictionary<string, object>)
                ? (Dictionary<string, object>)d["once_human"] : null;
            ApplyOnceHumanUi(oh);

            var dy = (d.ContainsKey("douyin_video") && d["douyin_video"] is Dictionary<string, object>)
                ? (Dictionary<string, object>)d["douyin_video"] : null;
            ApplyDouyinUi(dy);

            var gs = (d.ContainsKey("guard_status") && d["guard_status"] is Dictionary<string, object>)
                ? (Dictionary<string, object>)d["guard_status"] : null;
            int bbCount = gs != null ? (int)GetDbl(gs, "blackbox_count", 0) : 0;
            int deadBlockedB = gs != null ? (int)GetDbl(gs, "blocked_dead_resi_bytes", 0) : 0;

            if (btnNetLog != null)
            {
                btnNetLog.Content = bbCount > 0 ? string.Format("📜 断连日志({0})", bbCount) : "📜 断连与修复日志";
            }
            if (deadBlockedB > 0 && txtTodayAttSub != null)
            {
                txtTodayAttSub.Text = string.Format("本机累计扣额：{0}（已自动剔除到期死线握手探测 {1:0.00} KB · 0真实消耗）", FmtMB(totalAtt), deadBlockedB / 1024.0);
            }

            txtFooterStatus.Text = sysOk
                ? string.Format("7898住宅: {0}  ·  7897美区: {1}  ·  断网锁IP与自愈黑匣子: 守护中", p7898, p7897)
                : string.Format("7898住宅: {0}  ·  系统代理待修复: {1}  ·  点右侧一键自检修复", p7898, sysProxy);
            txtFooterStatus.Foreground = sysOk ? BrushHex("#94A3B8") : BrushHex("#FBBF24");

            listDaily.Children.Clear();
            var rows = d.ContainsKey("daily_rows") ? (d["daily_rows"] as ArrayList) : null;
            if (rows != null)
            {
                foreach (object ro in rows)
                {
                    var rd = ro as Dictionary<string, object>;
                    if (rd == null) continue;
                    bool isToday = rd.ContainsKey("is_today") && Convert.ToBoolean(rd["is_today"]);
                    string dt = GetStr(rd, "date") + (isToday ? " (今日)" : "");
                    double aMB = GetDbl(rd, "att_mb");
                    double wMB = GetDbl(rd, "workhorse_mb");
                    double dMB = GetDbl(rd, "direct_mb");

                    Border rowBorder = new Border { BorderBrush = BrushHex("#263348"), BorderThickness = new Thickness(0, 0, 0, 1), Padding = new Thickness(0, 8, 4, 8) };
                    Grid g = new Grid();
                    g.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(125) });
                    g.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });
                    g.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });
                    g.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(85) });

                    TextBlock t0 = new TextBlock { Text = dt, FontSize = 13, FontWeight = isToday ? FontWeights.Bold : FontWeights.Normal, Foreground = BrushHex("#F8FAFC") };
                    TextBlock t1 = new TextBlock { Text = FmtMB(aMB), FontSize = 13, FontWeight = FontWeights.Bold, Foreground = BrushHex("#34D399"), HorizontalAlignment = HorizontalAlignment.Right };
                    TextBlock t2 = new TextBlock { Text = FmtMB(wMB), FontSize = 13, Foreground = BrushHex("#38BDF8"), HorizontalAlignment = HorizontalAlignment.Right };
                    TextBlock t3 = new TextBlock { Text = FmtMB(dMB), FontSize = 12.5, Foreground = BrushHex("#94A3B8"), HorizontalAlignment = HorizontalAlignment.Right };

                    Grid.SetColumn(t0, 0); Grid.SetColumn(t1, 1); Grid.SetColumn(t2, 2); Grid.SetColumn(t3, 3);
                    g.Children.Add(t0); g.Children.Add(t1); g.Children.Add(t2); g.Children.Add(t3);
                    rowBorder.Child = g;
                    listDaily.Children.Add(rowBorder);
                }
            }

            listProcs.Children.Clear();
            var procs = d.ContainsKey("today_procs") ? (d["today_procs"] as ArrayList) : null;
            if (procs != null)
            {
                foreach (object po in procs)
                {
                    var pd = po as Dictionary<string, object>;
                    if (pd == null) continue;
                    string pr = GetStr(pd, "proc", "system");
                    string ln = GetStr(pd, "lane", "");
                    double mb = GetDbl(pd, "mb");

                    string laneText;
                    Brush laneBrush;
                    if (ln == "ATT-Residential") { laneText = "扣 200G 住宅专线"; laneBrush = BrushHex("#34D399"); }
                    else if (ln == "US-Workhorse") { laneText = "美区日常池 · 0扣200G"; laneBrush = BrushHex("#38BDF8"); }
                    else { laneText = "国内/局域网 · 0扣额度"; laneBrush = BrushHex("#94A3B8"); }

                    Border rowBorder = new Border { BorderBrush = BrushHex("#263348"), BorderThickness = new Thickness(0, 0, 0, 1), Padding = new Thickness(0, 7, 4, 7) };
                    Grid g = new Grid();
                    g.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1.3, GridUnitType.Star) });
                    g.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(95) });
                    g.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1.2, GridUnitType.Star) });

                    TextBlock t0 = new TextBlock { Text = pr, FontSize = 13, Foreground = BrushHex("#F8FAFC"), TextTrimming = TextTrimming.CharacterEllipsis };
                    TextBlock t1 = new TextBlock { Text = FmtMB(mb), FontSize = 13, FontWeight = FontWeights.SemiBold, Foreground = BrushHex("#FBBF24"), HorizontalAlignment = HorizontalAlignment.Right };
                    TextBlock t2 = new TextBlock { Text = laneText, FontSize = 12.5, Foreground = laneBrush, HorizontalAlignment = HorizontalAlignment.Right, TextTrimming = TextTrimming.CharacterEllipsis };

                    Grid.SetColumn(t0, 0); Grid.SetColumn(t1, 1); Grid.SetColumn(t2, 2);
                    g.Children.Add(t0); g.Children.Add(t1); g.Children.Add(t2);
                    rowBorder.Child = g;
                    listProcs.Children.Add(rowBorder);
                }
            }
        }

        private static bool Verify7898(out string verifiedIp)
        {
            verifiedIp = "";
            try
            {
                ProcessStartInfo psi = new ProcessStartInfo(PythonExe,
                    "\"" + Path.Combine(PanelDir, "Patrol-QuotaGuard.py") + "\" --verify-7898");
                psi.WorkingDirectory = PanelDir;
                psi.UseShellExecute = false;
                psi.CreateNoWindow = true;
                psi.RedirectStandardOutput = true;
                psi.StandardOutputEncoding = Encoding.UTF8;
                using (Process p = Process.Start(psi))
                {
                    string raw = p.StandardOutput.ReadToEnd().Trim();
                    p.WaitForExit(8000);
                    if (!string.IsNullOrWhiteSpace(raw))
                    {
                        var res = new JavaScriptSerializer().Deserialize<Dictionary<string, object>>(raw);
                        bool ok = res != null && res.ContainsKey("ok") && Convert.ToBoolean(res["ok"]);
                        verifiedIp = GetStr(res, "ip", "");
                        if (ok) return true;
                        string err = GetStr(res, "error", "7898 住宅专线校验未通过，已阻止启动以保护账号。");
                        MessageBox.Show(err, "防漏保护", MessageBoxButton.OK, MessageBoxImage.Warning);
                        return false;
                    }
                }
            }
            catch { }
            MessageBox.Show("无法校验 7898 住宅专线端口，请先点击右下角『一键自检修复』。", "防漏保护", MessageBoxButton.OK, MessageBoxImage.Warning);
            return false;
        }

        private static string FormatBlackboxLogText(Dictionary<string, object> res)
        {
            if (res == null || !res.ContainsKey("events")) return "暂无网络断连或自愈记录。";
            var arr = res["events"] as ArrayList;
            if (arr == null || arr.Count == 0) return "暂无网络断连或自愈记录（后台守护进程每 12 秒巡航监控中）。";
            StringBuilder sb = new StringBuilder();
            sb.AppendLine(string.Format("=== NENEXU 全链路断网前/断网后自愈黑匣子日志 (共 {0} 条，倒序展示最新记录) ===", GetStr(res, "total_count", arr.Count.ToString())));
            sb.AppendLine("日志文件: " + GetStr(res, "log_path", ""));
            sb.AppendLine(new string('=', 86));
            foreach (object item in arr)
            {
                var ev = item as Dictionary<string, object>;
                if (ev == null) continue;
                string ts = GetStr(ev, "ts", "");
                string lvl = GetStr(ev, "level", "INFO");
                string evName = GetStr(ev, "event", "");
                string detail = GetStr(ev, "detail", "");
                var pre = ev.ContainsKey("pre") ? (ev["pre"] as Dictionary<string, object>) : null;
                var post = ev.ContainsKey("post") ? (ev["post"] as Dictionary<string, object>) : null;
                sb.AppendLine(string.Format("[{0}] [{1}] {2}", ts, lvl, evName));
                sb.AppendLine("  详情: " + detail);
                if (pre != null && pre.Count > 0)
                {
                    sb.AppendLine(string.Format("  断前快照: WAN={0} | 美区出口={1}({2}) | Muse组={3} | 7897={4} | 30808={5}",
                        GetStr(pre, "wan_online", "-"), GetStr(pre, "daily_ip", "-"), GetStr(pre, "daily_node", "-"),
                        GetStr(pre, "muse_now", "-"), GetStr(pre, "p7897_alive", "-"), GetStr(pre, "velo_30808_alive", "-")));
                }
                if (post != null && post.Count > 0)
                {
                    sb.AppendLine(string.Format("  断后/恢复: WAN={0} | 美区出口={1}({2}) | AI通道={3} | 7897={4} | TUN={5}",
                        GetStr(post, "wan_online", "-"), GetStr(post, "daily_ip", "-"), GetStr(post, "daily_node", "-"),
                        GetStr(post, "muse_now", "-"), GetStr(post, "p7897_alive", "-"), GetStr(post, "tun_enable", "-")));
                }
                sb.AppendLine(new string('-', 86));
            }
            return sb.ToString();
        }

        private static void OpenNetworkBlackboxModal()
        {
            Window dlg = new Window
            {
                Title = "📜 NENEXU 全链路网络断连前/断连后与自动修复黑匣子日志",
                Width = 880,
                Height = 580,
                Owner = win,
                WindowStartupLocation = WindowStartupLocation.CenterOwner,
                Background = BrushHex("#0F172A"),
                Foreground = BrushHex("#F8FAFC"),
                FontFamily = new FontFamily("Microsoft YaHei UI")
            };
            Grid root = new Grid { Margin = new Thickness(18) };
            root.RowDefinitions.Add(new RowDefinition { Height = GridLength.Auto });
            root.RowDefinitions.Add(new RowDefinition { Height = new GridLength(1, GridUnitType.Star) });
            root.RowDefinitions.Add(new RowDefinition { Height = GridLength.Auto });

            TextBlock hdr = new TextBlock
            {
                Text = "断网前状态快照 → 故障/切换触发原因 → 恢复后自愈验真回执（自动保留最近 500 条持久化记录）",
                FontSize = 13,
                FontWeight = FontWeights.Bold,
                Foreground = BrushHex("#38BDF8"),
                Margin = new Thickness(0, 0, 0, 10)
            };
            Grid.SetRow(hdr, 0);
            root.Children.Add(hdr);

            TextBox box = new TextBox
            {
                IsReadOnly = true,
                TextWrapping = TextWrapping.Wrap,
                VerticalScrollBarVisibility = ScrollBarVisibility.Auto,
                Background = BrushHex("#090D16"),
                Foreground = BrushHex("#E2E8F0"),
                BorderBrush = BrushHex("#334155"),
                BorderThickness = new Thickness(1),
                Padding = new Thickness(12),
                FontFamily = new FontFamily("Consolas, Microsoft YaHei UI"),
                FontSize = 12,
                Text = "正在读取本地黑匣子日志..."
            };
            Grid.SetRow(box, 1);
            root.Children.Add(box);

            StackPanel bar = new StackPanel { Orientation = Orientation.Horizontal, HorizontalAlignment = HorizontalAlignment.Right, Margin = new Thickness(0, 12, 0, 0) };
            Button bReload = new Button { Content = "🔄 刷新日志", Padding = new Thickness(14, 7, 14, 7), Margin = new Thickness(0, 0, 10, 0), Background = BrushHex("#0284C7"), Foreground = Brushes.White, BorderThickness = new Thickness(0), FontWeight = FontWeights.Bold, Cursor = System.Windows.Input.Cursors.Hand };
            Button bCopy = new Button { Content = "📋 复制全部日志", Padding = new Thickness(14, 7, 14, 7), Margin = new Thickness(0, 0, 10, 0), Background = BrushHex("#059669"), Foreground = Brushes.White, BorderThickness = new Thickness(0), FontWeight = FontWeights.Bold, Cursor = System.Windows.Input.Cursors.Hand };
            Button bClose = new Button { Content = "关闭", Padding = new Thickness(16, 7, 16, 7), Background = BrushHex("#334155"), Foreground = Brushes.White, BorderThickness = new Thickness(0), Cursor = System.Windows.Input.Cursors.Hand };

            Action loadLogs = () =>
            {
                box.Text = "正在读取最新黑匣子记录...";
                ThreadPool.QueueUserWorkItem(_ =>
                {
                    Dictionary<string, object> logs = null;
                    try { logs = RunPythonJson("--net-logs", 6000); } catch { }
                    string txt = FormatBlackboxLogText(logs);
                    dlg.Dispatcher.BeginInvoke(new Action(() => { box.Text = txt; }));
                });
            };
            bReload.Click += (s, e) => loadLogs();
            bCopy.Click += (s, e) => { try { Clipboard.SetText(box.Text ?? ""); MessageBox.Show(dlg, "已复制全部网络黑匣子日志到剪贴板。", "复制成功", MessageBoxButton.OK, MessageBoxImage.Information); } catch { } };
            bClose.Click += (s, e) => dlg.Close();
            bar.Children.Add(bReload);
            bar.Children.Add(bCopy);
            bar.Children.Add(bClose);
            Grid.SetRow(bar, 2);
            root.Children.Add(bar);

            dlg.Content = root;
            dlg.ContentRendered += (s, e) => loadLogs();
            dlg.ShowDialog();
        }

        [STAThread]
        public static int Main(string[] args)
        {
            if (args != null && args.Length > 0 && args[0] == "--selftest")
            {
                Console.WriteLine("SELFTEST_OK_V" + AppVersion);
                return 0;
            }

            bool createdNew = false;
            singleInstanceMutex = new Mutex(true, @"Local\NENEXU_QuotaPanel_UI_SingleInstance_v24", out createdNew);
            if (!createdNew)
            {
                try
                {
                    Process cur = Process.GetCurrentProcess();
                    foreach (Process pr in Process.GetProcessesByName(cur.ProcessName))
                    {
                        if (pr.Id != cur.Id && pr.MainWindowHandle != IntPtr.Zero)
                        {
                            ShowWindow(pr.MainWindowHandle, 9);
                            SetForegroundWindow(pr.MainWindowHandle);
                            break;
                        }
                    }
                }
                catch { }
                return 0;
            }

            Application app = new Application();
            win = (Window)XamlReader.Parse(XamlUi);
            string ico = Path.Combine(PanelDir, "nenexu_guard.ico");
            if (!File.Exists(ico)) ico = Path.Combine(AppDomain.CurrentDomain.BaseDirectory, "nenexu_guard.ico");
            if (File.Exists(ico)) win.Icon = new BitmapImage(new Uri(ico, UriKind.Absolute));

            txtTitle = (TextBlock)win.FindName("TxtTitle");
            if (txtTitle != null) txtTitle.Text = "NENEXU 200G 流量管家 v" + AppVersion + " · 全链防漏与断连自愈版";
            win.Title = "NENEXU 200G 流量管家 v" + AppVersion + " · 全链防漏与断连自愈版 (Ctrl+Alt+Q)";
            bannerExpiryAlert = (Border)win.FindName("BannerExpiryAlert");
            txtExpiryBanner = (TextBlock)win.FindName("TxtExpiryBanner");
            try
            {
                string ackFile = Path.Combine(PanelDir, ".last_ack_expiry_alert");
                if (File.Exists(ackFile)) lastAckExpiryUid = File.ReadAllText(ackFile, Encoding.UTF8).Trim();
            }
            catch { }
            txtSub = (TextBlock)win.FindName("TxtSub");
            txtLaneClaude = (TextBlock)win.FindName("TxtLaneClaude");
            txtLaneDaily = (TextBlock)win.FindName("TxtLaneDaily");
            txtLaneDomestic = (TextBlock)win.FindName("TxtLaneDomestic");
            txtTodayAtt = (TextBlock)win.FindName("TxtTodayAtt");
            txtTodayAttSub = (TextBlock)win.FindName("TxtTodayAttSub");
            txtTodaySaved = (TextBlock)win.FindName("TxtTodaySaved");
            txtTodaySavedSub = (TextBlock)win.FindName("TxtTodaySavedSub");
            txtPoolRemain = (TextBlock)win.FindName("TxtPoolRemain");
            txtPoolSub = (TextBlock)win.FindName("TxtPoolSub");
            txtDailyCurrent = (TextBlock)win.FindName("TxtDailyCurrent");
            cmbDailyNodes = (ComboBox)win.FindName("CmbDailyNodes");
            btnSwitchDaily = (Button)win.FindName("BtnSwitchDaily");
            txtFooterStatus = (TextBlock)win.FindName("TxtFooterStatus");
            barPool = (ProgressBar)win.FindName("BarPool");
            listDaily = (StackPanel)win.FindName("ListDaily");
            listProcs = (StackPanel)win.FindName("ListProcs");
            btnRefresh = (Button)win.FindName("BtnRefresh");
            btnOtaUpdate = (Button)win.FindName("BtnOtaUpdate");
            btnDouyin = (Button)win.FindName("BtnDouyin");
            btnOnceHuman = (Button)win.FindName("BtnOnceHuman");
            btnClaudeWeb = (Button)win.FindName("BtnClaudeWeb");
            btnClaudeCli = (Button)win.FindName("BtnClaudeCli");
            btnNetLog = (Button)win.FindName("BtnNetLog");
            btnRepair = (Button)win.FindName("BtnRepair");

            cmbDailyNodes.SelectionChanged += delegate { if (!suppressComboEvent) userSelectionDirty = true; };
            Action triggerOtaCheck = null;
            btnRefresh.Click += delegate
            {
                userSelectionDirty = false;
                TriggerRefresh(true);
                if (triggerOtaCheck != null) triggerOtaCheck();
            };
            btnSwitchDaily.Click += (s, e) => SwitchDailyNodeSelected();
            btnDouyin.Click += (s, e) => ToggleDouyinRegion();
            btnOnceHuman.Click += (s, e) => ToggleOnceHumanRegion();
            btnClaudeWeb.Click += (s, e) =>
            {
                string resiIp;
                if (!Verify7898(out resiIp)) return;
                string localAppB = Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData);
                string[] bCands = new string[]
                {
                    @"C:\Program Files\Google\Chrome\Application\chrome.exe",
                    @"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
                    Path.Combine(localAppB, @"Google\Chrome\Application\chrome.exe"),
                    @"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
                    @"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
                };
                string browser = "";
                foreach (string bc in bCands)
                {
                    if (!string.IsNullOrEmpty(bc) && File.Exists(bc)) { browser = bc; break; }
                }
                if (string.IsNullOrEmpty(browser))
                {
                    MessageBox.Show(win, "未检测到已安装的 Chrome 或 Microsoft Edge 浏览器，请手动在浏览器设置代理 " + LocalIp + ":7898 访问 claude.ai。", "未找到浏览器", MessageBoxButton.OK, MessageBoxImage.Warning);
                    return;
                }
                string prof = Path.Combine(PanelDir, "claude-isolated-profile");
                Directory.CreateDirectory(prof);
                string p7898 = "http://" + LocalIp + ":7898";
                string bArgs = string.Format("--user-data-dir=\"{0}\" --proxy-server=\"{1}\" --host-resolver-rules=\"MAP * ~NOTFOUND , EXCLUDE {2}\" --force-webrtc-ip-handling-policy=disable_non_proxied_udp --disable-quic https://claude.ai/new", prof, p7898, LocalIp);
                try { Process.Start(browser, bArgs); }
                catch (Exception ex) { MessageBox.Show(win, "启动隔离浏览器专窗失败：" + ex.Message, "启动失败", MessageBoxButton.OK, MessageBoxImage.Warning); }
            };
            btnClaudeCli.Click += (s, e) =>
            {
                string resiIp;
                if (!Verify7898(out resiIp)) return;
                string p7898 = "http://" + LocalIp + ":7898";
                string cmd = "$env:HTTP_PROXY='" + p7898 + "'; $env:HTTPS_PROXY='" + p7898 + "'; $env:NO_PROXY='localhost," + LocalIp + ",100.64.0.0/10'; Write-Host '[NENEXU OK] 7898 Locked -> " + resiIp + " (US Static Residential)' -ForegroundColor Green";
                Clipboard.SetText(cmd);
                Process.Start("powershell.exe", "-NoExit -Command \"" + cmd + "\"");
            };
            if (btnNetLog != null)
            {
                btnNetLog.Click += (s, e) => OpenNetworkBlackboxModal();
            }
            btnRepair.Click += (s, e) =>
            {
                if (repairRunning) return;
                repairRunning = true;
                btnRepair.IsEnabled = false;
                btnRepair.Content = "🛠️ 全链修复中...";
                txtSub.Text = "正在执行全链路深度自检修复（Clash + 美区池 + 防横跳分流 + Meta TUN + 真实出口验真）并写入黑匣子日志...";
                ThreadPool.QueueUserWorkItem(_ =>
                {
                    Dictionary<string, object> repRes = null;
                    try
                    {
                        repRes = RunPythonJson("--deep-repair", 40000);
                    }
                    catch { }
                    win.Dispatcher.BeginInvoke(new Action(delegate
                    {
                        repairRunning = false;
                        btnRepair.IsEnabled = true;
                        btnRepair.Content = "🛠️ 一键自检修复";
                        TriggerRefresh(true);
                        if (repRes != null && repRes.ContainsKey("summary"))
                        {
                            string sumTxt = GetStr(repRes, "summary", "");
                            MessageBox.Show(win, sumTxt + "\n\n（本次修复前/修复后完整快照已写入『📜 断连日志』）", "NENEXU 全链路自检修复完成", MessageBoxButton.OK, MessageBoxImage.Information);
                        }
                    }));
                });
            };

            var busUrls = new List<string>();
            try
            {
                string hlPath = Path.Combine(PanelDir, "local_homelab.json");
                if (File.Exists(hlPath))
                {
                    var hlObj = new JavaScriptSerializer().Deserialize<Dictionary<string, object>>(File.ReadAllText(hlPath, Encoding.UTF8));
                    if (hlObj != null && hlObj.ContainsKey("release_bus_urls"))
                    {
                        IEnumerable rawUrls = hlObj["release_bus_urls"] as IEnumerable;
                        if (rawUrls != null)
                        {
                            foreach (object uItem in rawUrls)
                            {
                                string uStr = Convert.ToString(uItem ?? "").Trim();
                                if (uStr.StartsWith("http://", StringComparison.OrdinalIgnoreCase) || uStr.StartsWith("https://", StringComparison.OrdinalIgnoreCase))
                                    busUrls.Add(uStr);
                            }
                        }
                    }
                }
            }
            catch { }

            string exeSelf = Process.GetCurrentProcess().MainModule != null ? Process.GetCurrentProcess().MainModule.FileName : "";
            otaUpdater = new DesktopReleaseBusUpdater(
                "quota-guard",
                AppVersion,
                PanelDir,
                busUrls.ToArray(),
                exeSelf,
                "windows");

            triggerOtaCheck = delegate
            {
                otaUpdater.CheckAndStageAsync(st =>
                {
                    if (st == null || win == null) return;
                    win.Dispatcher.BeginInvoke(new Action(delegate
                    {
                        if (btnOtaUpdate == null) return;
                        if (st.StagedReady && !string.IsNullOrEmpty(st.LatestVersion))
                        {
                            btnOtaUpdate.Content = "🔄 重启更新 v" + st.LatestVersion;
                            btnOtaUpdate.ToolTip = string.IsNullOrEmpty(st.LatestNotes)
                                ? ("新版 v" + st.LatestVersion + " 已验签预下载，点击 3 秒原子覆盖更新")
                                : st.LatestNotes;
                            btnOtaUpdate.Visibility = Visibility.Visible;
                        }
                        else
                        {
                            btnOtaUpdate.Visibility = Visibility.Collapsed;
                        }
                    }));
                });
            };

            if (btnOtaUpdate != null)
            {
                btnOtaUpdate.Click += (s, e) =>
                {
                    btnOtaUpdate.IsEnabled = false;
                    btnOtaUpdate.Content = "⏳ 正在原子覆盖更新...";
                    if (!otaUpdater.LaunchAtomicSwapAndExit(() => win.Close()))
                    {
                        btnOtaUpdate.IsEnabled = true;
                        btnOtaUpdate.Content = "🔄 重启更新";
                        MessageBox.Show("更新包尚未就绪或校验未通过，请稍后重试。", "覆盖更新", MessageBoxButton.OK, MessageBoxImage.Warning);
                    }
                };
            }

            win.Title = "NENEXU 200G 流量管家 v" + AppVersion + " · 全链防漏与断连自愈版 (Ctrl+Alt+Q)";
            DispatcherTimer timer = new DispatcherTimer { Interval = TimeSpan.FromSeconds(10) };
            EventHandler collectTick = delegate { TriggerRefresh(false); };
            timer.Tick += collectTick;

            DispatcherTimer otaTimer = new DispatcherTimer { Interval = TimeSpan.FromMinutes(30) };
            EventHandler otaTick = delegate { triggerOtaCheck(); };
            otaTimer.Tick += otaTick;

            win.Closed += delegate
            {
                timer.Stop();
                timer.Tick -= collectTick;
                otaTimer.Stop();
                otaTimer.Tick -= otaTick;
            };
            timer.Start();
            otaTimer.Start();

            win.ContentRendered += delegate
            {
                triggerOtaCheck();
                string stampFile = Path.Combine(PanelDir, ".last_applied_stage2_ver");
                string appliedVer = "";
                try { if (File.Exists(stampFile)) appliedVer = File.ReadAllText(stampFile, Encoding.UTF8).Trim(); } catch { }
                if (!string.Equals(appliedVer, AppVersion, StringComparison.OrdinalIgnoreCase))
                {
                    repairRunning = true;
                    btnRepair.IsEnabled = false;
                    txtSub.Text = "正在应用 v" + AppVersion + " 最新防漏分流规则并刷新守护进程...";
                    ThreadPool.QueueUserWorkItem(_ =>
                    {
                        try
                        {
                            bool s2Ok = false;
                            ProcessStartInfo psi1 = new ProcessStartInfo(PythonExe, "\"" + Path.Combine(PanelDir, "stage2_deploy_and_cutover.py") + "\"");
                            psi1.WorkingDirectory = PanelDir;
                            psi1.UseShellExecute = false;
                            psi1.CreateNoWindow = true;
                            using (Process p1 = Process.Start(psi1))
                            {
                                if (p1 != null && p1.WaitForExit(18000) && p1.ExitCode == 0) s2Ok = true;
                            }

                            bool dmOk = false;
                            ProcessStartInfo psi2 = new ProcessStartInfo(PythonExe, "\"" + Path.Combine(PanelDir, "Patrol-QuotaGuard.py") + "\" --restart-daemon");
                            psi2.WorkingDirectory = PanelDir;
                            psi2.UseShellExecute = false;
                            psi2.CreateNoWindow = true;
                            using (Process p2 = Process.Start(psi2))
                            {
                                if (p2 != null && p2.WaitForExit(8000) && p2.ExitCode == 0) dmOk = true;
                            }

                            if (s2Ok && dmOk)
                            {
                                File.WriteAllText(stampFile, AppVersion, new UTF8Encoding(false));
                            }
                        }
                        catch { }
                        win.Dispatcher.BeginInvoke(new Action(delegate
                        {
                            repairRunning = false;
                            btnRepair.IsEnabled = true;
                            TriggerRefresh(true);
                        }));
                    });
                }
                else
                {
                    TriggerRefresh(false);
                }
            };
            app.Run(win);
            return 0;
        }
    }
}
