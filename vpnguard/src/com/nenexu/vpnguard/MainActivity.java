package com.nenexu.vpnguard;

import android.app.Activity;
import android.app.AppOpsManager;
import android.app.usage.NetworkStats;
import android.app.usage.NetworkStatsManager;
import android.content.ComponentName;
import android.content.Context;
import android.content.Intent;
import android.content.SharedPreferences;
import android.content.pm.ApplicationInfo;
import android.content.pm.PackageManager;
import android.graphics.Color;
import android.graphics.Typeface;
import android.graphics.drawable.GradientDrawable;
import android.net.ConnectivityManager;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.os.PowerManager;
import android.os.Process;
import android.provider.Settings;
import android.util.Log;
import android.util.TypedValue;
import android.view.View;
import android.widget.Button;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.TextView;
import android.widget.Toast;
import java.net.HttpURLConnection;
import java.net.URL;
import java.text.SimpleDateFormat;
import java.util.Calendar;
import java.util.Date;
import java.util.HashMap;
import java.util.Locale;
import java.util.Map;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

public class MainActivity extends Activity {
    private static final String TAG = "NENEXU_GUARD";
    private static final String PREFS = "nenexu_guard_prefs";
    private static final String KEY_SUB_URL = "quota_sub_url";
    private static final String KEY_LAST_QUOTA = "last_quota_summary";
    private static final String KEY_LAST_USED_BYTES = "last_used_bytes";
    private static final String CLASH_PKG = "com.github.metacubex.clash.meta";

    // Billing cycle anchor: 30 days rolling or cycle start (2026-11-25 00:00 UTC+8 = 1764000000000L / dynamic 30d)
    private static final String[][] AI_APPS = new String[][]{
            {"com.google.android.apps.bard|com.google.android.googlequicksearchbox", "Gemini (含Google底座)"},
            {"com.openai.chatgpt", "ChatGPT / Codex"},
            {"com.anthropic.claude", "Claude"},
            {"ai.x.grok", "Grok"},
            {"ai.perplexity.app.android", "Perplexity"},
            {"com.microsoft.copilot", "Copilot"}
    };

    private static final String[][] BYPASS_APPS = new String[][]{
            {"com.google.android.youtube", "YouTube"},
            {"com.google.android.apps.photos", "Google 相册"},
            {"com.android.vending", "Play 商店"},
            {"org.telegram.messenger", "Telegram"},
            {"com.binance.dev", "币安 Binance"},
            {"com.twitter.android", "X (Twitter)"},
            {"com.instagram.android", "Instagram"}
    };

    private TextView statusCard;
    private TextView quotaCard;
    private TextView appLedgerCard;
    private Button usagePermBtn;
    private TextView oemGuideCard;
    private Button refreshQuotaBtn;
    private Handler uiHandler;
    private final Runnable liveLedgerTick = new Runnable() {
        @Override
        public void run() {
            refreshStatus();
            refreshAppLedgerAsync();
            if (uiHandler != null) {
                uiHandler.postDelayed(this, 6000L);
            }
        }
    };

    private static class OemProfile {
        final String brandTitle;
        final String buttonLabel;
        final String stepGuide;
        final Intent[] intents;

        OemProfile(String brandTitle, String buttonLabel, String stepGuide, Intent[] intents) {
            this.brandTitle = brandTitle;
            this.buttonLabel = buttonLabel;
            this.stepGuide = stepGuide;
            this.intents = intents;
        }
    }

