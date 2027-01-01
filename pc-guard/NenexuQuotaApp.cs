using System;
using System.Collections;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.IO.Pipes;
using System.Net;
using System.Runtime.InteropServices;
using System.Text;
using System.Text.RegularExpressions;
using System.Threading;
using System.Web.Script.Serialization;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Controls.Primitives;
using System.Windows.Documents;
using System.Windows.Interop;
using System.Windows.Markup;
using System.Windows.Media;
using System.Windows.Media.Imaging;
using Shapes = System.Windows.Shapes;
using System.Windows.Threading;
using Drawing = System.Drawing;
using WinForms = System.Windows.Forms;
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

        private const string SingleInstanceMutexName = @"Local\NENEXU_QuotaPanel_UI_SingleInstance_v24";
        private const string WakeEventName = @"Local\NENEXU_QuotaPanel_Wake_Event";

        private static readonly string PanelDir = ResolvePanelDir();
        private static readonly string PythonExe = ResolvePythonExe();
        private static readonly string LocalIp = "127." + "0.0.1";
        private static readonly string AppVersion = DesktopReleaseBusUpdater.ReadVersionFile(PanelDir, "0.0.0");

        private static Window win;
        private static TextBlock txtTitle, txtSub, txtFooterStatus, txtDailyCurrent, txtDailyHint;
        private static TextBlock txtBadgeMode, txtBadgeResi;
        private static Border badgeMode, badgeResi, bannerExpiryAlert;
        private static TextBlock txtExpiryBanner;

        private static ColumnDefinition colLaneClaude, colLaneGap1, colDailyAtt;
        private static StackPanel panelLaneClaude;
        private static TextBlock txtLaneClaude, txtLaneDaily, txtLaneDomestic;

        private static Border cardKpi1, cardKpi2, cardKpi3;
        private static TextBlock txtKpi1Title, txtKpi1Val, txtKpi1Sub, txtAiAdmission;
        private static TextBlock txtKpi2Title, txtKpi2Val, txtKpi2Sub;
        private static TextBlock txtKpi3Title, txtKpi3Val, txtKpi3Sub;
        private static ProgressBar barPool;

        private static TextBlock txtDailyHdrAtt, txtDailyHdrWh, txtDailyHdrDir;
        private static Shapes.Ellipse liveDot;
        private static TextBlock txtLiveDown, txtLiveUp, txtLiveConns, txtTrafficPeak;
        private static TextBlock txtTrafficAiRate, txtTrafficDirRate, txtTrafficActive;
        private static Canvas trafficCanvas, rttCanvas;
        private static Border badgeStab;
        private static TextBlock txtStabGrade, txtStabMetrics, txtStabSub;
        private static TextBlock txtStabWinLeft, txtStabWinMid, txtStabWinRight;
        private static Shapes.Polygon trafficFillPoly;
        private static Shapes.Polyline trafficStrokeLine, trafficDirectStrokeLine;

        private static readonly double[] trafficRing = new double[60];
        private static readonly double[] aiTrafficRing = new double[60];
        private static readonly double[] directTrafficRing = new double[60];
        private static int trafficHead = 0;
        private static int trafficCount = 0;
        private static long lastTotalUp = -1;
        private static long lastTotalDown = -1;
        private static Dictionary<string, long> prevConnBytes = new Dictionary<string, long>(StringComparer.Ordinal);
        private static DateTime lastTrafficUtc = DateTime.MinValue;
        private static bool liveTickBusy = false;
        private static bool liveDotBright = true;
        private static string mihomoPipeName = "";
        private static string mihomoHttpAddr = "127." + "0.0.1:9097";
        private static string mihomoSecret = "";
        private static readonly Regex rxUploadTotal = new Regex("\"uploadTotal\"\\s*:\\s*(\\d+)", RegexOptions.Compiled);
        private static readonly Regex rxDownloadTotal = new Regex("\"downloadTotal\"\\s*:\\s*(\\d+)", RegexOptions.Compiled);
        private static readonly Regex rxConnMeta = new Regex("\"metadata\"\\s*:\\s*\\{", RegexOptions.Compiled);
        private static ArrayList lastRttBars = null;

        private static ComboBox cmbDailyNodes;
        private static StackPanel listDaily, listProcs;
        private static Button btnRefresh, btnOtaUpdate, btnScanPool, btnSwitchDaily, btnDouyin, btnOnceHuman, btnClaudeWeb, btnClaudeCli, btnPauseGuard, btnNetLog, btnRepair;

        private static DesktopReleaseBusUpdater otaUpdater;
        private static DispatcherTimer refreshTimer, otaTimer, liveSpeedTimer;
        private static WinForms.NotifyIcon trayIcon;
        private static WinForms.ContextMenuStrip trayMenu;
        private static WinForms.ToolStripMenuItem trayPauseItem;
        private static Drawing.Icon trayNativeIcon;
        private static Mutex singleInstanceMutex;
        private static EventWaitHandle wakeEvent;
        private static volatile bool shuttingDown = false;
        private static bool allowRealClose = false;
        private static bool shownTrayHintOnce = false;
        private static bool lastResidentialActive = false;
        private static bool guardPaused = false;
        private static bool isTogglingPause = false;

        private static string lastAckExpiryUid = "";
        private static bool expiryPopupShowing = false;
        private static bool isBusy = false;
        private static bool pendingRefresh = false;
        private static bool pendingVerifyPorts = false;
        private static bool isSwitching = false;
        private static bool isTogglingOh = false;
        private static bool isTogglingDy = false;
        private static bool repairRunning = false;
        private static bool suppressComboEvent = false;
        private static bool userSelectionDirty = false;

        [DllImport("user32.dll")]
        private static extern bool SetForegroundWindow(IntPtr hWnd);
        [DllImport("user32.dll")]
        private static extern bool ShowWindow(IntPtr hWnd, int nCmdShow);
        [DllImport("dwmapi.dll")]
        private static extern int DwmSetWindowAttribute(IntPtr hwnd, int attr, ref int attrValue, int attrSize);

        private static void EnableDarkTitleBar(Window target)
        {
            if (target == null) return;
            target.SourceInitialized += (s, e) =>
            {
                try
                {
                    IntPtr hwnd = new WindowInteropHelper(target).Handle;
                    if (hwnd == IntPtr.Zero) return;
                    int dark = 1;
                    DwmSetWindowAttribute(hwnd, 20, ref dark, sizeof(int));
                    int captionColor = 0x00151515;
                    DwmSetWindowAttribute(hwnd, 35, ref captionColor, sizeof(int));
                }
                catch { }
            };
        }

        private const string XamlUi = @"
