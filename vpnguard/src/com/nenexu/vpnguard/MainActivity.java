package com.nenexu.vpnguard;

import android.app.Activity;
import android.app.AlertDialog;
import android.content.ClipData;
import android.content.ClipboardManager;
import android.content.ComponentName;
import android.content.Context;
import android.content.Intent;
import android.content.SharedPreferences;
import android.content.pm.PackageManager;
import android.graphics.Color;
import android.graphics.Typeface;
import android.graphics.drawable.GradientDrawable;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.os.PowerManager;
import android.os.SystemClock;
import android.provider.Settings;
import android.util.Base64;
import android.util.Log;
import android.util.TypedValue;
import android.view.Gravity;
import android.widget.Button;
import android.widget.EditText;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.TextView;
import android.widget.Toast;
import java.io.ByteArrayOutputStream;
import java.io.InputStream;
import java.net.HttpURLConnection;
import java.net.Inet4Address;
import java.net.InetAddress;
import java.net.NetworkInterface;
import java.net.URL;
import java.nio.charset.StandardCharsets;
import java.text.SimpleDateFormat;
import java.util.ArrayList;
import java.util.Date;
import java.util.Enumeration;
import java.util.HashMap;
import java.util.HashSet;
import java.util.Iterator;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Set;
import java.util.TimeZone;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.TimeUnit;
import java.util.regex.Matcher;
import java.util.regex.Pattern;
import org.json.JSONArray;
import org.json.JSONObject;

public class MainActivity extends Activity {
    private static final String TAG = "NENEXU_GUARD";
    private static final String PREFS = "nenexu_guard_prefs";
    private static final String LIVE_PREFS = "nenexu_live_traffic_v2";
    private static final String KEY_SUB_URL = "quota_sub_url";
    private static final String KEY_LAST_QUOTA = "last_quota_summary";
    private static final String KEY_LAST_USED_BYTES = "last_used_bytes";
    private static final String KEY_TAILNET_TEXT = "tailnet_devices_text";
    private static final String KEY_LIVE_NAV_APPS_JSON = "tailnet_live_nav_apps_v22";
    private static final String KEY_LIVE_NAV_DEVS_JSON = "tailnet_live_nav_devs_v22";
    private static final String KEY_LIVE_NAV_SYNC_TIME = "tailnet_live_nav_sync_time";
    private static final long IP_RADAR_INTERVAL_MS = 30_000L;
    private static final String CLASH_PKG = "com.github.metacubex.clash.meta";
    private static final String CLASH_API_CONNS = "http://" + "127.0.0.1:9090/connections";

    private static final String[][] AI_BUCKETS = new String[][]{
            {"gemini", "Gemini (含Google底座)"},
            {"claude", "Claude"},
            {"chatgpt", "ChatGPT / Codex"},
            {"grok", "Grok"},
            {"perplexity", "Perplexity"},
            {"copilot", "Copilot"},
            {"browser_ai", "浏览器 AI 网页 (Claude/GPT/Gemini)"},
            {"other_ai", "其他 AI 住宅通道请求"}
    };

    private static final String[][] BYPASS_BUCKETS = new String[][]{
            {"youtube", "YouTube 视频"},
            {"photos", "Google 相册备份"},
            {"play_dl", "Play 商店 / 谷歌底座免流"},
            {"hk_lock", "币安 / 连登 / 港区家宽仓"},
            {"direct_cn", "微信 / 音乐 / 国内直连"},
            {"daily_other", "全球日常网页 / 其他免流"}
    };

    private static final Object TRACKER_LOCK = new Object();
    private static final Map<String, Long> seenConnBytes = new HashMap<>();
    private static long lastGlobalClashBytes = -1L;
    private static long lastPollElapsedMs = 0L;
    public static volatile boolean clashApiReachable = false;
    public static volatile int activeConnCount = 0;
    public static volatile String lastClashPollTime = "--:--:--";

    private TextView statusCard;
    private TextView quotaCard;
    private TextView appLedgerCard;
    private TextView oemGuideCard;
    private TextView ipRadarHeaderView;
    private LinearLayout ipRadarRowsLayout;
    private Button ipRadarRefreshBtn;
    private LinearLayout tailnetRowsLayout;
    private TextView tailnetSubHintView;
    private Button tabCoreAppsBtn;
    private Button tabAllAppsBtn;
    private Button tabDevicesBtn;
    private int currentTailnetTab = 0; // 0=Core Apps, 1=All Apps, 2=Device Pure IPs
    private volatile boolean navSyncRunning = false;
    private Button refreshQuotaBtn;
    private Handler uiHandler;
    private volatile boolean ipRadarRunning = false;

    private final Runnable ipRadarTick = new Runnable() {
        @Override
        public void run() {
            refreshMultiSourceIpRadarAsync();
            renderTailnetDirectoryCard();
            if (uiHandler != null) {
                uiHandler.postDelayed(this, IP_RADAR_INTERVAL_MS);
            }
        }
    };

    private final Runnable liveLedgerTick = new Runnable() {
        @Override
        public void run() {
            refreshStatus();
            refreshAppLedgerAsync(false);
            if (uiHandler != null) {
                uiHandler.postDelayed(this, 2000L);
            }
        }
    };

    private static String todayKey() {
        SimpleDateFormat sdf = new SimpleDateFormat("yyyy-MM-dd", Locale.US);
        sdf.setTimeZone(TimeZone.getTimeZone("Asia/Shanghai"));
        return sdf.format(new Date());
    }

    private static String nowClockStr() {
        SimpleDateFormat sdf = new SimpleDateFormat("HH:mm:ss", Locale.US);
        sdf.setTimeZone(TimeZone.getTimeZone("Asia/Shanghai"));
        return sdf.format(new Date());
    }

    private static String classifyAiBucket(String pkg, String host) {
        String p = pkg == null ? "" : pkg.toLowerCase(Locale.US);
        String h = host == null ? "" : host.toLowerCase(Locale.US);
        if (p.contains("bard") || p.contains("googlequicksearchbox")) return "gemini";
        if (p.contains("claude") || p.contains("anthropic")) return "claude";
        if (p.contains("chatgpt") || p.contains("openai")) return "chatgpt";
        if (p.contains("grok")) return "grok";
        if (p.contains("perplexity")) return "perplexity";
        if (p.contains("copilot")) return "copilot";
        if (p.contains("chrome") || p.contains("emmx") || p.contains("browser") || p.contains("firefox") || p.contains("via")) {
            return "browser_ai";
        }
        if (h.contains("gemini.google") || h.contains("robin-pa.googleapis") || h.contains("aistudio.google")) return "gemini";
        if (h.contains("claude.ai") || h.contains("anthropic.com")) return "claude";
        if (h.contains("chatgpt.com") || h.contains("openai.com") || h.contains("oaistatic.com")) return "chatgpt";
        if (h.contains("grok.com") || h.contains("x.ai")) return "grok";
        if (h.contains("perplexity.ai")) return "perplexity";
        return "other_ai";
    }

    private static String classifyBypassBucket(String pkg, String host, String chainsStr) {
        String p = pkg == null ? "" : pkg.toLowerCase(Locale.US);
        String h = host == null ? "" : host.toLowerCase(Locale.US);
        if (chainsStr.contains("加密与港区")) return "hk_lock";
        if (p.contains("youtube") || h.contains("googlevideo") || h.contains("youtube")) return "youtube";
        if (p.contains("apps.photos") || h.contains("photos.googleapis")) return "photos";
        if (p.contains("vending") || p.contains("gms") || h.contains("gvt1.com") || h.contains("googleapis.com")) return "play_dl";
        if (chainsStr.contains("本地与国内") || chainsStr.contains("DIRECT")) return "direct_cn";
        return "daily_other";
    }