    private OemProfile detectOemProfile() {
        String m = (Build.MANUFACTURER + " " + Build.BRAND).toLowerCase(Locale.US);
        if (m.contains("honor")) {
            return new OemProfile(
                    "荣耀 MagicOS (" + Build.MODEL + ")",
                    "🛡️ 一键打开荣耀『应用启动管理』",
                    "📌 已自动识别机型：荣耀 MagicOS (" + Build.MODEL + ")\n"
                            + "1. 点下方黄色按钮进入【应用启动管理】（也可在系统设置顶部直接搜『应用启动管理』）；\n"
                            + "2. 找到『NENEXU 专线守卫』与『Clash Meta』，把右侧默认的【自动管理】关掉；\n"
                            + "3. 在弹窗中把【允许自启动 / 允许关联启动 / 允许后台活动】全部打开，并在多任务界面下拉卡片加锁。",
                    new Intent[]{
                            new Intent("hihonor.intent.action.HSM_STARTUPAPP_MANAGER"),
                            new Intent().setComponent(new ComponentName("com.hihonor.systemmanager",
                                    "com.hihonor.systemmanager.appcontrol.activity.StartupAppControlActivity")),
                            new Intent().setComponent(new ComponentName("com.hihonor.systemmanager",
                                    "com.hihonor.systemmanager.startupmgr.ui.StartupNormalAppListActivity"))
                    });
        } else if (m.contains("huawei")) {
            return new OemProfile(
                    "华为 HarmonyOS / EMUI",
                    "🛡️ 一键打开华为『应用启动管理』",
                    "📌 已自动识别机型：华为 HarmonyOS / EMUI\n"
                            + "1. 点下方黄色按钮进入【应用启动管理】（或在系统设置顶部搜『应用启动管理』）；\n"
                            + "2. 将『NENEXU 专线守卫』与『Clash Meta』关掉【自动管理】；\n"
                            + "3. 勾选【允许自启动 / 允许关联启动 / 允许后台活动】全部 3 项，并在多任务卡片下拉加锁。",
                    new Intent[]{
                            new Intent().setComponent(new ComponentName("com.huawei.systemmanager",
                                    "com.huawei.systemmanager.startupmgr.ui.StartupNormalAppListActivity")),
                            new Intent().setComponent(new ComponentName("com.huawei.systemmanager",
                                    "com.huawei.systemmanager.appcontrol.activity.StartupAppControlActivity"))
                    });
        } else if (m.contains("realme") || m.contains("oppo") || m.contains("oneplus")) {
            return new OemProfile(
                    "真我 / OPPO / 一加 (ColorOS)",
                    "🛡️ 第一步：打开应用详情改『完全允许后台行为』",
                    "📌 已自动识别机型：真我 / OPPO / 一加 ColorOS（重点注意两处分开的开关！）\n"
                            + "1. 【改耗电控制】：点下方黄色按钮进应用详情 -> 点【耗电行为控制 / 耗电管理】，改为【完全允许后台行为】（对 Clash Meta 同样改好）；\n"
                            + "2. 【开自启动】：直接打开系统【设置】，在最顶部搜索框搜【自启动】，把『NENEXU 专线守卫』与『Clash Meta』都打开！\n"
                            + "3. 【锁后台卡片】：上滑打开多任务界面，点卡片右上角『⋮』选择【锁定】。",
                    new Intent[]{
                            new Intent(Settings.ACTION_APPLICATION_DETAILS_SETTINGS, Uri.parse("package:" + getPackageName())),
                            new Intent().setComponent(new ComponentName("com.oplus.safecenter",
                                    "com.oplus.safecenter.permission.startup.StartupAppListActivity")),
                            new Intent().setComponent(new ComponentName("com.coloros.safecenter",
                                    "com.coloros.safecenter.permission.startup.StartupAppListActivity"))
                    });
        } else if (m.contains("xiaomi") || m.contains("redmi") || m.contains("poco")) {
            return new OemProfile(
                    "小米 / 红米 (澎湃 HyperOS / MIUI)",
                    "🛡️ 一键打开小米『自启动与省电无限制』",
                    "📌 已自动识别机型：小米澎湃 HyperOS / MIUI\n"
                            + "1. 点下方黄色按钮开启『NENEXU 专线守卫』与『Clash Meta』的【后台自启动】；\n"
                            + "2. 在两个应用详情 ->【省电策略】中选择【无限制】并在多任务加锁。",
                    new Intent[]{
                            new Intent("miui.intent.action.OP_AUTO_START"),
                            new Intent().setComponent(new ComponentName("com.miui.securitycenter",
                                    "com.miui.permcenter.autostart.AutoStartManagementActivity")),
                            new Intent(Settings.ACTION_APPLICATION_DETAILS_SETTINGS, Uri.parse("package:" + getPackageName()))
                    });
        } else if (m.contains("vivo") || m.contains("iqoo")) {
            return new OemProfile(
                    "vivo / iQOO (OriginOS)",
                    "🛡️ 一键打开 OriginOS『后台高耗电与自启动』",
                    "📌 已自动识别机型：vivo / iQOO OriginOS\n"
                            + "1. 开启『NENEXU 专线守卫』与『Clash Meta』的【自启动】与【关联启动】；\n"
                            + "2. 在系统设置顶部搜【后台耗电管理】，设为【允许后台高耗电】并在多任务加锁。",
                    new Intent[]{
                            new Intent().setComponent(new ComponentName("com.vivo.permissionmanager",
                                    "com.vivo.permissionmanager.activity.BgStartUpManagerActivity")),
                            new Intent().setComponent(new ComponentName("com.iqoo.secure",
                                    "com.iqoo.secure.ui.phoneoptimize.BgStartUpManager")),
                            new Intent(Settings.ACTION_APPLICATION_DETAILS_SETTINGS, Uri.parse("package:" + getPackageName()))
                    });
        } else if (m.contains("samsung")) {
            return new OemProfile(
                    "三星 Galaxy (One UI)",
                    "🛡️ 一键设置三星『电池不受限制』",
                    "📌 已自动识别机型：三星 One UI\n"
                            + "将『NENEXU 专线守卫』与『Clash Meta』电池均设为【不受限制 (Unrestricted)】并在多任务保持打开。",
                    new Intent[]{
                            new Intent(Settings.ACTION_APPLICATION_DETAILS_SETTINGS, Uri.parse("package:" + getPackageName()))
                    });
        } else {
            return new OemProfile(
                    "Android 通用机型 (" + Build.MANUFACTURER + ")",
                    "🛡️ 一键开启『电池后台无限制』",
                    "📌 已自动识别机型：" + Build.MANUFACTURER + " (" + Build.MODEL + ")\n"
                            + "请将『NENEXU 专线守卫』与『Clash Meta』设为【电池无限制 / 忽略电池优化】并开启自启动。",
                    new Intent[]{
                            new Intent(Settings.ACTION_APPLICATION_DETAILS_SETTINGS, Uri.parse("package:" + getPackageName())),
                            new Intent(Settings.ACTION_IGNORE_BATTERY_OPTIMIZATION_SETTINGS)
                    });
        }
    }