<Window xmlns='http://schemas.microsoft.com/winfx/2006/xaml/presentation'
        xmlns:x='http://schemas.microsoft.com/winfx/2006/xaml'
        Title='NENEXU 流量管家 (Ctrl+Alt+Q)'
        Width='1080' Height='810' MinWidth='860' MinHeight='680'
        WindowStartupLocation='CenterScreen'
        Background='#0C0C0E' Foreground='#FAFAFA'
        FontFamily='Segoe UI Variable Text, Microsoft YaHei UI' TextOptions.TextFormattingMode='Display' UseLayoutRounding='True'>
    <Window.Resources>
        <!-- Minimal Neutral ScrollBar -->
        <Style TargetType='{x:Type ScrollBar}'>
            <Setter Property='Width' Value='6'/>
            <Setter Property='MinWidth' Value='6'/>
            <Setter Property='Background' Value='Transparent'/>
            <Setter Property='Template'>
                <Setter.Value>
                    <ControlTemplate TargetType='{x:Type ScrollBar}'>
                        <Grid Background='Transparent' SnapsToDevicePixels='True'>
                            <Track x:Name='PART_Track' IsDirectionReversed='True'>
                                <Track.Thumb>
                                    <Thumb>
                                        <Thumb.Template>
                                            <ControlTemplate TargetType='{x:Type Thumb}'>
                                                <Border x:Name='ThumbBorder' Background='#2E2E34' CornerRadius='3' Margin='1,2,1,2'/>
                                                <ControlTemplate.Triggers>
                                                    <Trigger Property='IsMouseOver' Value='True'>
                                                        <Setter TargetName='ThumbBorder' Property='Background' Value='#45454F'/>
                                                    </Trigger>
                                                    <Trigger Property='IsDragging' Value='True'>
                                                        <Setter TargetName='ThumbBorder' Property='Background' Value='#5A5A66'/>
                                                    </Trigger>
                                                </ControlTemplate.Triggers>
                                            </ControlTemplate>
                                        </Thumb.Template>
                                    </Thumb>
                                </Track.Thumb>
                            </Track>
                        </Grid>
                    </ControlTemplate>
                </Setter.Value>
            </Setter>
        </Style>

        <!-- Neutral Button System -->
        <Style x:Key='RoundedBtn' TargetType='{x:Type Button}'>
            <Setter Property='Foreground' Value='#F4F4F5'/>
            <Setter Property='Background' Value='#1E1E22'/>
            <Setter Property='BorderBrush' Value='#2C2C32'/>
            <Setter Property='BorderThickness' Value='1'/>
            <Setter Property='FontSize' Value='12.5'/>
            <Setter Property='FontWeight' Value='SemiBold'/>
            <Setter Property='Padding' Value='14,8'/>
            <Setter Property='Cursor' Value='Hand'/>
            <Setter Property='Template'>
                <Setter.Value>
                    <ControlTemplate TargetType='{x:Type Button}'>
                        <Border x:Name='Bd' Background='{TemplateBinding Background}' BorderBrush='{TemplateBinding BorderBrush}'
                                BorderThickness='{TemplateBinding BorderThickness}' CornerRadius='8' Padding='{TemplateBinding Padding}'
                                SnapsToDevicePixels='True'>
                            <ContentPresenter HorizontalAlignment='Center' VerticalAlignment='Center' RecognizesAccessKey='True'/>
                        </Border>
                        <ControlTemplate.Triggers>
                            <Trigger Property='IsMouseOver' Value='True'>
                                <Setter TargetName='Bd' Property='Opacity' Value='0.88'/>
                            </Trigger>
                            <Trigger Property='IsPressed' Value='True'>
                                <Setter TargetName='Bd' Property='Opacity' Value='0.76'/>
                            </Trigger>
                            <Trigger Property='IsEnabled' Value='False'>
                                <Setter TargetName='Bd' Property='Opacity' Value='0.45'/>
                            </Trigger>
                        </ControlTemplate.Triggers>
                    </ControlTemplate>
                </Setter.Value>
            </Setter>
        </Style>

        <Style x:Key='PrimaryBtn' TargetType='{x:Type Button}' BasedOn='{StaticResource RoundedBtn}'>
            <Setter Property='Background' Value='#3B82F6'/>
            <Setter Property='BorderBrush' Value='#3B82F6'/>
            <Setter Property='Foreground' Value='#FFFFFF'/>
            <Setter Property='FontWeight' Value='SemiBold'/>
        </Style>

        <Style x:Key='GhostBtn' TargetType='{x:Type Button}' BasedOn='{StaticResource RoundedBtn}'>
            <Setter Property='Background' Value='#151518'/>
            <Setter Property='BorderBrush' Value='#27272C'/>
            <Setter Property='Foreground' Value='#D4D4D8'/>
            <Setter Property='Padding' Value='12,7'/>
            <Setter Property='FontSize' Value='12'/>
        </Style>

        <!-- Neutral Charcoal ComboBox -->
        <Style x:Key='DarkComboItem' TargetType='{x:Type ComboBoxItem}'>
            <Setter Property='Foreground' Value='#E4E4E7'/>
            <Setter Property='Background' Value='Transparent'/>
            <Setter Property='Padding' Value='10,8'/>
            <Setter Property='FontSize' Value='12.5'/>
            <Setter Property='Template'>
                <Setter.Value>
                    <ControlTemplate TargetType='{x:Type ComboBoxItem}'>
                        <Border x:Name='ItemBd' Background='{TemplateBinding Background}' Padding='{TemplateBinding Padding}' CornerRadius='6' Margin='4,2'>
                            <ContentPresenter/>
                        </Border>
                        <ControlTemplate.Triggers>
                            <Trigger Property='IsHighlighted' Value='True'>
                                <Setter TargetName='ItemBd' Property='Background' Value='#26262C'/>
                                <Setter Property='Foreground' Value='#FAFAFA'/>
                            </Trigger>
                            <Trigger Property='IsSelected' Value='True'>
                                <Setter TargetName='ItemBd' Property='Background' Value='#1E293B'/>
                                <Setter Property='Foreground' Value='#93C5FD'/>
                            </Trigger>
                        </ControlTemplate.Triggers>
                    </ControlTemplate>
                </Setter.Value>
            </Setter>
        </Style>

        <Style x:Key='DarkComboBox' TargetType='{x:Type ComboBox}'>
            <Setter Property='Foreground' Value='#FAFAFA'/>
            <Setter Property='Background' Value='#1E1E22'/>
            <Setter Property='BorderBrush' Value='#2C2C32'/>
            <Setter Property='BorderThickness' Value='1'/>
            <Setter Property='Height' Value='36'/>
            <Setter Property='FontSize' Value='12.5'/>
            <Setter Property='FontWeight' Value='Medium'/>
            <Setter Property='ItemContainerStyle' Value='{StaticResource DarkComboItem}'/>
            <Setter Property='Template'>
                <Setter.Value>
                    <ControlTemplate TargetType='{x:Type ComboBox}'>
                        <Grid>
                            <ToggleButton x:Name='ToggleBtn' Focusable='False' ClickMode='Press'
                                          IsChecked='{Binding IsDropDownOpen, Mode=TwoWay, RelativeSource={RelativeSource TemplatedParent}}'>
                                <ToggleButton.Template>
                                    <ControlTemplate TargetType='{x:Type ToggleButton}'>
                                        <Border x:Name='DropBd' Background='#1E1E22' BorderBrush='#2C2C32' BorderThickness='1' CornerRadius='8'>
                                            <Grid>
                                                <Grid.ColumnDefinitions>
                                                    <ColumnDefinition Width='*'/>
                                                    <ColumnDefinition Width='28'/>
                                                </Grid.ColumnDefinitions>
                                                <Path Grid.Column='1' Data='M 0 0 L 4 4.5 L 8 0' Stroke='#A1A1AA' StrokeThickness='1.5'
                                                      HorizontalAlignment='Center' VerticalAlignment='Center'/>
                                            </Grid>
                                        </Border>
                                        <ControlTemplate.Triggers>
                                            <Trigger Property='IsMouseOver' Value='True'>
                                                <Setter TargetName='DropBd' Property='BorderBrush' Value='#52525B'/>
                                            </Trigger>
                                        </ControlTemplate.Triggers>
                                    </ControlTemplate>
                                </ToggleButton.Template>
                            </ToggleButton>
                            <ContentPresenter x:Name='ContentSite' IsHitTestVisible='False'
                                              Content='{TemplateBinding SelectionBoxItem}'
                                              ContentTemplate='{TemplateBinding SelectionBoxItemTemplate}'
                                              Margin='12,0,30,0' VerticalAlignment='Center' HorizontalAlignment='Left'/>
                            <Popup x:Name='Popup' Placement='Bottom' IsOpen='{TemplateBinding IsDropDownOpen}'
                                   AllowsTransparency='True' Focusable='False' PopupAnimation='Fade'>
                                <Border Margin='0,4,0,0' MinWidth='{TemplateBinding ActualWidth}' MaxHeight='280'
                                        Background='#151518' BorderBrush='#2E2E34' BorderThickness='1' CornerRadius='8' Padding='2'>
                                    <ScrollViewer VerticalScrollBarVisibility='Auto'>
                                        <StackPanel IsItemsHost='True'/>
                                    </ScrollViewer>
                                </Border>
                            </Popup>
                        </Grid>
                    </ControlTemplate>
                </Setter.Value>
            </Setter>
        </Style>

        <!-- Clean Flat ProgressBar -->
        <Style x:Key='FlatProgress' TargetType='{x:Type ProgressBar}'>
            <Setter Property='Height' Value='6'/>
            <Setter Property='Background' Value='#242429'/>
            <Setter Property='Foreground' Value='#10B981'/>
            <Setter Property='Template'>
                <Setter.Value>
                    <ControlTemplate TargetType='{x:Type ProgressBar}'>
                        <Border Background='{TemplateBinding Background}' CornerRadius='3'>
                            <Grid x:Name='PART_Track'>
                                <Border x:Name='PART_Indicator' Background='{TemplateBinding Foreground}' CornerRadius='3' HorizontalAlignment='Left'/>
                            </Grid>
                        </Border>
                    </ControlTemplate>
                </Setter.Value>
            </Setter>
        </Style>
    </Window.Resources>

    <Grid Margin='20,16,20,16'>
        <Grid.RowDefinitions>
            <RowDefinition Height='Auto'/>
            <RowDefinition Height='Auto'/>
            <RowDefinition Height='Auto'/>
            <RowDefinition Height='Auto'/>
            <RowDefinition Height='Auto'/>
            <RowDefinition Height='*'/>
            <RowDefinition Height='Auto'/>
        </Grid.RowDefinitions>

        <!-- Row 0: Clean Header -->
        <StackPanel Grid.Row='0' Margin='0,0,0,16'>
            <Grid>
                <Grid.ColumnDefinitions>
                    <ColumnDefinition Width='*'/>
                    <ColumnDefinition Width='Auto'/>
                </Grid.ColumnDefinitions>
                <StackPanel Grid.Column='0' Margin='0,0,16,0'>
                    <StackPanel Orientation='Horizontal' VerticalAlignment='Center'>
                        <TextBlock Name='TxtTitle' Text='NENEXU 流量管家' FontSize='20' FontWeight='SemiBold' Foreground='#FAFAFA' VerticalAlignment='Center'/>
                        <Border Name='BadgeMode' Background='#182234' BorderBrush='#263854' BorderThickness='1' CornerRadius='6' Padding='8,2' Margin='12,0,0,0' VerticalAlignment='Center'>
                            <TextBlock Name='TxtBadgeMode' Text='美区双线热备' FontSize='11' FontWeight='Medium' Foreground='#93C5FD'/>
                        </Border>
                        <Border Name='BadgeResi' Visibility='Collapsed' Background='#1C1C20' BorderBrush='#29292F' BorderThickness='1' CornerRadius='6' Padding='8,2' Margin='8,0,0,0' VerticalAlignment='Center'>
                            <TextBlock Name='TxtBadgeResi' Text='住宅舱停用 · :7898 已阻断' FontSize='11' Foreground='#A1A1AA'/>
                        </Border>
                    </StackPanel>
                    <TextBlock Name='TxtSub' Text='正在同步实时出口与分流账单' FontSize='12' Foreground='#71717A' Margin='0,4,0,0' TextTrimming='CharacterEllipsis' Typography.NumeralAlignment='Tabular'/>
                </StackPanel>
                <StackPanel Grid.Column='1' Orientation='Horizontal' VerticalAlignment='Center'>
                    <Button Name='BtnOtaUpdate' Style='{StaticResource RoundedBtn}' Content='重启更新' Margin='0,0,8,0' Visibility='Collapsed'
                            Background='#12261E' BorderBrush='#1E4435' Foreground='#34D399'/>
                    <Button Name='BtnRefresh' Style='{StaticResource PrimaryBtn}' Content='立即刷新'/>
                </StackPanel>
            </Grid>

            <Border Name='BannerExpiryAlert' Visibility='Collapsed' Background='#261E10' BorderBrush='#4A3718' BorderThickness='1' CornerRadius='8' Padding='12,8' Margin='0,12,0,0'>
                <TextBlock Name='TxtExpiryBanner' Text='' FontSize='12' FontWeight='Medium' Foreground='#FCD34D' TextWrapping='Wrap'/>
            </Border>
        </StackPanel>

        <!-- Row 1: Elastic Route Summary Bar -->
        <Border Grid.Row='1' Background='#151518' BorderBrush='#222227' BorderThickness='1' CornerRadius='12' Padding='16,12' Margin='0,0,0,12'>
            <Grid>
                <Grid.ColumnDefinitions>
                    <ColumnDefinition Name='ColLaneClaude' Width='0'/>
                    <ColumnDefinition Name='ColLaneGap1' Width='0'/>
                    <ColumnDefinition Width='1*'/>
                    <ColumnDefinition Width='16'/>
                    <ColumnDefinition Width='1*'/>
                </Grid.ColumnDefinitions>
                <StackPanel Name='PanelLaneClaude' Grid.Column='0' Visibility='Collapsed'>
                    <StackPanel Orientation='Horizontal' VerticalAlignment='Center'>
                        <Ellipse Width='6' Height='6' Fill='#10B981' Margin='0,0,6,0'/>
                        <TextBlock Text='静态住宅专窗 (:7898)' FontSize='11.5' Foreground='#A1A1AA' FontWeight='Medium'/>
                    </StackPanel>
                    <TextBlock Name='TxtLaneClaude' Text='--' FontSize='12.5' Foreground='#E4E4E7' Margin='0,4,0,0' TextTrimming='CharacterEllipsis' Typography.NumeralAlignment='Tabular'/>
                </StackPanel>
                <StackPanel Grid.Column='2'>
                    <StackPanel Orientation='Horizontal' VerticalAlignment='Center'>
                        <Ellipse Width='6' Height='6' Fill='#3B82F6' Margin='0,0,6,0'/>
                        <TextBlock Text='美区 AI 主力池 (:7897 / :18989)' FontSize='11.5' Foreground='#A1A1AA' FontWeight='Medium'/>
                    </StackPanel>
                    <TextBlock Name='TxtLaneDaily' Text='正在核验出口' FontSize='12.5' Foreground='#E4E4E7' Margin='0,4,0,0' TextTrimming='CharacterEllipsis' Typography.NumeralAlignment='Tabular'/>
                </StackPanel>
                <StackPanel Grid.Column='4'>
                    <StackPanel Orientation='Horizontal' VerticalAlignment='Center'>
                        <Ellipse Width='6' Height='6' Fill='#71717A' Margin='0,0,6,0'/>
                        <TextBlock Text='国内与局域网直连' FontSize='11.5' Foreground='#A1A1AA' FontWeight='Medium'/>
                    </StackPanel>
                    <TextBlock Name='TxtLaneDomestic' Text='本地宽带直连' FontSize='12.5' Foreground='#E4E4E7' Margin='0,4,0,0' TextTrimming='CharacterEllipsis'/>
                </StackPanel>
            </Grid>
        </Border>

        <!-- Row 2: Equal-Width 3 KPI Cards (8px grid, neutral surfaces, tabular numbers) -->
        <Grid Grid.Row='2' Margin='0,0,0,12'>
            <Grid.ColumnDefinitions>
                <ColumnDefinition Width='1*'/>
                <ColumnDefinition Width='12'/>
                <ColumnDefinition Width='1*'/>
                <ColumnDefinition Width='12'/>
                <ColumnDefinition Width='1*'/>
            </Grid.ColumnDefinitions>

            <Border Name='CardKpi1' Grid.Column='0' Background='#151518' BorderBrush='#222227' BorderThickness='1' CornerRadius='12' Padding='16,14'>
                <StackPanel>
                    <Grid>
                        <Grid.ColumnDefinitions>
                            <ColumnDefinition Width='*'/>
                            <ColumnDefinition Width='Auto'/>
                        </Grid.ColumnDefinitions>
                        <TextBlock Name='TxtKpi1Title' Grid.Column='0' Text='美区出口 IP' FontSize='12' Foreground='#A1A1AA' TextTrimming='CharacterEllipsis'/>
                        <TextBlock Name='TxtAiAdmission' Grid.Column='1' Text='' FontSize='11' FontWeight='Medium' Foreground='#34D399' Margin='8,0,0,0' VerticalAlignment='Center'/>
                    </Grid>
                    <TextBlock Name='TxtKpi1Val' Text='--' FontSize='24' FontWeight='SemiBold' Foreground='#FAFAFA' Margin='0,6,0,4' TextTrimming='CharacterEllipsis' Typography.NumeralAlignment='Tabular'/>
                    <TextBlock Name='TxtKpi1Sub' Text='正在读取主线与备线' FontSize='11.5' Foreground='#71717A' TextTrimming='CharacterEllipsis' Typography.NumeralAlignment='Tabular'/>
                </StackPanel>
            </Border>

            <Border Name='CardKpi2' Grid.Column='2' Background='#151518' BorderBrush='#222227' BorderThickness='1' CornerRadius='12' Padding='16,14'>
                <StackPanel>
                    <TextBlock Name='TxtKpi2Title' Text='今日 AI 池流量' FontSize='12' Foreground='#A1A1AA' TextTrimming='CharacterEllipsis'/>
                    <TextBlock Name='TxtKpi2Val' Text='0.00 MB' FontSize='24' FontWeight='SemiBold' Foreground='#FAFAFA' Margin='0,6,0,4' TextTrimming='CharacterEllipsis' Typography.NumeralAlignment='Tabular'/>
                    <TextBlock Name='TxtKpi2Sub' Text='统计中' FontSize='11.5' Foreground='#71717A' TextTrimming='CharacterEllipsis' Typography.NumeralAlignment='Tabular'/>
                </StackPanel>
            </Border>

            <Border Name='CardKpi3' Grid.Column='4' Background='#151518' BorderBrush='#222227' BorderThickness='1' CornerRadius='12' Padding='16,14'>
                <StackPanel>
                    <TextBlock Name='TxtKpi3Title' Text='今日国内直连' FontSize='12' Foreground='#A1A1AA' TextTrimming='CharacterEllipsis'/>
                    <TextBlock Name='TxtKpi3Val' Text='0.00 MB' FontSize='24' FontWeight='SemiBold' Foreground='#FAFAFA' Margin='0,6,0,4' TextTrimming='CharacterEllipsis' Typography.NumeralAlignment='Tabular'/>
                    <ProgressBar Name='BarPool' Style='{StaticResource FlatProgress}' Visibility='Collapsed' Minimum='0' Maximum='100' Value='0' Margin='0,2,0,4'/>
                    <TextBlock Name='TxtKpi3Sub' Text='统计中' FontSize='11.5' Foreground='#71717A' TextTrimming='CharacterEllipsis' Typography.NumeralAlignment='Tabular'/>
                </StackPanel>
            </Border>
        </Grid>

        <!-- Row 3: Equal-Width Live Throughput + Link Stability -->
        <Grid Grid.Row='3' Margin='0,0,0,12'>
            <Grid.ColumnDefinitions>
                <ColumnDefinition Width='1*'/>
                <ColumnDefinition Width='12'/>
                <ColumnDefinition Width='1*'/>
            </Grid.ColumnDefinitions>

            <Border Grid.Column='0' Background='#151518' BorderBrush='#222227' BorderThickness='1' CornerRadius='12' Padding='16,12'>
                <Grid>
                    <Grid.RowDefinitions>
                        <RowDefinition Height='Auto'/>
                        <RowDefinition Height='46'/>
                        <RowDefinition Height='Auto'/>
                    </Grid.RowDefinitions>
                    <Grid Grid.Row='0' Margin='0,0,0,6'>
                        <Grid.ColumnDefinitions>
                            <ColumnDefinition Width='Auto'/>
                            <ColumnDefinition Width='*'/>
                            <ColumnDefinition Width='Auto'/>
                        </Grid.ColumnDefinitions>
                        <StackPanel Grid.Column='0' Orientation='Horizontal' VerticalAlignment='Center'>
                            <Ellipse Name='LiveDot' Width='6' Height='6' Fill='#10B981' Margin='0,0,6,0' VerticalAlignment='Center'/>
                            <TextBlock Text='实时吞吐' FontSize='12' FontWeight='Medium' Foreground='#D4D4D8' VerticalAlignment='Center'/>
                        </StackPanel>
                        <StackPanel Grid.Column='1' Orientation='Horizontal' HorizontalAlignment='Center' VerticalAlignment='Center'>
                            <TextBlock Name='TxtLiveDown' Text='↓ 0.0 KB/s' FontSize='12' FontWeight='SemiBold' Foreground='#FAFAFA' Margin='0,0,10,0' Typography.NumeralAlignment='Tabular'/>
                            <TextBlock Name='TxtLiveUp' Text='↑ 0.0 KB/s' FontSize='12' FontWeight='SemiBold' Foreground='#A1A1AA' Typography.NumeralAlignment='Tabular'/>
                        </StackPanel>
                        <TextBlock Name='TxtLiveConns' Grid.Column='2' Text='连接 --' FontSize='11' Foreground='#71717A' VerticalAlignment='Center' Typography.NumeralAlignment='Tabular'/>
                    </Grid>
                    <Border Grid.Row='1' Background='#101013' CornerRadius='8' ClipToBounds='True'>
                        <Grid>
                            <Canvas Name='TrafficCanvas' ClipToBounds='True'/>
                            <Border Background='#CC101013' CornerRadius='4' Padding='5,1' HorizontalAlignment='Left' VerticalAlignment='Top' Margin='6,4,0,0' IsHitTestVisible='False'>
                                <TextBlock Name='TxtTrafficPeak' Text='60s 双轨波形' FontSize='10' Foreground='#71717A' Typography.NumeralAlignment='Tabular'/>
                            </Border>
                        </Grid>
                    </Border>
                    <Grid Grid.Row='2' Margin='2,6,2,0'>
                        <Grid.ColumnDefinitions>
                            <ColumnDefinition Width='Auto'/>
                            <ColumnDefinition Width='*'/>
                        </Grid.ColumnDefinitions>
                        <StackPanel Grid.Column='0' Orientation='Horizontal' VerticalAlignment='Center'>
                            <Ellipse Width='6' Height='6' Fill='#3B82F6' Margin='0,0,5,0' VerticalAlignment='Center'/>
                            <TextBlock Name='TxtTrafficAiRate' Text='AI池 0 B/s' FontSize='10.5' Foreground='#93C5FD' Margin='0,0,10,0' Typography.NumeralAlignment='Tabular'/>
                            <Ellipse Width='6' Height='6' Fill='#10B981' Margin='0,0,5,0' VerticalAlignment='Center'/>
                            <TextBlock Name='TxtTrafficDirRate' Text='直连 0 B/s' FontSize='10.5' Foreground='#6EE7B7' Typography.NumeralAlignment='Tabular'/>
                        </StackPanel>
                        <TextBlock Name='TxtTrafficActive' Grid.Column='1' Text='最近 60s · 待机中' FontSize='10.5' Foreground='#71717A'
                                   HorizontalAlignment='Right' VerticalAlignment='Center' TextTrimming='CharacterEllipsis' Typography.NumeralAlignment='Tabular'/>
                    </Grid>
                </Grid>
            </Border>

            <Border Grid.Column='2' Background='#151518' BorderBrush='#222227' BorderThickness='1' CornerRadius='12' Padding='16,12'>
                <Grid>
                    <Grid.RowDefinitions>
                        <RowDefinition Height='Auto'/>
                        <RowDefinition Height='46'/>
                        <RowDefinition Height='Auto'/>
                    </Grid.RowDefinitions>
                    <Grid Grid.Row='0' Margin='0,0,0,6'>
                        <Grid.ColumnDefinitions>
                            <ColumnDefinition Width='Auto'/>
                            <ColumnDefinition Width='*'/>
                        </Grid.ColumnDefinitions>
                        <StackPanel Grid.Column='0' Orientation='Horizontal' VerticalAlignment='Center'>
                            <TextBlock Text='链路稳定性' FontSize='12' FontWeight='Medium' Foreground='#D4D4D8' VerticalAlignment='Center'/>
                            <Border Name='BadgeStab' Background='#12261E' BorderBrush='#1E4435' BorderThickness='1' CornerRadius='6' Padding='6,1' Margin='8,0,0,0' VerticalAlignment='Center'>
                                <TextBlock Name='TxtStabGrade' Text='采集中' FontSize='10.5' FontWeight='Medium' Foreground='#34D399' Typography.NumeralAlignment='Tabular'/>
                            </Border>
                        </StackPanel>
                        <TextBlock Name='TxtStabMetrics' Grid.Column='1' Text='延迟 -- · 抖动 -- · P95 --' FontSize='11' Foreground='#A1A1AA' Typography.NumeralAlignment='Tabular'
                                   HorizontalAlignment='Right' VerticalAlignment='Center' TextTrimming='CharacterEllipsis'/>
                    </Grid>
                    <Border Grid.Row='1' Background='#101013' CornerRadius='8' Padding='8,4'>
                        <Grid>
                            <Grid.ColumnDefinitions>
                                <ColumnDefinition Width='*'/>
                                <ColumnDefinition Width='12'/>
                                <ColumnDefinition Width='Auto'/>
                            </Grid.ColumnDefinitions>
                            <Canvas Name='RttCanvas' Grid.Column='0' ClipToBounds='True'/>
                            <TextBlock Name='TxtStabSub' Grid.Column='2' Text='每 24s 自动探活&#x0a;异常写入日志'
                                       FontSize='10.5' Foreground='#71717A' VerticalAlignment='Center' HorizontalAlignment='Right'
                                       TextAlignment='Right' Typography.NumeralAlignment='Tabular'/>
                        </Grid>
                    </Border>
                    <Grid Grid.Row='2' Margin='2,6,2,0'>
                        <Grid.ColumnDefinitions>
                            <ColumnDefinition Width='Auto'/>
                            <ColumnDefinition Width='*'/>
                            <ColumnDefinition Width='Auto'/>
                        </Grid.ColumnDefinitions>
                        <TextBlock Name='TxtStabWinLeft' Grid.Column='0' Text='--:--' FontSize='10.5' Foreground='#52525B' Typography.NumeralAlignment='Tabular'/>
                        <TextBlock Name='TxtStabWinMid' Grid.Column='1' Text='近 24 次美区探活 · 柱高代表延迟' FontSize='10.5' Foreground='#71717A' HorizontalAlignment='Center' TextTrimming='CharacterEllipsis'/>
                        <TextBlock Name='TxtStabWinRight' Grid.Column='2' Text='实时' FontSize='10.5' Foreground='#71717A' Typography.NumeralAlignment='Tabular'/>
                    </Grid>
                </Grid>
            </Border>
        </Grid>

        <!-- Row 4: US Anchor Control & On-Demand Pool Scanner Entry -->
        <Border Grid.Row='4' Background='#151518' BorderBrush='#222227' BorderThickness='1' CornerRadius='12' Padding='16,12' Margin='0,0,0,12'>
            <Grid>
                <Grid.ColumnDefinitions>
                    <ColumnDefinition Width='1.1*'/>
                    <ColumnDefinition Width='12'/>
                    <ColumnDefinition Width='1*'/>
                    <ColumnDefinition Width='8'/>
                    <ColumnDefinition Width='Auto'/>
                    <ColumnDefinition Width='8'/>
                    <ColumnDefinition Width='Auto'/>
                </Grid.ColumnDefinitions>
                <StackPanel Grid.Column='0' VerticalAlignment='Center'>
                    <TextBlock Name='TxtDailyCurrent' Text='当前锚点：智能推荐美区池' FontSize='13' FontWeight='SemiBold' Foreground='#FAFAFA' TextTrimming='CharacterEllipsis' Typography.NumeralAlignment='Tabular'/>
                    <TextBlock Name='TxtDailyHint' Text='优先锁定加州住宅或原生节点，异常自动回落热备' FontSize='11.5' Foreground='#71717A' Margin='0,3,0,0' TextTrimming='CharacterEllipsis'/>
                </StackPanel>
                <ComboBox Name='CmbDailyNodes' Grid.Column='2' Style='{StaticResource DarkComboBox}' VerticalAlignment='Center'/>
                <Button Name='BtnScanPool' Grid.Column='4' Style='{StaticResource RoundedBtn}' Content='节点体检与选线' Padding='12,8' VerticalAlignment='Center'
                        ToolTip='按需扫描订阅中的美区节点，查看精准出口 IP、州/城市、住宅或机房类型、延迟及 AGY/Codex 准入'/>
                <Button Name='BtnSwitchDaily' Grid.Column='6' Style='{StaticResource PrimaryBtn}' Content='应用锚点' Padding='14,8' VerticalAlignment='Center'/>
            </Grid>
        </Border>

        <!-- Row 5: Equal-Width Daily Ledger & Process Breakdown -->
        <Grid Grid.Row='5'>
            <Grid.ColumnDefinitions>
                <ColumnDefinition Width='1*'/>
                <ColumnDefinition Width='12'/>
                <ColumnDefinition Width='1*'/>
            </Grid.ColumnDefinitions>

            <Border Grid.Column='0' Background='#151518' BorderBrush='#222227' BorderThickness='1' CornerRadius='12' Padding='16,14'>
                <Grid>
                    <Grid.RowDefinitions>
                        <RowDefinition Height='Auto'/>
                        <RowDefinition Height='Auto'/>
                        <RowDefinition Height='*'/>
                    </Grid.RowDefinitions>
                    <TextBlock Grid.Row='0' Text='每日流量账单' FontSize='13.5' FontWeight='SemiBold' Foreground='#FAFAFA' Margin='0,0,0,10'/>
                    <Border Grid.Row='1' BorderBrush='#242429' BorderThickness='0,0,0,1' Padding='0,0,10,8' Margin='0,0,0,4'>
                        <Grid>
                            <Grid.ColumnDefinitions>
                                <ColumnDefinition Width='124'/>
                                <ColumnDefinition Name='ColDailyAtt' Width='0'/>
                                <ColumnDefinition Width='*'/>
                                <ColumnDefinition Width='*'/>
                            </Grid.ColumnDefinitions>
                            <TextBlock Grid.Column='0' Text='日期' FontSize='11.5' Foreground='#71717A'/>
                            <TextBlock Name='TxtDailyHdrAtt' Grid.Column='1' Text='200G 住宅' FontSize='11.5' Foreground='#71717A' HorizontalAlignment='Right' Visibility='Collapsed'/>
                            <TextBlock Name='TxtDailyHdrWh' Grid.Column='2' Text='美区 AI 池' FontSize='11.5' Foreground='#71717A' HorizontalAlignment='Right'/>
                            <TextBlock Name='TxtDailyHdrDir' Grid.Column='3' Text='国内直连' FontSize='11.5' Foreground='#71717A' HorizontalAlignment='Right'/>
                        </Grid>
                    </Border>
                    <ScrollViewer Grid.Row='2' VerticalScrollBarVisibility='Auto'>
                        <StackPanel Name='ListDaily' Margin='0,0,6,0'/>
                    </ScrollViewer>
                </Grid>
            </Border>

            <Border Grid.Column='2' Background='#151518' BorderBrush='#222227' BorderThickness='1' CornerRadius='12' Padding='16,14'>
                <Grid>
                    <Grid.RowDefinitions>
                        <RowDefinition Height='Auto'/>
                        <RowDefinition Height='Auto'/>
                        <RowDefinition Height='*'/>
                    </Grid.RowDefinitions>
                    <TextBlock Grid.Row='0' Text='进程分流明细' FontSize='13.5' FontWeight='SemiBold' Foreground='#FAFAFA' Margin='0,0,0,10'/>
                    <Border Grid.Row='1' BorderBrush='#242429' BorderThickness='0,0,0,1' Padding='0,0,10,8' Margin='0,0,0,4'>
                        <Grid>
                            <Grid.ColumnDefinitions>
                                <ColumnDefinition Width='1.35*'/>
                                <ColumnDefinition Width='92'/>
                                <ColumnDefinition Width='1.05*'/>
                            </Grid.ColumnDefinitions>
                            <TextBlock Grid.Column='0' Text='进程名称' FontSize='11.5' Foreground='#71717A'/>
                            <TextBlock Grid.Column='1' Text='今日流量' FontSize='11.5' Foreground='#71717A' HorizontalAlignment='Right'/>
                            <TextBlock Grid.Column='2' Text='分流通道' FontSize='11.5' Foreground='#71717A' HorizontalAlignment='Right'/>
                        </Grid>
                    </Border>
                    <ScrollViewer Grid.Row='2' VerticalScrollBarVisibility='Auto'>
                        <StackPanel Name='ListProcs' Margin='0,0,6,0'/>
                    </ScrollViewer>
                </Grid>
            </Border>
        </Grid>

        <!-- Row 6: Calm Footer Bar -->
        <StackPanel Grid.Row='6' Margin='0,12,0,0'>
            <TextBlock Name='TxtFooterStatus' FontSize='11.5' Foreground='#71717A' Margin='0,0,0,8' TextTrimming='CharacterEllipsis' Typography.NumeralAlignment='Tabular'
                       Text='正在核验代理与守护状态'/>
            <Grid>
                <Grid.ColumnDefinitions>
                    <ColumnDefinition Width='*'/>
                    <ColumnDefinition Width='Auto'/>
                </Grid.ColumnDefinitions>
                <StackPanel Grid.Column='0' Orientation='Horizontal' HorizontalAlignment='Left'>
                    <Button Name='BtnDouyin' Style='{StaticResource GhostBtn}' Content='抖音 · 广州专线' Padding='12,7' Margin='0,0,8,0' Visibility='Collapsed'/>
                    <Button Name='BtnOnceHuman' Style='{StaticResource GhostBtn}' Content='七日世界 · 国际服' Padding='12,7' Margin='0,0,8,0' Visibility='Collapsed'/>
                </StackPanel>
                <StackPanel Grid.Column='1' Orientation='Horizontal' HorizontalAlignment='Right'>
                    <Button Name='BtnClaudeWeb' Style='{StaticResource GhostBtn}' Content='Claude 专窗' Margin='0,0,8,0' Visibility='Collapsed'/>
                    <Button Name='BtnClaudeCli' Style='{StaticResource GhostBtn}' Content='Claude 终端' Margin='0,0,8,0' Visibility='Collapsed'/>
                    <Button Name='BtnPauseGuard' Style='{StaticResource GhostBtn}' Content='暂停接管' Margin='0,0,8,0'
                            ToolTip='暂停后台自动锁定策略组与系统代理，方便手动在 Clash 中切线或开全局'/>
                    <Button Name='BtnNetLog' Style='{StaticResource GhostBtn}' Content='断连日志' Margin='0,0,8,0'
                            ToolTip='查看断网前快照、锁 IP 记录、恢复后自检及全链路自愈日志'/>
                    <Button Name='BtnRepair' Style='{StaticResource RoundedBtn}' Content='自检修复' Padding='14,7' FontSize='12'/>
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

        private static string FmtSpeed(double bps)
        {
            if (bps < 0) bps = 0;
            if (bps >= 1024.0 * 1024.0) return (bps / (1024.0 * 1024.0)).ToString("0.00") + " MB/s";
            if (bps >= 1024.0) return (bps / 1024.0).ToString("0.0") + " KB/s";
            return ((int)bps).ToString() + " B/s";
        }

        private static string FmtDuration(int sec)
        {
            if (sec <= 0) return "--";
            if (sec >= 86400) return string.Format("{0}d {1}h", sec / 86400, (sec % 86400) / 3600);
            if (sec >= 3600) return string.Format("{0}h {1}m", sec / 3600, (sec % 3600) / 60);
            if (sec >= 60) return string.Format("{0}m {1}s", sec / 60, sec % 60);
            return sec.ToString() + "s";
        }

        private static bool IsAiLaneChain(string chainText)
        {
            if (string.IsNullOrEmpty(chainText)) return false;
            return chainText.IndexOf("US-Workhorse", StringComparison.OrdinalIgnoreCase) >= 0
                || chainText.IndexOf("Muse-US-Auto", StringComparison.OrdinalIgnoreCase) >= 0
                || chainText.IndexOf("VeloCore", StringComparison.OrdinalIgnoreCase) >= 0
                || chainText.IndexOf("Tier2-", StringComparison.OrdinalIgnoreCase) >= 0
                || chainText.IndexOf("Tier3-", StringComparison.OrdinalIgnoreCase) >= 0
                || chainText.IndexOf("ATT-Residential", StringComparison.OrdinalIgnoreCase) >= 0
                || chainText.IndexOf("Mieru", StringComparison.OrdinalIgnoreCase) >= 0;
        }

        private static bool FetchMihomoTrafficTotals(
            out long upTotal, out long downTotal, out int activeConns,
            out double aiDeltaBytes, out double directDeltaBytes,
            out int aiConns, out int directConns,
            out string topProcName, out string topProcLane)
        {
            upTotal = 0; downTotal = 0; activeConns = 0;
            aiDeltaBytes = 0; directDeltaBytes = 0;
            aiConns = 0; directConns = 0;
            topProcName = ""; topProcLane = "";
            string raw = null;

            string pipe = mihomoPipeName;
            string secret = mihomoSecret;
            if (!string.IsNullOrEmpty(pipe))
            {
                try
                {
                    using (NamedPipeClientStream np = new NamedPipeClientStream(".", pipe, PipeDirection.InOut))
                    {
                        np.Connect(350);
                        string reqTxt = "GET /connections HTTP/1.1\r\nHost: localhost\r\n"
                            + (string.IsNullOrEmpty(secret) ? "" : ("Authorization: Bearer " + secret + "\r\n"))
                            + "Connection: close\r\n\r\n";
                        byte[] reqBytes = Encoding.UTF8.GetBytes(reqTxt);
                        np.Write(reqBytes, 0, reqBytes.Length);
                        np.Flush();
                        using (MemoryStream ms = new MemoryStream())
                        {
                            byte[] buf = new byte[32768];
                            int totalRead = 0;
                            while (totalRead < 6 * 1024 * 1024)
                            {
                                int n = np.Read(buf, 0, buf.Length);
                                if (n <= 0) break;
                                ms.Write(buf, 0, n);
                                totalRead += n;
                            }
                            raw = Encoding.UTF8.GetString(ms.ToArray());
                        }
                    }
                }
                catch { raw = null; }
            }

            if (string.IsNullOrEmpty(raw) && !string.IsNullOrEmpty(mihomoHttpAddr))
            {
                try
                {
                    HttpWebRequest hreq = (HttpWebRequest)WebRequest.Create("http://" + mihomoHttpAddr + "/connections");
                    hreq.Method = "GET";
                    hreq.Timeout = 500;
                    hreq.ReadWriteTimeout = 500;
                    hreq.Proxy = null;
                    if (!string.IsNullOrEmpty(secret)) hreq.Headers["Authorization"] = "Bearer " + secret;
                    using (HttpWebResponse hresp = (HttpWebResponse)hreq.GetResponse())
                    using (StreamReader sr = new StreamReader(hresp.GetResponseStream(), Encoding.UTF8))
                    {
                        raw = sr.ReadToEnd();
                    }
                }
                catch { raw = null; }
            }

            if (string.IsNullOrEmpty(raw)) return false;
            int jsonIdx = raw.IndexOf('{');
            if (jsonIdx < 0) return false;
            string jsonBody = raw.Substring(jsonIdx);
            Match mu = rxUploadTotal.Match(jsonBody);
            Match md = rxDownloadTotal.Match(jsonBody);
            if (!mu.Success || !md.Success) return false;
            long.TryParse(mu.Groups[1].Value, out upTotal);
            long.TryParse(md.Groups[1].Value, out downTotal);
            activeConns = rxConnMeta.Matches(jsonBody).Count;

            try
            {
                JavaScriptSerializer js = new JavaScriptSerializer { MaxJsonLength = 8 * 1024 * 1024 };
                var rootObj = js.Deserialize<Dictionary<string, object>>(jsonBody);
                var conns = (rootObj != null && rootObj.ContainsKey("connections")) ? (rootObj["connections"] as ArrayList) : null;
                if (conns != null)
                {
                    var nextConnBytes = new Dictionary<string, long>(conns.Count, StringComparer.Ordinal);
                    var procDelta = new Dictionary<string, double>(StringComparer.OrdinalIgnoreCase);
                    var procLane = new Dictionary<string, string>(StringComparer.OrdinalIgnoreCase);
                    bool hadPrev = prevConnBytes.Count > 0;
                    foreach (object co in conns)
                    {
                        var c = co as Dictionary<string, object>;
                        if (c == null) continue;
                        string cid = GetStr(c, "id", "");
                        long cu = (long)GetDbl(c, "upload", 0);
                        long cd = (long)GetDbl(c, "download", 0);
                        long ctot = cu + cd;
                        if (!string.IsNullOrEmpty(cid)) nextConnBytes[cid] = ctot;

                        string chainsJoined = "";
                        var chArr = c.ContainsKey("chains") ? (c["chains"] as ArrayList) : null;
                        if (chArr != null)
                        {
                            StringBuilder csb = new StringBuilder();
                            foreach (object ch in chArr) csb.Append(Convert.ToString(ch)).Append(' ');
                            chainsJoined = csb.ToString();
                        }
                        bool isAi = IsAiLaneChain(chainsJoined);
                        if (isAi) aiConns++; else directConns++;

                        if (hadPrev && !string.IsNullOrEmpty(cid))
                        {
                            long prevB;
                            long delta = prevConnBytes.TryGetValue(cid, out prevB) ? Math.Max(0, ctot - prevB) : Math.Min(ctot, 2 * 1024 * 1024);
                            if (delta > 0)
                            {
                                if (isAi) aiDeltaBytes += delta; else directDeltaBytes += delta;
                                var meta = c.ContainsKey("metadata") ? (c["metadata"] as Dictionary<string, object>) : null;
                                string pr = meta != null ? GetStr(meta, "process", "") : "";
                                if (string.IsNullOrEmpty(pr) && meta != null)
                                {
                                    string pp = GetStr(meta, "processPath", "");
                                    if (!string.IsNullOrEmpty(pp)) pr = Path.GetFileName(pp);
                                }
                                if (string.IsNullOrEmpty(pr)) pr = isAi ? "AI隧道" : "直连";
                                double curP;
                                procDelta[pr] = (procDelta.TryGetValue(pr, out curP) ? curP : 0.0) + delta;
                                procLane[pr] = isAi ? "AI池" : "直连";
                            }
                        }
                    }
                    prevConnBytes = nextConnBytes;
                    double bestDelta = 0.0;
                    foreach (var kv in procDelta)
                    {
                        if (kv.Value > bestDelta)
                        {
                            bestDelta = kv.Value;
                            topProcName = kv.Key;
                            topProcLane = procLane.ContainsKey(kv.Key) ? procLane[kv.Key] : "";
                        }
                    }
                }
            }
            catch { }
            return true;
        }

        private static void RedrawTrafficSparkline()
        {
            if (trafficCanvas == null || trafficFillPoly == null || trafficStrokeLine == null) return;
            double w = trafficCanvas.ActualWidth;
            double h = trafficCanvas.ActualHeight;
            if (w < 20 || h < 10) return;

            int n = Math.Min(trafficCount, trafficRing.Length);
            double peak = 1024.0;
            for (int i = 0; i < n; i++)
            {
                int idx = (trafficHead - n + i + trafficRing.Length) % trafficRing.Length;
                if (aiTrafficRing[idx] > peak) peak = aiTrafficRing[idx];
                if (directTrafficRing[idx] > peak) peak = directTrafficRing[idx];
                if (trafficRing[idx] > peak) peak = trafficRing[idx];
            }
            if (txtTrafficPeak != null)
            {
                txtTrafficPeak.Text = n > 0 ? ("60s 峰值 " + FmtSpeed(peak)) : "60s 双轨波形";
            }

            PointCollection aiStrokePts = new PointCollection();
            PointCollection aiFillPts = new PointCollection();
            PointCollection dirStrokePts = new PointCollection();
            double stepX = w / (trafficRing.Length - 1);
            int startSlot = trafficRing.Length - n;
            double padTop = 8.0;
            double usableH = Math.Max(4.0, h - padTop - 2.0);

            if (n > 0)
            {
                double firstX = startSlot * stepX;
                aiFillPts.Add(new Point(firstX, h));
                for (int i = 0; i < n; i++)
                {
                    int idx = (trafficHead - n + i + trafficRing.Length) % trafficRing.Length;
                    double x = (startSlot + i) * stepX;
                    double aiVal = aiTrafficRing[idx];
                    double dirVal = directTrafficRing[idx];
                    double aiRatio = Math.Max(0.0, Math.Min(1.0, aiVal / peak));
                    double dirRatio = Math.Max(0.0, Math.Min(1.0, dirVal / peak));
                    double yAi = h - 2.0 - (aiRatio * usableH);
                    double yDir = h - 2.0 - (dirRatio * usableH);
                    aiStrokePts.Add(new Point(x, yAi));
                    aiFillPts.Add(new Point(x, yAi));
                    dirStrokePts.Add(new Point(x, yDir));
                }
                double lastX = (startSlot + n - 1) * stepX;
                aiFillPts.Add(new Point(lastX, h));
            }
            trafficStrokeLine.Points = aiStrokePts;
            trafficFillPoly.Points = aiFillPts;
            if (trafficDirectStrokeLine != null) trafficDirectStrokeLine.Points = dirStrokePts;
        }

        private static void RedrawRttHeartbeatBars()
        {
            if (rttCanvas == null) return;
            rttCanvas.Children.Clear();
            double w = rttCanvas.ActualWidth;
            double h = rttCanvas.ActualHeight;
            if (w < 24 || h < 12) return;

            int slots = 24;
            double gap = 3.0;
            double barW = Math.Max(3.0, (w - gap * (slots - 1)) / slots);
            int count = (lastRttBars != null) ? Math.Min(slots, lastRttBars.Count) : 0;
            int startSlot = slots - count;
            double maxBarH = Math.Max(12.0, h - 4.0);

            for (int slot = 0; slot < slots; slot++)
            {
                if (slot < startSlot)
                {
                    double ph = Math.Max(5.0, maxBarH * 0.28);
                    Border emptyBar = new Border
                    {
                        Width = barW,
                        Height = ph,
                        CornerRadius = new CornerRadius(2.0),
                        Background = BrushHex("#242429"),
                        ToolTip = "等待 24s 自动探活采样"
                    };
                    Canvas.SetLeft(emptyBar, slot * (barW + gap));
                    Canvas.SetTop(emptyBar, h - ph - 2.0);
                    rttCanvas.Children.Add(emptyBar);
                    continue;
                }

                int idx = lastRttBars.Count - count + (slot - startSlot);
                var item = lastRttBars[idx] as Dictionary<string, object>;
                if (item == null) continue;
                bool ok = GetBool(item, "ok", true);
                double rtt = GetDbl(item, "rtt", 0);
                string hhmm = GetStr(item, "hhmm", "");
                double frac = !ok ? 1.0 : Math.Max(0.28, Math.Min(1.0, 0.22 + (rtt / 1600.0) * 0.78));
                double bh = Math.Max(8.0, frac * maxBarH);

                string hex = !ok ? "#EF4444" : (rtt >= 1800 ? "#EF4444" : (rtt >= 900 ? "#F59E0B" : "#10B981"));
                string timePrefix = string.IsNullOrEmpty(hhmm) ? "" : (hhmm + " · ");
                Border bar = new Border
                {
                    Width = barW,
                    Height = bh,
                    CornerRadius = new CornerRadius(2.0),
                    Background = BrushHex(hex),
                    ToolTip = ok
                        ? string.Format("{0}{1} ms · 正常", timePrefix, (int)rtt)
                        : string.Format("{0}探活超时/丢包 ({1} ms)", timePrefix, (int)rtt)
                };
                Canvas.SetLeft(bar, slot * (barW + gap));
                Canvas.SetTop(bar, h - bh - 2.0);
                rttCanvas.Children.Add(bar);
            }
        }

        private static void PollLiveSpeedTick()
        {
            if (liveTickBusy || shuttingDown || win == null || !win.IsVisible || win.WindowState == WindowState.Minimized) return;
            liveTickBusy = true;
            ThreadPool.QueueUserWorkItem(_ =>
            {
                long upT = 0, dnT = 0;
                int conns = 0, aiConns = 0, dirConns = 0;
                double aiDelta = 0, dirDelta = 0;
                string topProc = "", topLane = "";
                bool ok = FetchMihomoTrafficTotals(out upT, out dnT, out conns, out aiDelta, out dirDelta, out aiConns, out dirConns, out topProc, out topLane);
                DateTime nowUtc = DateTime.UtcNow;

                double upBps = 0.0, dnBps = 0.0, aiBps = 0.0, dirBps = 0.0;
                if (ok)
                {
                    if (lastTotalUp >= 0 && lastTrafficUtc != DateTime.MinValue)
                    {
                        double dt = Math.Max(0.2, (nowUtc - lastTrafficUtc).TotalSeconds);
                        if (upT >= lastTotalUp) upBps = (upT - lastTotalUp) / dt;
                        if (dnT >= lastTotalDown) dnBps = (dnT - lastTotalDown) / dt;
                        aiBps = aiDelta / dt;
                        dirBps = dirDelta / dt;
                        if (aiBps + dirBps < 1.0 && (upBps + dnBps) > 1.0)
                        {
                            if (aiConns >= dirConns) aiBps = upBps + dnBps; else dirBps = upBps + dnBps;
                        }
                    }
                    lastTotalUp = upT;
                    lastTotalDown = dnT;
                    lastTrafficUtc = nowUtc;
                }

                if (win == null || shuttingDown) { liveTickBusy = false; return; }
                win.Dispatcher.BeginInvoke(new Action(delegate
                {
                    liveTickBusy = false;
                    if (!ok) return;
                    liveDotBright = !liveDotBright;
                    if (liveDot != null) liveDot.Fill = BrushHex(liveDotBright ? "#34D399" : "#059669");
                    if (txtLiveDown != null) txtLiveDown.Text = "↓ " + FmtSpeed(dnBps);
                    if (txtLiveUp != null) txtLiveUp.Text = "↑ " + FmtSpeed(upBps);
                    if (txtLiveConns != null) txtLiveConns.Text = string.Format("连接 {0} (AI {1})", conns, aiConns);
                    if (txtTrafficAiRate != null) txtTrafficAiRate.Text = "AI池 " + FmtSpeed(aiBps);
                    if (txtTrafficDirRate != null) txtTrafficDirRate.Text = "直连 " + FmtSpeed(dirBps);
                    if (txtTrafficActive != null)
                    {
                        txtTrafficActive.Text = !string.IsNullOrEmpty(topProc)
                            ? string.Format("活跃：{0} ({1})", topProc, topLane)
                            : ((upBps + dnBps) >= 1024.0 ? "双通道传输中" : "最近 60s · 待机中");
                    }

                    trafficRing[trafficHead] = dnBps + upBps;
                    aiTrafficRing[trafficHead] = aiBps;
                    directTrafficRing[trafficHead] = dirBps;
                    trafficHead = (trafficHead + 1) % trafficRing.Length;
                    if (trafficCount < trafficRing.Length) trafficCount++;
                    RedrawTrafficSparkline();
                }));
            });
        }

        private static void RenderStabilityUi(Dictionary<string, object> st)
        {
            if (st == null) return;
            int cnt = (int)GetDbl(st, "sample_count", 0);
            int liveRtt = (int)GetDbl(st, "live_rtt_ms", -1);
            int p95Rtt = (int)GetDbl(st, "p95_rtt_ms", -1);
            int jitter = (int)GetDbl(st, "jitter_ms", 0);
            double rate = GetDbl(st, "success_rate_pct", 100.0);
            int streakSec = (int)GetDbl(st, "uptime_streak_sec", 0);
            int heals24 = (int)GetDbl(st, "heals_24h", 0);
            int spikes24 = (int)GetDbl(st, "spikes_24h", 0);
            int score = (int)GetDbl(st, "health_score", 100);
            string grade = GetStr(st, "health_grade", "采集中");
            string level = GetStr(st, "health_level", "good");

            if (txtStabGrade != null && badgeStab != null)
            {
                txtStabGrade.Text = cnt > 0 ? string.Format("{0} · {1:0.0}%", grade, rate) : "采集中";
                if (level == "ok")
                {
                    badgeStab.Background = BrushHex("#12261E");
                    badgeStab.BorderBrush = BrushHex("#1E4435");
                    txtStabGrade.Foreground = BrushHex("#34D399");
                }
                else if (level == "good")
                {
                    badgeStab.Background = BrushHex("#182234");
                    badgeStab.BorderBrush = BrushHex("#263854");
                    txtStabGrade.Foreground = BrushHex("#93C5FD");
                }
                else if (level == "warn")
                {
                    badgeStab.Background = BrushHex("#261E10");
                    badgeStab.BorderBrush = BrushHex("#4A3718");
                    txtStabGrade.Foreground = BrushHex("#FBBF24");
                }
                else
                {
                    badgeStab.Background = BrushHex("#2A1417");
                    badgeStab.BorderBrush = BrushHex("#52232A");
                    txtStabGrade.Foreground = BrushHex("#F87171");
                }
                badgeStab.ToolTip = string.Format("稳定度评分：{0}/100\n近 {1} 次探活成功率：{2:0.0}%\n24h 异常抖动告警：{3} 次 · 自动自愈：{4} 次", score, cnt, rate, spikes24, heals24);
            }

            if (txtStabMetrics != null)
            {
                string rttTxt = liveRtt > 0 ? (liveRtt + "ms") : "--";
                string p95Txt = p95Rtt > 0 ? (p95Rtt + "ms") : "--";
                txtStabMetrics.Text = string.Format("延迟 {0} · 抖动 ±{1}ms · P95 {2}", rttTxt, jitter, p95Txt);
            }

            if (txtStabSub != null)
            {
                string stStr = FmtDuration(streakSec);
                txtStabSub.Text = string.Format("连续稳定 {0}\n24h 自愈 {1} 次", stStr, heals24);
                txtStabSub.ToolTip = string.Format("近 {0} 次窗口采样 · 连续稳定 {1}\n24h 异常抖动 {2} 次 · 自动自愈 {3} 次（丢包或延迟飙升自动写黑匣子日志）", cnt, stStr, spikes24, heals24);
            }

            string winStart = GetStr(st, "window_start_hhmm", "");
            string winEnd = GetStr(st, "window_end_hhmm", "");
            int winCnt = (int)GetDbl(st, "window_count", Math.Min(24, cnt));
            if (txtStabWinLeft != null) txtStabWinLeft.Text = string.IsNullOrEmpty(winStart) ? "--:--" : winStart;
            if (txtStabWinMid != null) txtStabWinMid.Text = winCnt > 0 ? string.Format("近 {0} 次探活 · 柱高对应延迟", winCnt) : "每 24s 自动探活 · 柱高对应延迟";
            if (txtStabWinRight != null) txtStabWinRight.Text = string.IsNullOrEmpty(winEnd) ? "实时" : winEnd;

            lastRttBars = st.ContainsKey("recent_bars") ? (st["recent_bars"] as ArrayList) : null;
            RedrawRttHeartbeatBars();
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

        private static bool GetBool(Dictionary<string, object> d, string k, bool defVal = false)
        {
            if (d != null && d.ContainsKey(k) && d[k] != null)
            {
                try { return Convert.ToBoolean(d[k]); } catch { }
            }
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

        private static void WakeAndShowWindow()
        {
            if (win == null) return;
            win.Dispatcher.BeginInvoke(new Action(delegate
            {
                try
                {
                    if (!win.IsVisible) win.Show();
                    if (win.WindowState == WindowState.Minimized) win.WindowState = WindowState.Normal;
                    win.Activate();
                    win.Topmost = true;
                    win.Topmost = false;
                    win.Focus();
                    if (refreshTimer != null && !refreshTimer.IsEnabled) refreshTimer.Start();
                    if (liveSpeedTimer != null && !liveSpeedTimer.IsEnabled) liveSpeedTimer.Start();
                    TriggerRefresh(false);
                }
                catch { }
            }));
        }

        private static void HideToTray(bool showBalloon)
        {
            if (win == null) return;
            try
            {
                if (refreshTimer != null && refreshTimer.IsEnabled) refreshTimer.Stop();
                if (liveSpeedTimer != null && liveSpeedTimer.IsEnabled) liveSpeedTimer.Stop();
                win.Hide();
                if (showBalloon && !shownTrayHintOnce && trayIcon != null)
                {
                    shownTrayHintOnce = true;
                    trayIcon.ShowBalloonTip(2200, "NENEXU 流量管家仍在后台守护", "点击托盘图标或按 Ctrl+Alt+Q 可随时秒唤醒看板。", WinForms.ToolTipIcon.Info);
                }
            }
            catch { }
        }

        private static void TriggerRefresh(bool verifyPorts)
        {
            if (isBusy || isSwitching || repairRunning)
            {
                pendingRefresh = true;
                if (verifyPorts) pendingVerifyPorts = true;
                if (verifyPorts && btnRefresh != null && isBusy) btnRefresh.Content = "排队刷新中...";
                return;
            }
            isBusy = true;
            if (verifyPorts && btnRefresh != null) btnRefresh.Content = "核验刷新中...";
            ThreadPool.QueueUserWorkItem(_ =>
            {
                Dictionary<string, object> parsed = null;
                try
                {
                    string flag = verifyPorts ? "--full --verify-ports" : "--ui-fast";
                    parsed = RunPythonJson(flag, verifyPorts ? 30000 : 10000);
                }
                catch { }

                if (win == null || shuttingDown) return;
                win.Dispatcher.BeginInvoke(new Action(() =>
                {
                    isBusy = false;
                    if (btnRefresh != null) btnRefresh.Content = "立即刷新并验真";
                    if (parsed != null)
                    {
                        RenderData(parsed);
                    }
                    else if (txtSub != null && txtSub.Text.StartsWith("正在应用", StringComparison.Ordinal))
                    {
                        txtSub.Text = "后台同步耗时较长，10 秒后自动刷新（也可点右上角「立即刷新并验真」）";
                    }
                    if (pendingRefresh && !shuttingDown)
                    {
                        bool nextVerify = pendingVerifyPorts;
                        pendingRefresh = false;
                        pendingVerifyPorts = false;
                        TriggerRefresh(nextVerify);
                    }
                }));
            });
        }

        private static void ApplyDouyinUi(Dictionary<string, object> dy)
        {
            if (btnDouyin == null) return;
            bool avail = GetBool(dy, "available", false);
            if (!avail)
            {
                btnDouyin.Visibility = Visibility.Collapsed;
                return;
            }
            btnDouyin.Visibility = Visibility.Visible;
            if (isTogglingDy) return;
            string mode = GetStr(dy, "mode", "direct");
            string lbl = GetStr(dy, "label", mode == "gz" ? "抖音 · 广州专线" : "抖音 · 本地直连");
            string tip = GetStr(dy, "tooltip", "");
            btnDouyin.Content = lbl;
            if (mode == "gz")
            {
                btnDouyin.Background = BrushHex("#1E1E22");
                btnDouyin.BorderBrush = BrushHex("#3F3F46");
                btnDouyin.Foreground = BrushHex("#F4F4F5");
            }
            else if (mode == "gz_fallback")
            {
                btnDouyin.Background = BrushHex("#261E10");
                btnDouyin.BorderBrush = BrushHex("#4A3718");
                btnDouyin.Foreground = BrushHex("#FBBF24");
            }
            else
            {
                btnDouyin.Background = BrushHex("#151518");
                btnDouyin.BorderBrush = BrushHex("#27272C");
                btnDouyin.Foreground = BrushHex("#D4D4D8");
            }
            if (!string.IsNullOrEmpty(tip)) btnDouyin.ToolTip = tip;
        }

        private static void ToggleDouyinRegion()
        {
            if (isTogglingDy || repairRunning) return;
            isTogglingDy = true;
            btnDouyin.IsEnabled = false;
            btnDouyin.Content = "切换抖音线路中...";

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
                    bool ok = GetBool(res, "ok", false);
                    if (ok)
                    {
                        ApplyDouyinUi(res);
                        string mode = GetStr(res, "mode", "direct");
                        int closed = (int)GetDbl(res, "closed_conns", 0);
                        txtFooterStatus.Text = (mode == "gz" || mode == "gz_fallback")
                            ? string.Format("抖音已切至广州专线（已重置 {0} 条旧连接 · AI 通道无影响）", closed)
                            : string.Format("抖音已切至本地直连（已重置 {0} 条旧连接 · AI 通道无影响）", closed);
                        txtFooterStatus.Foreground = BrushHex("#A1A1AA");
                    }
                    else
                    {
                        string err = GetStr(res, "error", "切换抖音线路失败，请点击右下角「自检修复」。");
                        MessageBox.Show(win, err, "抖音线路切换", MessageBoxButton.OK, MessageBoxImage.Warning);
                        TriggerRefresh(false);
                    }
                }));
            });
        }

        private static void ApplyOnceHumanUi(Dictionary<string, object> oh)
        {
            if (btnOnceHuman == null) return;
            bool avail = GetBool(oh, "available", false);
            if (!avail)
            {
                btnOnceHuman.Visibility = Visibility.Collapsed;
                return;
            }
            btnOnceHuman.Visibility = Visibility.Visible;
            if (isTogglingOh) return;
            string mode = GetStr(oh, "mode", "global");
            string lbl = GetStr(oh, "label", mode == "cn" ? "七日世界 · 国服专线" : "七日世界 · 国际服");
            string tip = GetStr(oh, "tooltip", "");
            btnOnceHuman.Content = lbl;
            btnOnceHuman.Background = BrushHex(mode == "cn" ? "#261E10" : "#151518");
            btnOnceHuman.BorderBrush = BrushHex(mode == "cn" ? "#4A3718" : "#27272C");
            btnOnceHuman.Foreground = BrushHex(mode == "cn" ? "#FBBF24" : "#D4D4D8");
            if (!string.IsNullOrEmpty(tip)) btnOnceHuman.ToolTip = tip;
        }

        private static void ToggleOnceHumanRegion()
        {
            if (isTogglingOh || repairRunning) return;
            isTogglingOh = true;
            btnOnceHuman.IsEnabled = false;
            btnOnceHuman.Content = "切换区服中...";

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
                    bool ok = GetBool(res, "ok", false);
                    if (ok)
                    {
                        ApplyOnceHumanUi(res);
                        string mode = GetStr(res, "mode", "global");
                        txtFooterStatus.Text = mode == "cn"
                            ? "七日世界已切至国服广州专线（重开游戏生效 · AI 通道无影响）"
                            : "七日世界已切至国际服本地直连（重开游戏生效 · AI 通道无影响）";
                        txtFooterStatus.Foreground = BrushHex("#A1A1AA");
                    }
                    else
                    {
                        string err = GetStr(res, "error", "切换七日世界区服失败，请点击右下角「自检修复」。");
                        MessageBox.Show(win, err, "七日世界区服切换", MessageBoxButton.OK, MessageBoxImage.Warning);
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
            btnSwitchDaily.Content = "验真切换中...";
            txtDailyCurrent.Text = "正在切换并核验美区真实出口：" + sel.Name;

            string targetId = sel.Id;
            ThreadPool.QueueUserWorkItem(_ =>
            {
                Dictionary<string, object> res = null;
                try
                {
                    res = RunPythonJson("--switch-daily \"" + targetId.Replace("\"", "") + "\"", 48000);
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
                    btnSwitchDaily.Content = "应用并验真";
                    bool ok = GetBool(res, "ok", false);
                    if (ok)
                    {
                        string nm = GetStr(res, "name");
                        string ip = GetStr(res, "exit_ip");
                        string loc = GetStr(res, "loc");
                        if (!string.IsNullOrEmpty(ip) && txtKpi1Val != null && !lastResidentialActive) txtKpi1Val.Text = ip;
                        txtDailyCurrent.Text = string.Format("当前方案：{0}  ({1})", nm, ip);
                        txtDailyCurrent.ToolTip = string.Format("{0} · 实测出口 {1} ({2})", nm, ip, loc);
                        TriggerRefresh(true);
                    }
                    else
                    {
                        string err = (res == null)
                            ? "切换线路验真超时（>48s），请确认本地 v2rayN/Clash 订阅节点可用，或点击右下角『一键自检修复』。"
                            : GetStr(res, "error", "切换日常节点未通过美区验真");
                        MessageBox.Show(win, err, "美区纯净度门禁提示", MessageBoxButton.OK, MessageBoxImage.Warning);
                        TriggerRefresh(false);
                    }
                }));
            });
        }

        private static void ApplyElasticModeLayout(bool resiActive, string expDate)
        {
            lastResidentialActive = resiActive;
            if (resiActive)
            {
                txtTitle.Text = "NENEXU 200G 流量管家 v" + AppVersion;
                win.Title = "NENEXU 200G 流量管家 v" + AppVersion + " · 全链防漏与美区容灾看板 (Ctrl+Alt+Q)";
                badgeMode.Background = BrushHex("#064E3B");
                badgeMode.BorderBrush = BrushHex("#10B981");
                txtBadgeMode.Text = "200G 住宅舱在线";
                txtBadgeMode.Foreground = BrushHex("#6EE7B7");
                badgeResi.Visibility = Visibility.Collapsed;

                colLaneClaude.Width = new GridLength(1.05, GridUnitType.Star);
                colLaneGap1.Width = new GridLength(16);
                panelLaneClaude.Visibility = Visibility.Visible;

                colDailyAtt.Width = new GridLength(1, GridUnitType.Star);
                txtDailyHdrAtt.Visibility = Visibility.Visible;
                txtDailyHdrWh.Text = "美区日常 (0扣)";

                btnClaudeWeb.Visibility = Visibility.Visible;
                btnClaudeCli.Visibility = Visibility.Visible;

                cardKpi1.BorderBrush = BrushHex("#222227");
                txtKpi1Val.Foreground = BrushHex("#FAFAFA");
                barPool.Visibility = Visibility.Visible;
            }
            else
            {
                txtTitle.Text = "NENEXU 流量管家 v" + AppVersion;
                win.Title = "NENEXU 流量管家 v" + AppVersion + " (Ctrl+Alt+Q)";
                EnableDarkTitleBar(win);
                badgeMode.Background = BrushHex("#182234");
                badgeMode.BorderBrush = BrushHex("#263854");
                txtBadgeMode.Text = "美区双线热备";
                txtBadgeMode.Foreground = BrushHex("#93C5FD");

                badgeResi.Visibility = Visibility.Visible;
                txtBadgeResi.Text = "住宅舱停用 · :7898 已阻断";
                badgeResi.ToolTip = string.IsNullOrEmpty(expDate)
                    ? "200G 静态住宅包已停用，:7898 端口处于 Fail-Closed 保护态；续费后点「立即刷新」自动恢复显示。"
                    : string.Format("200G 静态住宅包已于 {0} 停用，已自动隐藏 200G 账单并保持 :7898 阻断保护；续费后自动恢复。", expDate);

                colLaneClaude.Width = new GridLength(0);
                colLaneGap1.Width = new GridLength(0);
                panelLaneClaude.Visibility = Visibility.Collapsed;

                colDailyAtt.Width = new GridLength(0);
                txtDailyHdrAtt.Visibility = Visibility.Collapsed;
                txtDailyHdrWh.Text = "美区 AI 池";

                btnClaudeWeb.Visibility = Visibility.Collapsed;
                btnClaudeCli.Visibility = Visibility.Collapsed;

                cardKpi1.BorderBrush = BrushHex("#222227");
                txtKpi1Val.Foreground = BrushHex("#FAFAFA");
                barPool.Visibility = Visibility.Collapsed;
                bannerExpiryAlert.Visibility = Visibility.Collapsed;
            }
        }

        private static void RenderData(Dictionary<string, object> d)
        {
            double todayAtt = GetDbl(d, "today_att_mb");
            double todayWh = GetDbl(d, "today_workhorse_mb");
            double todayDir = GetDbl(d, "today_direct_mb");
            double totalAtt = GetDbl(d, "total_att_mb");
            double totalWh = GetDbl(d, "total_workhorse_mb");
            double totalDir = GetDbl(d, "total_direct_mb");

            var q = (d.ContainsKey("quota") && d["quota"] is Dictionary<string, object>)
                ? (Dictionary<string, object>)d["quota"] : null;
            var badges = (d.ContainsKey("lane_badges") && d["lane_badges"] is Dictionary<string, object>)
                ? (Dictionary<string, object>)d["lane_badges"] : null;

            bool sysOk = GetBool(d, "sys_proxy_ok", false);
            string sysProxy = GetStr(d, "sys_proxy", "未核验");
            string p7898 = GetStr(d, "port7898_ip", "--");
            string p7897 = GetStr(d, "port7897_ip", "未核验");
            string p7897Loc = GetStr(d, "port7897_loc", "US");
            string p7897Region = GetStr(d, "port7897_region", "");
            string primaryCarrier = GetStr(d, "primary_carrier", "美区原生池");
            string localBackupIp = GetStr(d, "local_backup_ip", "");
            bool standbyActive = GetBool(d, "standby_active", false);

            bool resiActive = d.ContainsKey("residential_active")
                ? GetBool(d, "residential_active", false)
                : !(q != null && GetBool(q, "is_expired", false));
            string expStr = q != null ? GetStr(q, "expire_str", "") : "";
            string expDate = !string.IsNullOrEmpty(expStr) ? expStr.Split(' ')[0] : "";

            ApplyElasticModeLayout(resiActive, expDate);

            txtSub.Text = string.Format("最后同步：{0}   ·   系统代理：{1}   ·   关闭窗口自动最小化到托盘",
                GetStr(d, "updated_at", DateTime.Now.ToString("yyyy-MM-dd HH:mm:ss")),
                sysOk ? "已锁定 " + sysProxy + " + Meta TUN" : "待修复");

            if (badges != null)
            {
                string cTxt = GetStr(badges, "claude", p7898);
                string dTxt = GetStr(badges, "daily", p7897);
                string domTxt = GetStr(badges, "domestic", "本地宽带直连");
                txtLaneClaude.Text = cTxt;
                txtLaneClaude.ToolTip = cTxt;
                txtLaneDaily.Text = dTxt;
                txtLaneDaily.ToolTip = dTxt;
                txtLaneDomestic.Text = domTxt;
                txtLaneDomestic.ToolTip = domTxt;
            }

            if (resiActive)
            {
                // 200G Residential Active Mode (auto-restored on renewal)
                txtKpi1Title.Text = "今日消耗 200G 住宅额度";
                txtKpi1Val.Text = FmtMB(todayAtt);
                txtKpi1Sub.Text = string.Format("本机累计扣额：{0}（仅 :7898 住宅专窗）", FmtMB(totalAtt));
                txtKpi1Sub.ToolTip = txtKpi1Sub.Text;

                txtKpi2Title.Text = "今日美区日常免扣流量";
                txtKpi2Val.Text = FmtMB(todayWh);
                txtKpi2Sub.Text = string.Format("国内/内网直连另计 {0}（均 0 扣 200G）", FmtMB(todayDir));
                txtKpi2Sub.ToolTip = txtKpi2Sub.Text;

                txtKpi3Title.Text = "200GiB 共用总池实时剩余";
                if (q != null && q.ContainsKey("remain_gib") && q.ContainsKey("remain_pct"))
                {
                    double remG = GetDbl(q, "remain_gib");
                    double remPct = GetDbl(q, "remain_pct");
                    double usedG = GetDbl(q, "used_gib");
                    double safeG = GetDbl(q, "daily_safe_gib");
                    int daysLeft = (int)GetDbl(q, "days_left", 1);
                    string tier = GetStr(q, "alert_tier", "ok");
                    string alertTitle = GetStr(q, "alert_title", "");
                    string alertBanner = GetStr(q, "alert_banner", "");
                    string alertUid = GetStr(q, "alert_uid", "");

                    txtKpi3Val.Text = string.Format("{0:0.00} GiB ({1:0.0}%)", remG, remPct);
                    txtKpi3Val.Foreground = (tier == "24h" || tier == "3d") ? BrushHex("#FB923C") : (tier == "7d" ? BrushHex("#FBBF24") : BrushHex("#34D399"));
                    barPool.Value = Math.Max(0, Math.Min(100, remPct));
                    barPool.Foreground = (tier == "24h" || tier == "3d") ? BrushHex("#F97316") : BrushHex("#10B981");
                    txtKpi3Sub.Text = string.Format("已用 {0:0.00} GiB · 剩 {1} 天 · 日均 {2:0.00} GiB", usedG, daysLeft, safeG);
                    txtKpi3Sub.ToolTip = string.Format("已用 {0:0.00} GiB · 到期 {1} (剩{2}天) · 日均安全线 {3:0.00} GiB", usedG, expDate, daysLeft, safeG);

                    if (!string.IsNullOrEmpty(alertBanner) && tier != "ok" && tier != "expired")
                    {
                        txtExpiryBanner.Text = alertBanner;
                        bannerExpiryAlert.Background = (tier == "24h") ? BrushHex("#7F1D1D") : BrushHex("#451A03");
                        bannerExpiryAlert.BorderBrush = (tier == "24h") ? BrushHex("#EF4444") : BrushHex("#F59E0B");
                        txtExpiryBanner.Foreground = (tier == "24h") ? BrushHex("#FEE2E2") : BrushHex("#FEF3C7");
                        bannerExpiryAlert.Visibility = Visibility.Visible;
                    }
                    else
                    {
                        bannerExpiryAlert.Visibility = Visibility.Collapsed;
                    }

                    if (!string.IsNullOrEmpty(alertUid) && (tier == "7d" || tier == "3d" || tier == "24h") && !expiryPopupShowing && !string.Equals(alertUid, lastAckExpiryUid, StringComparison.Ordinal))
                    {
                        lastAckExpiryUid = alertUid;
                        try { File.WriteAllText(Path.Combine(PanelDir, ".last_ack_expiry_alert"), alertUid, Encoding.UTF8); } catch { }
                        expiryPopupShowing = true;
                        string popTitle = string.IsNullOrEmpty(alertTitle) ? "静态住宅包到期提醒" : alertTitle;
                        string popBody = alertBanner + "\n\n（续费后点『立即刷新并验真』即可解除预警）";
                        win.Dispatcher.BeginInvoke(new Action(delegate
                        {
                            try
                            {
                                WakeAndShowWindow();
                                MessageBox.Show(win, popBody, "NENEXU 流量管家 · " + popTitle, MessageBoxButton.OK, MessageBoxImage.Warning);
                            }
                            catch { }
                            finally { expiryPopupShowing = false; }
                        }));
                    }
                }
            }
            else
            {
                // Elastic Workhorse-Active Mode (200G cards & red banner cleanly hidden)
                txtKpi1Title.Text = "美区出口 IP";
                txtKpi1Val.Text = p7897;
                string locDesc = string.IsNullOrEmpty(p7897Region) ? p7897Loc : (p7897Loc + " · " + p7897Region);
                string bkHint = (standbyActive && !string.IsNullOrEmpty(localBackupIp) && localBackupIp != p7897)
                    ? string.Format("{0} · 备线 {1}", locDesc, localBackupIp)
                    : string.Format("{0} · {1}", locDesc, primaryCarrier);
                txtKpi1Sub.Text = bkHint;
                txtKpi1Sub.ToolTip = string.Format("主力承载：{0}\n实测出口：{1} ({2})\n本机备线：{3}", primaryCarrier, p7897, locDesc, string.IsNullOrEmpty(localBackupIp) ? "--" : localBackupIp);

                txtKpi2Title.Text = "今日 AI 池流量";
                txtKpi2Val.Text = FmtMB(todayWh);
                txtKpi2Val.Foreground = BrushHex("#FAFAFA");
                txtKpi2Sub.Text = string.Format("累计 {0} · 全端统一美区出口", FmtMB(totalWh));
                txtKpi2Sub.ToolTip = txtKpi2Sub.Text;

                txtKpi3Title.Text = "今日国内直连";
                txtKpi3Val.Text = FmtMB(todayDir);
                txtKpi3Val.Foreground = BrushHex("#FAFAFA");
                txtKpi3Sub.Text = string.Format("累计 {0} · 本地宽带直通", FmtMB(totalDir));
                txtKpi3Sub.ToolTip = txtKpi3Sub.Text;
            }

            if (trayIcon != null)
            {
                string trayTip = string.Format("NENEXU 流量管家 · 美区 {0} · 今日 {1}", p7897, FmtMB(todayWh));
                if (trayTip.Length > 63) trayTip = trayTip.Substring(0, 63);
                try { trayIcon.Text = trayTip; } catch { }
            }

            var ds = (d.ContainsKey("daily_selector") && d["daily_selector"] is Dictionary<string, object>)
                ? (Dictionary<string, object>)d["daily_selector"] : null;
            if (ds != null)
            {
                string actId = GetStr(ds, "active_id", "");
                string actName = GetStr(ds, "active_name", "--");
                string eIp = GetStr(ds, "exit_ip", p7897);
                string eLoc = GetStr(ds, "exit_loc", p7897Loc);
                if (!isSwitching)
                {
                    txtDailyCurrent.Text = string.Format("当前方案：{0}  ({1})", actName, eIp);
                    txtDailyCurrent.ToolTip = string.Format("{0} · 实测出口 {1} ({2})", actName, eIp, eLoc);
                    txtDailyHint.Text = standbyActive
                        ? string.Format("主线异常自动回落本机热备 ({0})，全程不断联", string.IsNullOrEmpty(localBackupIp) ? "待命" : localBackupIp)
                        : "自动过滤死节点与非美区线路，异常秒切热备不断联";
                    txtDailyHint.ToolTip = txtDailyHint.Text;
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

            var ipc = (d.ContainsKey("mihomo_ipc") && d["mihomo_ipc"] is Dictionary<string, object>)
                ? (Dictionary<string, object>)d["mihomo_ipc"] : null;
            if (ipc != null)
            {
                string pNm = GetStr(ipc, "pipe", "");
                string hAd = GetStr(ipc, "http", "");
                string sec = GetStr(ipc, "secret", "");
                if (!string.IsNullOrEmpty(pNm)) mihomoPipeName = pNm;
                if (!string.IsNullOrEmpty(hAd)) mihomoHttpAddr = hAd;
                mihomoSecret = sec;
            }

            var stab = (d.ContainsKey("stability") && d["stability"] is Dictionary<string, object>)
                ? (Dictionary<string, object>)d["stability"] : null;
            if (stab != null) RenderStabilityUi(stab);

            var gs = (d.ContainsKey("guard_status") && d["guard_status"] is Dictionary<string, object>)
                ? (Dictionary<string, object>)d["guard_status"] : null;
            int bbCount = gs != null ? (int)GetDbl(gs, "blackbox_count", 0) : 0;

            if (btnNetLog != null)
            {
                btnNetLog.Content = bbCount > 0 ? string.Format("断连日志 ({0})", bbCount) : "断连日志";
            }

            var aiAdm = (d.ContainsKey("ai_admission") && d["ai_admission"] is Dictionary<string, object>)
                ? (Dictionary<string, object>)d["ai_admission"] : null;
            if (txtAiAdmission != null)
            {
                if (aiAdm != null && aiAdm.ContainsKey("google_label"))
                {
                    bool gOk = GetBool(aiAdm, "google_ok", false);
                    bool cOk = GetBool(aiAdm, "codex_ok", false);
                    string gGl = GetStr(aiAdm, "google_gl", "");
                    string gLbl = gOk ? "US" : (string.IsNullOrEmpty(gGl) ? GetStr(aiAdm, "google_label", "待测") : gGl);
                    string cLbl = cOk ? "放行" : GetStr(aiAdm, "codex_label", "拦截");
                    txtAiAdmission.Text = string.Format("AGY {0} · Codex {1}", gLbl, cLbl);
                    txtAiAdmission.Foreground = (gOk && cOk) ? BrushHex("#34D399") : ((!gOk && !cOk) ? BrushHex("#F87171") : BrushHex("#FBBF24"));
                    txtAiAdmission.ToolTip = string.Format("主流 AI 出口准入实测 ({0})\nGoogle/AGY 归属区：{1}\nCodex/OpenAI 状态：{2}",
                        GetStr(aiAdm, "checked_at", "--"), GetStr(aiAdm, "google_label", "--"), GetStr(aiAdm, "codex_label", "--"));
                }
                else
                {
                    txtAiAdmission.Text = "";
                }
            }

            guardPaused = GetBool(d, "guard_paused", false);
            ApplyPauseGuardUi(guardPaused);

            if (guardPaused)
            {
                txtFooterStatus.Text = "已暂停后台接管 · 现在可自由在 Clash 手动切线或开全局（点击「恢复守护」重新接管）";
                txtFooterStatus.Foreground = BrushHex("#FBBF24");
            }
            else if (sysOk)
            {
                txtFooterStatus.Text = resiActive
                    ? string.Format("7898 住宅 {0}  ·  7897 美区 {1}  ·  守护运行中  ·  Ctrl+Alt+Q 唤醒", p7898, p7897)
                    : string.Format("7897 美区出口 {0} ({1})  ·  7898 已阻断  ·  守护运行中", p7897, primaryCarrier);
                txtFooterStatus.Foreground = BrushHex("#71717A");
            }
            else
            {
                txtFooterStatus.Text = string.Format("系统代理待修复 ({0})  ·  请点击右下角「自检修复」", sysProxy);
                txtFooterStatus.Foreground = BrushHex("#FBBF24");
            }

            listDaily.Children.Clear();
            var rows = d.ContainsKey("daily_rows") ? (d["daily_rows"] as ArrayList) : null;
            if (rows != null)
            {
                foreach (object ro in rows)
                {
                    var rd = ro as Dictionary<string, object>;
                    if (rd == null) continue;
                    bool isToday = GetBool(rd, "is_today", false);
                    string dt = GetStr(rd, "date") + (isToday ? " 今日" : "");
                    double aMB = GetDbl(rd, "att_mb");
                    double wMB = GetDbl(rd, "workhorse_mb");
                    double dMB = GetDbl(rd, "direct_mb");

                    Border rowBorder = new Border { BorderBrush = BrushHex("#202025"), BorderThickness = new Thickness(0, 0, 0, 1), Padding = new Thickness(0, 8, 4, 8) };
                    Grid g = new Grid();
                    g.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(124) });
                    g.ColumnDefinitions.Add(new ColumnDefinition { Width = resiActive ? new GridLength(1, GridUnitType.Star) : new GridLength(0) });
                    g.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });
                    g.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });

                    TextBlock t0 = new TextBlock { Text = dt, FontSize = 12.5, FontWeight = isToday ? FontWeights.SemiBold : FontWeights.Normal, Foreground = BrushHex(isToday ? "#FAFAFA" : "#A1A1AA") };
                    TextBlock t1 = new TextBlock { Text = FmtMB(aMB), FontSize = 12.5, FontWeight = FontWeights.SemiBold, Foreground = BrushHex("#34D399"), HorizontalAlignment = HorizontalAlignment.Right, Visibility = resiActive ? Visibility.Visible : Visibility.Collapsed };
                    TextBlock t2 = new TextBlock { Text = FmtMB(wMB), FontSize = 12.5, FontWeight = isToday ? FontWeights.SemiBold : FontWeights.Normal, Foreground = BrushHex(isToday ? "#FAFAFA" : "#D4D4D8"), HorizontalAlignment = HorizontalAlignment.Right };
                    TextBlock t3 = new TextBlock { Text = FmtMB(dMB), FontSize = 12.5, Foreground = BrushHex("#71717A"), HorizontalAlignment = HorizontalAlignment.Right };
                    Typography.SetNumeralAlignment(t0, FontNumeralAlignment.Tabular);
                    Typography.SetNumeralAlignment(t1, FontNumeralAlignment.Tabular);
                    Typography.SetNumeralAlignment(t2, FontNumeralAlignment.Tabular);
                    Typography.SetNumeralAlignment(t3, FontNumeralAlignment.Tabular);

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
                    if (ln == "ATT-Residential")
                    {
                        laneText = "200G 住宅专线";
                        laneBrush = BrushHex("#34D399");
                    }
                    else if (ln == "US-Workhorse")
                    {
                        laneText = resiActive ? "美区日常" : "美区 AI 池";
                        laneBrush = BrushHex("#93C5FD");
                    }
                    else
                    {
                        laneText = "国内直连";
                        laneBrush = BrushHex("#71717A");
                    }

                    Border rowBorder = new Border { BorderBrush = BrushHex("#202025"), BorderThickness = new Thickness(0, 0, 0, 1), Padding = new Thickness(0, 7, 4, 7) };
                    Grid g = new Grid();
                    g.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1.35, GridUnitType.Star) });
                    g.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(92) });
                    g.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1.05, GridUnitType.Star) });

                    TextBlock t0 = new TextBlock { Text = pr, FontSize = 12.5, Foreground = BrushHex("#E4E4E7"), TextTrimming = TextTrimming.CharacterEllipsis, ToolTip = pr };
                    TextBlock t1 = new TextBlock { Text = FmtMB(mb), FontSize = 12.5, FontWeight = FontWeights.Medium, Foreground = BrushHex("#FAFAFA"), HorizontalAlignment = HorizontalAlignment.Right };
                    TextBlock t2 = new TextBlock { Text = laneText, FontSize = 12, Foreground = laneBrush, HorizontalAlignment = HorizontalAlignment.Right, TextTrimming = TextTrimming.CharacterEllipsis };
                    Typography.SetNumeralAlignment(t1, FontNumeralAlignment.Tabular);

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
                        bool ok = GetBool(res, "ok", false);
                        verifiedIp = GetStr(res, "ip", "");
                        if (ok) return true;
                        string err = GetStr(res, "error", "7898 住宅专线校验未通过，已阻止启动以保护账号。");
                        MessageBox.Show(win, err, "防漏保护", MessageBoxButton.OK, MessageBoxImage.Warning);
                        return false;
                    }
                }
            }
            catch { }
            MessageBox.Show(win, "无法校验 7898 住宅专线端口，请先点击右下角『一键自检修复』。", "防漏保护", MessageBoxButton.OK, MessageBoxImage.Warning);
            return false;
        }

        private static string FormatBlackboxLogText(Dictionary<string, object> res)
        {
            if (res == null || !res.ContainsKey("events")) return "暂无网络断连或自愈记录。";
            var arr = res["events"] as ArrayList;
            if (arr == null || arr.Count == 0) return "暂无网络断连或自愈记录（后台守护进程每 12 秒巡航监控中）。";
            StringBuilder sb = new StringBuilder();
            var st = (res.ContainsKey("stability") && res["stability"] is Dictionary<string, object>)
                ? (Dictionary<string, object>)res["stability"] : null;
            if (st != null)
            {
                sb.AppendLine("=== 实时网络稳定性体检摘要 (滑动窗口自动探活 + 异常自动入账) ===");
                sb.AppendLine(string.Format("稳定度评分: {0}/100 ({1}) | 成功率: {2:0.0}% (丢包 {3:0.0}% · 样本 {4} 次)",
                    (int)GetDbl(st, "health_score", 100), GetStr(st, "health_grade", "--"),
                    GetDbl(st, "success_rate_pct", 100.0), GetDbl(st, "loss_pct", 0.0), (int)GetDbl(st, "sample_count", 0)));
                sb.AppendLine(string.Format("延迟(当前/均值/P95): {0} / {1} / {2} ms | 抖动: ±{3} ms | 连续稳定: {4} | 24h 自愈/抖动告警: {5} / {6} 次",
                    (int)GetDbl(st, "live_rtt_ms", -1), (int)GetDbl(st, "avg_rtt_ms", -1), (int)GetDbl(st, "p95_rtt_ms", -1),
                    (int)GetDbl(st, "jitter_ms", 0), FmtDuration((int)GetDbl(st, "uptime_streak_sec", 0)),
                    (int)GetDbl(st, "heals_24h", 0), (int)GetDbl(st, "spikes_24h", 0)));
                sb.AppendLine(new string('=', 86));
            }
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
                    if (post.ContainsKey("rtt_ms") || post.ContainsKey("success_rate_pct"))
                    {
                        sb.AppendLine(string.Format("  稳定性指标: RTT={0}ms | P95={1}ms | 抖动=±{2}ms | 成功率={3}%",
                            GetStr(post, "rtt_ms", "-"), GetStr(post, "p95_rtt_ms", "-"),
                            GetStr(post, "jitter_ms", "-"), GetStr(post, "success_rate_pct", "-")));
                    }
                    else
                    {
                        sb.AppendLine(string.Format("  断后/恢复: WAN={0} | 美区出口={1}({2}) | AI通道={3} | 7897={4} | TUN={5}",
                            GetStr(post, "wan_online", "-"), GetStr(post, "daily_ip", "-"), GetStr(post, "daily_node", "-"),
                            GetStr(post, "muse_now", "-"), GetStr(post, "p7897_alive", "-"), GetStr(post, "tun_enable", "-")));
                    }
                }
                sb.AppendLine(new string('-', 86));
            }
            return sb.ToString();
        }

        private static void OpenUsPoolScannerModal()
        {
            Window dlg = new Window
            {
                Title = "美区节点池体检与选线",
                Width = 980,
                Height = 620,
                MinWidth = 840,
                MinHeight = 520,
                Owner = win.IsVisible ? win : null,
                WindowStartupLocation = win.IsVisible ? WindowStartupLocation.CenterOwner : WindowStartupLocation.CenterScreen,
                Background = BrushHex("#0C0C0E"),
                Foreground = BrushHex("#FAFAFA"),
                FontFamily = new FontFamily("Segoe UI Variable Text, Microsoft YaHei UI")
            };
            EnableDarkTitleBar(dlg);
            Style primaryBtnStyle = win.TryFindResource("PrimaryBtn") as Style;
            Style roundedBtnStyle = win.TryFindResource("RoundedBtn") as Style;
            Style ghostBtnStyle = win.TryFindResource("GhostBtn") as Style;
            Style scrollStyle = win.TryFindResource(typeof(ScrollBar)) as Style;
            if (scrollStyle != null) dlg.Resources.Add(typeof(ScrollBar), scrollStyle);

            Grid root = new Grid { Margin = new Thickness(20) };
            root.RowDefinitions.Add(new RowDefinition { Height = GridLength.Auto });
            root.RowDefinitions.Add(new RowDefinition { Height = GridLength.Auto });
            root.RowDefinitions.Add(new RowDefinition { Height = new GridLength(1, GridUnitType.Star) });
            root.RowDefinitions.Add(new RowDefinition { Height = GridLength.Auto });

            // Row 0: Header + On-Demand Scan Button
            Grid topBar = new Grid { Margin = new Thickness(0, 0, 0, 12) };
            topBar.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });
            topBar.ColumnDefinitions.Add(new ColumnDefinition { Width = GridLength.Auto });

            StackPanel titleWrap = new StackPanel();
            TextBlock tHdr = new TextBlock { Text = "美区节点池体检", FontSize = 18, FontWeight = FontWeights.SemiBold, Foreground = BrushHex("#FAFAFA") };
            TextBlock tSummary = new TextBlock { Text = "按需在隔离沙箱 (:30819) 验真真实 IP、州/城市、住宅或机房属性与 AI 准入，不影响当前在线连接", FontSize = 12, Foreground = BrushHex("#71717A"), Margin = new Thickness(0, 4, 0, 0) };
            Typography.SetNumeralAlignment(tSummary, FontNumeralAlignment.Tabular);
            titleWrap.Children.Add(tHdr);
            titleWrap.Children.Add(tSummary);
            Grid.SetColumn(titleWrap, 0);
            topBar.Children.Add(titleWrap);

            Button bScan = new Button
            {
                Style = primaryBtnStyle,
                Content = "扫描美区池",
                Padding = new Thickness(16, 8, 16, 8),
                VerticalAlignment = VerticalAlignment.Center
            };
            Grid.SetColumn(bScan, 1);
            topBar.Children.Add(bScan);
            Grid.SetRow(topBar, 0);
            root.Children.Add(topBar);

            // Row 1: Filter Tabs + Summary Counts
            Grid filterBar = new Grid { Margin = new Thickness(0, 0, 0, 12) };
            filterBar.ColumnDefinitions.Add(new ColumnDefinition { Width = GridLength.Auto });
            filterBar.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });

            StackPanel tabRow = new StackPanel { Orientation = Orientation.Horizontal };
            string currentFilter = "all";
            Button bAll = new Button { Style = ghostBtnStyle, Content = "全部节点", Padding = new Thickness(12, 6, 12, 6), Margin = new Thickness(0, 0, 8, 0), FontSize = 12 };
            Button bCa = new Button { Style = ghostBtnStyle, Content = "仅看加州", Padding = new Thickness(12, 6, 12, 6), Margin = new Thickness(0, 0, 8, 0), FontSize = 12 };
            Button bResi = new Button { Style = ghostBtnStyle, Content = "仅看住宅/原生", Padding = new Thickness(12, 6, 12, 6), Margin = new Thickness(0, 0, 8, 0), FontSize = 12 };
            tabRow.Children.Add(bAll);
            tabRow.Children.Add(bCa);
            tabRow.Children.Add(bResi);
            Grid.SetColumn(tabRow, 0);
            filterBar.Children.Add(tabRow);

            TextBlock tStats = new TextBlock { Text = "尚未扫描", FontSize = 12, Foreground = BrushHex("#A1A1AA"), HorizontalAlignment = HorizontalAlignment.Right, VerticalAlignment = VerticalAlignment.Center };
            Typography.SetNumeralAlignment(tStats, FontNumeralAlignment.Tabular);
            Grid.SetColumn(tStats, 1);
            filterBar.Children.Add(tStats);
            Grid.SetRow(filterBar, 1);
            root.Children.Add(filterBar);

            // Row 2: Neutral Table Surface
            Border tableCard = new Border { Background = BrushHex("#151518"), BorderBrush = BrushHex("#222227"), BorderThickness = new Thickness(1), CornerRadius = new CornerRadius(12), Padding = new Thickness(14, 12, 14, 12) };
            Grid tableGrid = new Grid();
            tableGrid.RowDefinitions.Add(new RowDefinition { Height = GridLength.Auto });
            tableGrid.RowDefinitions.Add(new RowDefinition { Height = new GridLength(1, GridUnitType.Star) });

            Border hdrRow = new Border { BorderBrush = BrushHex("#242429"), BorderThickness = new Thickness(0, 0, 0, 1), Padding = new Thickness(6, 0, 12, 8), Margin = new Thickness(0, 0, 0, 4) };
            Grid hg = new Grid();
            hg.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1.4, GridUnitType.Star) });
            hg.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(116) });
            hg.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(126) });
            hg.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1.2, GridUnitType.Star) });
            hg.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(68) });
            hg.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(148) });
            hg.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(84) });
            string[] hdrs = new string[] { "节点名称", "真实出口 IP", "州 / 地区", "类型与 ISP", "延迟", "AI 准入", "操作" };
            for (int i = 0; i < hdrs.Length; i++)
            {
                TextBlock ht = new TextBlock
                {
                    Text = hdrs[i],
                    FontSize = 11.5,
                    Foreground = BrushHex("#71717A"),
                    Margin = (i == 5) ? new Thickness(14, 0, 0, 0) : new Thickness(0),
                    HorizontalAlignment = (i == 4 || i == 6) ? HorizontalAlignment.Right : HorizontalAlignment.Left
                };
                Grid.SetColumn(ht, i);
                hg.Children.Add(ht);
            }
            hdrRow.Child = hg;
            Grid.SetRow(hdrRow, 0);
            tableGrid.Children.Add(hdrRow);

            StackPanel rowsPanel = new StackPanel { Margin = new Thickness(0, 0, 6, 0) };
            ScrollViewer sv = new ScrollViewer { VerticalScrollBarVisibility = ScrollBarVisibility.Auto, Content = rowsPanel };
            Grid.SetRow(sv, 1);
            tableGrid.Children.Add(sv);
            tableCard.Child = tableGrid;
            Grid.SetRow(tableCard, 2);
            root.Children.Add(tableCard);

            // Row 3: Footer (Safety note + Auto-Lock Recommended + Close)
            Grid ftr = new Grid { Margin = new Thickness(0, 12, 0, 0) };
            ftr.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });
            ftr.ColumnDefinitions.Add(new ColumnDefinition { Width = GridLength.Auto });

            TextBlock tAdvice = new TextBlock
            {
                Text = "安全建议：优先锁定加州住宅或原生节点并长期保持单一 IP，避免频繁换线触发风控。",
                FontSize = 11.5,
                Foreground = BrushHex("#71717A"),
                VerticalAlignment = VerticalAlignment.Center
            };
            Grid.SetColumn(tAdvice, 0);
            ftr.Children.Add(tAdvice);

            StackPanel ftrBtns = new StackPanel { Orientation = Orientation.Horizontal };
            Button bAutoBest = new Button
            {
                Style = roundedBtnStyle,
                Content = "锁定最优加州住宅",
                Padding = new Thickness(14, 7, 14, 7),
                Margin = new Thickness(0, 0, 8, 0),
                Background = BrushHex("#12261E"),
                BorderBrush = BrushHex("#1E4435"),
                Foreground = BrushHex("#34D399"),
                FontSize = 12,
                IsEnabled = false
            };
            Button bClose = new Button
            {
                Style = ghostBtnStyle,
                Content = "关闭",
                Padding = new Thickness(16, 7, 16, 7),
                FontSize = 12
            };
            ftrBtns.Children.Add(bAutoBest);
            ftrBtns.Children.Add(bClose);
            Grid.SetColumn(ftrBtns, 1);
            ftr.Children.Add(ftrBtns);
            Grid.SetRow(ftr, 3);
            root.Children.Add(ftr);

            Dictionary<string, object> lastPayload = null;
            bool scanning = false;
            bool switchingNode = false;
            Action refreshModalCache = null;

            Action styleTabs = () =>
            {
                Action<Button, bool> setTab = (b, act) =>
                {
                    b.Background = BrushHex(act ? "#182234" : "#151518");
                    b.BorderBrush = BrushHex(act ? "#3B82F6" : "#27272C");
                    b.Foreground = BrushHex(act ? "#93C5FD" : "#A1A1AA");
                };
                setTab(bAll, currentFilter == "all");
                setTab(bCa, currentFilter == "ca");
                setTab(bResi, currentFilter == "resi");
            };

            Action<string, string, int> applyAnchor = (targetId, displayName, tierNum) =>
            {
                if (switchingNode || string.IsNullOrEmpty(targetId)) return;
                bool useEmergency = (tierNum >= 3);
                if (useEmergency)
                {
                    MessageBoxResult mr = MessageBox.Show(
                        dlg,
                        string.Format("节点「{0}」为非加州或机房备选节点。\n\n切换后可立刻恢复 AGY / Codex 顺滑；若本机运行有 Muse 多号矩阵，应急期间请暂勿执行批量登录或换绑等敏感操作。\n\n确认切换为应急锚点吗？", displayName),
                        "应急切换确认",
                        MessageBoxButton.YesNo,
                        MessageBoxImage.Warning);
                    if (mr != MessageBoxResult.Yes) return;
                }
                switchingNode = true;
                tSummary.Text = string.Format("正在切换并验真锚点：{0} ...", displayName);
                tSummary.Foreground = BrushHex("#93C5FD");
                ThreadPool.QueueUserWorkItem(_ =>
                {
                    Dictionary<string, object> swRes = null;
                    string argStr = "--switch-daily \"" + targetId.Replace("\"", "") + "\"" + (useEmergency ? " --allow-emergency" : "");
                    try { swRes = RunPythonJson(argStr, 48000); }
                    catch (Exception ex) { swRes = new Dictionary<string, object> { { "ok", false }, { "error", ex.Message } }; }
                    dlg.Dispatcher.BeginInvoke(new Action(() =>
                    {
                        switchingNode = false;
                        if (swRes != null && GetBool(swRes, "ok", false))
                        {
                            string ip = GetStr(swRes, "exit_ip", "");
                            tSummary.Text = string.Format("已切为本机直管锚点：{0} ({1})", displayName, ip);
                            tSummary.Foreground = BrushHex("#34D399");
                            if (!string.IsNullOrEmpty(ip) && txtKpi1Val != null && !lastResidentialActive) txtKpi1Val.Text = ip;
                            if (txtDailyCurrent != null) txtDailyCurrent.Text = string.Format("当前方案：{0}  ({1})", displayName, ip);
                            userSelectionDirty = false;
                            TriggerRefresh(true);
                            if (refreshModalCache != null) refreshModalCache();
                        }
                        else
                        {
                            string err = GetStr(swRes, "error", "切换失败");
                            tSummary.Text = "切换未通过：" + err;
                            tSummary.Foreground = BrushHex("#F87171");
                            MessageBox.Show(dlg, err, "锚点切换拦截", MessageBoxButton.OK, MessageBoxImage.Warning);
                        }
                    }));
                });
            };

            Action renderRows = () =>
            {
                styleTabs();
                rowsPanel.Children.Clear();
                if (lastPayload == null) return;

                string scAt = GetStr(lastPayload, "scanned_at", "");
                int tot = (int)GetDbl(lastPayload, "total_candidates", 0);
                int cnt = (int)GetDbl(lastPayload, "scanned_count", 0);
                int caCnt = (int)GetDbl(lastPayload, "california_count", 0);
                int resiCnt = (int)GetDbl(lastPayload, "residential_count", 0);
                string recId = GetStr(lastPayload, "recommended_id", "");
                string recName = GetStr(lastPayload, "recommended_name", "");
                bool modalStandbyActive = GetBool(lastPayload, "standby_active", false);
                string modalStandbyLabel = GetStr(lastPayload, "standby_label", "备机热备主线 (Tier2)");
                string modalActiveIp = GetStr(lastPayload, "active_exit_ip", "");

                if (!scanning && !switchingNode && modalStandbyActive)
                {
                    string ipPart = string.IsNullOrEmpty(modalActiveIp) ? "" : (" (" + modalActiveIp + ")");
                    tSummary.Text = string.Format("当前主线：{0}{1} · 以下为本机节点池，点切换将切为本机直管", modalStandbyLabel, ipPart);
                    tSummary.Foreground = BrushHex("#A1A1AA");
                }

                bAutoBest.IsEnabled = !string.IsNullOrEmpty(recId);
                bAutoBest.ToolTip = string.IsNullOrEmpty(recName) ? "请先执行扫描" : ("锁定最优推荐锚点：" + recName);
                tStats.Text = cnt > 0
                    ? string.Format("共 {0} 候选 · 已测 {1} · 加州 {2} · 住宅/原生 {3} · 更新 {4}", tot, cnt, caCnt, resiCnt, scAt)
                    : "暂无缓存，点击右上角「扫描美区池」开始体检";

                var arr = lastPayload.ContainsKey("nodes") ? (lastPayload["nodes"] as ArrayList) : null;
                if (arr == null || arr.Count == 0)
                {
                    rowsPanel.Children.Add(new TextBlock
                    {
                        Text = "尚未执行节点体检。点击右上角「扫描美区池」，系统会在隔离沙箱 (:30819) 中并发探测美区候选节点的真实出口 IP、所在州、住宅/机房属性与 AI 准入。",
                        FontSize = 12.5,
                        Foreground = BrushHex("#71717A"),
                        TextWrapping = TextWrapping.Wrap,
                        Margin = new Thickness(8, 28, 8, 8)
                    });
                    return;
                }

                int shown = 0;
                foreach (object o in arr)
                {
                    var nd = o as Dictionary<string, object>;
                    if (nd == null) continue;
                    bool isCa = GetBool(nd, "is_california", false);
                    string ipType = GetStr(nd, "ip_type", "");
                    int tier = (int)GetDbl(nd, "tier", 4);
                    if (currentFilter == "ca" && !isCa) continue;
                    if (currentFilter == "resi" && ipType != "residential" && ipType != "isp_native") continue;
                    shown++;

                    string nodeId = GetStr(nd, "id", "");
                    string nm = GetStr(nd, "name", "--");
                    bool isCur = GetBool(nd, "is_current", false);
                    bool isLocalBackup = GetBool(nd, "is_local_backup", false);
                    string eip = GetStr(nd, "exit_ip", "--");
                    string reg = GetStr(nd, "region", "--");
                    string org = GetStr(nd, "org", "--");
                    string ipTypeLbl = GetStr(nd, "ip_type_label", "--");
                    int ms = (int)GetDbl(nd, "delay_ms", -1);
                    bool gOk = GetBool(nd, "google_ok", false);
                    bool cOk = GetBool(nd, "codex_ok", false);
                    string gGl = GetStr(nd, "google_gl", "--");
                    string cLbl = GetStr(nd, "codex_label", "--");

                    Border rb = new Border
                    {
                        Background = isCur ? BrushHex("#1A1D24") : (isLocalBackup ? BrushHex("#1A1815") : Brushes.Transparent),
                        BorderBrush = BrushHex("#202025"),
                        BorderThickness = new Thickness(0, 0, 0, 1),
                        Padding = new Thickness(6, 9, 6, 9)
                    };
                    Grid rg = new Grid();
                    rg.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1.4, GridUnitType.Star) });
                    rg.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(116) });
                    rg.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(126) });
                    rg.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1.2, GridUnitType.Star) });
                    rg.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(68) });
                    rg.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(148) });
                    rg.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(84) });

                    StackPanel nameWrap = new StackPanel { Orientation = Orientation.Horizontal, VerticalAlignment = VerticalAlignment.Center };
                    if (isCur || isLocalBackup)
                    {
                        nameWrap.Children.Add(new Shapes.Ellipse { Width = 6, Height = 6, Fill = BrushHex(isCur ? "#3B82F6" : "#F59E0B"), Margin = new Thickness(0, 0, 6, 0), VerticalAlignment = VerticalAlignment.Center });
                    }
                    TextBlock cName = new TextBlock { Text = nm, FontSize = 12.5, FontWeight = (isCur || isLocalBackup) ? FontWeights.SemiBold : FontWeights.Normal, Foreground = BrushHex(tier <= 2 ? "#FAFAFA" : "#A1A1AA"), TextTrimming = TextTrimming.CharacterEllipsis, ToolTip = nm };
                    nameWrap.Children.Add(cName);

                    TextBlock cIp = new TextBlock { Text = eip, FontSize = 12, Foreground = BrushHex("#E4E4E7"), VerticalAlignment = VerticalAlignment.Center, TextTrimming = TextTrimming.CharacterEllipsis };
                    Typography.SetNumeralAlignment(cIp, FontNumeralAlignment.Tabular);

                    TextBlock cReg = new TextBlock { Text = reg, FontSize = 12, Foreground = BrushHex(isCa ? "#34D399" : "#A1A1AA"), FontWeight = isCa ? FontWeights.Medium : FontWeights.Normal, VerticalAlignment = VerticalAlignment.Center, TextTrimming = TextTrimming.CharacterEllipsis, ToolTip = reg };

                    string orgShort = org.Length > 24 ? org.Substring(0, 24) + "..." : org;
                    TextBlock cType = new TextBlock
                    {
                        Text = (org != "--" && !string.IsNullOrEmpty(org)) ? (ipTypeLbl + " · " + orgShort) : ipTypeLbl,
                        FontSize = 11.5,
                        Foreground = BrushHex(ipType == "residential" ? "#34D399" : (ipType == "isp_native" ? "#93C5FD" : (ipType == "datacenter" ? "#FBBF24" : "#F87171"))),
                        VerticalAlignment = VerticalAlignment.Center,
                        TextTrimming = TextTrimming.CharacterEllipsis,
                        ToolTip = ipTypeLbl + "\n" + org
                    };

                    TextBlock cMs = new TextBlock
                    {
                        Text = ms > 0 ? (ms + " ms") : "--",
                        FontSize = 12,
                        Foreground = BrushHex(ms > 0 && ms < 350 ? "#E4E4E7" : (ms > 0 && ms < 900 ? "#FBBF24" : "#71717A")),
                        HorizontalAlignment = HorizontalAlignment.Right,
                        VerticalAlignment = VerticalAlignment.Center
                    };
                    Typography.SetNumeralAlignment(cMs, FontNumeralAlignment.Tabular);

                    string admTxt = string.Format("AGY {0} · Codex {1}", gOk ? "US" : gGl, cOk ? "放行" : cLbl);
                    TextBlock cAdm = new TextBlock
                    {
                        Text = admTxt,
                        FontSize = 11.5,
                        Foreground = BrushHex((gOk && cOk) ? "#34D399" : ((gOk || cOk) ? "#FBBF24" : "#F87171")),
                        VerticalAlignment = VerticalAlignment.Center,
                        Margin = new Thickness(14, 0, 0, 0),
                        TextTrimming = TextTrimming.CharacterEllipsis
                    };

                    UIElement actionEl;
                    if (isCur)
                    {
                        actionEl = new Border
                        {
                            Background = BrushHex("#182234"),
                            BorderBrush = BrushHex("#263854"),
                            BorderThickness = new Thickness(1),
                            CornerRadius = new CornerRadius(6),
                            Padding = new Thickness(10, 4, 10, 4),
                            HorizontalAlignment = HorizontalAlignment.Right,
                            VerticalAlignment = VerticalAlignment.Center,
                            Child = new TextBlock { Text = "当前使用", FontSize = 11.5, FontWeight = FontWeights.Medium, Foreground = BrushHex("#93C5FD") }
                        };
                    }
                    else if (isLocalBackup)
                    {
                        actionEl = new Border
                        {
                            Background = BrushHex("#261E10"),
                            BorderBrush = BrushHex("#4A3718"),
                            BorderThickness = new Thickness(1),
                            CornerRadius = new CornerRadius(6),
                            Padding = new Thickness(10, 4, 10, 4),
                            HorizontalAlignment = HorizontalAlignment.Right,
                            VerticalAlignment = VerticalAlignment.Center,
                            ToolTip = "当前由备机热备主线承接流量，此节点作为本机热备待命；如需强制改由本机直管，可在主界面下拉框选中它并点「应用并验真」",
                            Child = new TextBlock { Text = "本机备线", FontSize = 11.5, FontWeight = FontWeights.Medium, Foreground = BrushHex("#FBBF24") }
                        };
                    }
                    else if (tier >= 4)
                    {
                        actionEl = new Border
                        {
                            Background = BrushHex("#1B1B1F"),
                            BorderBrush = BrushHex("#27272D"),
                            BorderThickness = new Thickness(1),
                            CornerRadius = new CornerRadius(6),
                            Padding = new Thickness(10, 4, 10, 4),
                            HorizontalAlignment = HorizontalAlignment.Right,
                            VerticalAlignment = VerticalAlignment.Center,
                            ToolTip = "该节点未通过地区或 ASN 安全校验，已禁止设为锚点",
                            Child = new TextBlock { Text = "已排雷", FontSize = 11.5, Foreground = BrushHex("#71717A") }
                        };
                    }
                    else
                    {
                        Button bPin = new Button
                        {
                            Style = ghostBtnStyle,
                            Content = (tier >= 3) ? "应急切换" : "设为锚点",
                            Padding = new Thickness(10, 4, 10, 4),
                            FontSize = 11.5,
                            HorizontalAlignment = HorizontalAlignment.Right,
                            VerticalAlignment = VerticalAlignment.Center,
                            Background = BrushHex((tier >= 3) ? "#261E10" : "#1E1E22"),
                            BorderBrush = BrushHex((tier >= 3) ? "#4A3718" : "#2E2E36"),
                            Foreground = BrushHex((tier >= 3) ? "#FBBF24" : "#F4F4F5")
                        };
                        string capId = nodeId;
                        string capNm = nm;
                        int capTier = tier;
                        bPin.Click += (s, e) => applyAnchor(capId, capNm, capTier);
                        actionEl = bPin;
                    }

                    Grid.SetColumn(nameWrap, 0); Grid.SetColumn(cIp, 1); Grid.SetColumn(cReg, 2);
                    Grid.SetColumn(cType, 3); Grid.SetColumn(cMs, 4); Grid.SetColumn(cAdm, 5); Grid.SetColumn(actionEl, 6);
                    rg.Children.Add(nameWrap); rg.Children.Add(cIp); rg.Children.Add(cReg);
                    rg.Children.Add(cType); rg.Children.Add(cMs); rg.Children.Add(cAdm); rg.Children.Add(actionEl);
                    rb.Child = rg;
                    rowsPanel.Children.Add(rb);
                }
                if (shown == 0)
                {
                    rowsPanel.Children.Add(new TextBlock
                    {
                        Text = "当前筛选条件下没有匹配节点，可切换至「全部节点」查看完整结果。",
                        FontSize = 12,
                        Foreground = BrushHex("#71717A"),
                        Margin = new Thickness(8, 24, 8, 8)
                    });
                }
            };

            Action<bool> loadScan = (fresh) =>
            {
                if (scanning) return;
                scanning = true;
                bScan.IsEnabled = false;
                bScan.Content = fresh ? "扫描中..." : "读取中...";
                if (fresh)
                {
                    tSummary.Text = "正在隔离沙箱 (:30819) 中扫描美区候选节点（约 15–25 秒，不影响当前代理）...";
                    tSummary.Foreground = BrushHex("#93C5FD");
                }
                ThreadPool.QueueUserWorkItem(_ =>
                {
                    Dictionary<string, object> res = null;
                    try { res = RunPythonJson(fresh ? "--scan-us-pool" : "--get-us-pool-scan", fresh ? 90000 : 8000); }
                    catch (Exception ex) { res = new Dictionary<string, object> { { "ok", false }, { "error", ex.Message } }; }
                    dlg.Dispatcher.BeginInvoke(new Action(() =>
                    {
                        scanning = false;
                        bScan.IsEnabled = true;
                        bScan.Content = "扫描美区池";
                        if (res != null && GetBool(res, "ok", false))
                        {
                            lastPayload = res;
                            if (fresh)
                            {
                                tSummary.Text = "扫描完成 · 已按「加州住宅/原生 > 其他美区纯净 > 机房备选」排序";
                                tSummary.Foreground = BrushHex("#34D399");
                            }
                            renderRows();
                        }
                        else
                        {
                            string err = GetStr(res, "error", "扫描失败");
                            tSummary.Text = "扫描异常：" + err;
                            tSummary.Foreground = BrushHex("#F87171");
                        }
                    }));
                });
            };

            refreshModalCache = () => loadScan(false);

            bAll.Click += (s, e) => { currentFilter = "all"; renderRows(); };
            bCa.Click += (s, e) => { currentFilter = "ca"; renderRows(); };
            bResi.Click += (s, e) => { currentFilter = "resi"; renderRows(); };
            bScan.Click += (s, e) => loadScan(true);
            bAutoBest.Click += (s, e) =>
            {
                if (lastPayload != null) applyAnchor(GetStr(lastPayload, "recommended_id", ""), GetStr(lastPayload, "recommended_name", ""), 1);
            };
            bClose.Click += (s, e) => dlg.Close();

            dlg.Content = root;
            dlg.ContentRendered += (s, e) => loadScan(false);
            dlg.ShowDialog();
        }

        private static void OpenNetworkBlackboxModal()
        {
            Window dlg = new Window
            {
                Title = "网络断连与自愈日志",
                Width = 860,
                Height = 560,
                Owner = win.IsVisible ? win : null,
                WindowStartupLocation = win.IsVisible ? WindowStartupLocation.CenterOwner : WindowStartupLocation.CenterScreen,
                Background = BrushHex("#0C0C0E"),
                Foreground = BrushHex("#FAFAFA"),
                FontFamily = new FontFamily("Segoe UI Variable Text, Microsoft YaHei UI")
            };
            EnableDarkTitleBar(dlg);
            Style logPrimaryStyle = win.TryFindResource("PrimaryBtn") as Style;
            Style logRoundedStyle = win.TryFindResource("RoundedBtn") as Style;
            Style logGhostStyle = win.TryFindResource("GhostBtn") as Style;
            Style logScrollStyle = win.TryFindResource(typeof(ScrollBar)) as Style;
            if (logScrollStyle != null) dlg.Resources.Add(typeof(ScrollBar), logScrollStyle);
            Grid root = new Grid { Margin = new Thickness(20) };
            root.RowDefinitions.Add(new RowDefinition { Height = GridLength.Auto });
            root.RowDefinitions.Add(new RowDefinition { Height = new GridLength(1, GridUnitType.Star) });
            root.RowDefinitions.Add(new RowDefinition { Height = GridLength.Auto });

            TextBlock hdr = new TextBlock
            {
                Text = "断网前快照、异常触发原因与恢复后验真记录（保留最近 500 条）",
                FontSize = 12.5,
                FontWeight = FontWeights.Medium,
                Foreground = BrushHex("#A1A1AA"),
                Margin = new Thickness(0, 0, 0, 10)
            };
            Grid.SetRow(hdr, 0);
            root.Children.Add(hdr);

            TextBox box = new TextBox
            {
                IsReadOnly = true,
                TextWrapping = TextWrapping.Wrap,
                VerticalScrollBarVisibility = ScrollBarVisibility.Auto,
                Background = BrushHex("#151518"),
                Foreground = BrushHex("#E4E4E7"),
                BorderBrush = BrushHex("#242429"),
                BorderThickness = new Thickness(1),
                Padding = new Thickness(12),
                FontFamily = new FontFamily("Consolas, Microsoft YaHei UI"),
                FontSize = 12,
                Text = "正在读取本地日志..."
            };
            Grid.SetRow(box, 1);
            root.Children.Add(box);

            StackPanel bar = new StackPanel { Orientation = Orientation.Horizontal, HorizontalAlignment = HorizontalAlignment.Right, Margin = new Thickness(0, 12, 0, 0) };
            Button bReload = new Button { Style = logPrimaryStyle, Content = "刷新日志", Padding = new Thickness(14, 7, 14, 7), Margin = new Thickness(0, 0, 8, 0) };
            Button bCopy = new Button { Style = logRoundedStyle, Content = "复制全部", Padding = new Thickness(14, 7, 14, 7), Margin = new Thickness(0, 0, 8, 0) };
            Button bClose = new Button { Style = logGhostStyle, Content = "关闭", Padding = new Thickness(16, 7, 16, 7) };

            Action loadLogs = () =>
            {
                box.Text = "正在读取最新日志...";
                ThreadPool.QueueUserWorkItem(_ =>
                {
                    Dictionary<string, object> logs = null;
                    try { logs = RunPythonJson("--net-logs", 6000); } catch { }
                    string txt = FormatBlackboxLogText(logs);
                    dlg.Dispatcher.BeginInvoke(new Action(() => { box.Text = txt; }));
                });
            };
            bReload.Click += (s, e) => loadLogs();
            bCopy.Click += (s, e) => { try { Clipboard.SetText(box.Text ?? ""); MessageBox.Show(dlg, "已复制全部网络日志到剪贴板。", "复制成功", MessageBoxButton.OK, MessageBoxImage.Information); } catch { } };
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

        private static void ApplyPauseGuardUi(bool paused)
        {
            if (btnPauseGuard != null)
            {
                if (paused)
                {
                    btnPauseGuard.Content = "恢复守护";
                    btnPauseGuard.Background = BrushHex("#261E10");
                    btnPauseGuard.Foreground = BrushHex("#FBBF24");
                    btnPauseGuard.BorderBrush = BrushHex("#4A3718");
                    btnPauseGuard.ToolTip = "当前已暂停后台接管，点击恢复自动锁 IP 与防漏巡检";
                }
                else
                {
                    btnPauseGuard.Content = "暂停接管";
                    btnPauseGuard.Background = BrushHex("#151518");
                    btnPauseGuard.Foreground = BrushHex("#D4D4D8");
                    btnPauseGuard.BorderBrush = BrushHex("#27272C");
                    btnPauseGuard.ToolTip = "暂停后台自动锁定策略组与系统代理，方便手动在 Clash 中切线或开全局";
                }
            }
            if (trayPauseItem != null)
            {
                trayPauseItem.Text = paused ? "恢复后台守护" : "暂停后台接管 (允许手动切线)";
            }
        }

        private static void TogglePauseGuard()
        {
            if (isTogglingPause) return;
            isTogglingPause = true;
            bool nextPaused = !guardPaused;
            if (btnPauseGuard != null) btnPauseGuard.IsEnabled = false;
            ThreadPool.QueueUserWorkItem(_ =>
            {
                Dictionary<string, object> res = null;
                try
                {
                    res = RunPythonJson(nextPaused ? "--pause-guard" : "--resume-guard", 8000);
                }
                catch { }
                if (win == null || shuttingDown) { isTogglingPause = false; return; }
                win.Dispatcher.BeginInvoke(new Action(delegate
                {
                    isTogglingPause = false;
                    if (btnPauseGuard != null) btnPauseGuard.IsEnabled = true;
                    if (res != null && GetBool(res, "ok", false))
                    {
                        guardPaused = GetBool(res, "guard_paused", nextPaused);
                        ApplyPauseGuardUi(guardPaused);
                    }
                    TriggerRefresh(!guardPaused);
                }));
            });
        }

        private static void SetupTrayIcon(string icoPath)
        {
            try
            {
                trayMenu = new WinForms.ContextMenuStrip();
                var itemOpen = new WinForms.ToolStripMenuItem("打开流量看板 (Ctrl+Alt+Q)");
                itemOpen.Font = new Drawing.Font(itemOpen.Font, Drawing.FontStyle.Bold);
                itemOpen.Click += (s, e) => WakeAndShowWindow();

                var itemRefresh = new WinForms.ToolStripMenuItem("立即刷新并验真");
                itemRefresh.Click += (s, e) =>
                {
                    WakeAndShowWindow();
                    TriggerRefresh(true);
                };

                var itemLogs = new WinForms.ToolStripMenuItem("断连与修复日志");
                itemLogs.Click += (s, e) =>
                {
                    if (win != null) win.Dispatcher.BeginInvoke(new Action(delegate { OpenNetworkBlackboxModal(); }));
                };

                trayPauseItem = new WinForms.ToolStripMenuItem("暂停后台接管 (允许手动切线)");
                trayPauseItem.Click += (s, e) =>
                {
                    if (win != null) win.Dispatcher.BeginInvoke(new Action(delegate { TogglePauseGuard(); }));
                };

                var itemExitUi = new WinForms.ToolStripMenuItem("仅关闭面板 (后台继续守护)");
                itemExitUi.Click += (s, e) =>
                {
                    if (win != null)
                    {
                        win.Dispatcher.BeginInvoke(new Action(delegate
                        {
                            allowRealClose = true;
                            win.Close();
                        }));
                    }
                };

                var itemStopAll = new WinForms.ToolStripMenuItem("彻底停止守护并退出");
                itemStopAll.Click += (s, e) =>
                {
                    if (win != null)
                    {
                        win.Dispatcher.BeginInvoke(new Action(delegate
                        {
                            ThreadPool.QueueUserWorkItem(_ =>
                            {
                                try { RunPythonJson("--stop-daemon", 8000); } catch { }
                                if (win != null)
                                {
                                    win.Dispatcher.BeginInvoke(new Action(delegate
                                    {
                                        allowRealClose = true;
                                        win.Close();
                                    }));
                                }
                            });
                        }));
                    }
                };

                trayMenu.Items.Add(itemOpen);
                trayMenu.Items.Add(itemRefresh);
                trayMenu.Items.Add(itemLogs);
                trayMenu.Items.Add(trayPauseItem);
                trayMenu.Items.Add(new WinForms.ToolStripSeparator());
                trayMenu.Items.Add(itemExitUi);
                trayMenu.Items.Add(itemStopAll);

                if (!string.IsNullOrEmpty(icoPath) && File.Exists(icoPath))
                {
                    trayNativeIcon = new Drawing.Icon(icoPath);
                }

                trayIcon = new WinForms.NotifyIcon
                {
                    Icon = trayNativeIcon != null ? trayNativeIcon : Drawing.SystemIcons.Shield,
                    Text = "NENEXU 流量管家 · 后台守护中 (Ctrl+Alt+Q)",
                    ContextMenuStrip = trayMenu,
                    Visible = true
                };
                trayIcon.DoubleClick += (s, e) => WakeAndShowWindow();
                trayIcon.MouseClick += (s, e) =>
                {
                    if (e.Button == WinForms.MouseButtons.Left) WakeAndShowWindow();
                };
            }
            catch { }
        }

        private static void CleanupResources()
        {
            shuttingDown = true;
            try { if (refreshTimer != null) refreshTimer.Stop(); } catch { }
            try { if (liveSpeedTimer != null) liveSpeedTimer.Stop(); } catch { }
            try { if (otaTimer != null) otaTimer.Stop(); } catch { }
            try
            {
                if (wakeEvent != null)
                {
                    wakeEvent.Set();
                    wakeEvent.Dispose();
                    wakeEvent = null;
                }
            }
            catch { }
            try
            {
                if (trayIcon != null)
                {
                    trayIcon.Visible = false;
                    trayIcon.Dispose();
                    trayIcon = null;
                }
            }
            catch { }
            try
            {
                if (trayMenu != null)
                {
                    trayMenu.Dispose();
                    trayMenu = null;
                }
            }
            catch { }
            try
            {
                if (trayNativeIcon != null)
                {
                    trayNativeIcon.Dispose();
                    trayNativeIcon = null;
                }
            }
            catch { }
            try
            {
                if (singleInstanceMutex != null)
                {
                    singleInstanceMutex.ReleaseMutex();
                    singleInstanceMutex.Dispose();
                    singleInstanceMutex = null;
                }
            }
            catch { }
        }

        [STAThread]
        public static int Main(string[] args)
        {
            bool startMinimized = false;
            if (args != null)
            {
                foreach (string a in args)
                {
                    if (string.Equals(a, "--selftest", StringComparison.OrdinalIgnoreCase))
                    {
                        Console.WriteLine("SELFTEST_OK_V" + AppVersion);
                        return 0;
                    }
                    if (string.Equals(a, "--minimized", StringComparison.OrdinalIgnoreCase)
                        || string.Equals(a, "--tray", StringComparison.OrdinalIgnoreCase))
                    {
                        startMinimized = true;
                    }
                }
            }

            bool createdNew = false;
            singleInstanceMutex = new Mutex(true, SingleInstanceMutexName, out createdNew);
            if (!createdNew)
            {
                if (!startMinimized)
                {
                    try
                    {
                        using (EventWaitHandle ev = EventWaitHandle.OpenExisting(WakeEventName))
                        {
                            ev.Set();
                        }
                    }
                    catch { }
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
                }
                try { singleInstanceMutex.Dispose(); } catch { }
                return 0;
            }

            try
            {
                wakeEvent = new EventWaitHandle(false, EventResetMode.AutoReset, WakeEventName);
                Thread wakeThread = new Thread((ThreadStart)delegate
                {
                    while (!shuttingDown && wakeEvent != null)
                    {
                        try
                        {
                            if (wakeEvent.WaitOne())
                            {
                                if (shuttingDown) break;
                                WakeAndShowWindow();
                            }
                        }
                        catch { break; }
                    }
                });
                wakeThread.IsBackground = true;
                wakeThread.Start();

                Application app = new Application();
                app.ShutdownMode = ShutdownMode.OnExplicitShutdown;

                win = (Window)XamlReader.Parse(XamlUi);
                string ico = Path.Combine(PanelDir, "nenexu_guard.ico");
                if (!File.Exists(ico)) ico = Path.Combine(AppDomain.CurrentDomain.BaseDirectory, "nenexu_guard.ico");
                if (File.Exists(ico)) win.Icon = new BitmapImage(new Uri(ico, UriKind.Absolute));

                SetupTrayIcon(ico);

                txtTitle = (TextBlock)win.FindName("TxtTitle");
                txtSub = (TextBlock)win.FindName("TxtSub");
                badgeMode = (Border)win.FindName("BadgeMode");
                txtBadgeMode = (TextBlock)win.FindName("TxtBadgeMode");
                badgeResi = (Border)win.FindName("BadgeResi");
                txtBadgeResi = (TextBlock)win.FindName("TxtBadgeResi");
                bannerExpiryAlert = (Border)win.FindName("BannerExpiryAlert");
                txtExpiryBanner = (TextBlock)win.FindName("TxtExpiryBanner");

                colLaneClaude = (ColumnDefinition)win.FindName("ColLaneClaude");
                colLaneGap1 = (ColumnDefinition)win.FindName("ColLaneGap1");
                panelLaneClaude = (StackPanel)win.FindName("PanelLaneClaude");
                txtLaneClaude = (TextBlock)win.FindName("TxtLaneClaude");
                txtLaneDaily = (TextBlock)win.FindName("TxtLaneDaily");
                txtLaneDomestic = (TextBlock)win.FindName("TxtLaneDomestic");

                cardKpi1 = (Border)win.FindName("CardKpi1");
                cardKpi2 = (Border)win.FindName("CardKpi2");
                cardKpi3 = (Border)win.FindName("CardKpi3");
                txtKpi1Title = (TextBlock)win.FindName("TxtKpi1Title");
                txtAiAdmission = (TextBlock)win.FindName("TxtAiAdmission");
                txtKpi1Val = (TextBlock)win.FindName("TxtKpi1Val");
                txtKpi1Sub = (TextBlock)win.FindName("TxtKpi1Sub");
                txtKpi2Title = (TextBlock)win.FindName("TxtKpi2Title");
                txtKpi2Val = (TextBlock)win.FindName("TxtKpi2Val");
                txtKpi2Sub = (TextBlock)win.FindName("TxtKpi2Sub");
                txtKpi3Title = (TextBlock)win.FindName("TxtKpi3Title");
                txtKpi3Val = (TextBlock)win.FindName("TxtKpi3Val");
                txtKpi3Sub = (TextBlock)win.FindName("TxtKpi3Sub");
                barPool = (ProgressBar)win.FindName("BarPool");

                colDailyAtt = (ColumnDefinition)win.FindName("ColDailyAtt");
                txtDailyHdrAtt = (TextBlock)win.FindName("TxtDailyHdrAtt");
                txtDailyHdrWh = (TextBlock)win.FindName("TxtDailyHdrWh");
                txtDailyHdrDir = (TextBlock)win.FindName("TxtDailyHdrDir");

                liveDot = (Shapes.Ellipse)win.FindName("LiveDot");
                txtLiveDown = (TextBlock)win.FindName("TxtLiveDown");
                txtLiveUp = (TextBlock)win.FindName("TxtLiveUp");
                txtLiveConns = (TextBlock)win.FindName("TxtLiveConns");
                txtTrafficPeak = (TextBlock)win.FindName("TxtTrafficPeak");
                txtTrafficAiRate = (TextBlock)win.FindName("TxtTrafficAiRate");
                txtTrafficDirRate = (TextBlock)win.FindName("TxtTrafficDirRate");
                txtTrafficActive = (TextBlock)win.FindName("TxtTrafficActive");
                trafficCanvas = (Canvas)win.FindName("TrafficCanvas");
                rttCanvas = (Canvas)win.FindName("RttCanvas");
                badgeStab = (Border)win.FindName("BadgeStab");
                txtStabGrade = (TextBlock)win.FindName("TxtStabGrade");
                txtStabMetrics = (TextBlock)win.FindName("TxtStabMetrics");
                txtStabSub = (TextBlock)win.FindName("TxtStabSub");
                txtStabWinLeft = (TextBlock)win.FindName("TxtStabWinLeft");
                txtStabWinMid = (TextBlock)win.FindName("TxtStabWinMid");
                txtStabWinRight = (TextBlock)win.FindName("TxtStabWinRight");

                if (trafficCanvas != null)
                {
                    trafficFillPoly = new Shapes.Polygon
                    {
                        Fill = new SolidColorBrush(Color.FromArgb(36, 59, 130, 246)),
                        IsHitTestVisible = false
                    };
                    trafficDirectStrokeLine = new Shapes.Polyline
                    {
                        Stroke = new SolidColorBrush(Color.FromArgb(185, 16, 185, 129)),
                        StrokeThickness = 1.4,
                        StrokeLineJoin = PenLineJoin.Round,
                        IsHitTestVisible = false
                    };
                    trafficStrokeLine = new Shapes.Polyline
                    {
                        Stroke = BrushHex("#3B82F6"),
                        StrokeThickness = 1.7,
                        StrokeLineJoin = PenLineJoin.Round,
                        IsHitTestVisible = false
                    };
                    trafficCanvas.Children.Add(trafficFillPoly);
                    trafficCanvas.Children.Add(trafficDirectStrokeLine);
                    trafficCanvas.Children.Add(trafficStrokeLine);
                    trafficCanvas.SizeChanged += (s, e) => RedrawTrafficSparkline();
                }
                if (rttCanvas != null)
                {
                    rttCanvas.SizeChanged += (s, e) => RedrawRttHeartbeatBars();
                }

                txtDailyCurrent = (TextBlock)win.FindName("TxtDailyCurrent");
                txtDailyHint = (TextBlock)win.FindName("TxtDailyHint");
                cmbDailyNodes = (ComboBox)win.FindName("CmbDailyNodes");
                btnScanPool = (Button)win.FindName("BtnScanPool");
                btnSwitchDaily = (Button)win.FindName("BtnSwitchDaily");
                txtFooterStatus = (TextBlock)win.FindName("TxtFooterStatus");
                listDaily = (StackPanel)win.FindName("ListDaily");
                listProcs = (StackPanel)win.FindName("ListProcs");
                btnRefresh = (Button)win.FindName("BtnRefresh");
                btnOtaUpdate = (Button)win.FindName("BtnOtaUpdate");
                btnDouyin = (Button)win.FindName("BtnDouyin");
                btnOnceHuman = (Button)win.FindName("BtnOnceHuman");
                btnClaudeWeb = (Button)win.FindName("BtnClaudeWeb");
                btnClaudeCli = (Button)win.FindName("BtnClaudeCli");
                btnPauseGuard = (Button)win.FindName("BtnPauseGuard");
                btnNetLog = (Button)win.FindName("BtnNetLog");
                btnRepair = (Button)win.FindName("BtnRepair");

                txtTitle.Text = "NENEXU 流量管家 v" + AppVersion;
                win.Title = "NENEXU 流量管家 v" + AppVersion + " (Ctrl+Alt+Q)";
                EnableDarkTitleBar(win);

                try
                {
                    string ackFile = Path.Combine(PanelDir, ".last_ack_expiry_alert");
                    if (File.Exists(ackFile)) lastAckExpiryUid = File.ReadAllText(ackFile, Encoding.UTF8).Trim();
                }
                catch { }

                cmbDailyNodes.SelectionChanged += delegate { if (!suppressComboEvent) userSelectionDirty = true; };
                Action triggerOtaCheck = null;
                btnRefresh.Click += delegate
                {
                    userSelectionDirty = false;
                    TriggerRefresh(true);
                    if (triggerOtaCheck != null) triggerOtaCheck();
                };
                if (btnScanPool != null) btnScanPool.Click += (s, e) => OpenUsPoolScannerModal();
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
                        MessageBox.Show(win, "未检测到已安装的 Chrome 或 Microsoft Edge 浏览器，请手动设置代理 " + LocalIp + ":7898 访问 claude.ai。", "未找到浏览器", MessageBoxButton.OK, MessageBoxImage.Warning);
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
                if (btnPauseGuard != null) btnPauseGuard.Click += (s, e) => TogglePauseGuard();
                btnNetLog.Click += (s, e) => OpenNetworkBlackboxModal();
                btnRepair.Click += (s, e) =>
                {
                    if (repairRunning) return;
                    repairRunning = true;
                    btnRepair.IsEnabled = false;
                    btnRepair.Content = "修复中...";
                    txtSub.Text = "正在执行全链路自检修复（Clash + 美区池 + 分流规则 + Meta TUN + 真实出口验真）...";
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
                            btnRepair.Content = "自检修复";
                            TriggerRefresh(true);
                            if (repRes != null && repRes.ContainsKey("summary"))
                            {
                                string sumTxt = GetStr(repRes, "summary", "");
                                MessageBox.Show(win, sumTxt + "\n\n（本次修复前后快照已写入「断连日志」）", "NENEXU 自检修复完成", MessageBoxButton.OK, MessageBoxImage.Information);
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
                        if (st == null || win == null || shuttingDown) return;
                        win.Dispatcher.BeginInvoke(new Action(delegate
                        {
                            if (btnOtaUpdate == null) return;
                            if (st.StagedReady && !string.IsNullOrEmpty(st.LatestVersion))
                            {
                                btnOtaUpdate.Content = "重启更新 v" + st.LatestVersion;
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

                btnOtaUpdate.Click += (s, e) =>
                {
                    btnOtaUpdate.IsEnabled = false;
                    btnOtaUpdate.Content = "正在更新...";
                    if (!otaUpdater.LaunchAtomicSwapAndExit(() => { allowRealClose = true; win.Close(); }))
                    {
                        btnOtaUpdate.IsEnabled = true;
                        btnOtaUpdate.Content = "重启更新";
                        MessageBox.Show(win, "更新包尚未就绪或校验未通过，请稍后重试。", "覆盖更新", MessageBoxButton.OK, MessageBoxImage.Warning);
                    }
                };

                refreshTimer = new DispatcherTimer { Interval = TimeSpan.FromSeconds(10) };
                EventHandler collectTick = delegate { if (win != null && win.IsVisible) TriggerRefresh(false); };
                refreshTimer.Tick += collectTick;

                liveSpeedTimer = new DispatcherTimer { Interval = TimeSpan.FromSeconds(1) };
                EventHandler liveTick = delegate { PollLiveSpeedTick(); };
                liveSpeedTimer.Tick += liveTick;

                otaTimer = new DispatcherTimer { Interval = TimeSpan.FromMinutes(30) };
                EventHandler otaTick = delegate { triggerOtaCheck(); };
                otaTimer.Tick += otaTick;

                win.Closing += (s, e) =>
                {
                    if (!allowRealClose)
                    {
                        e.Cancel = true;
                        HideToTray(true);
                    }
                };

                win.StateChanged += (s, e) =>
                {
                    if (win.WindowState == WindowState.Minimized)
                    {
                        if (refreshTimer != null && refreshTimer.IsEnabled) refreshTimer.Stop();
                        if (liveSpeedTimer != null && liveSpeedTimer.IsEnabled) liveSpeedTimer.Stop();
                    }
                    else if (win.IsVisible)
                    {
                        if (refreshTimer != null && !refreshTimer.IsEnabled) refreshTimer.Start();
                        if (liveSpeedTimer != null && !liveSpeedTimer.IsEnabled) liveSpeedTimer.Start();
                        TriggerRefresh(false);
                    }
                };

                win.Closed += delegate
                {
                    refreshTimer.Tick -= collectTick;
                    liveSpeedTimer.Tick -= liveTick;
                    otaTimer.Tick -= otaTick;
                    CleanupResources();
                    app.Shutdown();
                };

                otaTimer.Start();

                Action migrateLegacyShortcuts = delegate
                {
                    try
                    {
                        string[] dirs = new string[]
                        {
                            Environment.GetFolderPath(Environment.SpecialFolder.DesktopDirectory),
                            Environment.GetFolderPath(Environment.SpecialFolder.StartMenu),
                            Environment.GetFolderPath(Environment.SpecialFolder.Programs)
                        };
                        foreach (string d in dirs)
                        {
                            if (string.IsNullOrEmpty(d) || !Directory.Exists(d)) continue;
                            string oldLnk = Path.Combine(d, "NENEXU 200G流量管家.lnk");
                            string newLnk = Path.Combine(d, "NENEXU 流量管家.lnk");
                            if (File.Exists(oldLnk))
                            {
                                try
                                {
                                    if (!File.Exists(newLnk)) File.Move(oldLnk, newLnk);
                                    else File.Delete(oldLnk);
                                }
                                catch { }
                            }
                        }
                    }
                    catch { }
                };

                Action runInitialSync = delegate
                {
                    triggerOtaCheck();
                    ThreadPool.QueueUserWorkItem(_ => migrateLegacyShortcuts());
                    string stampFile = Path.Combine(PanelDir, ".last_applied_stage2_ver");
                    string appliedVer = "";
                    try { if (File.Exists(stampFile)) appliedVer = File.ReadAllText(stampFile, Encoding.UTF8).Trim(); } catch { }
                    if (!string.Equals(appliedVer, AppVersion, StringComparison.OrdinalIgnoreCase))
                    {
                        // Render cached snapshot immediately (<1s) so UI never looks frozen during post-OTA rule sync
                        TriggerRefresh(false);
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
                                    if (p1 != null)
                                    {
                                        if (p1.WaitForExit(18000)) { if (p1.ExitCode == 0) s2Ok = true; }
                                        else { try { p1.Kill(); } catch { } }
                                    }
                                }

                                bool dmOk = false;
                                ProcessStartInfo psi2 = new ProcessStartInfo(PythonExe, "\"" + Path.Combine(PanelDir, "Patrol-QuotaGuard.py") + "\" --restart-daemon");
                                psi2.WorkingDirectory = PanelDir;
                                psi2.UseShellExecute = false;
                                psi2.CreateNoWindow = true;
                                using (Process p2 = Process.Start(psi2))
                                {
                                    if (p2 != null)
                                    {
                                        if (p2.WaitForExit(8000)) { if (p2.ExitCode == 0) dmOk = true; }
                                        else { try { p2.Kill(); } catch { } }
                                    }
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

                bool initialSyncDone = false;
                win.ContentRendered += delegate
                {
                    if (!initialSyncDone)
                    {
                        initialSyncDone = true;
                        runInitialSync();
                    }
                };

                if (startMinimized)
                {
                    initialSyncDone = true;
                    win.Dispatcher.BeginInvoke(new Action(delegate { runInitialSync(); }));
                    app.Run();
                }
                else
                {
                    refreshTimer.Start();
                    liveSpeedTimer.Start();
                    win.Show();
                    app.Run();
                }
                return 0;
            }
            finally
            {
                CleanupResources();
            }
        }
    }
}
