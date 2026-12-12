package com.nenexu.vpnguard;

import android.content.ComponentName;
import android.content.Context;
import android.content.Intent;
import android.content.SharedPreferences;
import android.content.pm.PackageManager;
import android.net.ConnectivityManager;
import android.net.ProxyInfo;
import android.net.Uri;
import android.os.Build;
import android.os.SystemClock;
import android.provider.Settings;
import android.util.Log;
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
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.TimeUnit;
import java.util.regex.Matcher;
import java.util.regex.Pattern;
import org.json.JSONArray;
import org.json.JSONObject;

final class GuardLedgerTracker {
    static final String TAG = "NENEXU_GUARD";
    static final String PREFS = "nenexu_guard_prefs";
    static final String LIVE_PREFS = "nenexu_live_traffic_v2";
    static final String KEY_SUB_URL = "quota_sub_url";
    static final String KEY_LAST_QUOTA = "last_quota_summary";
    static final String KEY_LAST_COMPACT_QUOTA = "last_compact_quota";
    static final String KEY_LAST_USED_BYTES = "last_used_bytes";
    static final String CLASH_PKG = "com.github.metacubex.clash.meta";

    private static final String CLASH_API_CONNS = "http://" + "127.0.0.1:9090/connections";
    private static final int MAX_SEEN_CONNS = 1024;

    private static final String[][] RES_AI_BUCKETS = new String[][]{
            {"claude", "Claude (Anthropic)"},
            {"muse", "Meta Muse / Aura"},
            {"chatgpt", "ChatGPT (合盖回退时)"},
            {"gemini", "Gemini (合盖回退时)"},
            {"browser_ai", "浏览器住宅专窗"},
            {"other_ai", "其他住宅通道请求"}
    };

    private static final String[][] US_WORKHORSE_BUCKETS = new String[][]{
            {"chatgpt", "ChatGPT / Codex"},
            {"gemini", "Gemini / AI Studio"},
            {"grok", "Grok / xAI"},
            {"perplexity", "Perplexity"},
            {"copilot", "Copilot / GitHub"},
            {"browser_ai", "浏览器 AI 网页 (*.ai)"},
            {"other_ai", "其他美区 AI 生态"}
    };

    private static final String[][] BYPASS_BUCKETS = new String[][]{
            {"xhs_cn", "小红书 / 微信 / 国内直连"},
            {"hk_lock", "港银 / 券商 / 港区铁锁仓"},
            {"youtube", "YouTube / 流媒体视频"},
            {"photos", "Google 相册原画备份"},
            {"play_dl", "Play 商店 / 谷歌底座"},
            {"daily_other", "海外日常 / 内网中轴免流"}
    };

    private static final Object TRACKER_LOCK = new Object();
    private static final Map<String, Long> seenConnBytes = new HashMap<>();
    private static long lastGlobalClashBytes = -1L;
    private static long lastPollElapsedMs = 0L;

    static volatile boolean clashApiReachable = false;
    static volatile int activeConnCount = 0;
    static volatile String lastClashPollTime = "--:--:--";

    private GuardLedgerTracker() {}

    static String todayKey() {
        SimpleDateFormat sdf = new SimpleDateFormat("yyyy-MM-dd", Locale.US);
        sdf.setTimeZone(TimeZone.getTimeZone("Asia/Shanghai"));
        return sdf.format(new Date());
    }

    static String nowClockStr() {
        SimpleDateFormat sdf = new SimpleDateFormat("HH:mm:ss", Locale.US);
        sdf.setTimeZone(TimeZone.getTimeZone("Asia/Shanghai"));
        return sdf.format(new Date());
    }