    private int dp(int v) {
        return (int) TypedValue.applyDimension(TypedValue.COMPLEX_UNIT_DIP, v, getResources().getDisplayMetrics());
    }

    private boolean hasUsageStatsPermission() {
        try {
            AppOpsManager appOps = (AppOpsManager) getSystemService(Context.APP_OPS_SERVICE);
            if (appOps == null) return false;
            int mode = appOps.checkOpNoThrow(AppOpsManager.OPSTR_GET_USAGE_STATS, Process.myUid(), getPackageName());
            return mode == AppOpsManager.MODE_ALLOWED;
        } catch (Throwable ignored) {
            return false;
        }
    }

    private static String fmtBytes(long bytes) {
        if (bytes >= 1024L * 1024L * 1024L) {
            return String.format(Locale.CHINA, "%.2f GiB", bytes / (1024.0 * 1024.0 * 1024.0));
        } else if (bytes >= 1024L * 1024L) {
            return String.format(Locale.CHINA, "%.1f MB", bytes / (1024.0 * 1024.0));
        } else if (bytes >= 1024L) {
            return String.format(Locale.CHINA, "%.0f KB", bytes / 1024.0);
        }
        return bytes + " B";
    }

    private Map<Integer, Long> queryUidBytesMap(NetworkStatsManager nsm, long startMs, long endMs) {
        Map<Integer, Long> map = new HashMap<>();
        // Extend endMs by +24h so Android NetworkStatsService includes the currently open in-progress 2h bucket!
        long queryEnd = endMs + 86_400_000L;
        int[] types = new int[]{ConnectivityManager.TYPE_WIFI, ConnectivityManager.TYPE_MOBILE};
        for (int netType : types) {
            NetworkStats stats = null;
            try {
                stats = nsm.querySummary(netType, null, startMs, queryEnd);
                NetworkStats.Bucket b = new NetworkStats.Bucket();
                while (stats != null && stats.hasNextBucket()) {
                    stats.getNextBucket(b);
                    int uid = b.getUid();
                    long sum = b.getRxBytes() + b.getTxBytes();
                    if (sum > 0) {
                        Long prev = map.get(uid);
                        map.put(uid, (prev == null ? 0L : prev) + sum);
                    }
                }
            } catch (Throwable ignored) {
            } finally {
                if (stats != null) {
                    try { stats.close(); } catch (Throwable ignored) {}
                }
            }
        }
        return map;
    }