    public static void pollClashLiveTraffic(Context ctx, boolean force) {
        synchronized (TRACKER_LOCK) {
            long nowEl = SystemClock.elapsedRealtime();
            if (!force && lastPollElapsedMs > 0L && (nowEl - lastPollElapsedMs) < 500L) {
                return;
            }
            lastPollElapsedMs = nowEl;

            HttpURLConnection conn = null;
            try {
                conn = (HttpURLConnection) new URL(CLASH_API_CONNS).openConnection();
                conn.setRequestMethod("GET");
                conn.setConnectTimeout(1200);
                conn.setReadTimeout(1500);
                int code = conn.getResponseCode();
                if (code != 200) {
                    clashApiReachable = false;
                    return;
                }
                InputStream is = conn.getInputStream();
                ByteArrayOutputStream bos = new ByteArrayOutputStream();
                byte[] buf = new byte[8192];
                int n;
                while ((n = is.read(buf)) != -1) {
                    bos.write(buf, 0, n);
                }
                is.close();
                String raw = new String(bos.toByteArray(), StandardCharsets.UTF_8);

                JSONObject root = new JSONObject(raw);
                long dlTotal = root.optLong("downloadTotal", 0L);
                long ulTotal = root.optLong("uploadTotal", 0L);
                long sumGlobal = dlTotal + ulTotal;

                SharedPreferences lp = ctx.getSharedPreferences(LIVE_PREFS, Context.MODE_PRIVATE);
                String today = todayKey();
                String savedDay = lp.getString("day_key", "");
                SharedPreferences.Editor ed = lp.edit();

                if (!today.equals(savedDay)) {
                    for (String k : lp.getAll().keySet()) {
                        if (k.startsWith("today_")) {
                            ed.remove(k);
                        }
                    }
                    ed.putString("day_key", today);
                }

                long globalDelta = 0L;
                if (lastGlobalClashBytes >= 0L && sumGlobal >= lastGlobalClashBytes) {
                    globalDelta = sumGlobal - lastGlobalClashBytes;
                } else if (lastGlobalClashBytes > sumGlobal) {
                    seenConnBytes.clear();
                }
                lastGlobalClashBytes = sumGlobal;

                if (globalDelta > 0L) {
                    long prevTG = lp.getLong("today_clash_global", 0L);
                    long prevCG = lp.getLong("cumul_clash_global", 0L);
                    ed.putLong("today_clash_global", prevTG + globalDelta);
                    ed.putLong("cumul_clash_global", prevCG + globalDelta);
                }

                JSONArray conns = root.optJSONArray("connections");
                Set<String> currentIds = new HashSet<>();
                Map<String, Long> addToday = new HashMap<>();
                Map<String, Long> addCumul = new HashMap<>();
                PackageManager pm = ctx.getPackageManager();

                if (conns != null) {
                    activeConnCount = conns.length();
                    for (int i = 0; i < conns.length(); i++) {
                        JSONObject c = conns.optJSONObject(i);
                        if (c == null) continue;
                        String id = c.optString("id", "");
                        if (id.isEmpty()) continue;
                        currentIds.add(id);

                        long up = c.optLong("upload", 0L);
                        long down = c.optLong("download", 0L);
                        long curBytes = up + down;
                        Long prevObj = seenConnBytes.get(id);
                        long delta = (prevObj == null) ? curBytes : Math.max(0L, curBytes - prevObj);
                        seenConnBytes.put(id, curBytes);
                        if (delta <= 0L) continue;

                        JSONArray chains = c.optJSONArray("chains");
                        String chainsStr = chains != null ? chains.toString() : "";
                        JSONObject meta = c.optJSONObject("metadata");
                        String proc = meta != null ? meta.optString("process", "") : "";
                        String host = meta != null ? meta.optString("host", "") : "";
                        if (host.isEmpty() && meta != null) {
                            host = meta.optString("sniffHost", "");
                        }
                        int uid = meta != null ? meta.optInt("uid", 0) : 0;
                        if (proc.isEmpty() && uid > 1000) {
                            try {
                                String[] pkgs = pm.getPackagesForUid(uid);
                                if (pkgs != null && pkgs.length > 0) proc = pkgs[0];
                            } catch (Throwable ignored) {}
                        }

                        boolean isAiLane = chainsStr.contains("AI 纯净住宅")
                                || chainsStr.contains("AT&T")
                                || chainsStr.contains("RESIP");

                        if (isAiLane) {
                            String b = classifyAiBucket(proc, host);
                            acc(addToday, "today_ai_total", delta);
                            acc(addCumul, "cumul_ai_total", delta);
                            acc(addToday, "today_ai_" + b, delta);
                            acc(addCumul, "cumul_ai_" + b, delta);
                        } else {
                            String b = classifyBypassBucket(proc, host, chainsStr);
                            acc(addToday, "today_bypass_total", delta);
                            acc(addCumul, "cumul_bypass_total", delta);
                            acc(addToday, "today_bp_" + b, delta);
                            acc(addCumul, "cumul_bp_" + b, delta);
                        }
                    }
                } else {
                    activeConnCount = 0;
                }

                // Prune closed connections so map never grows unbounded
                Iterator<String> it = seenConnBytes.keySet().iterator();
                while (it.hasNext()) {
                    if (!currentIds.contains(it.next())) {
                        it.remove();
                    }
                }

                for (Map.Entry<String, Long> e : addToday.entrySet()) {
                    long base = savedDay.equals(today) ? lp.getLong(e.getKey(), 0L) : 0L;
                    ed.putLong(e.getKey(), base + e.getValue());
                }
                for (Map.Entry<String, Long> e : addCumul.entrySet()) {
                    ed.putLong(e.getKey(), lp.getLong(e.getKey(), 0L) + e.getValue());
                }
                ed.apply();

                clashApiReachable = true;
                lastClashPollTime = nowClockStr();
            } catch (Throwable t) {
                clashApiReachable = false;
                Log.w(TAG, "pollClashLiveTraffic err: " + t.getMessage());
            } finally {
                if (conn != null) {
                    try { conn.disconnect(); } catch (Throwable ignored) {}
                }
            }
        }
    }

    private static void acc(Map<String, Long> m, String k, long v) {
        Long p = m.get(k);
        m.put(k, (p == null ? 0L : p) + v);
    }

    private static String fmtBytesLive(long bytes) {
        if (bytes >= 1024L * 1024L * 1024L) {
            return String.format(Locale.CHINA, "%.2f GiB", bytes / (1024.0 * 1024.0 * 1024.0));
        } else if (bytes >= 1024L * 1024L) {
            return String.format(Locale.CHINA, "%.2f MB", bytes / (1024.0 * 1024.0));
        } else if (bytes >= 1024L) {
            return String.format(Locale.CHINA, "%.1f KB", bytes / 1024.0);
        }
        return bytes + " B";
    }

    private void refreshAppLedgerAsync(final boolean force) {
        final Context appCtx = getApplicationContext();
        new Thread(() -> {
            pollClashLiveTraffic(appCtx, force);
            String text = buildLedgerReportText(appCtx);
            uiHandler.post(() -> appLedgerCard.setText(text));
        }).start();
    }

