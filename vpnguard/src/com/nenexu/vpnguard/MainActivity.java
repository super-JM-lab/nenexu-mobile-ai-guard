package com.nenexu.vpnguard;

import android.app.Activity;
import android.app.AlertDialog;
import android.content.ClipData;
import android.content.ClipboardManager;
import android.content.Context;
import android.content.Intent;
import android.content.SharedPreferences;
import android.graphics.Color;
import android.graphics.Typeface;
import android.graphics.drawable.GradientDrawable;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.os.PowerManager;
import android.provider.Settings;
import android.text.Editable;
import android.text.TextWatcher;
import android.util.Base64;
import android.util.TypedValue;
import android.view.Gravity;
import android.view.View;
import android.view.inputmethod.InputMethodManager;
import android.widget.Button;
import android.widget.EditText;
import android.widget.FrameLayout;
import android.widget.LinearLayout;
import android.widget.ListView;
import android.widget.ScrollView;
import android.widget.TextView;
import android.widget.Toast;
import java.nio.charset.StandardCharsets;
import java.util.List;

public class MainActivity extends Activity {
    private static final long IP_RADAR_INTERVAL_MS = 30_000L;

    public static void pollClashLiveTraffic(Context ctx, boolean force) {
        GuardLedgerTracker.pollClashLiveTraffic(ctx, force);
    }

    private Handler uiHandler;
    private int currentMainTab = 0; // 0=Exit Radar, 1=Quota & Guard, 2=Tailnet Directory
    private int currentNavSubTab = 0; // 0=Core, 1=All Apps, 2=Devices+NICs
    private boolean toolboxExpanded = false;
    private volatile boolean ipRadarRunning = false;
    private volatile boolean navSyncRunning = false;

    // Top Pinned Cockpit Header
    private TextView topBadgeView;
    private Button otaUpdateBtn;
    private volatile ReleaseBusOta.UpdateInfo pendingOtaInfo;
    private volatile boolean otaBusy = false;
    private TextView healthStripView;
    private Button mainTabRadarBtn;
    private Button mainTabLedgerBtn;
    private Button mainTabNavBtn;

    // 3 Cockpit Pages
    private View pageRadar;
    private View pageLedger;
    private View pageNav;

    // Page 0: Exit Radar (1-Screen Zero-Scroll Cockpit)
    private TextView compactQuotaPill;
    private TextView ipRadarHeaderView;
    private LinearLayout ipRadarRowsLayout;
    private Button ipRadarRefreshBtn;

    // Page 1: Quota, 3-Tier Ledger & Collapsible Permission Toolbox
    private TextView quotaCard;
    private Button refreshQuotaBtn;
    private TextView appLedgerCard;
    private Button toggleToolboxBtn;
    private LinearLayout toolboxContainer;
    private TextView statusDetailCard;
    private TextView oemGuideCard;

    // Page 2: Virtualized Tailnet Navigation (ListView + Instant Search)
    private TextView navSummaryView;
    private EditText navSearchInput;
    private Button navSubCoreBtn;
    private Button navSubAllBtn;
    private Button navSubDevBtn;
    private ListView navListView;
    private TextView navEmptyView;
    private TailnetDirectoryHelper.NavListAdapter navAdapter;

    private final Runnable ipRadarTick = new Runnable() {
        @Override
        public void run() {
            refreshMultiSourceIpRadarAsync();
            refreshNavList();
            if (uiHandler != null) {
                uiHandler.postDelayed(this, IP_RADAR_INTERVAL_MS);
            }
        }
    };

    private final Runnable liveLedgerTick = new Runnable() {
        @Override
        public void run() {
            refreshHealthAndStatus();
            refreshAppLedgerAsync(false);
            if (uiHandler != null) {
                uiHandler.postDelayed(this, 2000L);
            }
        }
    };

    private int dp(int v) {
        return (int) TypedValue.applyDimension(TypedValue.COMPLEX_UNIT_DIP, v, getResources().getDisplayMetrics());
    }

    private GradientDrawable roundedBox(String fillHex, String strokeHex, int radiusDp) {
        GradientDrawable gd = new GradientDrawable();
        gd.setColor(Color.parseColor(fillHex));
        if (strokeHex != null) {
            gd.setStroke(dp(1), Color.parseColor(strokeHex));
        }
        gd.setCornerRadius(dp(radiusDp));
        return gd;
    }

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        uiHandler = new Handler(Looper.getMainLooper());
        handleProvisionIntent(getIntent());
        GuardJobService.schedulePeriodic(this);