    private static String classifyAiBucket(String pkg, String host) {
        String p = pkg == null ? "" : pkg.toLowerCase(Locale.US);
        String h = host == null ? "" : host.toLowerCase(Locale.US);
        if (p.contains("claude") || p.contains("anthropic") || h.contains("claude.") || h.contains("anthropic.com")) {
            return "claude";
        }
        if (p.contains("aura") || h.contains("muse.ai") || h.contains("meta.com")) {
            return "muse";
        }
        if (p.contains("chatgpt") || p.contains("openai") || h.contains("chatgpt.com")
                || h.contains("openai.com") || h.contains("oaistatic.com")) {
            return "chatgpt";
        }
        if (p.contains("bard") || h.contains("gemini.google") || h.contains("robinfrontend-pa")
                || h.contains("robin-pa") || h.contains("aistudio.google") || h.contains("generativelanguage")) {
            return "gemini";
        }
        if (p.contains("grok") || h.contains("grok.com") || h.contains("x.ai")) return "grok";
        if (p.contains("perplexity") || h.contains("perplexity.ai")) return "perplexity";
        if (p.contains("copilot") || h.contains("githubcopilot")) return "copilot";
        if (p.contains("chrome") || p.contains("emmx") || p.contains("browser") || p.contains("firefox") || p.contains("via")) {
            return "browser_ai";
        }
        return "other_ai";
    }

    private static String classifyBypassBucket(String pkg, String host, String chainsStr) {
        String p = pkg == null ? "" : pkg.toLowerCase(Locale.US);
        String h = host == null ? "" : host.toLowerCase(Locale.US);
        if (p.contains("xingin.xhs") || h.contains("xiaohongshu") || h.contains("xhscdn")
                || chainsStr.contains("小红书") || chainsStr.contains("本地与国内") || chainsStr.contains("18990")) {
            return "xhs_cn";
        }
        if (chainsStr.contains("加密与港区")) return "hk_lock";
        if (p.contains("youtube") || h.contains("googlevideo") || h.contains("youtube")) return "youtube";
        if (p.contains("apps.photos") || h.contains("photos.googleapis")) return "photos";
        if (p.contains("vending") || p.contains("gms") || h.contains("gvt1.com") || h.contains("play.google")) return "play_dl";
        return "daily_other";
    }