    private String buildLedgerReportText(Context ctx) {
        SharedPreferences lp = ctx.getSharedPreferences(LIVE_PREFS, Context.MODE_PRIVATE);
        SharedPreferences sp = ctx.getSharedPreferences(PREFS, Context.MODE_PRIVATE);
        PackageManager pm = ctx.getPackageManager();

        long todayAiTotal = lp.getLong("today_ai_total", 0L);
        long cumulAiTotal = lp.getLong("cumul_ai_total", 0L);
        long todayBypassTotal = lp.getLong("today_bypass_total", 0L);
        long cumulBypassTotal = lp.getLong("cumul_bypass_total", 0L);
        long subUsedBytes = sp.getLong(KEY_LAST_USED_BYTES, 0L);

        StringBuilder sb = new StringBuilder();
        if (clashApiReachable) {
            sb.append("⚡ 实时内核级账本 (每2秒自动刷新 · ").append(lastClashPollTime)
                    .append(" · 活跃连接 ").append(activeConnCount).append(")\n");
        } else {
            sb.append("⚠️ 尚未接通 Clash Meta 实时内核端口 (127.0.0.1:9090)\n")
                    .append("请确认 Clash Meta 已启动，且『设置 → 覆写 → External Controller』填有 127.0.0.1:9090\n");
        }
        sb.append("────────────────────────\n");
        sb.append("🎯 今日这台设备消耗 200G 住宅额度：").append(fmtBytesLive(todayAiTotal))
                .append("  (本机累计 ").append(fmtBytesLive(cumulAiTotal)).append(")\n");
        sb.append("🛡️ 今日已旁路免流省下额度：").append(fmtBytesLive(todayBypassTotal))
                .append("  (0 扣 200G，累计省 ").append(fmtBytesLive(cumulBypassTotal)).append(")\n\n");

        sb.append("【🔒 移动端 100% 走 200G 美国住宅专线的 AI 明细】\n");
        sb.append("(注：手机/平板上 Gemini、Claude、ChatGPT/Codex 全走美国纯净住宅 IP)\n");

        for (String[] item : AI_BUCKETS) {
            String key = item[0];
            String label = item[1];
            long tVal = lp.getLong("today_ai_" + key, 0L);
            long cVal = lp.getLong("cumul_ai_" + key, 0L);
            boolean show = cVal > 0L || tVal > 0L || isCoreAiInstalled(pm, key);
            if (show) {
                sb.append("• ").append(label).append("：今日 ")
                        .append(fmtBytesLive(tVal))
                        .append("  |  累计 ").append(fmtBytesLive(cVal)).append("\n");
            }
        }

        sb.append("\n【⚖️ 200G 共用总池归属对账】\n");
        sb.append("• 本台设备累计用掉 200G 额度：").append(fmtBytesLive(cumulAiTotal)).append("\n");
        if (subUsedBytes > 0L) {
            long otherBytes = Math.max(0L, subUsedBytes - cumulAiTotal);
            sb.append("• 其他设备 / 朋友共用消耗：").append(fmtBytesLive(otherBytes)).append("\n");
        }

        sb.append("\n【🌐 已自动分流免流项目 (实证 0 消耗 200G 住宅池)】\n");
        int shownBp = 0;
        for (String[] item : BYPASS_BUCKETS) {
            String key = item[0];
            String label = item[1];
            long tVal = lp.getLong("today_bp_" + key, 0L);
            long cVal = lp.getLong("cumul_bp_" + key, 0L);
            if (cVal > 0L || tVal > 0L || shownBp < 3) {
                sb.append("• ").append(label).append("：今日 ")
                        .append(fmtBytesLive(tVal)).append(" → 0耗住宅\n");
                shownBp++;
            }
        }
        return sb.toString().trim();
    }

    private boolean isCoreAiInstalled(PackageManager pm, String bucketKey) {
        String[] pkgs;
        if ("gemini".equals(bucketKey)) {
            pkgs = new String[]{"com.google.android.apps.bard", "com.google.android.googlequicksearchbox"};
        } else if ("claude".equals(bucketKey)) {
            pkgs = new String[]{"com.anthropic.claude"};
        } else if ("chatgpt".equals(bucketKey)) {
            pkgs = new String[]{"com.openai.chatgpt"};
        } else if ("grok".equals(bucketKey)) {
            pkgs = new String[]{"ai.x.grok"};
        } else if ("perplexity".equals(bucketKey)) {
            pkgs = new String[]{"ai.perplexity.app.android"};
        } else if ("browser_ai".equals(bucketKey)) {
            pkgs = new String[]{"com.android.chrome"};
        } else {
            return false;
        }
        for (String p : pkgs) {
            try {
                pm.getApplicationInfo(p, 0);
                return true;
            } catch (PackageManager.NameNotFoundException ignored) {}
        }
        return false;
    }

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
        title.setText("🛡️ NENEXU 专线守卫 v2.2.0");
        title.setTextSize(TypedValue.COMPLEX_UNIT_SP, 21);
        title.setTypeface(Typeface.DEFAULT_BOLD);
        title.setTextColor(Color.WHITE);
        root.addView(title);