        Intent svc = new Intent(this, VpnGuardService.class);
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            startForegroundService(svc);
        } else {
            startService(svc);
        }

        final GuardLedgerTracker.OemProfile oem = GuardLedgerTracker.detectOemProfile(this);

        LinearLayout shell = new LinearLayout(this);
        shell.setOrientation(LinearLayout.VERTICAL);
        shell.setBackgroundColor(Color.parseColor("#0B1120"));
        shell.setPadding(dp(14), dp(36), dp(14), dp(10));

        // 1. Pinned Top Title + Live Guard Pill
        LinearLayout titleRow = new LinearLayout(this);
        titleRow.setOrientation(LinearLayout.HORIZONTAL);
        titleRow.setGravity(Gravity.CENTER_VERTICAL);

        TextView titleTv = new TextView(this);
        String verLabel = "2.3.2";
        try {
            verLabel = getPackageManager().getPackageInfo(getPackageName(), 0).versionName;
        } catch (Throwable ignored) {}
        titleTv.setText("🛡️ NENEXU 专线守卫 v" + verLabel);
        titleTv.setTextSize(TypedValue.COMPLEX_UNIT_SP, 17.5f);
        titleTv.setTypeface(Typeface.DEFAULT_BOLD);
        titleTv.setTextColor(Color.WHITE);
        titleTv.setOnClickListener(v -> checkReleaseBusOtaAsync(true));
        titleRow.addView(titleTv, new LinearLayout.LayoutParams(
                0, LinearLayout.LayoutParams.WRAP_CONTENT, 1.0f));

        otaUpdateBtn = new Button(this);
        otaUpdateBtn.setText("🔄 更新");
        otaUpdateBtn.setAllCaps(false);
        otaUpdateBtn.setTextSize(TypedValue.COMPLEX_UNIT_SP, 11f);
        otaUpdateBtn.setTypeface(Typeface.DEFAULT_BOLD);
        otaUpdateBtn.setTextColor(Color.WHITE);
        otaUpdateBtn.setPadding(dp(9), dp(3), dp(9), dp(3));
        otaUpdateBtn.setMinHeight(0);
        otaUpdateBtn.setMinimumHeight(0);
        otaUpdateBtn.setMinWidth(0);
        otaUpdateBtn.setMinimumWidth(0);
        otaUpdateBtn.setBackground(roundedBox("#059669", "#34D399", 99));
        otaUpdateBtn.setVisibility(View.GONE);
        otaUpdateBtn.setOnClickListener(v -> startApkOtaInstall());
        LinearLayout.LayoutParams otaLp = new LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.WRAP_CONTENT, LinearLayout.LayoutParams.WRAP_CONTENT);
        otaLp.rightMargin = dp(6);
        titleRow.addView(otaUpdateBtn, otaLp);

        topBadgeView = new TextView(this);
        topBadgeView.setText("🟢 V5.7 全域守护");
        topBadgeView.setTextSize(TypedValue.COMPLEX_UNIT_SP, 11f);
        topBadgeView.setTypeface(Typeface.DEFAULT_BOLD);
        topBadgeView.setTextColor(Color.parseColor("#A7F3D0"));
        topBadgeView.setPadding(dp(9), dp(4), dp(9), dp(4));
        topBadgeView.setBackground(roundedBox("#064E3B", "#10B981", 99));
        titleRow.addView(topBadgeView);
        shell.addView(titleRow);

        // 2. Auto-Collapsed 1-Line Health Strip
        healthStripView = new TextView(this);
        healthStripView.setTextSize(TypedValue.COMPLEX_UNIT_SP, 11.5f);
        healthStripView.setTextColor(Color.parseColor("#D1FAE5"));
        healthStripView.setPadding(dp(11), dp(7), dp(11), dp(7));
        LinearLayout.LayoutParams hsLp = new LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT);
        hsLp.topMargin = dp(7);
        hsLp.bottomMargin = dp(8);
        healthStripView.setOnClickListener(v -> {
            switchMainTab(1);
            setToolboxExpanded(true);
        });
        shell.addView(healthStripView, hsLp);

        // 3. Pinned 3-Tab Segmented Navigation Bar
        LinearLayout mainTabs = new LinearLayout(this);
        mainTabs.setOrientation(LinearLayout.HORIZONTAL);
        mainTabs.setPadding(dp(3), dp(3), dp(3), dp(3));
        mainTabs.setBackground(roundedBox("#111827", "#1F2937", 12));

        mainTabRadarBtn = makeSegButton("🌐 出口雷达");
        mainTabLedgerBtn = makeSegButton("📊 流量与守护");
        mainTabNavBtn = makeSegButton("🔗 内网导航");

        mainTabRadarBtn.setOnClickListener(v -> switchMainTab(0));
        mainTabLedgerBtn.setOnClickListener(v -> switchMainTab(1));
        mainTabNavBtn.setOnClickListener(v -> switchMainTab(2));

        LinearLayout.LayoutParams mtLp1 = new LinearLayout.LayoutParams(0, dp(36), 1.0f);
        mtLp1.rightMargin = dp(3);
        LinearLayout.LayoutParams mtLp2 = new LinearLayout.LayoutParams(0, dp(36), 1.05f);
        mtLp2.rightMargin = dp(3);
        LinearLayout.LayoutParams mtLp3 = new LinearLayout.LayoutParams(0, dp(36), 1.0f);
        mainTabs.addView(mainTabRadarBtn, mtLp1);
        mainTabs.addView(mainTabLedgerBtn, mtLp2);
        mainTabs.addView(mainTabNavBtn, mtLp3);

        LinearLayout.LayoutParams barLp = new LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT);
        barLp.bottomMargin = dp(8);
        shell.addView(mainTabs, barLp);

        // 4. Content Viewport (FrameLayout holding 3 independent pages)
        FrameLayout viewport = new FrameLayout(this);
        pageRadar = buildRadarPage();
        pageLedger = buildLedgerAndGuardPage(oem);
        pageNav = buildVirtualNavPage();

        viewport.addView(pageRadar, new FrameLayout.LayoutParams(
                FrameLayout.LayoutParams.MATCH_PARENT, FrameLayout.LayoutParams.MATCH_PARENT));
        viewport.addView(pageLedger, new FrameLayout.LayoutParams(
                FrameLayout.LayoutParams.MATCH_PARENT, FrameLayout.LayoutParams.MATCH_PARENT));
        viewport.addView(pageNav, new FrameLayout.LayoutParams(
                FrameLayout.LayoutParams.MATCH_PARENT, FrameLayout.LayoutParams.MATCH_PARENT));

        shell.addView(viewport, new LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT, 0, 1.0f));

        setContentView(shell);
        switchMainTab(0);
        refreshHealthAndStatus();
        refreshNavList();
        if (uiHandler != null) {
            uiHandler.postDelayed(() -> checkReleaseBusOtaAsync(false), 3000L);
        }
    }

    private void checkReleaseBusOtaAsync(final boolean showToastWhenUpToDate) {
        if (otaBusy) return;
        otaBusy = true;
        new Thread(() -> {
            try {
                final ReleaseBusOta.UpdateInfo info = ReleaseBusOta.checkLatest(MainActivity.this);
                pendingOtaInfo = info;
                if (uiHandler != null) {
                    uiHandler.post(() -> {
                        otaBusy = false;
                        if (otaUpdateBtn != null) {
                            if (info.hasUpdate) {
                                otaUpdateBtn.setText("🔄 更新 v" + info.latestVersion);
                                otaUpdateBtn.setVisibility(View.VISIBLE);
                                if (showToastWhenUpToDate) {
                                    Toast.makeText(MainActivity.this, "发现新版 v" + info.latestVersion + "，点右上角绿色按钮一键覆盖更新", Toast.LENGTH_LONG).show();
                                }
                            } else {
                                otaUpdateBtn.setVisibility(View.GONE);
                                if (showToastWhenUpToDate) {
                                    Toast.makeText(MainActivity.this, "✅ 已是最新版 v" + info.currentVersion, Toast.LENGTH_SHORT).show();
                                }
                            }
                        }
                    });
                } else {
                    otaBusy = false;
                }
            } catch (final Throwable t) {
                if (uiHandler != null) {
                    uiHandler.post(() -> {
                        otaBusy = false;
                        if (showToastWhenUpToDate) {
                            Toast.makeText(MainActivity.this, "检查更新失败：" + t.getMessage(), Toast.LENGTH_SHORT).show();
                        }
                    });
                } else {
                    otaBusy = false;
                }
            }
        }, "nenexu-vpnguard-ota-check").start();
    }

    private void startApkOtaInstall() {
        final ReleaseBusOta.UpdateInfo info = pendingOtaInfo;
        if (info == null || !info.hasUpdate || otaBusy) return;
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O && !getPackageManager().canRequestPackageInstalls()) {
            Toast.makeText(this, "请先开启『允许安装未知应用』，返回后再点一次绿色更新按钮", Toast.LENGTH_LONG).show();
            try {
                Intent permIntent = new Intent(Settings.ACTION_MANAGE_UNKNOWN_APP_SOURCES,
                        Uri.parse("package:" + getPackageName()));
                startActivity(permIntent);
            } catch (Throwable ignored) {}
            return;
        }
        otaBusy = true;
        if (otaUpdateBtn != null) otaUpdateBtn.setText("⬇ 0%");
        new Thread(() -> {
            try {
                final java.io.File apk = ReleaseBusOta.downloadAndVerifyApk(MainActivity.this, info, pct -> {
                    if (uiHandler != null && otaUpdateBtn != null) {
                        uiHandler.post(() -> otaUpdateBtn.setText("⬇ " + pct + "%"));
                    }
                });
                if (uiHandler != null && otaUpdateBtn != null) {
                    uiHandler.post(() -> otaUpdateBtn.setText("⏳ 调起安装"));
                }
                ReleaseBusOta.installApkViaSession(MainActivity.this, apk);
                if (uiHandler != null) {
                    uiHandler.post(() -> {
                        otaBusy = false;
                        if (otaUpdateBtn != null) otaUpdateBtn.setText("🔄 更新 v" + info.latestVersion);
                    });
                } else {
                    otaBusy = false;
                }
            } catch (final Throwable t) {
                if (uiHandler != null) {
                    uiHandler.post(() -> {
                        otaBusy = false;
                        if (otaUpdateBtn != null) otaUpdateBtn.setText("🔄 更新 v" + info.latestVersion);
                        Toast.makeText(MainActivity.this, "下载或校验失败：" + t.getMessage(), Toast.LENGTH_LONG).show();
                    });
                } else {
                    otaBusy = false;
                }
            }
        }, "nenexu-vpnguard-ota-dl").start();
    }

    private Button makeSegButton(String text) {
        Button b = new Button(this);
        b.setText(text);
        b.setAllCaps(false);
        b.setTextSize(TypedValue.COMPLEX_UNIT_SP, 12.5f);
        b.setPadding(dp(4), 0, dp(4), 0);
        return b;
    }

    private View buildRadarPage() {
        ScrollView sv = new ScrollView(this);
        sv.setVerticalScrollBarEnabled(false);
        LinearLayout box = new LinearLayout(this);
        box.setOrientation(LinearLayout.VERTICAL);
        sv.addView(box);

        // Compact 200G & Today Savings Summary Pill (Tap -> Tab 1 Ledger)
        compactQuotaPill = new TextView(this);
        compactQuotaPill.setTextSize(TypedValue.COMPLEX_UNIT_SP, 12f);
        compactQuotaPill.setTextColor(Color.parseColor("#E0F2FE"));
        compactQuotaPill.setPadding(dp(12), dp(9), dp(12), dp(9));
        compactQuotaPill.setBackground(roundedBox("#13233A", "#0284C7", 12));
        compactQuotaPill.setText(GuardLedgerTracker.buildCompactQuotaBanner(this));
        compactQuotaPill.setOnClickListener(v -> switchMainTab(1));
        LinearLayout.LayoutParams cpLp = new LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT);
        cpLp.bottomMargin = dp(8);
        box.addView(compactQuotaPill, cpLp);

        // 5-Source High-Density Single-Screen Exit Radar Card
        LinearLayout radarCard = new LinearLayout(this);
        radarCard.setOrientation(LinearLayout.VERTICAL);
        radarCard.setPadding(dp(12), dp(11), dp(12), dp(11));
        radarCard.setBackground(roundedBox("#131E36", "#3B82F6", 14));

        ipRadarHeaderView = new TextView(this);
        ipRadarHeaderView.setText("🌐 五源分流出口实时雷达 (每30秒自检 · 点行复制 IP)");
        ipRadarHeaderView.setTextSize(TypedValue.COMPLEX_UNIT_SP, 12.5f);
        ipRadarHeaderView.setTypeface(Typeface.DEFAULT_BOLD);
        ipRadarHeaderView.setTextColor(Color.parseColor("#93C5FD"));
        radarCard.addView(ipRadarHeaderView);

        ipRadarRowsLayout = new LinearLayout(this);
        ipRadarRowsLayout.setOrientation(LinearLayout.VERTICAL);
        LinearLayout.LayoutParams rowsLp = new LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT);
        rowsLp.topMargin = dp(7);
        rowsLp.bottomMargin = dp(7);
        radarCard.addView(ipRadarRowsLayout, rowsLp);

        ipRadarRefreshBtn = new Button(this);
        ipRadarRefreshBtn.setText("⚡ 并发校对 5 大独立出口源 (双阶防抖探针)");
        ipRadarRefreshBtn.setAllCaps(false);
        ipRadarRefreshBtn.setTextSize(TypedValue.COMPLEX_UNIT_SP, 12.5f);
        ipRadarRefreshBtn.setTypeface(Typeface.DEFAULT_BOLD);
        ipRadarRefreshBtn.setTextColor(Color.WHITE);
        ipRadarRefreshBtn.setBackground(roundedBox("#1D4ED8", null, 10));
        ipRadarRefreshBtn.setPadding(dp(10), dp(7), dp(10), dp(7));
        ipRadarRefreshBtn.setOnClickListener(v -> refreshMultiSourceIpRadarAsync());
        radarCard.addView(ipRadarRefreshBtn, new LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT, dp(38)));

        LinearLayout.LayoutParams rcLp = new LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT);
        rcLp.bottomMargin = dp(8);
        box.addView(radarCard, rcLp);

        // Crisp V5.6.1 4-Lane Routing Architecture Reference Card
        TextView routeSummary = new TextView(this);
        routeSummary.setTextSize(TypedValue.COMPLEX_UNIT_SP, 11.5f);
        routeSummary.setTextColor(Color.parseColor("#CBD5E1"));
        routeSummary.setPadding(dp(12), dp(10), dp(12), dp(10));
        routeSummary.setBackground(roundedBox("#111827", "#1E293B", 12));
        routeSummary.setText("🧭 V5.7 全域差旅丝滑分流定式 (MTU 1360 · 零热重载死锁)\n"
                + "• 200G 静态住宅：仅 Claude / Meta Muse 独占 (合盖兜底)\n"
                + "• 9TB 美区主力：ChatGPT / Gemini / 90+ *.ai 零扣住宅\n"
                + "• 港银加密铁锁：币安/长桥/富途/港银全境锁香港家宽防冻结\n"
                + "• 差旅全境直通：相机图传/交易台免隧 + 高铁酒店认证秒弹 + 海外一键回国");
        box.addView(routeSummary);

        return sv;
    }

    private View buildLedgerAndGuardPage(final GuardLedgerTracker.OemProfile oem) {
        ScrollView sv = new ScrollView(this);
        LinearLayout box = new LinearLayout(this);
        box.setOrientation(LinearLayout.VERTICAL);
        sv.addView(box);

        SharedPreferences sp = getSharedPreferences(GuardLedgerTracker.PREFS, Context.MODE_PRIVATE);
        quotaCard = new TextView(this);
        quotaCard.setTextSize(TypedValue.COMPLEX_UNIT_SP, 13f);
        quotaCard.setTextColor(Color.WHITE);
        quotaCard.setPadding(dp(14), dp(12), dp(14), dp(12));
        quotaCard.setBackground(roundedBox("#17253B", "#38BDF8", 14));
        quotaCard.setText(sp.getString(GuardLedgerTracker.KEY_LAST_QUOTA, "📊 套餐流量面板\n正在读取实时剩余流量…"));
        LinearLayout.LayoutParams qLp = new LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT);
        qLp.bottomMargin = dp(8);
        box.addView(quotaCard, qLp);

        refreshQuotaBtn = new Button(this);
        refreshQuotaBtn.setText("🔄 立即刷新 200G 总池与 9090 实时三层账本");
        refreshQuotaBtn.setAllCaps(false);
        refreshQuotaBtn.setTextSize(TypedValue.COMPLEX_UNIT_SP, 13f);
        refreshQuotaBtn.setTypeface(Typeface.DEFAULT_BOLD);
        refreshQuotaBtn.setTextColor(Color.WHITE);
        refreshQuotaBtn.setBackground(roundedBox("#0284C7", null, 10));
        refreshQuotaBtn.setOnClickListener(v -> {
            fetchQuotaAsync();
            refreshAppLedgerAsync(true);
        });
        LinearLayout.LayoutParams rbLp = new LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT, dp(40));
        rbLp.bottomMargin = dp(8);
        box.addView(refreshQuotaBtn, rbLp);

        appLedgerCard = new TextView(this);
        appLedgerCard.setTextSize(TypedValue.COMPLEX_UNIT_SP, 12f);
        appLedgerCard.setTextColor(Color.parseColor("#E2E8F0"));
        appLedgerCard.setPadding(dp(14), dp(12), dp(14), dp(12));
        appLedgerCard.setBackground(roundedBox("#0F2439", "#10B981", 14));
        appLedgerCard.setText("⚡ 正在读取 Clash Meta (127.0.0.1:9090) 三层精确账本…");
        LinearLayout.LayoutParams alLp = new LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT);
        alLp.bottomMargin = dp(10);
        box.addView(appLedgerCard, alLp);

        // Collapsible OEM & Permission Guard Toolbox (Auto-collapsed when green!)
        toggleToolboxBtn = new Button(this);
        toggleToolboxBtn.setAllCaps(false);
        toggleToolboxBtn.setTextSize(TypedValue.COMPLEX_UNIT_SP, 12.5f);
        toggleToolboxBtn.setTypeface(Typeface.DEFAULT_BOLD);
        toggleToolboxBtn.setTextColor(Color.parseColor("#FDE68A"));
        toggleToolboxBtn.setBackground(roundedBox("#1E293B", "#475569", 10));
        toggleToolboxBtn.setOnClickListener(v -> setToolboxExpanded(!toolboxExpanded));
        LinearLayout.LayoutParams tbBtnLp = new LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT, dp(38));
        tbBtnLp.bottomMargin = dp(8);
        box.addView(toggleToolboxBtn, tbBtnLp);

        toolboxContainer = new LinearLayout(this);
        toolboxContainer.setOrientation(LinearLayout.VERTICAL);

        statusDetailCard = new TextView(this);
        statusDetailCard.setTextSize(TypedValue.COMPLEX_UNIT_SP, 12f);
        statusDetailCard.setTextColor(Color.WHITE);
        statusDetailCard.setPadding(dp(13), dp(11), dp(13), dp(11));
        LinearLayout.LayoutParams sdLp = new LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT);
        sdLp.bottomMargin = dp(8);
        toolboxContainer.addView(statusDetailCard, sdLp);

        oemGuideCard = new TextView(this);
        oemGuideCard.setTextSize(TypedValue.COMPLEX_UNIT_SP, 11.5f);
        oemGuideCard.setTextColor(Color.parseColor("#FEF3C7"));
        oemGuideCard.setPadding(dp(13), dp(11), dp(13), dp(11));
        oemGuideCard.setBackground(roundedBox("#1E293B", "#F59E0B", 12));
        oemGuideCard.setText(oem.stepGuide);
        LinearLayout.LayoutParams ogLp = new LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT);
        ogLp.bottomMargin = dp(8);
        toolboxContainer.addView(oemGuideCard, ogLp);

        addActionButton(toolboxContainer, oem.buttonLabel, "#FBBF24", "#0F172A",
                v -> openOemStartupSettings(oem));
        addActionButton(toolboxContainer, "⚡ 打开 Clash Meta 详情 (设电池无限制)", "#1E293B", "#E2E8F0",
                v -> {
                    try {
                        startActivity(new Intent(Settings.ACTION_APPLICATION_DETAILS_SETTINGS,
                                Uri.parse("package:" + GuardLedgerTracker.CLASH_PKG)));
                    } catch (Throwable ignored) {
                        Toast.makeText(this, "未检测到 Clash Meta", Toast.LENGTH_SHORT).show();
                    }
                });
        addActionButton(toolboxContainer, "🔔 演习测试：触发 VPN 断线防误触红盾", "#2563EB", "#FFFFFF",
                v -> {
                    if (!Settings.canDrawOverlays(this)) {
                        startActivity(new Intent(Settings.ACTION_MANAGE_OVERLAY_PERMISSION,
                                Uri.parse("package:" + getPackageName())));
                        return;
                    }
                    Intent t = new Intent(this, VpnGuardService.class);
                    t.setAction(VpnGuardService.ACTION_TEST_SHIELD);
                    startService(t);
                });
        addActionButton(toolboxContainer, "⏸️ 出勤排障：临时暂停红盾 3 分钟 (供特殊酒店/航班认证)", "#0F766E", "#FFFFFF",
                v -> {
                    Intent p = new Intent(this, VpnGuardService.class);
                    p.setAction(VpnGuardService.ACTION_PAUSE_3MIN);
                    startService(p);
                    Toast.makeText(this, "⏸️ 已临时暂停防误触红盾 3 分钟（期满自动恢复保护）", Toast.LENGTH_LONG).show();
                });
        addActionButton(toolboxContainer, "🔒 检查系统级常驻绑定 (防后台回收)", "#1E293B", "#E2E8F0",
                v -> {
                    try {
                        startActivity(new Intent("android.settings.ACTION_NOTIFICATION_LISTENER_SETTINGS"));
                    } catch (Throwable ignored) {}
                });
        addActionButton(toolboxContainer, "⚙️ 检查悬浮窗全屏护盾权限", "#1E293B", "#E2E8F0",
                v -> startActivity(new Intent(Settings.ACTION_MANAGE_OVERLAY_PERMISSION,
                        Uri.parse("package:" + getPackageName()))));

        box.addView(toolboxContainer);
        setToolboxExpanded(false);
        return sv;
    }

    private void addActionButton(LinearLayout parent, String label, String bgHex, String fgHex, View.OnClickListener listener) {
        Button b = new Button(this);
        b.setText(label);
        b.setAllCaps(false);
        b.setTextSize(TypedValue.COMPLEX_UNIT_SP, 12.5f);
        b.setTypeface(Typeface.DEFAULT_BOLD);
        b.setTextColor(Color.parseColor(fgHex));
        b.setBackground(roundedBox(bgHex, "#334155", 10));
        b.setOnClickListener(listener);
        LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT, dp(39));
        lp.bottomMargin = dp(7);
        parent.addView(b, lp);
    }

    private View buildVirtualNavPage() {
        LinearLayout box = new LinearLayout(this);
        box.setOrientation(LinearLayout.VERTICAL);

        navSummaryView = new TextView(this);
        navSummaryView.setTextSize(TypedValue.COMPLEX_UNIT_SP, 11f);
        navSummaryView.setTextColor(Color.parseColor("#94A3B8"));
        LinearLayout.LayoutParams nsLp = new LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT);
        nsLp.bottomMargin = dp(6);
        box.addView(navSummaryView, nsLp);

        // Search Row with Instant Filter + Clear Button
        LinearLayout searchRow = new LinearLayout(this);
        searchRow.setOrientation(LinearLayout.HORIZONTAL);
        searchRow.setGravity(Gravity.CENTER_VERTICAL);
        searchRow.setPadding(dp(10), dp(2), dp(6), dp(2));
        searchRow.setBackground(roundedBox("#131E33", "#334155", 10));

        navSearchInput = new EditText(this);
        navSearchInput.setHint("🔍 搜索应用、端口 (如 9093 / 8096) 或节点…");
        navSearchInput.setHintTextColor(Color.parseColor("#64748B"));
        navSearchInput.setTextColor(Color.WHITE);
        navSearchInput.setTextSize(TypedValue.COMPLEX_UNIT_SP, 12.5f);
        navSearchInput.setSingleLine(true);
        navSearchInput.setBackground(null);
        navSearchInput.setPadding(dp(2), dp(6), dp(6), dp(6));
        navSearchInput.addTextChangedListener(new TextWatcher() {
            @Override
            public void beforeTextChanged(CharSequence s, int start, int count, int after) {}

            @Override
            public void onTextChanged(CharSequence s, int start, int before, int count) {
                refreshNavList();
            }

            @Override
            public void afterTextChanged(Editable s) {}
        });
        searchRow.addView(navSearchInput, new LinearLayout.LayoutParams(
                0, LinearLayout.LayoutParams.WRAP_CONTENT, 1.0f));

        TextView clearBtn = new TextView(this);
        clearBtn.setText("✕");
        clearBtn.setTextSize(TypedValue.COMPLEX_UNIT_SP, 13f);
        clearBtn.setTextColor(Color.parseColor("#94A3B8"));
        clearBtn.setPadding(dp(8), dp(4), dp(8), dp(4));
        clearBtn.setOnClickListener(v -> {
            navSearchInput.setText("");
            hideKeyboard(navSearchInput);
        });
        searchRow.addView(clearBtn);

        LinearLayout.LayoutParams srLp = new LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT);
        srLp.bottomMargin = dp(7);
        box.addView(searchRow, srLp);

        // 3 Sub-Filter Chips
        LinearLayout subRow = new LinearLayout(this);
        subRow.setOrientation(LinearLayout.HORIZONTAL);
        navSubCoreBtn = makeSegButton("⭐ 常用");
        navSubAllBtn = makeSegButton("🖥️ 全部应用");
        navSubDevBtn = makeSegButton("📡 设备与网卡");

        navSubCoreBtn.setOnClickListener(v -> { currentNavSubTab = 0; refreshNavList(); });
        navSubAllBtn.setOnClickListener(v -> { currentNavSubTab = 1; refreshNavList(); });
        navSubDevBtn.setOnClickListener(v -> { currentNavSubTab = 2; refreshNavList(); });

        LinearLayout.LayoutParams s1 = new LinearLayout.LayoutParams(0, dp(32), 0.95f);
        s1.rightMargin = dp(5);
        LinearLayout.LayoutParams s2 = new LinearLayout.LayoutParams(0, dp(32), 1.05f);
        s2.rightMargin = dp(5);
        LinearLayout.LayoutParams s3 = new LinearLayout.LayoutParams(0, dp(32), 1.05f);
        subRow.addView(navSubCoreBtn, s1);
        subRow.addView(navSubAllBtn, s2);
        subRow.addView(navSubDevBtn, s3);

        LinearLayout.LayoutParams subLp = new LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT);
        subLp.bottomMargin = dp(6);
        box.addView(subRow, subLp);

        // Virtualized ListView (ViewHolder recycled, zero OOM even at 500+ items!)
        FrameLayout listFrame = new FrameLayout(this);
        navListView = new ListView(this);
        navListView.setDivider(null);
        navListView.setDividerHeight(0);
        navAdapter = new TailnetDirectoryHelper.NavListAdapter(this, this::copyToClipboard);
        navListView.setAdapter(navAdapter);

        navEmptyView = new TextView(this);
        navEmptyView.setText("未找到匹配项，点下方『🔄 同步中轴』拉取最新内网目录");
        navEmptyView.setTextSize(TypedValue.COMPLEX_UNIT_SP, 12.5f);
        navEmptyView.setTextColor(Color.parseColor("#94A3B8"));
        navEmptyView.setGravity(Gravity.CENTER);
        navEmptyView.setPadding(dp(16), dp(24), dp(16), dp(24));
        navListView.setEmptyView(navEmptyView);

        listFrame.addView(navListView, new FrameLayout.LayoutParams(
                FrameLayout.LayoutParams.MATCH_PARENT, FrameLayout.LayoutParams.MATCH_PARENT));
        listFrame.addView(navEmptyView, new FrameLayout.LayoutParams(
                FrameLayout.LayoutParams.MATCH_PARENT, FrameLayout.LayoutParams.MATCH_PARENT));

        box.addView(listFrame, new LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT, 0, 1.0f));

        // Pinned Compact Bottom Action Bar
        LinearLayout bottomRow = new LinearLayout(this);
        bottomRow.setOrientation(LinearLayout.HORIZONTAL);
        LinearLayout.LayoutParams brLp = new LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT);
        brLp.topMargin = dp(6);

        Button syncBtn = makeSegButton("🔄 同步中轴");
        syncBtn.setTextColor(Color.WHITE);
        syncBtn.setTypeface(Typeface.DEFAULT_BOLD);
        syncBtn.setBackground(roundedBox("#0284C7", null, 9));
        syncBtn.setOnClickListener(v -> syncLiveTailnetAppsFromNavAsync(false));

        Button pasteBtn = makeSegButton("📋 粘贴导入");
        pasteBtn.setTextColor(Color.WHITE);
        pasteBtn.setBackground(roundedBox("#6D28D9", null, 9));
        pasteBtn.setOnClickListener(v -> importTailnetFromClipboard());

        Button editBtn = makeSegButton("✏️ 编辑设备");
        editBtn.setTextColor(Color.parseColor("#E2E8F0"));
        editBtn.setBackground(roundedBox("#334155", null, 9));
        editBtn.setOnClickListener(v -> showEditTailnetDialog());

        LinearLayout.LayoutParams b1 = new LinearLayout.LayoutParams(0, dp(35), 1.05f);
        b1.rightMargin = dp(5);
        LinearLayout.LayoutParams b2 = new LinearLayout.LayoutParams(0, dp(35), 0.98f);
        b2.rightMargin = dp(5);
        LinearLayout.LayoutParams b3 = new LinearLayout.LayoutParams(0, dp(35), 0.98f);
        bottomRow.addView(syncBtn, b1);
        bottomRow.addView(pasteBtn, b2);
        bottomRow.addView(editBtn, b3);
        box.addView(bottomRow, brLp);

        return box;
    }

    private void switchMainTab(int idx) {
        currentMainTab = idx;
        if (pageRadar != null) pageRadar.setVisibility(idx == 0 ? View.VISIBLE : View.GONE);
        if (pageLedger != null) pageLedger.setVisibility(idx == 1 ? View.VISIBLE : View.GONE);
        if (pageNav != null) pageNav.setVisibility(idx == 2 ? View.VISIBLE : View.GONE);

        styleMainTabBtn(mainTabRadarBtn, idx == 0);
        styleMainTabBtn(mainTabLedgerBtn, idx == 1);
        styleMainTabBtn(mainTabNavBtn, idx == 2);

        if (idx != 2 && navSearchInput != null) {
            hideKeyboard(navSearchInput);
        } else if (idx == 2) {
            refreshNavList();
        }
    }

    private void styleMainTabBtn(Button btn, boolean active) {
        if (btn == null) return;
        if (active) {
            btn.setBackground(roundedBox("#2563EB", "#60A5FA", 9));
            btn.setTextColor(Color.WHITE);
            btn.setTypeface(Typeface.DEFAULT_BOLD);
        } else {
            btn.setBackground(roundedBox("#111827", null, 9));
            btn.setTextColor(Color.parseColor("#94A3B8"));
            btn.setTypeface(Typeface.DEFAULT);
        }
    }

    private void styleSubFilterBtn(Button btn, boolean active) {
        if (btn == null) return;
        if (active) {
            btn.setBackground(roundedBox("#6D28D9", "#A78BFA", 8));
            btn.setTextColor(Color.WHITE);
            btn.setTypeface(Typeface.DEFAULT_BOLD);
        } else {
            btn.setBackground(roundedBox("#131E33", "#334155", 8));
            btn.setTextColor(Color.parseColor("#94A3B8"));
            btn.setTypeface(Typeface.DEFAULT);
        }
    }

    private void setToolboxExpanded(boolean expanded) {
        toolboxExpanded = expanded;
        if (toolboxContainer != null) {
            toolboxContainer.setVisibility(expanded ? View.VISIBLE : View.GONE);
        }
        if (toggleToolboxBtn != null) {
            toggleToolboxBtn.setText(expanded
                    ? "🛡️ 收起机型保活与防误触红盾工具箱 ▴"
                    : "🛡️ 展开机型保活、悬浮窗权限与红盾演习工具箱 ▾");
        }
    }

    private void hideKeyboard(View v) {
        try {
            InputMethodManager imm = (InputMethodManager) getSystemService(Context.INPUT_METHOD_SERVICE);
            if (imm != null) imm.hideSoftInputFromWindow(v.getWindowToken(), 0);
        } catch (Throwable ignored) {}
    }

    private void refreshNavList() {
        if (navAdapter == null) return;
        int[] counts = new int[5];
        String q = navSearchInput != null && navSearchInput.getText() != null
                ? navSearchInput.getText().toString() : "";
        List<TailnetDirectoryHelper.NavRowItem> rows =
                TailnetDirectoryHelper.buildFilteredRows(this, currentNavSubTab, q, counts);
        navAdapter.submitList(rows);

        if (navSubCoreBtn != null) navSubCoreBtn.setText("⭐ 常用 (" + counts[0] + ")");
        if (navSubAllBtn != null) navSubAllBtn.setText("🖥️ 应用 (" + counts[1] + ")");
        if (navSubDevBtn != null) navSubDevBtn.setText("📡 设备/网卡 (" + counts[2] + ")");

        boolean searching = !q.trim().isEmpty();
        styleSubFilterBtn(navSubCoreBtn, !searching && currentNavSubTab == 0);
        styleSubFilterBtn(navSubAllBtn, !searching && currentNavSubTab == 1);
        styleSubFilterBtn(navSubDevBtn, !searching && currentNavSubTab == 2);

        SharedPreferences sp = getSharedPreferences(GuardLedgerTracker.PREFS, Context.MODE_PRIVATE);
        String syncTime = sp.getString(TailnetDirectoryHelper.KEY_LIVE_NAV_SYNC_TIME, "");
        if (navSummaryView != null) {
            navSummaryView.setText("免开独立客户端 · 共收录 " + counts[3] + " 个内网应用 + " + counts[4] + " 台组网节点"
                    + (syncTime.isEmpty() ? "" : (" · 中轴同步 " + syncTime))
                    + (searching ? (" · 命中 " + rows.size() + " 项") : ""));
        }
        if (mainTabNavBtn != null) {
            mainTabNavBtn.setText("🔗 内网 (" + counts[3] + ")");
        }
    }

    private void refreshMultiSourceIpRadarAsync() {
        if (ipRadarRunning) return;
        ipRadarRunning = true;
        if (ipRadarRefreshBtn != null) {
            ipRadarRefreshBtn.setEnabled(false);
            ipRadarRefreshBtn.setText("⏳ 正在并发校对 5 大出口源 (含双阶自愈重试)…");
        }

        new Thread(() -> {
            final GuardLedgerTracker.ProbeItem[] all = GuardLedgerTracker.runFiveSourceProbesBlocking();
            final boolean dnsAnomaly = all[3].ok && !all[2].ok && !all[0].ok;
            int okCount = 0;
            for (GuardLedgerTracker.ProbeItem p : all) {
                if (p.ok) okCount++;
            }
            final int passCount = okCount;
            final String hdrText = "🌐 五源出口雷达 (" + passCount + "/5 连通 · "
                    + GuardLedgerTracker.nowClockStr()
                    + (dnsAnomaly ? " · ⚠️疑似DNS异常" : " · ✅DNS正常") + ")";

            if (uiHandler == null) {
                ipRadarRunning = false;
                return;
            }
            uiHandler.post(() -> {
                ipRadarRunning = false;
                if (isFinishing() || isDestroyed()) return;
                if (ipRadarHeaderView != null) {
                    ipRadarHeaderView.setText(hdrText);
                    ipRadarHeaderView.setTextColor(Color.parseColor(dnsAnomaly ? "#FCA5A5" : "#93C5FD"));
                }
                if (ipRadarRefreshBtn != null) {
                    ipRadarRefreshBtn.setEnabled(true);
                    ipRadarRefreshBtn.setText("⚡ 并发校对 5 大独立出口源 (双阶防抖探针)");
                }
                if (ipRadarRowsLayout != null) {
                    ipRadarRowsLayout.removeAllViews();
                    for (final GuardLedgerTracker.ProbeItem item : all) {
                        ipRadarRowsLayout.addView(buildCompactProbeRow(item));
                    }
                }
            });
        }).start();
    }

    private View buildCompactProbeRow(final GuardLedgerTracker.ProbeItem item) {
        LinearLayout row = new LinearLayout(this);
        row.setOrientation(LinearLayout.HORIZONTAL);
        row.setGravity(Gravity.CENTER_VERTICAL);
        row.setPadding(dp(10), dp(7), dp(10), dp(7));
        row.setBackground(roundedBox("#0B1324", item.ok ? "#1E3A5F" : "#7F1D1D", 9));

        LinearLayout leftCol = new LinearLayout(this);
        leftCol.setOrientation(LinearLayout.VERTICAL);
        LinearLayout.LayoutParams lLp = new LinearLayout.LayoutParams(
                0, LinearLayout.LayoutParams.WRAP_CONTENT, 0.92f);

        TextView tvTitle = new TextView(this);
        tvTitle.setText(item.title);
        tvTitle.setTextSize(TypedValue.COMPLEX_UNIT_SP, 12f);
        tvTitle.setTypeface(Typeface.DEFAULT_BOLD);
        tvTitle.setTextColor(Color.parseColor("#E2E8F0"));
        tvTitle.setSingleLine(true);
        leftCol.addView(tvTitle);

        TextView tvLane = new TextView(this);
        tvLane.setText(item.laneTag);
        tvLane.setTextSize(TypedValue.COMPLEX_UNIT_SP, 10f);
        tvLane.setTextColor(Color.parseColor("#94A3B8"));
        tvLane.setSingleLine(true);
        leftCol.addView(tvLane);
        row.addView(leftCol, lLp);

        TextView tvVal = new TextView(this);
        tvVal.setText((item.ok ? "🟢 " : "🔴 ") + item.badge);
        tvVal.setTextSize(TypedValue.COMPLEX_UNIT_SP, 11.5f);
        tvVal.setTypeface(Typeface.MONOSPACE, Typeface.BOLD);
        tvVal.setGravity(Gravity.END);
        tvVal.setSingleLine(true);
        tvVal.setTextColor(Color.parseColor(item.ok ? "#38BDF8" : "#F87171"));
        row.addView(tvVal, new LinearLayout.LayoutParams(
                0, LinearLayout.LayoutParams.WRAP_CONTENT, 1.38f));

        row.setOnClickListener(v -> copyToClipboard(item.title, item.ip));

        LinearLayout wrap = new LinearLayout(this);
        wrap.setOrientation(LinearLayout.VERTICAL);
        LinearLayout.LayoutParams rLp = new LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT);
        rLp.bottomMargin = dp(5);
        wrap.addView(row, rLp);
        return wrap;
    }

    private void refreshAppLedgerAsync(final boolean force) {
        final Context appCtx = getApplicationContext();
        new Thread(() -> {
            GuardLedgerTracker.pollClashLiveTraffic(appCtx, force);
            final String ledgerTxt = GuardLedgerTracker.buildLedgerReportText(appCtx);
            final String compactTxt = GuardLedgerTracker.buildCompactQuotaBanner(appCtx);
            if (uiHandler != null) {
                uiHandler.post(() -> {
                    if (isFinishing() || isDestroyed()) return;
                    if (appLedgerCard != null) appLedgerCard.setText(ledgerTxt);
                    if (compactQuotaPill != null) compactQuotaPill.setText(compactTxt);
                });
            }
        }).start();
    }

    private void fetchQuotaAsync() {
        final Context appCtx = getApplicationContext();
        if (refreshQuotaBtn != null) {
            refreshQuotaBtn.setEnabled(false);
            refreshQuotaBtn.setText("⏳ 正在同步 200G 总池余量…");
        }
        new Thread(() -> {
            final String summary = GuardLedgerTracker.fetchQuotaBlocking(appCtx);
            final String compact = GuardLedgerTracker.buildCompactQuotaBanner(appCtx);
            if (uiHandler != null) {
                uiHandler.post(() -> {
                    if (isFinishing() || isDestroyed()) return;
                    if (quotaCard != null) quotaCard.setText(summary);
                    if (compactQuotaPill != null) compactQuotaPill.setText(compact);
                    if (refreshQuotaBtn != null) {
                        refreshQuotaBtn.setEnabled(true);
                        refreshQuotaBtn.setText("🔄 立即刷新 200G 总池与 9090 实时三层账本");
                    }
                    refreshAppLedgerAsync(true);
                });
            }
        }).start();
    }

    private void syncLiveTailnetAppsFromNavAsync(final boolean silent) {
        if (navSyncRunning) return;
        navSyncRunning = true;
        final Context appCtx = getApplicationContext();
        new Thread(() -> {
            final int count = TailnetDirectoryHelper.syncLiveNavBlocking(appCtx);
            if (uiHandler != null) {
                uiHandler.post(() -> {
                    navSyncRunning = false;
                    if (isFinishing() || isDestroyed()) return;
                    if (count > 0) {
                        refreshNavList();
                        if (!silent) {
                            Toast.makeText(MainActivity.this, "✅ 已从中轴同步 " + count + " 个内网应用！", Toast.LENGTH_SHORT).show();
                        }
                    } else if (!silent) {
                        Toast.makeText(MainActivity.this, "暂未连上内网中轴 (nas:8096)，请确认 Clash Meta 已开启", Toast.LENGTH_SHORT).show();
                    }
                });
            } else {
                navSyncRunning = false;
            }
        }).start();
    }

    private void refreshHealthAndStatus() {
        boolean overlayOk = Settings.canDrawOverlays(this);
        boolean vpnOk = VpnGuardService.isVpnOnline;
        boolean nlsOk = KeepAliveNotificationService.isEnabled(this);
        PowerManager pm = (PowerManager) getSystemService(Context.POWER_SERVICE);
        boolean battOk = pm != null && pm.isIgnoringBatteryOptimizations(getPackageName());
        GuardLedgerTracker.OemProfile oem = GuardLedgerTracker.detectOemProfile(this);

        String hygieneWarn = GuardLedgerTracker.detectSystemTunnelHygieneWarning(this);
        boolean hasHygieneWarn = !hygieneWarn.isEmpty();

        if (vpnOk && overlayOk) {
            if (topBadgeView != null) {
                topBadgeView.setText(hasHygieneWarn ? "🟡 待关附加代理" : "🟢 V5.7 全域守护");
                topBadgeView.setTextColor(Color.parseColor(hasHygieneWarn ? "#FEF08A" : "#A7F3D0"));
                topBadgeView.setBackground(roundedBox(hasHygieneWarn ? "#713F12" : "#064E3B",
                        hasHygieneWarn ? "#EAB308" : "#10B981", 99));
            }
            if (healthStripView != null) {
                if (hasHygieneWarn) {
                    healthStripView.setText(hygieneWarn);
                    healthStripView.setTextColor(Color.parseColor("#FEF9C3"));
                    healthStripView.setBackground(roundedBox("#713F12", "#EAB308", 10));
                } else {
                    healthStripView.setText("✅ 隧道与防误触红盾就绪 · 纯净无双重代理 · 活跃 "
                            + GuardLedgerTracker.activeConnCount + " 连接 · 工具箱 ▸");
                    healthStripView.setTextColor(Color.parseColor("#D1FAE5"));
                    healthStripView.setBackground(roundedBox("#064E3B", "#059669", 10));
                }
            }
            if (statusDetailCard != null) {
                statusDetailCard.setBackground(roundedBox("#065F46", "#10B981", 12));
                statusDetailCard.setText("✅ V5.7 全域差旅架构 + 9090 叶子级三层记账生效中\n"
                        + "• 识别机型：" + oem.brandTitle + "\n"
                        + "• 住宅铁锁仓：Claude / Meta Muse 独占美国静态住宅\n"
                        + "• 美区主力仓：ChatGPT / Gemini / 90+ *.ai 走 9TB 桥 (60s 主动自愈)\n"
                        + "• 港银加密仓：币安 / 长桥 / 富途 / 港银全境锁香港家宽防冻结\n"
                        + "• 常驻保护：" + (nlsOk ? "已绑定 system_server" : "前台服务守护")
                        + (battOk ? " + 电池白名单" : "")
                        + (hasHygieneWarn ? ("\n" + hygieneWarn) : ""));
            }
        } else {
            if (topBadgeView != null) {
                topBadgeView.setText("🔴 待开启守护");
                topBadgeView.setTextColor(Color.parseColor("#FECACA"));
                topBadgeView.setBackground(roundedBox("#7F1D1D", "#EF4444", 99));
            }
            if (healthStripView != null) {
                healthStripView.setText("⚠️ " + (!vpnOk ? "VPN 未连接 (请开 Clash Meta)" : "悬浮窗红盾未授权")
                        + " · 点此立即修复 ▸");
                healthStripView.setTextColor(Color.parseColor("#FEE2E2"));
                healthStripView.setBackground(roundedBox("#7F1D1D", "#EF4444", 10));
            }
            if (statusDetailCard != null) {
                statusDetailCard.setBackground(roundedBox("#991B1B", "#EF4444", 12));
                statusDetailCard.setText("⚠️ 待完善项 (" + oem.brandTitle + ")：\n"
                        + "• VPN 隧道：" + (vpnOk ? "在线" : "未连接 (请开启 Clash Meta)")
                        + "\n• 全屏红盾权限：" + (overlayOk ? "已开启" : "未开启 (请点下方按钮授权)")
                        + "\n• 系统常驻绑定：" + (nlsOk ? "已开启" : "建议开启防后台清理"));
            }
            if (!toolboxExpanded) {
                setToolboxExpanded(true);
            }
        }
    }

    private void openOemStartupSettings(GuardLedgerTracker.OemProfile oem) {
        PowerManager pm = (PowerManager) getSystemService(Context.POWER_SERVICE);
        if (pm != null && !pm.isIgnoringBatteryOptimizations(getPackageName())) {
            try {
                startActivity(new Intent(Settings.ACTION_REQUEST_IGNORE_BATTERY_OPTIMIZATIONS,
                        Uri.parse("package:" + getPackageName())));
            } catch (Throwable ignored) {}
        }
        for (Intent it : oem.intents) {
            try {
                it.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
                startActivity(it);
                Toast.makeText(this, "已打开 " + oem.brandTitle + " 设置页", Toast.LENGTH_LONG).show();
                return;
            } catch (Throwable ignored) {}
        }
        try {
            startActivity(new Intent(Settings.ACTION_APPLICATION_DETAILS_SETTINGS,
                    Uri.parse("package:" + getPackageName())));
        } catch (Throwable ignored) {}
    }

    private void copyToClipboard(String label, String val) {
        if (val == null || val.isEmpty() || val.startsWith("超时") || val.startsWith("检测中")) {
            return;
        }
        ClipboardManager cm = (ClipboardManager) getSystemService(Context.CLIPBOARD_SERVICE);
        if (cm != null) {
            cm.setPrimaryClip(ClipData.newPlainText(label, val));
            Toast.makeText(this, "✅ 已复制 " + label + "：" + val, Toast.LENGTH_SHORT).show();
        }
    }

    private void importTailnetFromClipboard() {
        ClipboardManager cm = (ClipboardManager) getSystemService(Context.CLIPBOARD_SERVICE);
        if (cm == null || !cm.hasPrimaryClip() || cm.getPrimaryClip() == null
                || cm.getPrimaryClip().getItemCount() == 0) {
            Toast.makeText(this, "剪贴板为空，请先复制设备列表", Toast.LENGTH_SHORT).show();
            return;
        }
        CharSequence cs = cm.getPrimaryClip().getItemAt(0).coerceToText(this);
        String parsed = TailnetDirectoryHelper.parseAnyTailnetInput(cs == null ? "" : cs.toString());
        if (parsed.isEmpty()) {
            Toast.makeText(this, "未识别到『设备名=内网IP』格式内容", Toast.LENGTH_LONG).show();
            return;
        }
        getSharedPreferences(GuardLedgerTracker.PREFS, Context.MODE_PRIVATE)
                .edit().putString(TailnetDirectoryHelper.KEY_TAILNET_TEXT, parsed).apply();
        refreshNavList();
        Toast.makeText(this, "✅ 已导入组网设备速查表！", Toast.LENGTH_SHORT).show();
    }

    private void showEditTailnetDialog() {
        final SharedPreferences sp = getSharedPreferences(GuardLedgerTracker.PREFS, Context.MODE_PRIVATE);
        final EditText et = new EditText(this);
        et.setHint("每行一台设备，格式：\n家里NAS=内网IP\n主力工作站=内网IP");
        et.setText(sp.getString(TailnetDirectoryHelper.KEY_TAILNET_TEXT, ""));
        et.setMinLines(6);
        et.setTextColor(Color.WHITE);
        et.setHintTextColor(Color.GRAY);
        et.setPadding(dp(14), dp(12), dp(14), dp(12));

        new AlertDialog.Builder(this, android.R.style.Theme_DeviceDefault_Dialog_Alert)
                .setTitle("编辑自定义组网设备表")
                .setView(et)
                .setPositiveButton("保存", (d, w) -> {
                    String parsed = TailnetDirectoryHelper.parseAnyTailnetInput(et.getText().toString());
                    sp.edit().putString(TailnetDirectoryHelper.KEY_TAILNET_TEXT, parsed).apply();
                    refreshNavList();
                    Toast.makeText(MainActivity.this, "✅ 已保存设备速查表", Toast.LENGTH_SHORT).show();
                })
                .setNegativeButton("取消", null)
                .show();
    }

    @Override
    protected void onNewIntent(Intent intent) {
        super.onNewIntent(intent);
        setIntent(intent);
        handleProvisionIntent(intent);
    }

    private void handleProvisionIntent(Intent intent) {
        if (intent == null) return;
        SharedPreferences.Editor ed = getSharedPreferences(GuardLedgerTracker.PREFS, Context.MODE_PRIVATE).edit();
        boolean changed = false;
        String subUrl = intent.getStringExtra("quota_sub_url");
        if (subUrl != null && subUrl.startsWith("https://")) {
            ed.putString(GuardLedgerTracker.KEY_SUB_URL, subUrl.trim());
            changed = true;
        }
        String tailnetB64 = intent.getStringExtra("tailnet_b64");
        if (tailnetB64 != null && !tailnetB64.isEmpty()) {
            try {
                String decoded = new String(Base64.decode(tailnetB64, Base64.DEFAULT), StandardCharsets.UTF_8);
                String normalized = TailnetDirectoryHelper.parseAnyTailnetInput(decoded);
                if (!normalized.isEmpty()) {
                    ed.putString(TailnetDirectoryHelper.KEY_TAILNET_TEXT, normalized);
                    changed = true;
                }
            } catch (Throwable ignored) {}
        }
        if (changed) {
            ed.apply();
            refreshNavList();
        }
    }

    @Override
    protected void onResume() {
        super.onResume();
        refreshHealthAndStatus();
        fetchQuotaAsync();
        syncLiveTailnetAppsFromNavAsync(true);
        if (uiHandler != null) {
            uiHandler.removeCallbacks(liveLedgerTick);
            uiHandler.post(liveLedgerTick);
            uiHandler.removeCallbacks(ipRadarTick);
            uiHandler.post(ipRadarTick);
        }
    }

    @Override
    protected void onPause() {
        super.onPause();
        if (uiHandler != null) {
            uiHandler.removeCallbacks(liveLedgerTick);
            uiHandler.removeCallbacks(ipRadarTick);
        }
    }

    @Override
    protected void onDestroy() {
        if (uiHandler != null) {
            uiHandler.removeCallbacksAndMessages(null);
        }
        super.onDestroy();
    }
}