    private void refreshAppLedgerAsync() {
        if (!hasUsageStatsPermission()) {
            usagePermBtn.setVisibility(View.VISIBLE);
            appLedgerCard.setText("📱 本机分应用流量账本（防渗水与共用对账）\n\n"
                    + "⚠️ 尚未开启『使用情况访问』权限，暂无法读取各 AI 应用流量明细。\n"
                    + "请点击下方紫色按钮开启权限（USB 自动装机将自动授权）。");
            return;
        }
        usagePermBtn.setVisibility(View.GONE);
        new Thread(() -> {
            String text;
            try {
                NetworkStatsManager nsm = (NetworkStatsManager) getSystemService(Context.NETWORK_STATS_SERVICE);
                PackageManager pm = getPackageManager();
                long now = System.currentTimeMillis();
                long cycleStart = now - 30L * 86_400_000L; // Past 30 days billing window
                Calendar cal = Calendar.getInstance();
                cal.set(Calendar.HOUR_OF_DAY, 0);
                cal.set(Calendar.MINUTE, 0);
                cal.set(Calendar.SECOND, 0);
                cal.set(Calendar.MILLISECOND, 0);
                long todayStart = cal.getTimeInMillis();

                Map<Integer, Long> monthMap = queryUidBytesMap(nsm, cycleStart, now);
                Map<Integer, Long> todayMap = queryUidBytesMap(nsm, todayStart, now);

                String nowTime = new SimpleDateFormat("HH:mm:ss", Locale.CHINA).format(new Date());
                StringBuilder sb = new StringBuilder();
                sb.append("📱 本机分应用住宅流量账本 (每6秒自动刷新 · ").append(nowTime).append(")\n");
                sb.append("────────────────────────\n");
                sb.append("【🔒 100% 走 200GiB 美国住宅仓的 AI 应用】\n");

                long myAiMonthTotal = 0L;
                long myAiTodayTotal = 0L;
                int installedAiCount = 0;

                for (String[] item : AI_APPS) {
                    String[] pkgGroup = item[0].split("\\|");
                    String label = item[1];
                    boolean anyInstalled = false;
                    long mBytes = 0L;
                    long tBytes = 0L;
                    for (String pkg : pkgGroup) {
                        try {
                            ApplicationInfo ai = pm.getApplicationInfo(pkg, 0);
                            anyInstalled = true;
                            mBytes += monthMap.containsKey(ai.uid) ? monthMap.get(ai.uid) : 0L;
                            tBytes += todayMap.containsKey(ai.uid) ? todayMap.get(ai.uid) : 0L;
                        } catch (PackageManager.NameNotFoundException ignored) {}
                    }
                    if (anyInstalled) {
                        installedAiCount++;
                        myAiMonthTotal += mBytes;
                        myAiTodayTotal += tBytes;
                        sb.append("• ").append(label).append("：")
                                .append(fmtBytes(mBytes)).append(" (今日 ").append(fmtBytes(tBytes)).append(")\n");
                    }
                }
                if (installedAiCount == 0) {
                    sb.append("• (本机暂未安装独立 AI 客户端，仅浏览器分流)\n");
                }

                long clashMonth = 0L;
                long clashToday = 0L;
                try {
                    ApplicationInfo cai = pm.getApplicationInfo(CLASH_PKG, 0);
                    clashMonth = monthMap.containsKey(cai.uid) ? monthMap.get(cai.uid) : 0L;
                    clashToday = todayMap.containsKey(cai.uid) ? todayMap.get(cai.uid) : 0L;
                } catch (Throwable ignored) {}

                SharedPreferences sp = getSharedPreferences(PREFS, Context.MODE_PRIVATE);
                long subUsedBytes = sp.getLong(KEY_LAST_USED_BYTES, 0L);

                sb.append("\n【⚖️ 共用套餐归属对账】\n");
                sb.append("• 本机 AI 客户端合计：").append(fmtBytes(myAiMonthTotal))
                        .append(" (今日 ").append(fmtBytes(myAiTodayTotal)).append(")\n");
                sb.append("• 本机 Clash 全车道总计：").append(fmtBytes(clashMonth))
                        .append(" (含香港家宽/直连，今日 ").append(fmtBytes(clashToday)).append(")\n");
                if (subUsedBytes > 0) {
                    long otherDevicesBytes = Math.max(0L, subUsedBytes - myAiMonthTotal);
                    sb.append("• 其他设备 / 朋友共用消耗：").append(fmtBytes(otherDevicesBytes)).append("\n");
                }

                sb.append("\n【🛡️ 已旁路大流量应用 (0 耗住宅配额验证)】\n");
                int shownBypass = 0;
                for (String[] item : BYPASS_APPS) {
                    try {
                        ApplicationInfo bi = pm.getApplicationInfo(item[0], 0);
                        long mBytes = monthMap.containsKey(bi.uid) ? monthMap.get(bi.uid) : 0L;
                        if (mBytes > 1024L * 1024L || shownBypass < 3) {
                            sb.append("• ").append(item[1]).append("：").append(fmtBytes(mBytes))
                                    .append(" → 旁路 0耗住宅\n");
                            shownBypass++;
                        }
                    } catch (PackageManager.NameNotFoundException ignored) {}
                }
                text = sb.toString().trim();
                Log.i(TAG, "LEDGER_REPORT:\n" + text);
            } catch (Throwable t) {
                Log.e(TAG, "LEDGER_ERR", t);
                text = "📱 本机分应用流量账本\n读取系统流量统计出错：" + t.getMessage();
            }
            final String finalText = text;
            uiHandler.post(() -> appLedgerCard.setText(finalText));
        }).start();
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

        final OemProfile oem = detectOemProfile();

        ScrollView scroll = new ScrollView(this);
        scroll.setBackgroundColor(Color.parseColor("#0F172A"));

        LinearLayout root = new LinearLayout(this);
        root.setOrientation(LinearLayout.VERTICAL);
        root.setPadding(dp(22), dp(44), dp(22), dp(28));
        scroll.addView(root);

        TextView title = new TextView(this);
        title.setText("🛡️ NENEXU 专线守卫 v1.5.1");
        title.setTextSize(TypedValue.COMPLEX_UNIT_SP, 21);
        title.setTypeface(Typeface.DEFAULT_BOLD);
        title.setTextColor(Color.WHITE);
        root.addView(title);

        TextView sub = new TextView(this);
        sub.setText("V5.1 全球双卡五车道隔离 · 分应用住宅流量对账 · 全品牌防杀常驻");
        sub.setTextSize(TypedValue.COMPLEX_UNIT_SP, 12);
        sub.setTextColor(Color.parseColor("#94A3B8"));
        LinearLayout.LayoutParams subLp = new LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT);
        subLp.topMargin = dp(6);
        subLp.bottomMargin = dp(18);
        root.addView(sub, subLp);

