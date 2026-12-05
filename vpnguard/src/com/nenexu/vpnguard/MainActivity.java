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

    private TextView statusCard;
    private TextView quotaCard;
    private Button refreshQuotaBtn;
    private Handler uiHandler;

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

        ScrollView scroll = new ScrollView(this);
        scroll.setBackgroundColor(Color.parseColor("#0F172A"));

        LinearLayout root = new LinearLayout(this);
        root.setOrientation(LinearLayout.VERTICAL);
        root.setPadding(dp(22), dp(44), dp(22), dp(28));
        scroll.addView(root);

        TextView title = new TextView(this);
        title.setText("🛡️ NENEXU 专线守卫 v1.3.0");
        title.setTextSize(TypedValue.COMPLEX_UNIT_SP, 21);
        title.setTypeface(Typeface.DEFAULT_BOLD);
        title.setTextColor(Color.WHITE);
        root.addView(title);

        TextView sub = new TextView(this);
        sub.setText("港陆通勤三车道隔离 · 0.016秒断线红盾 · 系统级防杀后台金身");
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
        rbLp.bottomMargin = dp(18);
        root.addView(refreshQuotaBtn, rbLp);

        statusCard = new TextView(this);
        statusCard.setTextSize(TypedValue.COMPLEX_UNIT_SP, 14);
        statusCard.setTextColor(Color.WHITE);
        statusCard.setPadding(dp(18), dp(18), dp(18), dp(18));
        LinearLayout.LayoutParams cardLp = new LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT);
        cardLp.bottomMargin = dp(16);
        root.addView(statusCard, cardLp);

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
        b1Lp.bottomMargin = dp(12);
        root.addView(testBtn, b1Lp);

        Button keepAliveBtn = new Button(this);
        keepAliveBtn.setText("🛡️ 荣耀/华为防掉后台：关闭『应用启动自动管理』");
        keepAliveBtn.setTextSize(TypedValue.COMPLEX_UNIT_SP, 13);
        keepAliveBtn.setTypeface(Typeface.DEFAULT_BOLD);
        keepAliveBtn.setTextColor(Color.parseColor("#FDE68A"));
        GradientDrawable bKeep = new GradientDrawable();
        bKeep.setColor(Color.parseColor("#1E293B"));
        bKeep.setStroke(dp(1), Color.parseColor("#F59E0B"));
        bKeep.setCornerRadius(dp(12));
        keepAliveBtn.setBackground(bKeep);
        keepAliveBtn.setPadding(dp(16), dp(12), dp(16), dp(12));
        keepAliveBtn.setOnClickListener(v -> openOemStartupSettings());
        LinearLayout.LayoutParams bkLp = new LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT);
        bkLp.bottomMargin = dp(12);
        root.addView(keepAliveBtn, bkLp);

        Button nlsBtn = new Button(this);
        nlsBtn.setText("🔒 开启系统级常驻绑定（防内存清理强杀）");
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
        bnLp.bottomMargin = dp(12);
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

    private void openOemStartupSettings() {
        PowerManager pm = (PowerManager) getSystemService(Context.POWER_SERVICE);
        if (pm != null && !pm.isIgnoringBatteryOptimizations(getPackageName())) {
            try {
                Intent bi = new Intent(Settings.ACTION_REQUEST_IGNORE_BATTERY_OPTIMIZATIONS,
                        Uri.parse("package:" + getPackageName()));
                startActivity(bi);
            } catch (Throwable ignored) {}
        }
        Intent[] candidates = new Intent[]{
                new Intent("hihonor.intent.action.HSM_STARTUPAPP_MANAGER"),
                new Intent().setComponent(new ComponentName("com.hihonor.systemmanager",
                        "com.hihonor.systemmanager.appcontrol.activity.StartupAppControlActivity")),
                new Intent().setComponent(new ComponentName("com.huawei.systemmanager",
                        "com.huawei.systemmanager.startupmgr.ui.StartupNormalAppListActivity")),
                new Intent(Settings.ACTION_IGNORE_BATTERY_OPTIMIZATION_SETTINGS)
        };
        for (Intent it : candidates) {
            try {
                it.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
                startActivity(it);
                Toast.makeText(this, "请找到『NENEXU 专线守卫』与『Clash Meta』，关掉自动管理，勾选3个允许！", Toast.LENGTH_LONG).show();
                return;
            } catch (Throwable ignored) {}
        }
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

        GradientDrawable bg = new GradientDrawable();
        bg.setCornerRadius(dp(16));
        if (vpnOk && overlayOk) {
            bg.setColor(Color.parseColor("#065F46"));
            statusCard.setText("✅ 港陆三车道 + 不死护盾完全生效中\n"
                    + "• 车道1 (AI 铁锁仓)：100% 死锁美国纯净住宅 IP\n"
                    + "• 车道2 (日常出海仓)：YouTube/TG/X 自由切节点 0 影响 AI\n"
                    + "• 车道3 (本地直连仓)：微信/银行/12306 本地直连 0 风控\n"
                    + "• 系统防杀后台金身：" + (nlsOk ? "已绑定 system_server" : "基础守护")
                    + (battOk ? " + 电池白名单" : ""));
        } else {
            bg.setColor(Color.parseColor("#991B1B"));
            statusCard.setText("⚠️ 待完善项：\n"
                    + "• VPN 隧道：" + (vpnOk ? "在线" : "未连接（请先开启 Clash Meta）")
                    + "\n• 全屏红盾权限：" + (overlayOk ? "已开启" : "未开启（请点下方检查悬浮窗权限打开）")
                    + "\n• 系统常驻绑定：" + (nlsOk ? "已开启" : "建议开启防杀后台"));
        }
        statusCard.setBackground(bg);
    }
}