    static void pollClashLiveTraffic(Context ctx, boolean force) {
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
                if (conn.getResponseCode() != 200) {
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
                JSONObject root = new JSONObject(new String(bos.toByteArray(), StandardCharsets.UTF_8));
                long sumGlobal = root.optLong("downloadTotal", 0L) + root.optLong("uploadTotal", 0L);

                SharedPreferences lp = ctx.getSharedPreferences(LIVE_PREFS, Context.MODE_PRIVATE);
                String today = todayKey();
                String savedDay = lp.getString("day_key", "");
                SharedPreferences.Editor ed = lp.edit();

                if (!today.equals(savedDay)) {
                    for (String k : lp.getAll().keySet()) {
                        if (k.startsWith("today_")) ed.remove(k);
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
                    ed.putLong("today_clash_global", (today.equals(savedDay) ? lp.getLong("today_clash_global", 0L) : 0L) + globalDelta);
                    ed.putLong("cumul_clash_global", lp.getLong("cumul_clash_global", 0L) + globalDelta);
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

                        long curBytes = c.optLong("upload", 0L) + c.optLong("download", 0L);
                        Long prevObj = seenConnBytes.get(id);
                        long delta = (prevObj == null) ? curBytes : Math.max(0L, curBytes - prevObj);
                        seenConnBytes.put(id, curBytes);
                        if (delta <= 0L) continue;

                        JSONArray chains = c.optJSONArray("chains");
                        String leaf = (chains != null && chains.length() > 0) ? chains.optString(0, "") : "";
                        String chainsStr = chains != null ? chains.toString() : "";
                        JSONObject meta = c.optJSONObject("metadata");
                        String proc = meta != null ? meta.optString("process", "") : "";
                        String host = meta != null ? meta.optString("host", "") : "";
                        if (host.isEmpty() && meta != null) host = meta.optString("sniffHost", "");
                        int uid = meta != null ? meta.optInt("uid", 0) : 0;
                        if (proc.isEmpty() && uid > 1000) {
                            try {
                                String[] pkgs = pm.getPackagesForUid(uid);
                                if (pkgs != null && pkgs.length > 0) proc = pkgs[0];
                            } catch (Throwable ignored) {}
                        }

                        boolean isResLeaf = leaf.contains("AT&T") || leaf.contains("静态住宅")
                                || leaf.contains("住宅专线") || leaf.contains("RESIP")
                                || (leaf.isEmpty() && chainsStr.contains("AI 纯净住宅"));
                        boolean isUsWorkhorse = !isResLeaf && (leaf.contains("18989")
                                || leaf.contains("美区主力") || leaf.contains("Workhorse")
                                || chainsStr.contains("美区全量AI"));

                        if (isResLeaf) {
                            String b = classifyAiBucket(proc, host);
                            acc(addToday, "today_ai_total", delta);
                            acc(addCumul, "cumul_ai_total", delta);
                            acc(addToday, "today_ai_" + b, delta);
                            acc(addCumul, "cumul_ai_" + b, delta);
                        } else if (isUsWorkhorse) {
                            String b = classifyAiBucket(proc, host);
                            acc(addToday, "today_usw_total", delta);
                            acc(addCumul, "cumul_usw_total", delta);
                            acc(addToday, "today_usw_" + b, delta);
                            acc(addCumul, "cumul_usw_" + b, delta);
                            acc(addToday, "today_bypass_total", delta);
                            acc(addCumul, "cumul_bypass_total", delta);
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

                Iterator<String> it = seenConnBytes.keySet().iterator();
                while (it.hasNext()) {
                    if (!currentIds.contains(it.next())) it.remove();
                }
                if (seenConnBytes.size() > MAX_SEEN_CONNS) {
                    seenConnBytes.clear();
                }

                for (Map.Entry<String, Long> e : addToday.entrySet()) {
                    long base = today.equals(savedDay) ? lp.getLong(e.getKey(), 0L) : 0L;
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

    static String fmtBytes(long bytes) {
        if (bytes >= 1024L * 1024L * 1024L) {
            return String.format(Locale.CHINA, "%.2f GiB", bytes / (1024.0 * 1024.0 * 1024.0));
        } else if (bytes >= 1024L * 1024L) {
            return String.format(Locale.CHINA, "%.2f MB", bytes / (1024.0 * 1024.0));
        } else if (bytes >= 1024L) {
            return String.format(Locale.CHINA, "%.1f KB", bytes / 1024.0);
        }
        return bytes + " B";
    }

    static String buildCompactQuotaBanner(Context ctx) {
        SharedPreferences sp = ctx.getSharedPreferences(PREFS, Context.MODE_PRIVATE);
        SharedPreferences lp = ctx.getSharedPreferences(LIVE_PREFS, Context.MODE_PRIVATE);
        String compact = sp.getString(KEY_LAST_COMPACT_QUOTA, "🏠 200G 住宅总池：正在同步余量…");
        long tRes = lp.getLong("today_ai_total", 0L);
        long tUsw = lp.getLong("today_usw_total", 0L);
        long tBp = lp.getLong("today_bypass_total", 0L);
        return compact + "\n⚡ 今日住宅 " + fmtBytes(tRes)
                + " · 9TB美区AI " + fmtBytes(tUsw)
                + " · 总免流省 " + fmtBytes(tBp) + " (点此看账本 ▸)";
    }

    static String buildLedgerReportText(Context ctx) {
        SharedPreferences lp = ctx.getSharedPreferences(LIVE_PREFS, Context.MODE_PRIVATE);
        SharedPreferences sp = ctx.getSharedPreferences(PREFS, Context.MODE_PRIVATE);

        long todayRes = lp.getLong("today_ai_total", 0L);
        long cumulRes = lp.getLong("cumul_ai_total", 0L);
        long todayUsw = lp.getLong("today_usw_total", 0L);
        long cumulUsw = lp.getLong("cumul_usw_total", 0L);
        long todayBp = lp.getLong("today_bypass_total", 0L);
        long cumulBp = lp.getLong("cumul_bypass_total", 0L);
        long subUsedBytes = sp.getLong(KEY_LAST_USED_BYTES, 0L);

        StringBuilder sb = new StringBuilder();
        if (clashApiReachable) {
            sb.append("⚡ 9090 内核叶子节点级三层账本 (").append(lastClashPollTime)
                    .append(" · 活跃 ").append(activeConnCount).append(" 连接)\n");
        } else {
            sb.append("⚠️ 未连上 Clash Meta 内核 (127.0.0.1:9090)，请确认 VPN 已开启\n");
        }
        sb.append("────────────────────────\n");
        sb.append("🏠 今日消耗 200G 静态住宅：").append(fmtBytes(todayRes))
                .append(" (累计 ").append(fmtBytes(cumulRes)).append(")\n");
        sb.append("🚀 今日 9TB 美区主力免流：").append(fmtBytes(todayUsw))
                .append(" (0 扣住宅 · 累计 ").append(fmtBytes(cumulUsw)).append(")\n");
        sb.append("🛡️ 今日全机旁路总省额度：").append(fmtBytes(todayBp))
                .append(" (累计省 ").append(fmtBytes(cumulBp)).append(")\n\n");

        sb.append("【🏠 第一层：200G 静态住宅独占仓 (Claude / Muse / 合盖容灾)】\n");
        int shownRes = 0;
        for (String[] item : RES_AI_BUCKETS) {
            long tVal = lp.getLong("today_ai_" + item[0], 0L);
            long cVal = lp.getLong("cumul_ai_" + item[0], 0L);
            if (tVal > 0L || cVal > 0L || "claude".equals(item[0]) || "muse".equals(item[0])) {
                sb.append("• ").append(item[1]).append("：今日 ").append(fmtBytes(tVal))
                        .append(" | 累计 ").append(fmtBytes(cVal)).append("\n");
                shownRes++;
            }
        }
        if (shownRes == 0) sb.append("• 今日暂无 200G 住宅池消耗\n");

        sb.append("\n【🚀 第二层：9.04 TiB 美区主力 AI 仓 (:18989 桥 · 0 耗住宅)】\n");
        int shownUsw = 0;
        for (String[] item : US_WORKHORSE_BUCKETS) {
            long tVal = lp.getLong("today_usw_" + item[0], 0L);
            long cVal = lp.getLong("cumul_usw_" + item[0], 0L);
            if (tVal > 0L || cVal > 0L || shownUsw < 2) {
                sb.append("• ").append(item[1]).append("：今日 ").append(fmtBytes(tVal))
                        .append(" → 0耗住宅\n");
                shownUsw++;
            }
        }

        sb.append("\n【⚡ 第三层：本地直连 / 港区 / 日常免流仓 (0 耗住宅)】\n");
        int shownBp = 0;
        for (String[] item : BYPASS_BUCKETS) {
            long tVal = lp.getLong("today_bp_" + item[0], 0L);
            long cVal = lp.getLong("cumul_bp_" + item[0], 0L);
            if (tVal > 0L || cVal > 0L || shownBp < 3) {
                sb.append("• ").append(item[1]).append("：今日 ").append(fmtBytes(tVal))
                        .append(" → 0耗住宅\n");
                shownBp++;
            }
        }

        if (subUsedBytes > 0L) {
            long otherBytes = Math.max(0L, subUsedBytes - cumulRes);
            sb.append("\n【⚖️ 200G 总池跨端对账】本机累计 ").append(fmtBytes(cumulRes))
                    .append(" | 电脑与其他设备共用 ").append(fmtBytes(otherBytes));
        }
        return sb.toString().trim();
    }

    static String fetchQuotaBlocking(Context ctx) {
        SharedPreferences sp = ctx.getSharedPreferences(PREFS, Context.MODE_PRIVATE);
        String urlStr = sp.getString(KEY_SUB_URL, "");
        if (urlStr == null || urlStr.isEmpty()) {
            String msg = "📊 200G 静态住宅总池\n当前为公开模板模式（未绑定订阅进度查询地址）。";
            sp.edit().putString(KEY_LAST_COMPACT_QUOTA, "🏠 200G 静态住宅池：独立模板模式").apply();
            return msg;
        }
        long usedBytesOut = sp.getLong(KEY_LAST_USED_BYTES, 0L);
        String summary;
        String compact = sp.getString(KEY_LAST_COMPACT_QUOTA, "🏠 200G 住宅总池：暂未连通订阅源");
        HttpURLConnection conn = null;
        try {
            conn = (HttpURLConnection) new URL(urlStr).openConnection();
            conn.setRequestMethod("GET");
            conn.setRequestProperty("User-Agent", "clash-verge/v2.0.0");
            conn.setConnectTimeout(6500);
            conn.setReadTimeout(6500);
            int code = conn.getResponseCode();
            String hdr = conn.getHeaderField("subscription-userinfo");
            if (hdr == null) hdr = conn.getHeaderField("Subscription-Userinfo");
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

                compact = String.format(Locale.CHINA,
                        "🏠 200G 住宅余量：%.2f GiB (%.1f%%) · 剩 %d 天 (日均 %.1fG)",
                        remGiB, pctRem, daysLeft, dailySafe);
                summary = String.format(Locale.CHINA,
                        "📊 美国静态住宅专线总池 (每 5~15 分钟结算)\n"
                                + "剩余：%.2f GiB (%.1f%%)  |  已用：%.2f / %.0f GiB\n"
                                + "%s\n"
                                + "到期：%s（剩 %d 天 · 日均安全线 %.1f GiB）· 同步 %s",
                        remGiB, pctRem, usedGiB, totalGiB, bar.toString(), expStr, daysLeft, dailySafe, nowClockStr());
            } else {
                summary = "📊 套餐流量面板\nHTTP " + code + "（服务端未返回流量头）";
            }
        } catch (Throwable t) {
            summary = sp.getString(KEY_LAST_QUOTA, "📊 套餐流量面板\n暂无法连接订阅服务器，稍后自动重试。");
        } finally {
            if (conn != null) {
                try { conn.disconnect(); } catch (Throwable ignored) {}
            }
        }
        sp.edit()
                .putString(KEY_LAST_QUOTA, summary)
                .putString(KEY_LAST_COMPACT_QUOTA, compact)
                .putLong(KEY_LAST_USED_BYTES, usedBytesOut)
                .apply();
        return summary;
    }

    private static long extractLong(String s, String key) {
        Matcher m = Pattern.compile(key + "=(\\d+)").matcher(s);
        return m.find() ? Long.parseLong(m.group(1)) : 0L;
    }

    static String httpGetQuick(String urlStr, int timeoutMs) throws Exception {
        HttpURLConnection c = null;
        try {
            c = (HttpURLConnection) new URL(urlStr).openConnection();
            c.setRequestMethod("GET");
            c.setRequestProperty("User-Agent", "Mozilla/5.0 (Android 16; Mobile)");
            c.setConnectTimeout(timeoutMs);
            c.setReadTimeout(timeoutMs);
            int code = c.getResponseCode();
            if (code < 200 || code >= 400) throw new RuntimeException("HTTP " + code);
            InputStream is = c.getInputStream();
            ByteArrayOutputStream bos = new ByteArrayOutputStream();
            byte[] buf = new byte[4096];
            int n;
            while ((n = is.read(buf)) != -1) bos.write(buf, 0, n);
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

    private static String[] fetchCfTraceWithRetry(String url, int firstMs, int retryMs) throws Exception {
        try {
            String[] r1 = parseCfTrace(httpGetQuick(url, firstMs));
            if (!r1[0].isEmpty()) return new String[]{r1[0], r1[1], "0"};
        } catch (Throwable firstErr) {
            try { Thread.sleep(380L); } catch (InterruptedException ignored) {}
            String[] r2 = parseCfTrace(httpGetQuick(url, retryMs));
            if (!r2[0].isEmpty()) return new String[]{r2[0], r2[1], "1"};
            throw firstErr;
        }
        try { Thread.sleep(380L); } catch (InterruptedException ignored) {}
        String[] r2 = parseCfTrace(httpGetQuick(url, retryMs));
        return new String[]{r2[0], r2[1], "1"};
    }

    static final class ProbeItem {
        final String title;
        final String laneTag;
        String ip = "";
        String badge = "检测中…";
        boolean ok = false;

        ProbeItem(String title, String laneTag) {
            this.title = title;
            this.laneTag = laneTag;
        }
    }

    static ProbeItem[] runFiveSourceProbesBlocking() {
        final ProbeItem pClaude = new ProbeItem("🇺🇸 Claude 专线", "200G住宅");
        final ProbeItem pChatgpt = new ProbeItem("🤖 ChatGPT 美区", "9TB主力/容灾");
        final ProbeItem pGlobal = new ProbeItem("🌏 海外日常出海", "0耗住宅");
        final ProbeItem pRawIp = new ProbeItem("🔍 免DNS纯IP探针", "1.0.0.1直探");
        final ProbeItem pLocal = new ProbeItem("🏠 本地与国内直连", "0ms直通");

        ExecutorService pool = Executors.newFixedThreadPool(5);
        CountDownLatch latch = new CountDownLatch(5);

        pool.execute(() -> {
            long t0 = SystemClock.elapsedRealtime();
            try {
                String[] r = fetchCfTraceWithRetry("https://claude.ai/cdn-cgi/trace", 3400, 4200);
                long ms = SystemClock.elapsedRealtime() - t0;
                if (!r[0].isEmpty()) {
                    pClaude.ip = r[0];
                    pClaude.badge = r[0] + " · " + r[1] + " · " + ms + "ms";
                    pClaude.ok = true;
                }
            } catch (Throwable e) {
                pClaude.badge = "超时/受限";
            } finally {
                latch.countDown();
            }
        });

        pool.execute(() -> {
            long t0 = SystemClock.elapsedRealtime();
            try {
                String[] r = fetchCfTraceWithRetry("https://chatgpt.com/cdn-cgi/trace", 3400, 4200);
                long ms = SystemClock.elapsedRealtime() - t0;
                if (!r[0].isEmpty()) {
                    pChatgpt.ip = r[0];
                    pChatgpt.badge = r[0] + " · " + r[1] + " · " + ms + "ms";
                    pChatgpt.ok = true;
                }
            } catch (Throwable e) {
                pChatgpt.badge = "超时/不可达";
            } finally {
                latch.countDown();
            }
        });

        pool.execute(() -> {
            long t0 = SystemClock.elapsedRealtime();
            try {
                String[] r = fetchCfTraceWithRetry("https://www.cloudflare.com/cdn-cgi/trace", 3000, 3600);
                long ms = SystemClock.elapsedRealtime() - t0;
                if (!r[0].isEmpty()) {
                    pGlobal.ip = r[0];
                    pGlobal.badge = r[0] + " · " + r[1] + " · " + ms + "ms";
                    pGlobal.ok = true;
                    return;
                }
            } catch (Throwable ignored) {
            } finally {
                if (!pGlobal.ok) {
                    try {
                        String ip2 = httpGetQuick("https://api.ipify.org", 3500).trim();
                        long ms2 = SystemClock.elapsedRealtime() - t0;
                        if (!ip2.isEmpty()) {
                            pGlobal.ip = ip2;
                            pGlobal.badge = ip2 + " · ipify · " + ms2 + "ms";
                            pGlobal.ok = true;
                        }
                    } catch (Throwable e2) {
                        pGlobal.badge = "双源超时";
                    }
                }
                latch.countDown();
            }
        });

        pool.execute(() -> {
            long t0 = SystemClock.elapsedRealtime();
            try {
                String[] r = fetchCfTraceWithRetry("https://1.0.0.1/cdn-cgi/trace", 3000, 3600);
                long ms = SystemClock.elapsedRealtime() - t0;
                if (!r[0].isEmpty()) {
                    pRawIp.ip = r[0];
                    pRawIp.badge = r[0] + " · " + r[1] + " · " + ms + "ms";
                    pRawIp.ok = true;
                    return;
                }
            } catch (Throwable ignored) {
            } finally {
                if (!pRawIp.ok) {
                    try {
                        String[] r2 = parseCfTrace(httpGetQuick("https://1.1.1.1/cdn-cgi/trace", 3400));
                        long ms2 = SystemClock.elapsedRealtime() - t0;
                        if (!r2[0].isEmpty()) {
                            pRawIp.ip = r2[0];
                            pRawIp.badge = r2[0] + " · " + r2[1] + " · " + ms2 + "ms";
                            pRawIp.ok = true;
                        }
                    } catch (Throwable e2) {
                        pRawIp.badge = "纯IP不可达";
                    }
                }
                latch.countDown();
            }
        });

        pool.execute(() -> {
            long t0 = SystemClock.elapsedRealtime();
            try {
                String raw = httpGetQuick("https://api.bilibili.com/x/web-interface/zone", 3400);
                JSONObject d = new JSONObject(raw).optJSONObject("data");
                long ms = SystemClock.elapsedRealtime() - t0;
                if (d != null && !d.optString("addr", "").isEmpty()) {
                    String ip = d.optString("addr", "");
                    String geo = (d.optString("province", "") + d.optString("isp", "")).trim();
                    if (geo.isEmpty()) geo = d.optString("country", "直连");
                    pLocal.ip = ip;
                    pLocal.badge = ip + " · " + geo + " · " + ms + "ms";
                    pLocal.ok = true;
                    return;
                }
            } catch (Throwable ignored) {
            } finally {
                if (!pLocal.ok) {
                    try {
                        String txt = httpGetQuick("https://myip.ipip.net", 3400).trim();
                        Matcher m = Pattern.compile("(\\d+\\.\\d+\\.\\d+\\.\\d+)").matcher(txt);
                        long ms2 = SystemClock.elapsedRealtime() - t0;
                        if (m.find()) {
                            pLocal.ip = m.group(1);
                            pLocal.badge = pLocal.ip + " · 本地直连 · " + ms2 + "ms";
                            pLocal.ok = true;
                        }
                    } catch (Throwable e2) {
                        pLocal.badge = "本地源超时";
                    }
                }
                latch.countDown();
            }
        });

        try {
            latch.await(8200, TimeUnit.MILLISECONDS);
        } catch (InterruptedException ignored) {}
        pool.shutdownNow();
        return new ProbeItem[]{pClaude, pChatgpt, pGlobal, pRawIp, pLocal};
    }

    static String detectSystemTunnelHygieneWarning(Context ctx) {
        StringBuilder warn = new StringBuilder();
        try {
            ConnectivityManager cm = (ConnectivityManager) ctx.getSystemService(Context.CONNECTIVITY_SERVICE);
            if (cm != null) {
                ProxyInfo pi = cm.getDefaultProxy();
                if (pi != null && pi.getHost() != null && !pi.getHost().isEmpty()) {
                    warn.append("⚠️ 检测到 Clash 附加 HTTP 代理(").append(pi.getHost()).append(")，请在 Clash『设置→网络→系统代理』关闭！");
                }
            }
        } catch (Throwable ignored) {}
        try {
            String pdns = Settings.Global.getString(ctx.getContentResolver(), "private_dns_mode");
            if ("hostname".equalsIgnoreCase(pdns)) {
                if (warn.length() > 0) warn.append("\n");
                warn.append("⚠️ 系统『私人 DNS』已开启自定义域名，可能绕过分流规则！");
            }
        } catch (Throwable ignored) {}
        return warn.toString();
    }

    static final class OemProfile {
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

    static OemProfile detectOemProfile(Context ctx) {
        String m = (Build.MANUFACTURER + " " + Build.BRAND).toLowerCase(Locale.US);
        String pkg = ctx.getPackageName();
        if (m.contains("honor")) {
            return new OemProfile(
                    "荣耀 MagicOS (" + Build.MODEL + ")",
                    "🛡️ 打开荣耀『应用启动管理』",
                    "📌 机型：荣耀 MagicOS (" + Build.MODEL + ")\n"
                            + "1. 将『NENEXU 专线守卫』与『Clash Meta』关闭【自动管理】，勾选允许自启动/关联启动/后台活动；\n"
                            + "2. 多任务界面下拉两张卡片加锁；严禁同时打开独立 Tailscale App 抢占 VPN 槽位。",
                    new Intent[]{
                            new Intent("hihonor.intent.action.HSM_STARTUPAPP_MANAGER"),
                            new Intent().setComponent(new ComponentName("com.hihonor.systemmanager",
                                    "com.hihonor.systemmanager.appcontrol.activity.StartupAppControlActivity")),
                            new Intent().setComponent(new ComponentName("com.hihonor.systemmanager",
                                    "com.hihonor.systemmanager.startupmgr.ui.StartupNormalAppListActivity"))
                    });
        } else if (m.contains("realme") || m.contains("oppo") || m.contains("oneplus")) {
            return new OemProfile(
                    "ColorOS (" + Build.MODEL + ")",
                    "🛡️ 打开应用详情设『完全允许后台』",
                    "📌 机型：真我 / OPPO / 一加 ColorOS\n"
                            + "1. 将本应用与 Clash Meta【耗电管理】均设为【完全允许后台行为】；\n"
                            + "2. 系统设置搜【自启动】打开两项，并在多任务右上角锁定卡片。",
                    new Intent[]{
                            new Intent(Settings.ACTION_APPLICATION_DETAILS_SETTINGS, Uri.parse("package:" + pkg)),
                            new Intent().setComponent(new ComponentName("com.oplus.safecenter",
                                    "com.oplus.safecenter.permission.startup.StartupAppListActivity"))
                    });
        } else if (m.contains("huawei")) {
            return new OemProfile(
                    "华为 HarmonyOS / EMUI",
                    "🛡️ 打开华为『应用启动管理』",
                    "📌 机型：华为 HarmonyOS / EMUI\n关闭本应用与 Clash Meta【自动管理】并打开全部 3 项后台开关。",
                    new Intent[]{
                            new Intent().setComponent(new ComponentName("com.huawei.systemmanager",
                                    "com.huawei.systemmanager.startupmgr.ui.StartupNormalAppListActivity"))
                    });
        } else if (m.contains("xiaomi") || m.contains("redmi") || m.contains("poco")) {
            return new OemProfile(
                    "小米 HyperOS / MIUI",
                    "🛡️ 打开小米『自启动与省电无限制』",
                    "📌 机型：小米澎湃 HyperOS / MIUI\n开启本应用与 Clash Meta 后台自启动，并将省电策略设为【无限制】。",
                    new Intent[]{
                            new Intent("miui.intent.action.OP_AUTO_START"),
                            new Intent(Settings.ACTION_APPLICATION_DETAILS_SETTINGS, Uri.parse("package:" + pkg))
                    });
        } else if (m.contains("vivo") || m.contains("iqoo")) {
            return new OemProfile(
                    "vivo / iQOO OriginOS",
                    "🛡️ 打开 OriginOS『自启动与高耗电』",
                    "📌 机型：vivo / iQOO OriginOS\n开启本应用与 Clash Meta 自启动，并在后台耗电管理中允许后台高耗电。",
                    new Intent[]{
                            new Intent().setComponent(new ComponentName("com.vivo.permissionmanager",
                                    "com.vivo.permissionmanager.activity.BgStartUpManagerActivity")),
                            new Intent(Settings.ACTION_APPLICATION_DETAILS_SETTINGS, Uri.parse("package:" + pkg))
                    });
        }
        return new OemProfile(
                Build.MANUFACTURER + " (" + Build.MODEL + ")",
                "🛡️ 开启『电池后台无限制』",
                "📌 机型：" + Build.MANUFACTURER + " (" + Build.MODEL + ")\n请将本应用与 Clash Meta 设为忽略电池优化并锁定后台。",
                new Intent[]{
                        new Intent(Settings.ACTION_APPLICATION_DETAILS_SETTINGS, Uri.parse("package:" + pkg)),
                        new Intent(Settings.ACTION_IGNORE_BATTERY_OPTIMIZATION_SETTINGS)
                });
    }
}
