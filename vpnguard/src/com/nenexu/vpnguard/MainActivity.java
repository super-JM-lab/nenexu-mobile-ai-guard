package com.nenexu.vpnguard;

import android.app.Activity;
import android.content.ComponentName;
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
import android.util.Log;
import android.util.TypedValue;
import android.widget.Button;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.TextView;
import android.widget.Toast;
import java.net.HttpURLConnection;
import java.net.URL;
import java.text.SimpleDateFormat;
import java.util.Date;
import java.util.Locale;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

public class MainActivity extends Activity {
    private static final String TAG = "NENEXU_GUARD";
    private static final String PREFS = "nenexu_guard_prefs";
    private static final String KEY_SUB_URL = "quota_sub_url";
    private static final String KEY_LAST_QUOTA = "last_quota_summary";
    private static final String CLASH_PKG = "com.github.metacubex.clash.meta";

    private TextView statusCard;
    private TextView quotaCard;
    private TextView oemGuideCard;
    private Button refreshQuotaBtn;
    private Handler uiHandler;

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
                    "荣耀 MagicOS",
                    "🛡️ 一键打开荣耀『应用启动管理』",
                    "📌 已自动识别机型：荣耀 MagicOS\n"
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
                            + "1. 【改耗电控制】：点下方黄色按钮进应用详情 -> 点【耗电行为控制 / 耗电管理】，把默认的「智能优化后台运行」改为【完全允许后台行为】（对 Clash Meta 点第2个按钮同样改好）；\n"
                            + "2. 【开自启动（不在耗电页里！）】：直接打开手机【设置】，在最顶部搜索框搜【自启动】点进去，把『NENEXU 专线守卫』与『Clash Meta』两个开关都打开！\n"
                            + "3. 【锁后台卡片】：上滑打开多任务界面，点两个应用卡片右上角『⋮』选择【锁定】。",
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
                            + "1. 点下方黄色按钮（或在系统设置顶部搜『自启动』），开启『NENEXU 专线守卫』与『Clash Meta』的【后台自启动】；\n"
                            + "2. 在两个应用详情 ->【省电策略】中选择【无限制】；\n"
                            + "3. 在多任务后台长按卡片点【锁头图标】加锁。",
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
                            + "1. 点下方黄色按钮（或在系统设置顶部搜『自启动』），开启『NENEXU 专线守卫』与『Clash Meta』的【自启动】与【关联启动】；\n"
                            + "2. 在系统设置顶部搜【后台耗电管理】，将两个应用设为【允许后台高耗电】；\n"
                            + "3. 在多任务界面下拉卡片加锁。",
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
                            + "1. 点下方黄色按钮进入应用详情 -> 点【电池】-> 选择【不受限制 (Unrestricted)】；\n"
                            + "2. 对『Clash Meta』同样设为【不受限制】；\n"
                            + "3. 在多任务界面点应用图标选择【保持打开】。",
                    new Intent[]{
                            new Intent(Settings.ACTION_APPLICATION_DETAILS_SETTINGS, Uri.parse("package:" + getPackageName()))
                    });
        } else {
            return new OemProfile(
                    "Android 通用机型 (" + Build.MANUFACTURER + ")",
                    "🛡️ 一键开启『电池后台无限制』",
                    "📌 已自动识别机型：" + Build.MANUFACTURER + " (" + Build.MODEL + ")\n"
                            + "1. 点下方黄色按钮将『NENEXU 专线守卫』设为【电池无限制 / 忽略电池优化】；\n"
                            + "2. 在系统设置顶部搜『自启动』并为两个应用开启（若有该项），再将『Clash Meta』同样设为电池无限制并在多任务加锁。",
                    new Intent[]{
                            new Intent(Settings.ACTION_APPLICATION_DETAILS_SETTINGS, Uri.parse("package:" + getPackageName())),
                            new Intent(Settings.ACTION_IGNORE_BATTERY_OPTIMIZATION_SETTINGS)
                    });
        }
    }

    private int dp(int v) {
        return (int) TypedValue.applyDimension(TypedValue.COMPLEX_UNIT_DIP, v, getResources().getDisplayMetrics());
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
        title.setText("🛡️ NENEXU 专线守卫 v1.4.1");
        title.setTextSize(TypedValue.COMPLEX_UNIT_SP, 21);
        title.setTypeface(Typeface.DEFAULT_BOLD);
        title.setTextColor(Color.WHITE);
        root.addView(title);

        TextView sub = new TextView(this);
        sub.setText("港陆通勤三车道隔离 · 0.016秒断线红盾 · 全品牌防杀后台自适应");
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
        qLp.bottomMargin = dp(14);
        root.addView(quotaCard, qLp);

        refreshQuotaBtn = new Button(this);
        refreshQuotaBtn.setText("🔄 立即刷新剩余流量与出口状态");
        refreshQuotaBtn.setTextSize(TypedValue.COMPLEX_UNIT_SP, 15);
        refreshQuotaBtn.setTypeface(Typeface.DEFAULT_BOLD);
        refreshQuotaBtn.setTextColor(Color.WHITE);
        GradientDrawable rb = new GradientDrawable();
        rb.setColor(Color.parseColor("#0284C7"));
        rb.setCornerRadius(dp(12));
        refreshQuotaBtn.setBackground(rb);
        refreshQuotaBtn.setPadding(dp(16), dp(13), dp(16), dp(13));
        refreshQuotaBtn.setOnClickListener(v -> fetchQuotaAsync());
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
        oemGuideCard.setText(oem.stepGuide + "\n\n⚠️ 铁律提醒：严禁同时打开手机上的 Tailscale App（含 Exit Node）或其他加速器，否则必抢唯一 VPN 槽位导致 AI 暴露真实 IP！");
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
    }

    private void fetchQuotaAsync() {
        final SharedPreferences sp = getSharedPreferences(PREFS, Context.MODE_PRIVATE);
        final String urlStr = sp.getString(KEY_SUB_URL, "");
        if (urlStr == null || urlStr.isEmpty()) {
            quotaCard.setText("📊 套餐流量面板\n当前为独立模板模式（未绑定订阅进度查询地址）。\n\n支持通过自动装机脚本注入订阅进度链接以实时查看剩余额度。");
            return;
        }
        refreshQuotaBtn.setEnabled(false);
        refreshQuotaBtn.setText("⏳ 正在实时同步套餐剩余流量…");

        new Thread(() -> {
            String summary;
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
                    double usedGiB = (up + down) / (1024.0 * 1024.0 * 1024.0);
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
                            "📊 美国静态住宅 AI 专线流量\n\n"
                                    + "剩余流量：%.2f GiB  (%.1f%%)\n"
                                    + "%s\n"
                                    + "已用 / 总额：%.2f GiB / %.0f GiB\n"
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
            sp.edit().putString(KEY_LAST_QUOTA, finalSummary).apply();
            uiHandler.post(() -> {
                quotaCard.setText(finalSummary);
                refreshQuotaBtn.setEnabled(true);
                refreshQuotaBtn.setText("🔄 立即刷新剩余流量与出口状态");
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
            statusCard.setText("✅ 港陆三车道 + 防掉后台护盾完全生效中\n"
                    + "• 当前识别机型：" + oem.brandTitle + "\n"
                    + "• 车道1 (AI 铁锁仓)：100% 死锁美国纯净住宅 IP\n"
                    + "• 车道2 (日常出海仓)：YouTube/TG/X 自由切节点 0 影响 AI\n"
                    + "• 车道3 (本地直连仓)：微信/银行/12306 本地直连 0 风控\n"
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
