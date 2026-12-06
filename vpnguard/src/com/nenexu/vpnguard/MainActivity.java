package com.nenexu.vpnguard;

import android.app.Activity;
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
import android.util.Log;
import android.util.TypedValue;
import android.widget.Button;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.TextView;
import android.widget.Toast;
import java.io.ByteArrayOutputStream;
import java.io.InputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.nio.charset.StandardCharsets;
import java.text.SimpleDateFormat;
import java.util.Date;
import java.util.HashMap;
import java.util.HashSet;
import java.util.Iterator;
import java.util.Locale;
import java.util.Map;
import java.util.Set;
import java.util.TimeZone;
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
    private Button refreshQuotaBtn;
    private Handler uiHandler;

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
        title.setText("🛡️ NENEXU 专线守卫 v2.0.0");
        title.setTextSize(TypedValue.COMPLEX_UNIT_SP, 21);
        title.setTypeface(Typeface.DEFAULT_BOLD);
        title.setTextColor(Color.WHITE);
        root.addView(title);

        TextView sub = new TextView(this);
        sub.setText("V5.1 五车道隔离 · Mihomo 9090 内核级 2 秒实时分应用对账");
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