        TextView sub = new TextView(this);
        sub.setText("V5.2 五车道隔离 · 9090 秒级对账 · 多源防 DNS 雷达 · 全量 Tailscale 应用与设备 IP");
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
        appLedgerCard.setText("⚡ 正在连接 Clash Meta (127.0.0.1:9090) 实时分应用账本…");
        LinearLayout.LayoutParams lLp = new LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT);
        lLp.bottomMargin = dp(12);
        root.addView(appLedgerCard, lLp);

        refreshQuotaBtn = new Button(this);
        refreshQuotaBtn.setText("🔄 立即刷新 200G 总池与本机实时分应用账本");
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
            refreshAppLedgerAsync(true);
        });
        LinearLayout.LayoutParams rbLp = new LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT);
        rbLp.bottomMargin = dp(16);
        root.addView(refreshQuotaBtn, rbLp);

        // --- NEW CARD 1: Multi-Source Public Exit & Anti-DNS-Failure Auto-Refresh Radar ---
        LinearLayout radarBox = new LinearLayout(this);
        radarBox.setOrientation(LinearLayout.VERTICAL);
        radarBox.setPadding(dp(16), dp(15), dp(16), dp(15));
        GradientDrawable radarBg = new GradientDrawable();
        radarBg.setColor(Color.parseColor("#172554"));
        radarBg.setStroke(dp(1), Color.parseColor("#60A5FA"));
        radarBg.setCornerRadius(dp(16));
        radarBox.setBackground(radarBg);

        ipRadarHeaderView = new TextView(this);
        ipRadarHeaderView.setText("🌐 多源出口与防 DNS 故障定时雷达 (每30秒自动刷新 · 点行复制 IP)");
        ipRadarHeaderView.setTextSize(TypedValue.COMPLEX_UNIT_SP, 13);
        ipRadarHeaderView.setTypeface(Typeface.DEFAULT_BOLD);
        ipRadarHeaderView.setTextColor(Color.parseColor("#93C5FD"));
        radarBox.addView(ipRadarHeaderView);

        ipRadarRowsLayout = new LinearLayout(this);
        ipRadarRowsLayout.setOrientation(LinearLayout.VERTICAL);
        LinearLayout.LayoutParams rrLp = new LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT);
        rrLp.topMargin = dp(8);
        rrLp.bottomMargin = dp(8);
        radarBox.addView(ipRadarRowsLayout, rrLp);

        ipRadarRefreshBtn = new Button(this);
        ipRadarRefreshBtn.setText("⚡ 立即并发校对 5 大独立测速源 (含免 DNS 纯 IP 探针)");
        ipRadarRefreshBtn.setTextSize(TypedValue.COMPLEX_UNIT_SP, 13);
        ipRadarRefreshBtn.setTextColor(Color.WHITE);
        GradientDrawable rBtnBg = new GradientDrawable();
        rBtnBg.setColor(Color.parseColor("#1D4ED8"));
        rBtnBg.setCornerRadius(dp(10));
        ipRadarRefreshBtn.setBackground(rBtnBg);
        ipRadarRefreshBtn.setPadding(dp(12), dp(9), dp(12), dp(9));
        ipRadarRefreshBtn.setOnClickListener(v -> refreshMultiSourceIpRadarAsync());
        radarBox.addView(ipRadarRefreshBtn);

        LinearLayout.LayoutParams radarBoxLp = new LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT);
        radarBoxLp.bottomMargin = dp(14);
        root.addView(radarBox, radarBoxLp);

        // --- NEW CARD 2: Tailscale All Applications (IP:Port) & Fixed Mesh Devices Directory ---
        LinearLayout tsBox = new LinearLayout(this);
        tsBox.setOrientation(LinearLayout.VERTICAL);
        tsBox.setPadding(dp(16), dp(15), dp(16), dp(15));
        GradientDrawable tsBg = new GradientDrawable();
        tsBg.setColor(Color.parseColor("#1E293B"));
        tsBg.setStroke(dp(1), Color.parseColor("#A78BFA"));
        tsBg.setCornerRadius(dp(16));
        tsBox.setBackground(tsBg);

        TextView tsTitle = new TextView(this);
        tsTitle.setText("🔗 Tailscale 全量内网应用与设备 IP 总表 (点行复制 · 点『打开』直达)");
        tsTitle.setTextSize(TypedValue.COMPLEX_UNIT_SP, 13);
        tsTitle.setTypeface(Typeface.DEFAULT_BOLD);
        tsTitle.setTextColor(Color.parseColor("#DDD6FE"));
        tsBox.addView(tsTitle);

        tailnetSubHintView = new TextView(this);
        tailnetSubHintView.setText("免开 Tailscale App！Clash 已内置组网，自动同步中轴全部内网应用端口与固定 100.x 设备 IP：");
        tailnetSubHintView.setTextSize(TypedValue.COMPLEX_UNIT_SP, 11);
        tailnetSubHintView.setTextColor(Color.parseColor("#94A3B8"));
        LinearLayout.LayoutParams thLp = new LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT);
        thLp.topMargin = dp(4);
        thLp.bottomMargin = dp(8);
        tsBox.addView(tailnetSubHintView, thLp);

        LinearLayout tabRow = new LinearLayout(this);
        tabRow.setOrientation(LinearLayout.HORIZONTAL);
        LinearLayout.LayoutParams trLp = new LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT);
        trLp.bottomMargin = dp(8);

        tabCoreAppsBtn = new Button(this);
        tabCoreAppsBtn.setText("⭐ 常用应用");
        tabCoreAppsBtn.setTextSize(TypedValue.COMPLEX_UNIT_SP, 11);
        tabCoreAppsBtn.setAllCaps(false);
        tabCoreAppsBtn.setPadding(dp(6), dp(7), dp(6), dp(7));
        tabCoreAppsBtn.setOnClickListener(v -> {
            currentTailnetTab = 0;
            renderTailnetDirectoryCard();
        });
        LinearLayout.LayoutParams tLp1 = new LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, 1.0f);
        tLp1.rightMargin = dp(5);
        tabRow.addView(tabCoreAppsBtn, tLp1);

        tabAllAppsBtn = new Button(this);
        tabAllAppsBtn.setText("🖥️ 全部应用");
        tabAllAppsBtn.setTextSize(TypedValue.COMPLEX_UNIT_SP, 11);
        tabAllAppsBtn.setAllCaps(false);
        tabAllAppsBtn.setPadding(dp(6), dp(7), dp(6), dp(7));
        tabAllAppsBtn.setOnClickListener(v -> {
            currentTailnetTab = 1;
            renderTailnetDirectoryCard();
        });
        LinearLayout.LayoutParams tLp2 = new LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, 1.0f);
        tLp2.rightMargin = dp(5);
        tabRow.addView(tabAllAppsBtn, tLp2);

        tabDevicesBtn = new Button(this);
        tabDevicesBtn.setText("📡 设备纯IP");
        tabDevicesBtn.setTextSize(TypedValue.COMPLEX_UNIT_SP, 11);
        tabDevicesBtn.setAllCaps(false);
        tabDevicesBtn.setPadding(dp(6), dp(7), dp(6), dp(7));
        tabDevicesBtn.setOnClickListener(v -> {
            currentTailnetTab = 2;
            renderTailnetDirectoryCard();
        });
        LinearLayout.LayoutParams tLp3 = new LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, 1.0f);
        tabRow.addView(tabDevicesBtn, tLp3);
        tsBox.addView(tabRow, trLp);

        tailnetRowsLayout = new LinearLayout(this);
        tailnetRowsLayout.setOrientation(LinearLayout.VERTICAL);
        tsBox.addView(tailnetRowsLayout);

        LinearLayout tsBtnRow = new LinearLayout(this);
        tsBtnRow.setOrientation(LinearLayout.HORIZONTAL);
        LinearLayout.LayoutParams tbrLp = new LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT);
        tbrLp.topMargin = dp(8);

        Button syncNavBtn = new Button(this);
        syncNavBtn.setText("🔄 同步全部应用");
        syncNavBtn.setTextSize(TypedValue.COMPLEX_UNIT_SP, 11);
        syncNavBtn.setTextColor(Color.WHITE);
        GradientDrawable sbBg = new GradientDrawable();
        sbBg.setColor(Color.parseColor("#0284C7"));
        sbBg.setCornerRadius(dp(10));
        syncNavBtn.setBackground(sbBg);
        syncNavBtn.setOnClickListener(v -> syncLiveTailnetAppsFromNavAsync(false));
        LinearLayout.LayoutParams thirdLp0 = new LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, 1.05f);
        thirdLp0.rightMargin = dp(5);
        tsBtnRow.addView(syncNavBtn, thirdLp0);

        Button pasteTsBtn = new Button(this);
        pasteTsBtn.setText("📋 粘贴导入");
        pasteTsBtn.setTextSize(TypedValue.COMPLEX_UNIT_SP, 11);
        pasteTsBtn.setTextColor(Color.WHITE);
        GradientDrawable pbBg = new GradientDrawable();
        pbBg.setColor(Color.parseColor("#6D28D9"));
        pbBg.setCornerRadius(dp(10));
        pasteTsBtn.setBackground(pbBg);
        pasteTsBtn.setOnClickListener(v -> importTailnetFromClipboard());
        LinearLayout.LayoutParams halfLp1 = new LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, 0.95f);
        halfLp1.rightMargin = dp(5);
        tsBtnRow.addView(pasteTsBtn, halfLp1);

        Button editTsBtn = new Button(this);
        editTsBtn.setText("✏️ 自定义编辑");
        editTsBtn.setTextSize(TypedValue.COMPLEX_UNIT_SP, 11);
        editTsBtn.setTextColor(Color.parseColor("#E2E8F0"));
        GradientDrawable ebBg = new GradientDrawable();
        ebBg.setColor(Color.parseColor("#334155"));
        ebBg.setCornerRadius(dp(10));
        editTsBtn.setBackground(ebBg);
        editTsBtn.setOnClickListener(v -> showEditTailnetDialog());
        LinearLayout.LayoutParams halfLp2 = new LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, 0.95f);
        tsBtnRow.addView(editTsBtn, halfLp2);

        tsBox.addView(tsBtnRow, tbrLp);
        LinearLayout.LayoutParams tsBoxLp = new LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT);
        tsBoxLp.bottomMargin = dp(14);
        root.addView(tsBox, tsBoxLp);
        renderTailnetDirectoryCard();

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
        SharedPreferences.Editor ed = getSharedPreferences(PREFS, Context.MODE_PRIVATE).edit();
        boolean changed = false;
        String subUrl = intent.getStringExtra("quota_sub_url");
        if (subUrl != null && subUrl.startsWith("https://")) {
            ed.putString(KEY_SUB_URL, subUrl.trim());
            changed = true;
        }
        String tailnetB64 = intent.getStringExtra("tailnet_b64");
        if (tailnetB64 != null && !tailnetB64.isEmpty()) {
            try {
                String decoded = new String(Base64.decode(tailnetB64, Base64.DEFAULT), StandardCharsets.UTF_8);
                String normalized = parseAnyTailnetInput(decoded);
                if (!normalized.isEmpty()) {
                    ed.putString(KEY_TAILNET_TEXT, normalized);
                    changed = true;
                }
            } catch (Throwable ignored) {}
        }
        if (changed) {
            ed.apply();
            if (tailnetRowsLayout != null) {
                renderTailnetDirectoryCard();
            }
        }
    }

    @Override
    protected void onResume() {
        super.onResume();
        refreshStatus();
        fetchQuotaAsync();
        syncLiveTailnetAppsFromNavAsync(true);
        uiHandler.removeCallbacks(liveLedgerTick);
        uiHandler.post(liveLedgerTick);
        uiHandler.removeCallbacks(ipRadarTick);
        uiHandler.post(ipRadarTick);
    }

    @Override
    protected void onPause() {
        super.onPause();
        if (uiHandler != null) {
            uiHandler.removeCallbacks(liveLedgerTick);
            uiHandler.removeCallbacks(ipRadarTick);
        }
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

    private static String httpGetQuick(String urlStr, int timeoutMs) throws Exception {
        HttpURLConnection c = null;
        try {
            c = (HttpURLConnection) new URL(urlStr).openConnection();
            c.setRequestMethod("GET");
            c.setRequestProperty("User-Agent", "Mozilla/5.0 (Android 16; Mobile)");
            c.setConnectTimeout(timeoutMs);
            c.setReadTimeout(timeoutMs);
            int code = c.getResponseCode();
            if (code < 200 || code >= 400) {
                throw new RuntimeException("HTTP " + code);
            }
            InputStream is = c.getInputStream();
            ByteArrayOutputStream bos = new ByteArrayOutputStream();
            byte[] buf = new byte[4096];
            int n;
            while ((n = is.read(buf)) != -1) {
                bos.write(buf, 0, n);
            }
            is.close();
            return new String(bos.toByteArray(), StandardCharsets.UTF_8);
        } finally {
            if (c != null) {
                try { c.disconnect(); } catch (Throwable ignored) {}
            }
        }
    }

    private static String[] parseCfTrace(String raw) {
        String ip = "";
        String loc = "";
        String colo = "";
        for (String line : raw.split("\n")) {
            int eq = line.indexOf('=');
            if (eq > 0) {
                String k = line.substring(0, eq).trim();
                String v = line.substring(eq + 1).trim();
                if ("ip".equals(k)) ip = v;
                else if ("loc".equals(k)) loc = v;
                else if ("colo".equals(k)) colo = v;
            }
        }
        String meta = (loc + (colo.isEmpty() ? "" : "/" + colo)).trim();
        return new String[]{ip, meta};
    }

    private static class ProbeItem {
        final String title;
        String ip = "";
        String detail = "检测中…";
        boolean ok = false;

        ProbeItem(String title) {
            this.title = title;
        }
    }

    private void refreshMultiSourceIpRadarAsync() {
        if (ipRadarRunning) return;
        ipRadarRunning = true;
        if (ipRadarRefreshBtn != null) {
            ipRadarRefreshBtn.setEnabled(false);
            ipRadarRefreshBtn.setText("⏳ 正在并发探测 5 大独立源 (防 DNS 误报)…");
        }

        new Thread(() -> {
            final ProbeItem pClaude = new ProbeItem("🇺🇸 Claude 专线源 (claude.ai)");
            final ProbeItem pChatgpt = new ProbeItem("🤖 ChatGPT 源 (chatgpt.com)");
            final ProbeItem pGlobal = new ProbeItem("🌏 海外通用源 (cloudflare/ipify)");
            final ProbeItem pRawIp = new ProbeItem("🔍 免 DNS 纯 IP 源 (1.0.0.1 直探)");
            final ProbeItem pCnDirect = new ProbeItem("🇨🇳 国内/本地直连源 (B站/IPIP)");

            ExecutorService pool = Executors.newFixedThreadPool(5);
            CountDownLatch latch = new CountDownLatch(5);

            pool.execute(() -> {
                long t0 = SystemClock.elapsedRealtime();
                try {
                    String[] r = parseCfTrace(httpGetQuick("https://claude.ai/cdn-cgi/trace", 4800));
                    long ms = SystemClock.elapsedRealtime() - t0;
                    if (!r[0].isEmpty()) {
                        pClaude.ip = r[0];
                        pClaude.detail = r[0] + " (" + r[1] + " · " + ms + "ms)";
                        pClaude.ok = true;
                    }
                } catch (Throwable e) {
                    pClaude.detail = "超时/受限 (" + e.getClass().getSimpleName() + ")";
                } finally {
                    latch.countDown();
                }
            });

            pool.execute(() -> {
                long t0 = SystemClock.elapsedRealtime();
                try {
                    String[] r = parseCfTrace(httpGetQuick("https://chatgpt.com/cdn-cgi/trace", 4800));
                    long ms = SystemClock.elapsedRealtime() - t0;
                    if (!r[0].isEmpty()) {
                        pChatgpt.ip = r[0];
                        pChatgpt.detail = r[0] + " (" + r[1] + " · " + ms + "ms)";
                        pChatgpt.ok = true;
                    }
                } catch (Throwable e) {
                    pChatgpt.detail = "超时/不可达";
                } finally {
                    latch.countDown();
                }
            });

            pool.execute(() -> {
                long t0 = SystemClock.elapsedRealtime();
                try {
                    String[] r = parseCfTrace(httpGetQuick("https://www.cloudflare.com/cdn-cgi/trace", 4200));
                    long ms = SystemClock.elapsedRealtime() - t0;
                    if (!r[0].isEmpty()) {
                        pGlobal.ip = r[0];
                        pGlobal.detail = r[0] + " (" + r[1] + " · " + ms + "ms)";
                        pGlobal.ok = true;
                        return;
                    }
                } catch (Throwable ignored) {
                } finally {
                    if (!pGlobal.ok) {
                        try {
                            String ip2 = httpGetQuick("https://api.ipify.org", 3800).trim();
                            long ms2 = SystemClock.elapsedRealtime() - t0;
                            if (!ip2.isEmpty()) {
                                pGlobal.ip = ip2;
                                pGlobal.detail = ip2 + " (ipify备源 · " + ms2 + "ms)";
                                pGlobal.ok = true;
                            }
                        } catch (Throwable e2) {
                            pGlobal.detail = "双源均超时";
                        }
                    }
                    latch.countDown();
                }
            });

            pool.execute(() -> {
                long t0 = SystemClock.elapsedRealtime();
                try {
                    String[] r = parseCfTrace(httpGetQuick("https://1.0.0.1/cdn-cgi/trace", 4200));
                    long ms = SystemClock.elapsedRealtime() - t0;
                    if (!r[0].isEmpty()) {
                        pRawIp.ip = r[0];
                        pRawIp.detail = r[0] + " (免DNS纯IP · " + r[1] + " · " + ms + "ms)";
                        pRawIp.ok = true;
                        return;
                    }
                } catch (Throwable ignored) {
                } finally {
                    if (!pRawIp.ok) {
                        try {
                            String[] r2 = parseCfTrace(httpGetQuick("https://1.1.1.1/cdn-cgi/trace", 3800));
                            long ms2 = SystemClock.elapsedRealtime() - t0;
                            if (!r2[0].isEmpty()) {
                                pRawIp.ip = r2[0];
                                pRawIp.detail = r2[0] + " (1.1.1.1纯IP · " + ms2 + "ms)";
                                pRawIp.ok = true;
                            }
                        } catch (Throwable e2) {
                            pRawIp.detail = "纯 IP 探针不可达";
                        }
                    }
                    latch.countDown();
                }
            });

            pool.execute(() -> {
                long t0 = SystemClock.elapsedRealtime();
                try {
                    String raw = httpGetQuick("https://api.bilibili.com/x/web-interface/zone", 4200);
                    JSONObject d = new JSONObject(raw).optJSONObject("data");
                    long ms = SystemClock.elapsedRealtime() - t0;
                    if (d != null && !d.optString("addr", "").isEmpty()) {
                        String ip = d.optString("addr", "");
                        String geo = (d.optString("country", "") + d.optString("province", "") + d.optString("isp", "")).trim();
                        pCnDirect.ip = ip;
                        pCnDirect.detail = ip + " (" + geo + " · " + ms + "ms)";
                        pCnDirect.ok = true;
                        return;
                    }
                } catch (Throwable ignored) {
                } finally {
                    if (!pCnDirect.ok) {
                        try {
                            String txt = httpGetQuick("https://myip.ipip.net", 3800).trim();
                            Matcher m = Pattern.compile("(\\d+\\.\\d+\\.\\d+\\.\\d+)").matcher(txt);
                            if (m.find()) {
                                pCnDirect.ip = m.group(1);
                                pCnDirect.detail = txt.replace("当前 IP：", "").trim();
                                pCnDirect.ok = true;
                            }
                        } catch (Throwable e2) {
                            pCnDirect.detail = "国内源超时";
                        }
                    }
                    latch.countDown();
                }
            });

            try {
                latch.await(5800, TimeUnit.MILLISECONDS);
            } catch (InterruptedException ignored) {}
            pool.shutdownNow();

            final ProbeItem[] all = new ProbeItem[]{pClaude, pChatgpt, pGlobal, pRawIp, pCnDirect};
            final boolean dnsAnomaly = pRawIp.ok && !pGlobal.ok && !pClaude.ok;
            final String hdrText = "🌐 多源出口与防 DNS 故障定时雷达 (每30秒刷新 · " + nowClockStr()
                    + (dnsAnomaly ? " · ⚠️疑似DNS解析故障!" : " · ✅DNS正常") + ")";

            uiHandler.post(() -> {
                ipRadarRunning = false;
                if (ipRadarHeaderView != null) {
                    ipRadarHeaderView.setText(hdrText);
                    ipRadarHeaderView.setTextColor(Color.parseColor(dnsAnomaly ? "#FCA5A5" : "#93C5FD"));
                }
                if (ipRadarRefreshBtn != null) {
                    ipRadarRefreshBtn.setEnabled(true);
                    ipRadarRefreshBtn.setText("⚡ 立即并发校对 5 大独立测速源 (含免 DNS 纯 IP 探针)");
                }
                if (ipRadarRowsLayout != null) {
                    ipRadarRowsLayout.removeAllViews();
                    for (final ProbeItem item : all) {
                        LinearLayout row = new LinearLayout(MainActivity.this);
                        row.setOrientation(LinearLayout.VERTICAL);
                        row.setPadding(dp(10), dp(7), dp(10), dp(7));
                        GradientDrawable rBg = new GradientDrawable();
                        rBg.setColor(Color.parseColor("#0F172A"));
                        rBg.setCornerRadius(dp(8));
                        row.setBackground(rBg);

                        TextView tvLabel = new TextView(MainActivity.this);
                        tvLabel.setText(item.title);
                        tvLabel.setTextSize(TypedValue.COMPLEX_UNIT_SP, 11);
                        tvLabel.setTextColor(Color.parseColor("#94A3B8"));
                        row.addView(tvLabel);

                        TextView tvVal = new TextView(MainActivity.this);
                        tvVal.setText(item.detail);
                        tvVal.setTextSize(TypedValue.COMPLEX_UNIT_SP, 13);
                        tvVal.setTypeface(Typeface.MONOSPACE, Typeface.BOLD);
                        tvVal.setTextColor(Color.parseColor(item.ok ? "#38BDF8" : "#F87171"));
                        row.addView(tvVal);

                        row.setOnClickListener(v -> copyToClipboard(item.title, item.ip));
                        LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(
                                LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT);
                        lp.bottomMargin = dp(6);
                        ipRadarRowsLayout.addView(row, lp);
                    }
                }
            });
        }).start();
    }

    private List<String[]> collectLocalInterfaceIps() {
        List<String[]> out = new ArrayList<>();
        try {
            Enumeration<NetworkInterface> en = NetworkInterface.getNetworkInterfaces();
            while (en != null && en.hasMoreElements()) {
                NetworkInterface nif = en.nextElement();
                if (!nif.isUp() || nif.isLoopback()) continue;
                String name = nif.getName();
                Enumeration<InetAddress> addrs = nif.getInetAddresses();
                while (addrs.hasMoreElements()) {
                    InetAddress a = addrs.nextElement();
                    if (a instanceof Inet4Address && !a.isLoopbackAddress()) {
                        String label = name.startsWith("tun") ? ("本机 VPN 虚拟网卡 (" + name + ")")
                                : (name.startsWith("wlan") ? ("本机 Wi-Fi 局域网 (" + name + ")") : ("本机移动网卡 (" + name + ")"));
                        out.add(new String[]{label, a.getHostAddress()});
                    }
                }
            }
        } catch (Throwable ignored) {}
        return out;
    }

    private static String parseAnyTailnetInput(String raw) {
        if (raw == null) return "";
        String trimmed = raw.trim();
        StringBuilder sb = new StringBuilder();
        if (trimmed.startsWith("[")) {
            try {
                JSONArray arr = new JSONArray(trimmed);
                for (int i = 0; i < arr.length(); i++) {
                    JSONObject o = arr.optJSONObject(i);
                    if (o != null) {
                        String n = o.optString("name", "").trim();
                        String ip = o.optString("ip", "").trim();
                        if (!n.isEmpty() && !ip.isEmpty()) {
                            sb.append(n).append("=").append(ip).append("\n");
                        }
                    }
                }
                return sb.toString().trim();
            } catch (Throwable ignored) {}
        }
        for (String line : trimmed.split("\n")) {
            String l = line.trim();
            if (l.isEmpty() || l.startsWith("#")) continue;
            Matcher m = Pattern.compile("^(.+?)[=:：\\s]+(100\\.\\d+\\.\\d+\\.\\d+|192\\.168\\.\\d+\\.\\d+|10\\.\\d+\\.\\d+\\.\\d+)").matcher(l);
            if (m.find()) {
                String n = m.group(1).replaceAll("[|=:：]+$", "").trim();
                String ip = m.group(2).trim();
                sb.append(n).append("=").append(ip).append("\n");
            }
        }
        return sb.toString().trim();
    }

    private static class TailnetAppEntry {
        final String name;
        final String url;
        final String ipPortDisplay;
        final boolean core;

        TailnetAppEntry(String name, String url, String ipPortDisplay, boolean core) {
            this.name = name;
            this.url = url;
            this.ipPortDisplay = ipPortDisplay;
            this.core = core;
        }
    }

    private static String extractIpPortBadge(String urlStr) {
        if (urlStr == null || urlStr.isEmpty()) return "";
        try {
            Uri u = Uri.parse(urlStr);
            String h = u.getHost();
            int p = u.getPort();
            String path = u.getPath();
            if (h == null || h.isEmpty()) return urlStr;
            String base = p > 0 ? (h + ":" + p) : h;
            if (path != null && !path.isEmpty() && !"/".equals(path) && path.length() <= 18) {
                return base + path;
            }
            return base;
        } catch (Throwable ignored) {
            return urlStr;
        }
    }

    private JSONObject readBundledTailnetAsset() {
        try {
            InputStream is = getAssets().open("tailnet_directory.json");
            ByteArrayOutputStream bos = new ByteArrayOutputStream();
            byte[] buf = new byte[4096];
            int n;
            while ((n = is.read(buf)) != -1) {
                bos.write(buf, 0, n);
            }
            is.close();
            return new JSONObject(new String(bos.toByteArray(), StandardCharsets.UTF_8));
        } catch (Throwable ignored) {
            return null;
        }
    }

    private void syncLiveTailnetAppsFromNavAsync(final boolean silent) {
        if (navSyncRunning) return;
        navSyncRunning = true;
        new Thread(() -> {
            List<String> candidateUrls = new ArrayList<>();
            JSONObject bundled = readBundledTailnetAsset();
            if (bundled != null) {
                JSONArray navUrls = bundled.optJSONArray("nav_api_urls");
                if (navUrls != null) {
                    for (int i = 0; i < navUrls.length(); i++) {
                        String u = navUrls.optString(i, "").trim();
                        if (!u.isEmpty()) candidateUrls.add(u);
                    }
                }
            }
            if (!candidateUrls.contains("http://nas:8096/api/nav")) {
                candidateUrls.add("http://nas:8096/api/nav");
            }

            JSONArray syncedApps = null;
            JSONArray syncedDevs = null;
            for (String api : candidateUrls) {
                try {
                    String raw = httpGetQuick(api, 3500);
                    JSONObject obj = new JSONObject(raw);
                    JSONArray items = obj.optJSONArray("items");
                    if (items != null && items.length() > 0) {
                        JSONArray clean = new JSONArray();
                        JSONArray devs = new JSONArray();
                        Set<String> seenHosts = new HashSet<>();
                        for (int i = 0; i < items.length(); i++) {
                            JSONObject it = items.optJSONObject(i);
                            if (it == null) continue;
                            String tsUrl = it.optString("tailscaleUrl", "").trim();
                            if (tsUrl.isEmpty()) tsUrl = it.optString("internalBackup", "").trim();
                            if (tsUrl.isEmpty()) continue;
                            String icon = it.optString("icon", "").trim();
                            String nm = it.optString("name", "").trim();
                            if (nm.isEmpty()) continue;
                            String fullTitle = (icon.isEmpty() ? "" : (icon + " ")) + nm;
                            int port = it.optInt("port", 0);
                            boolean isCorePort = (port == 8099 || port == 8096 || port == 9093 || port == 9000
                                    || port == 8765 || port == 8098 || port == 8100 || port == 8088);
                            boolean isFav = it.optBoolean("favorite", false)
                                    || "常用".equals(it.optString("navGroup", ""))
                                    || (isCorePort && "服务与端口".equals(it.optString("navGroup", "")));
                            JSONObject entry = new JSONObject();
                            entry.put("name", fullTitle);
                            entry.put("url", tsUrl);
                            entry.put("core", isFav);
                            clean.put(entry);

                            try {
                                Uri u = Uri.parse(tsUrl);
                                String hIp = u.getHost();
                                String hLabel = it.optString("host", "").trim();
                                if (hIp != null && hIp.startsWith("100.") && !seenHosts.contains(hIp)) {
                                    seenHosts.add(hIp);
                                    JSONObject dv = new JSONObject();
                                    dv.put("name", hLabel.isEmpty() ? ("内网节点 " + hIp) : ("组网节点 · " + hLabel));
                                    dv.put("ip", hIp);
                                    devs.put(dv);
                                }
                            } catch (Throwable ignored) {}
                        }
                        if (clean.length() > 0) {
                            syncedApps = clean;
                            syncedDevs = devs;
                            break;
                        }
                    }
                } catch (Throwable ignored) {}
            }

            final JSONArray finalApps = syncedApps;
            final JSONArray finalDevs = syncedDevs;
            uiHandler.post(() -> {
                navSyncRunning = false;
                if (finalApps != null) {
                    String nowStr = nowClockStr();
                    SharedPreferences.Editor ed = getSharedPreferences(PREFS, Context.MODE_PRIVATE).edit()
                            .putString(KEY_LIVE_NAV_APPS_JSON, finalApps.toString())
                            .putString(KEY_LIVE_NAV_SYNC_TIME, nowStr);
                    if (finalDevs != null && finalDevs.length() > 0) {
                        ed.putString(KEY_LIVE_NAV_DEVS_JSON, finalDevs.toString());
                    }
                    ed.apply();
                    renderTailnetDirectoryCard();
                    if (!silent) {
                        Toast.makeText(MainActivity.this, "✅ 已从中轴同步 " + finalApps.length() + " 个 Tailscale 应用 IP！", Toast.LENGTH_SHORT).show();
                    }
                } else if (!silent) {
                    Toast.makeText(MainActivity.this, "暂未连上内网中轴 (http://nas:8096)，请确认 Clash Meta 已开启", Toast.LENGTH_SHORT).show();
                }
            });
        }).start();
    }

    private void styleTabButton(Button btn, boolean active) {
        if (btn == null) return;
        GradientDrawable bg = new GradientDrawable();
        bg.setCornerRadius(dp(8));
        if (active) {
            bg.setColor(Color.parseColor("#7C3AED"));
            btn.setTextColor(Color.WHITE);
            btn.setTypeface(Typeface.DEFAULT_BOLD);
        } else {
            bg.setColor(Color.parseColor("#0F172A"));
            bg.setStroke(dp(1), Color.parseColor("#334155"));
            btn.setTextColor(Color.parseColor("#94A3B8"));
            btn.setTypeface(Typeface.DEFAULT);
        }
        btn.setBackground(bg);
    }

    private void renderTailnetDirectoryCard() {
        if (tailnetRowsLayout == null) return;
        tailnetRowsLayout.removeAllViews();

        JSONObject bundled = readBundledTailnetAsset();
        SharedPreferences sp = getSharedPreferences(PREFS, Context.MODE_PRIVATE);

        // 1. Merge bundled apps + live synced Nav apps (deduplicated by normalized URL)
        List<TailnetAppEntry> allApps = new ArrayList<>();
        Set<String> seenUrls = new HashSet<>();

        if (bundled != null) {
            JSONArray bApps = bundled.optJSONArray("apps");
            if (bApps != null) {
                for (int i = 0; i < bApps.length(); i++) {
                    JSONObject o = bApps.optJSONObject(i);
                    if (o == null) continue;
                    String nm = o.optString("name", "").trim();
                    String ur = o.optString("url", "").trim();
                    boolean cr = o.optBoolean("core", false);
                    String norm = ur.replaceAll("/+$", "");
                    if (!nm.isEmpty() && !ur.isEmpty() && !seenUrls.contains(norm)) {
                        seenUrls.add(norm);
                        allApps.add(new TailnetAppEntry(nm, ur, extractIpPortBadge(ur), cr));
                    }
                }
            }
        }

        String liveJson = sp.getString(KEY_LIVE_NAV_APPS_JSON, "");
        if (liveJson != null && !liveJson.isEmpty()) {
            try {
                JSONArray lArr = new JSONArray(liveJson);
                for (int i = 0; i < lArr.length(); i++) {
                    JSONObject o = lArr.optJSONObject(i);
                    if (o == null) continue;
                    String nm = o.optString("name", "").trim();
                    String ur = o.optString("url", "").trim();
                    boolean cr = o.optBoolean("core", false);
                    String norm = ur.replaceAll("/+$", "");
                    if (!nm.isEmpty() && !ur.isEmpty() && !seenUrls.contains(norm)) {
                        seenUrls.add(norm);
                        allApps.add(new TailnetAppEntry(nm, ur, extractIpPortBadge(ur), cr));
                    }
                }
            } catch (Throwable ignored) {}
        }

        // 2. Merge bundled devices + user saved/edited devices (deduplicated by IP)
        List<String[]> allDevices = new ArrayList<>();
        Set<String> seenDevIps = new HashSet<>();
        if (bundled != null) {
            JSONArray bDevs = bundled.optJSONArray("devices");
            if (bDevs != null) {
                for (int i = 0; i < bDevs.length(); i++) {
                    JSONObject o = bDevs.optJSONObject(i);
                    if (o == null) continue;
                    String nm = o.optString("name", "").trim();
                    String ip = o.optString("ip", "").trim();
                    if (!nm.isEmpty() && !ip.isEmpty() && !seenDevIps.contains(ip)) {
                        seenDevIps.add(ip);
                        allDevices.add(new String[]{nm, ip});
                    }
                }
            }
        }
        String liveDevsJson = sp.getString(KEY_LIVE_NAV_DEVS_JSON, "");
        if (liveDevsJson != null && !liveDevsJson.isEmpty()) {
            try {
                JSONArray dArr = new JSONArray(liveDevsJson);
                for (int i = 0; i < dArr.length(); i++) {
                    JSONObject o = dArr.optJSONObject(i);
                    if (o == null) continue;
                    String nm = o.optString("name", "").trim();
                    String ip = o.optString("ip", "").trim();
                    if (!nm.isEmpty() && !ip.isEmpty() && !seenDevIps.contains(ip)) {
                        seenDevIps.add(ip);
                        allDevices.add(new String[]{nm, ip});
                    }
                }
            } catch (Throwable ignored) {}
        }
        String saved = sp.getString(KEY_TAILNET_TEXT, "");
        if (saved != null && !saved.trim().isEmpty()) {
            for (String line : saved.split("\n")) {
                int eq = line.indexOf('=');
                if (eq > 0) {
                    String name = line.substring(0, eq).trim();
                    String ip = line.substring(eq + 1).trim();
                    if (!ip.isEmpty() && !seenDevIps.contains(ip)) {
                        seenDevIps.add(ip);
                        allDevices.add(new String[]{name, ip});
                    }
                }
            }
        }

        int coreCount = 0;
        for (TailnetAppEntry e : allApps) {
            if (e.core) coreCount++;
        }
        if (tabCoreAppsBtn != null) tabCoreAppsBtn.setText("⭐ 常用 (" + (coreCount > 0 ? coreCount : Math.min(12, allApps.size())) + ")");
        if (tabAllAppsBtn != null) tabAllAppsBtn.setText("🖥️ 全部应用 (" + allApps.size() + ")");
        if (tabDevicesBtn != null) tabDevicesBtn.setText("📡 设备IP (" + allDevices.size() + ")");

        styleTabButton(tabCoreAppsBtn, currentTailnetTab == 0);
        styleTabButton(tabAllAppsBtn, currentTailnetTab == 1);
        styleTabButton(tabDevicesBtn, currentTailnetTab == 2);

        String syncTime = sp.getString(KEY_LIVE_NAV_SYNC_TIME, "");
        if (tailnetSubHintView != null) {
            tailnetSubHintView.setText("免开 Tailscale App！Clash 内置组网已连通 · 共收录 "
                    + allApps.size() + " 个应用端口 + " + allDevices.size() + " 台设备"
                    + (syncTime.isEmpty() ? "" : (" (中轴同步 " + syncTime + ")")));
        }

        // Always show live local NIC IPs at the top
        for (final String[] kv : collectLocalInterfaceIps()) {
            addCopyableIpRow(tailnetRowsLayout, "📡 " + kv[0], kv[1], "#34D399", null);
        }

        if (currentTailnetTab == 2) {
            if (allDevices.isEmpty()) {
                addEmptyTailnetHint("暂未收录固定设备 IP。点下方『🔄 同步全部应用』或『📋 粘贴导入』即可保存。");
            } else {
                for (String[] dv : allDevices) {
                    addCopyableIpRow(tailnetRowsLayout, "🔹 " + dv[0], dv[1], "#C4B5FD", null);
                }
            }
        } else {
            if (allApps.isEmpty()) {
                addEmptyTailnetHint("正在连接内网中轴同步应用列表… 也可点下方『🔄 同步全部应用』立即拉取。");
            } else {
                int shown = 0;
                for (TailnetAppEntry app : allApps) {
                    if (currentTailnetTab == 0 && !app.core && coreCount > 0) continue;
                    if (currentTailnetTab == 0 && coreCount == 0 && shown >= 12) break;
                    addCopyableIpRow(tailnetRowsLayout, app.name, app.ipPortDisplay, "#38BDF8", app.url);
                    shown++;
                }
            }
        }
    }

    private void addEmptyTailnetHint(String msg) {
        TextView empty = new TextView(this);
        empty.setText(msg);
        empty.setTextSize(TypedValue.COMPLEX_UNIT_SP, 12);
        empty.setTextColor(Color.parseColor("#CBD5E1"));
        empty.setPadding(dp(8), dp(6), dp(8), dp(6));
        tailnetRowsLayout.addView(empty);
    }

    private void addCopyableIpRow(LinearLayout parent, final String name, final String displayIp, String ipHexColor, final String openUrl) {
        LinearLayout row = new LinearLayout(this);
        row.setOrientation(LinearLayout.HORIZONTAL);
        row.setGravity(Gravity.CENTER_VERTICAL);
        row.setPadding(dp(10), dp(8), dp(10), dp(8));
        GradientDrawable bg = new GradientDrawable();
        bg.setColor(Color.parseColor("#0F172A"));
        bg.setCornerRadius(dp(8));
        row.setBackground(bg);

        LinearLayout textCol = new LinearLayout(this);
        textCol.setOrientation(LinearLayout.VERTICAL);
        LinearLayout.LayoutParams tclp = new LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, 1.0f);

        TextView tvName = new TextView(this);
        tvName.setText(name);
        tvName.setTextSize(TypedValue.COMPLEX_UNIT_SP, 12);
        tvName.setTextColor(Color.parseColor("#E2E8F0"));
        textCol.addView(tvName);

        TextView tvIp = new TextView(this);
        tvIp.setText(displayIp + " 📋");
        tvIp.setTextSize(TypedValue.COMPLEX_UNIT_SP, 12);
        tvIp.setTypeface(Typeface.MONOSPACE, Typeface.BOLD);
        tvIp.setTextColor(Color.parseColor(ipHexColor));
        textCol.addView(tvIp);

        row.addView(textCol, tclp);

        final String copyTarget = (openUrl != null && !openUrl.isEmpty()) ? openUrl : displayIp;
        row.setOnClickListener(v -> copyToClipboard(name, copyTarget));

        if (openUrl != null && (openUrl.startsWith("http://") || openUrl.startsWith("https://"))) {
            TextView openChip = new TextView(this);
            openChip.setText("🌐 打开");
            openChip.setTextSize(TypedValue.COMPLEX_UNIT_SP, 11);
            openChip.setTypeface(Typeface.DEFAULT_BOLD);
            openChip.setTextColor(Color.WHITE);
            openChip.setPadding(dp(10), dp(6), dp(10), dp(6));
            GradientDrawable obg = new GradientDrawable();
            obg.setColor(Color.parseColor("#0284C7"));
            obg.setCornerRadius(dp(7));
            openChip.setBackground(obg);
            LinearLayout.LayoutParams olp = new LinearLayout.LayoutParams(
                    LinearLayout.LayoutParams.WRAP_CONTENT, LinearLayout.LayoutParams.WRAP_CONTENT);
            olp.leftMargin = dp(8);
            openChip.setOnClickListener(v -> {
                try {
                    Intent bi = new Intent(Intent.ACTION_VIEW, Uri.parse(openUrl));
                    bi.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
                    startActivity(bi);
                } catch (Throwable e) {
                    Toast.makeText(MainActivity.this, "无法打开链接：" + openUrl, Toast.LENGTH_SHORT).show();
                }
            });
            row.addView(openChip, olp);
        }

        LinearLayout.LayoutParams rlp = new LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT);
        rlp.bottomMargin = dp(5);
        parent.addView(row, rlp);
    }

    private void importTailnetFromClipboard() {
        ClipboardManager cm = (ClipboardManager) getSystemService(Context.CLIPBOARD_SERVICE);
        if (cm == null || !cm.hasPrimaryClip() || cm.getPrimaryClip() == null || cm.getPrimaryClip().getItemCount() == 0) {
            Toast.makeText(this, "剪贴板为空，请先复制设备 IP 列表", Toast.LENGTH_SHORT).show();
            return;
        }
        CharSequence cs = cm.getPrimaryClip().getItemAt(0).coerceToText(this);
        String parsed = parseAnyTailnetInput(cs == null ? "" : cs.toString());
        if (parsed.isEmpty()) {
            Toast.makeText(this, "未在剪贴板识别到『设备名=100.x.x.x』格式内容", Toast.LENGTH_LONG).show();
            return;
        }
        getSharedPreferences(PREFS, Context.MODE_PRIVATE).edit().putString(KEY_TAILNET_TEXT, parsed).apply();
        renderTailnetDirectoryCard();
        Toast.makeText(this, "✅ 已永久导入组网设备 IP 速查表！", Toast.LENGTH_SHORT).show();
    }

    private void showEditTailnetDialog() {
        final SharedPreferences sp = getSharedPreferences(PREFS, Context.MODE_PRIVATE);
        final EditText et = new EditText(this);
        et.setHint("每行一台设备，格式：\n主力手机=100.xx.xx.xx\n家里NAS=100.xx.xx.xx");
        et.setText(sp.getString(KEY_TAILNET_TEXT, ""));
        et.setMinLines(6);
        et.setTextColor(Color.WHITE);
        et.setHintTextColor(Color.GRAY);
        et.setPadding(dp(14), dp(12), dp(14), dp(12));

        new AlertDialog.Builder(this, android.R.style.Theme_DeviceDefault_Dialog_Alert)
                .setTitle("编辑固定 Tailscale / 内网设备表")
                .setView(et)
                .setPositiveButton("保存", (d, w) -> {
                    String parsed = parseAnyTailnetInput(et.getText().toString());
                    sp.edit().putString(KEY_TAILNET_TEXT, parsed).apply();
                    renderTailnetDirectoryCard();
                    Toast.makeText(MainActivity.this, "✅ 已保存设备速查表", Toast.LENGTH_SHORT).show();
                })
                .setNegativeButton("取消", null)
                .show();
    }

    private void fetchQuotaAsync() {
        final SharedPreferences sp = getSharedPreferences(PREFS, Context.MODE_PRIVATE);
        final String urlStr = sp.getString(KEY_SUB_URL, "");
        if (urlStr == null || urlStr.isEmpty()) {
            quotaCard.setText("📊 套餐流量面板\n当前为独立模板模式（未绑定订阅进度查询地址）。");
            return;
        }
        refreshQuotaBtn.setEnabled(false);
        refreshQuotaBtn.setText("⏳ 正在同步 200G 总池与本机实时分应用账本…");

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

                    SimpleDateFormat expFmt = new SimpleDateFormat("yyyy-MM-dd HH:mm", Locale.CHINA);
                    expFmt.setTimeZone(TimeZone.getTimeZone("Asia/Shanghai"));
                    String expStr = exp > 0 ? expFmt.format(new Date(exp * 1000L)) : "长期";
                    long daysLeft = exp > 0 ? Math.max(0L, (exp * 1000L - System.currentTimeMillis()) / 86_400_000L) : 0L;
                    double dailySafe = daysLeft > 0 ? remGiB / daysLeft : remGiB;

                    summary = String.format(Locale.CHINA,
                            "📊 美国静态住宅 AI 专线总池 (运营商每5~15分钟结算)\n\n"
                                    + "剩余流量：%.2f GiB  (剩余 %.1f%%)\n"
                                    + "%s\n"
                                    + "总已用 / 总额：%.2f GiB / %.0f GiB\n"
                                    + "到期时间：%s（剩 %d 天，日均可用 %.1f GiB）\n"
                                    + "最后同步：%s",
                            remGiB, pctRem, bar.toString(), usedGiB, totalGiB, expStr, daysLeft, dailySafe, nowClockStr());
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
                refreshQuotaBtn.setText("🔄 立即刷新 200G 总池与本机实时分应用账本");
                refreshAppLedgerAsync(true);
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
            statusCard.setText("✅ V5.1 五车道隔离 + 9090 内核秒级记账生效中\n"
                    + "• 当前识别设备：" + oem.brandTitle + "\n"
                    + "• 车道1 (AI 住宅仓)：Gemini/Claude/ChatGPT 死锁美国住宅 IP\n"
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