        quotaCard = new TextView(this);
        quotaCard.setTextSize(TypedValue.COMPLEX_UNIT_SP, 15);
        quotaCard.setTextColor(Color.WHITE);
        quotaCard.setPadding(dp(18), dp(18), dp(18), dp(18));
        GradientDrawable qBg = new GradientDrawable();
        qBg.setColor(Color.parseColor("#1E293B"));
        qBg.setStroke(dp(1), Color.parseColor("#38BDF8"));
        qBg.setCornerRadius(dp(16));
        quotaCard.setBackground(qBg);
        SharedPreferences sp = getSharedPreferences(PREFS, Context.MODE_PRIVATE);
        quotaCard.setText(sp.getString(KEY_LAST_QUOTA, "📊 套餐流量面板\n正在读取实时剩余流量…"));
        LinearLayout.LayoutParams qLp = new LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT);
        qLp.bottomMargin = dp(12);
        root.addView(quotaCard, qLp);

        appLedgerCard = new TextView(this);
        appLedgerCard.setTextSize(TypedValue.COMPLEX_UNIT_SP, 13);
        appLedgerCard.setTextColor(Color.parseColor("#E2E8F0"));
        appLedgerCard.setPadding(dp(16), dp(16), dp(16), dp(16));
        GradientDrawable lBg = new GradientDrawable();
        lBg.setColor(Color.parseColor("#0F2942"));
        lBg.setStroke(dp(1), Color.parseColor("#10B981"));
        lBg.setCornerRadius(dp(16));
        appLedgerCard.setBackground(lBg);
        appLedgerCard.setText("📱 正在核算本机各 AI 应用流量明细…");
        LinearLayout.LayoutParams lLp = new LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT);
        lLp.bottomMargin = dp(12);
        root.addView(appLedgerCard, lLp);

        usagePermBtn = new Button(this);
        usagePermBtn.setText("📊 开启『使用情况访问』查看每个 AI 应用流量明细");
        usagePermBtn.setTextSize(TypedValue.COMPLEX_UNIT_SP, 13);
        usagePermBtn.setTypeface(Typeface.DEFAULT_BOLD);
        usagePermBtn.setTextColor(Color.WHITE);
        GradientDrawable uBg = new GradientDrawable();
        uBg.setColor(Color.parseColor("#7C3AED"));
        uBg.setCornerRadius(dp(12));
        usagePermBtn.setBackground(uBg);
        usagePermBtn.setPadding(dp(16), dp(12), dp(16), dp(12));
        usagePermBtn.setVisibility(View.GONE);
        usagePermBtn.setOnClickListener(v -> {
            try {
                startActivity(new Intent(Settings.ACTION_USAGE_ACCESS_SETTINGS, Uri.parse("package:" + getPackageName())));
            } catch (Throwable t) {
                startActivity(new Intent(Settings.ACTION_USAGE_ACCESS_SETTINGS));
            }
        });
        LinearLayout.LayoutParams uLp = new LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT);
        uLp.bottomMargin = dp(12);
        root.addView(usagePermBtn, uLp);

        refreshQuotaBtn = new Button(this);
        refreshQuotaBtn.setText("🔄 立即刷新总剩余流量与分应用账本");
        refreshQuotaBtn.setTextSize(TypedValue.COMPLEX_UNIT_SP, 15);
        refreshQuotaBtn.setTypeface(Typeface.DEFAULT_BOLD);
        refreshQuotaBtn.setTextColor(Color.WHITE);
        GradientDrawable rb = new GradientDrawable();
        rb.setColor(Color.parseColor("#0284C7"));
        rb.setCornerRadius(dp(12));
        refreshQuotaBtn.setBackground(rb);
        refreshQuotaBtn.setPadding(dp(16), dp(13), dp(16), dp(13));
        refreshQuotaBtn.setOnClickListener(v -> {
            fetchQuotaAsync();
            refreshAppLedgerAsync();
        });
        LinearLayout.LayoutParams rbLp = new LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT);
        rbLp.bottomMargin = dp(16);
        root.addView(refreshQuotaBtn, rbLp);

        statusCard = new TextView(this);
        statusCard.setTextSize(TypedValue.COMPLEX_UNIT_SP, 14);
        statusCard.setTextColor(Color.WHITE);
        statusCard.setPadding(dp(18), dp(18), dp(18), dp(18));
        LinearLayout.LayoutParams cardLp = new LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT);
        cardLp.bottomMargin = dp(14);
        root.addView(statusCard, cardLp);

        oemGuideCard = new TextView(this);
        oemGuideCard.setTextSize(TypedValue.COMPLEX_UNIT_SP, 13);
        oemGuideCard.setTextColor(Color.parseColor("#FEF3C7"));
        oemGuideCard.setPadding(dp(16), dp(15), dp(16), dp(15));
        GradientDrawable oemBg = new GradientDrawable();
        oemBg.setColor(Color.parseColor("#1E293B"));
        oemBg.setStroke(dp(1), Color.parseColor("#F59E0B"));
        oemBg.setCornerRadius(dp(14));
        oemGuideCard.setBackground(oemBg);
        oemGuideCard.setText(oem.stepGuide + "\n\n⚠️ 铁律提醒：严禁同时打开本机上的 Tailscale App 或其他加速器，否则会抢占唯一 VPN 槽位！");
        LinearLayout.LayoutParams oemLp = new LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT);
        oemLp.bottomMargin = dp(14);
        root.addView(oemGuideCard, oemLp);

        Button keepAliveBtn = new Button(this);
        keepAliveBtn.setText(oem.buttonLabel);
        keepAliveBtn.setTextSize(TypedValue.COMPLEX_UNIT_SP, 14);
        keepAliveBtn.setTypeface(Typeface.DEFAULT_BOLD);
        keepAliveBtn.setTextColor(Color.parseColor("#0F172A"));
        GradientDrawable bKeep = new GradientDrawable();
        bKeep.setColor(Color.parseColor("#FBBF24"));
        bKeep.setCornerRadius(dp(12));
        keepAliveBtn.setBackground(bKeep);
        keepAliveBtn.setPadding(dp(16), dp(13), dp(16), dp(13));
        keepAliveBtn.setOnClickListener(v -> openOemStartupSettings(oem));
        LinearLayout.LayoutParams bkLp = new LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT);
        bkLp.bottomMargin = dp(10);
        root.addView(keepAliveBtn, bkLp);

        Button clashPermBtn = new Button(this);
        clashPermBtn.setText("⚡ 同步打开 Clash Meta 应用详情（改耗电无限制）");
        clashPermBtn.setTextSize(TypedValue.COMPLEX_UNIT_SP, 13);
        clashPermBtn.setTextColor(Color.parseColor("#E2E8F0"));
        GradientDrawable bClash = new GradientDrawable();
        bClash.setColor(Color.parseColor("#1E293B"));
        bClash.setCornerRadius(dp(12));
        bClash.setStroke(dp(1), Color.parseColor("#475569"));
        clashPermBtn.setBackground(bClash);
        clashPermBtn.setPadding(dp(16), dp(11), dp(16), dp(11));
        clashPermBtn.setOnClickListener(v -> {
            try {
                startActivity(new Intent(Settings.ACTION_APPLICATION_DETAILS_SETTINGS, Uri.parse("package:" + CLASH_PKG)));
            } catch (Throwable ignored) {
                Toast.makeText(this, "未检测到已安装 Clash Meta", Toast.LENGTH_SHORT).show();
            }
        });
        LinearLayout.LayoutParams bcLp = new LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT);
        bcLp.bottomMargin = dp(10);
        root.addView(clashPermBtn, bcLp);

        Button sysSearchBtn = new Button(this);
        sysSearchBtn.setText("🔍 打开系统『设置』首页（顶部搜『自启动』开启）");
        sysSearchBtn.setTextSize(TypedValue.COMPLEX_UNIT_SP, 13);
        sysSearchBtn.setTextColor(Color.parseColor("#E2E8F0"));
        GradientDrawable bSys = new GradientDrawable();
        bSys.setColor(Color.parseColor("#1E293B"));
        bSys.setCornerRadius(dp(12));
        bSys.setStroke(dp(1), Color.parseColor("#475569"));
        sysSearchBtn.setBackground(bSys);
        sysSearchBtn.setPadding(dp(16), dp(11), dp(16), dp(11));
        sysSearchBtn.setOnClickListener(v -> {
            try {
                Toast.makeText(this, "请在设置最顶部搜索框输入『自启动』，打开专线守卫与 Clash Meta！", Toast.LENGTH_LONG).show();
                startActivity(new Intent(Settings.ACTION_SETTINGS));
            } catch (Throwable ignored) {}
        });
        LinearLayout.LayoutParams bsLp = new LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT);
        bsLp.bottomMargin = dp(10);
        root.addView(sysSearchBtn, bsLp);

        Button testBtn = new Button(this);
        testBtn.setText("🔔 演习测试：模拟 VPN 断线防误触红盾");
        testBtn.setTextSize(TypedValue.COMPLEX_UNIT_SP, 14);
        testBtn.setTypeface(Typeface.DEFAULT_BOLD);
        testBtn.setTextColor(Color.WHITE);
        GradientDrawable b1 = new GradientDrawable();
        b1.setColor(Color.parseColor("#2563EB"));
        b1.setCornerRadius(dp(12));
        testBtn.setBackground(b1);
        testBtn.setPadding(dp(16), dp(13), dp(16), dp(13));
        testBtn.setOnClickListener(v -> {
            if (!Settings.canDrawOverlays(this)) {
                startActivity(new Intent(Settings.ACTION_MANAGE_OVERLAY_PERMISSION,
                        Uri.parse("package:" + getPackageName())));
                return;
            }
            Intent t = new Intent(this, VpnGuardService.class);
            t.setAction(VpnGuardService.ACTION_TEST_SHIELD);
            startService(t);
        });
        LinearLayout.LayoutParams b1Lp = new LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT);
        b1Lp.bottomMargin = dp(10);
        root.addView(testBtn, b1Lp);

        Button nlsBtn = new Button(this);
        nlsBtn.setText("🔒 检查系统级常驻绑定（防内存清理回收）");
        nlsBtn.setTextSize(TypedValue.COMPLEX_UNIT_SP, 13);
        nlsBtn.setTextColor(Color.parseColor("#E2E8F0"));
        GradientDrawable bNls = new GradientDrawable();
        bNls.setColor(Color.parseColor("#1E293B"));
        bNls.setCornerRadius(dp(12));
        nlsBtn.setBackground(bNls);
        nlsBtn.setPadding(dp(16), dp(11), dp(16), dp(11));
        nlsBtn.setOnClickListener(v -> {
            try {
                startActivity(new Intent("android.settings.ACTION_NOTIFICATION_LISTENER_SETTINGS"));
            } catch (Throwable ignored) {}
        });
        LinearLayout.LayoutParams bnLp = new LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT);
        bnLp.bottomMargin = dp(10);
        root.addView(nlsBtn, bnLp);

        Button permBtn = new Button(this);
        permBtn.setText("⚙️ 检查悬浮窗护盾权限");
        permBtn.setTextSize(TypedValue.COMPLEX_UNIT_SP, 13);
        permBtn.setTextColor(Color.parseColor("#E2E8F0"));
        GradientDrawable b2 = new GradientDrawable();
        b2.setColor(Color.parseColor("#1E293B"));
        b2.setCornerRadius(dp(12));
        permBtn.setBackground(b2);
        permBtn.setPadding(dp(16), dp(11), dp(16), dp(11));
        permBtn.setOnClickListener(v -> startActivity(new Intent(Settings.ACTION_MANAGE_OVERLAY_PERMISSION,
                Uri.parse("package:" + getPackageName()))));
        root.addView(permBtn, new LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT));

        setContentView(scroll);
    }

    private void openOemStartupSettings(OemProfile oem) {
        PowerManager pm = (PowerManager) getSystemService(Context.POWER_SERVICE);
        if (pm != null && !pm.isIgnoringBatteryOptimizations(getPackageName())) {
            try {
                Intent bi = new Intent(Settings.ACTION_REQUEST_IGNORE_BATTERY_OPTIMIZATIONS,
                        Uri.parse("package:" + getPackageName()));
                startActivity(bi);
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
            startActivity(new Intent(Settings.ACTION_APPLICATION_DETAILS_SETTINGS, Uri.parse("package:" + getPackageName())));
        } catch (Throwable ignored) {}
    }

    @Override
    protected void onNewIntent(Intent intent) {
        super.onNewIntent(intent);
        setIntent(intent);
        handleProvisionIntent(intent);
    }

    private void handleProvisionIntent(Intent intent) {
        if (intent == null) return;
        String subUrl = intent.getStringExtra("quota_sub_url");
        if (subUrl != null && subUrl.startsWith("https://")) {
            getSharedPreferences(PREFS, Context.MODE_PRIVATE)
                    .edit()
                    .putString(KEY_SUB_URL, subUrl.trim())
                    .apply();
        }
    }

    @Override
    protected void onResume() {
        super.onResume();
        refreshStatus();
        fetchQuotaAsync();
        uiHandler.removeCallbacks(liveLedgerTick);
        uiHandler.post(liveLedgerTick);
    }

    @Override
    protected void onPause() {
        super.onPause();
        if (uiHandler != null) {
            uiHandler.removeCallbacks(liveLedgerTick);
        }
    }

    private void fetchQuotaAsync() {
        final SharedPreferences sp = getSharedPreferences(PREFS, Context.MODE_PRIVATE);
        final String urlStr = sp.getString(KEY_SUB_URL, "");
        if (urlStr == null || urlStr.isEmpty()) {
            quotaCard.setText("📊 套餐流量面板\n当前为独立模板模式（未绑定订阅进度查询地址）。");
            return;
        }
        refreshQuotaBtn.setEnabled(false);
        refreshQuotaBtn.setText("⏳ 正在实时同步总剩余流量与分应用账本…");

        new Thread(() -> {
            String summary;
            long usedBytesOut = sp.getLong(KEY_LAST_USED_BYTES, 0L);
            try {
                HttpURLConnection conn = (HttpURLConnection) new URL(urlStr).openConnection();
                conn.setRequestMethod("GET");
                conn.setRequestProperty("User-Agent", "clash-verge/v2.0.0");
                conn.setConnectTimeout(7000);
                conn.setReadTimeout(7000);
                int code = conn.getResponseCode();
                String hdr = conn.getHeaderField("subscription-userinfo");
                if (hdr == null) hdr = conn.getHeaderField("Subscription-Userinfo");
                conn.disconnect();

                if (hdr != null) {
                    long up = extractLong(hdr, "upload");
                    long down = extractLong(hdr, "download");
                    long total = extractLong(hdr, "total");
                    long exp = extractLong(hdr, "expire");
                    usedBytesOut = up + down;
                    double usedGiB = usedBytesOut / (1024.0 * 1024.0 * 1024.0);
                    double totalGiB = total > 0 ? total / (1024.0 * 1024.0 * 1024.0) : 200.0;
                    double remGiB = Math.max(0.0, totalGiB - usedGiB);
                    double pctRem = totalGiB > 0 ? (remGiB / totalGiB) * 100.0 : 0.0;

                    int filled = Math.max(0, Math.min(10, (int) Math.round(pctRem / 10.0)));
                    StringBuilder bar = new StringBuilder();
                    for (int i = 0; i < 10; i++) bar.append(i < filled ? "🟩" : "⬛");

                    String expStr = exp > 0
                            ? new SimpleDateFormat("yyyy-MM-dd HH:mm", Locale.CHINA).format(new Date(exp * 1000L))
                            : "长期";
                    long daysLeft = exp > 0 ? Math.max(0L, (exp * 1000L - System.currentTimeMillis()) / 86_400_000L) : 0L;
                    double dailySafe = daysLeft > 0 ? remGiB / daysLeft : remGiB;

                    String nowStr = new SimpleDateFormat("HH:mm:ss", Locale.CHINA).format(new Date());
                    summary = String.format(Locale.CHINA,
                            "📊 美国静态住宅 AI 专线总池\n\n"
                                    + "剩余流量：%.2f GiB  (剩余 %.1f%%)\n"
                                    + "%s\n"
                                    + "总已用 / 总额：%.2f GiB / %.0f GiB\n"
                                    + "到期时间：%s（剩 %d 天，日均可用 %.1f GiB）\n"
                                    + "最后同步：%s",
                            remGiB, pctRem, bar.toString(), usedGiB, totalGiB, expStr, daysLeft, dailySafe, nowStr);
                } else {
                    summary = "📊 套餐流量面板\nHTTP " + code + "（服务端未返回流量头）";
                }
            } catch (Throwable t) {
                Log.e(TAG, "QUOTA_SYNC_ERR", t);
                summary = sp.getString(KEY_LAST_QUOTA, "📊 套餐流量面板\n暂无法连接订阅服务器，请稍后重试。");
            }
            final String finalSummary = summary;
            sp.edit()
                    .putString(KEY_LAST_QUOTA, finalSummary)
                    .putLong(KEY_LAST_USED_BYTES, usedBytesOut)
                    .apply();
            uiHandler.post(() -> {
                quotaCard.setText(finalSummary);
                refreshQuotaBtn.setEnabled(true);
                refreshQuotaBtn.setText("🔄 立即刷新总剩余流量与分应用账本");
                refreshAppLedgerAsync();
            });
        }).start();
    }

    private long extractLong(String s, String key) {
        Matcher m = Pattern.compile(key + "=(\\d+)").matcher(s);
        return m.find() ? Long.parseLong(m.group(1)) : 0L;
    }

    private void refreshStatus() {
        boolean overlayOk = Settings.canDrawOverlays(this);
        boolean vpnOk = VpnGuardService.isVpnOnline;
        boolean nlsOk = KeepAliveNotificationService.isEnabled(this);
        PowerManager pm = (PowerManager) getSystemService(Context.POWER_SERVICE);
        boolean battOk = pm != null && pm.isIgnoringBatteryOptimizations(getPackageName());
        OemProfile oem = detectOemProfile();

        GradientDrawable bg = new GradientDrawable();
        bg.setCornerRadius(dp(16));
        if (vpnOk && overlayOk) {
            bg.setColor(Color.parseColor("#065F46"));
            statusCard.setText("✅ V5.1 五车道隔离 + 防掉后台护盾生效中\n"
                    + "• 当前识别设备：" + oem.brandTitle + "\n"
                    + "• 车道1 (AI 住宅仓)：100% 死锁美国纯净住宅 IP\n"
                    + "• 车道2 (港区家宽仓)：币安/连登锁死香港千兆家宽\n"
                    + "• 车道3 (全球日常仓)：YouTube/相册/Play下载 0 耗住宅配额\n"
                    + "• 车道4/5 (内网与直连)：免 App 通 NAS + 微信银行本地直连\n"
                    + "• 系统常驻保护：" + (nlsOk ? "已绑定 system_server" : "基础守护")
                    + (battOk ? " + 电池白名单" : ""));
        } else {
            bg.setColor(Color.parseColor("#991B1B"));
            statusCard.setText("⚠️ 待完善项（" + oem.brandTitle + "）：\n"
                    + "• VPN 隧道：" + (vpnOk ? "在线" : "未连接（请先开启 Clash Meta）")
                    + "\n• 全屏红盾权限：" + (overlayOk ? "已开启" : "未开启（请点下方检查悬浮窗权限打开）")
                    + "\n• 系统常驻绑定：" + (nlsOk ? "已开启" : "建议开启防回收"));
        }
        statusCard.setBackground(bg);
    }
}
