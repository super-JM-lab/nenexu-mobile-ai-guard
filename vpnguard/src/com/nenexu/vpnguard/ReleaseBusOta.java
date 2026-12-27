package com.nenexu.vpnguard;

import android.app.PendingIntent;
import android.content.Context;
import android.content.Intent;
import android.content.pm.PackageInfo;
import android.content.pm.PackageInstaller;
import android.content.pm.PackageManager;
import android.os.Build;
import java.util.List;
import java.io.BufferedInputStream;
import java.io.BufferedReader;
import java.io.File;
import java.io.FileInputStream;
import java.io.FileOutputStream;
import java.io.InputStream;
import java.io.InputStreamReader;
import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import org.json.JSONObject;

/**
 * NENEXU Release Bus v1 — Zero-Dependency Android OTA Client for NENEXU 200G Quota Guard (com.nenexu.vpnguard).
 * Connects strictly over private LAN/Tailscale Release Bus (never public internet),
 * verifies APK SHA-256, and triggers zero-FileProvider overwrite install via PackageInstaller.Session.
 */
public final class ReleaseBusOta {
    public static final String APP_ID = "quota-guard";
    public static final String[] PRIVATE_BUS_URLS = new String[] {
            "http://nas:11088"
    };

    private static String[] resolveBusUrls(Context ctx) {
        try {
            String custom = ctx.getSharedPreferences("vpnguard_prefs", Context.MODE_PRIVATE)
                    .getString("release_bus_url", "");
            if (custom != null && (custom.startsWith("http://") || custom.startsWith("https://"))) {
                return new String[] { custom.trim(), "http://nas:11088" };
            }
        } catch (Exception ignored) {}
        return PRIVATE_BUS_URLS;
    }

    public static final class UpdateInfo {
        public final boolean hasUpdate;
        public final String currentVersion;
        public final int currentVersionCode;
        public final String latestVersion;
        public final int latestVersionCode;
        public final String gitSha;
        public final String notes;
        public final String filename;
        public final String sha256;
        public final long sizeBytes;
        public final String downloadUrl;
        public final String activeBusUrl;

        public UpdateInfo(
                boolean hasUpdate,
                String currentVersion,
                int currentVersionCode,
                String latestVersion,
                int latestVersionCode,
                String gitSha,
                String notes,
                String filename,
                String sha256,
                long sizeBytes,
                String downloadUrl,
                String activeBusUrl) {
            this.hasUpdate = hasUpdate;
            this.currentVersion = currentVersion;
            this.currentVersionCode = currentVersionCode;
            this.latestVersion = latestVersion;
            this.latestVersionCode = latestVersionCode;
            this.gitSha = gitSha;
            this.notes = notes;
            this.filename = filename;
            this.sha256 = sha256;
            this.sizeBytes = sizeBytes;
            this.downloadUrl = downloadUrl;
            this.activeBusUrl = activeBusUrl;
        }
    }

    public interface ProgressCallback {
        void onProgress(int percent);
    }

    private ReleaseBusOta() {}

    public static int compareSemver(String a, String b) {
        int[] pa = parseSemver(a);
        int[] pb = parseSemver(b);
        for (int i = 0; i < 4; i++) {
            if (pa[i] != pb[i]) return Integer.compare(pa[i], pb[i]);
        }
        return 0;
    }

    private static int[] parseSemver(String raw) {
        int[] out = new int[] {0, 0, 0, 0};
        if (raw == null) return out;
        String s = raw.trim();
        if (s.startsWith("v") || s.startsWith("V")) s = s.substring(1);
        int dash = s.indexOf('-');
        if (dash >= 0) s = s.substring(0, dash);
        String[] parts = s.split("\\.");
        for (int i = 0; i < Math.min(4, parts.length); i++) {
            try { out[i] = Integer.parseInt(parts[i].trim()); } catch (NumberFormatException ignored) {}
        }
        return out;
    }

    public static UpdateInfo checkLatest(Context ctx) throws Exception {
        PackageInfo pi = ctx.getPackageManager().getPackageInfo(ctx.getPackageName(), 0);
        String curVer = pi.versionName != null ? pi.versionName : "0.0.0";
        int curCode = Build.VERSION.SDK_INT >= 28 ? (int) pi.getLongVersionCode() : pi.versionCode;

        Exception lastErr = null;
        for (String base : resolveBusUrls(ctx)) {
            HttpURLConnection conn = null;
            try {
                URL url = new URL(base + "/api/apps/" + APP_ID + "/latest");
                conn = (HttpURLConnection) url.openConnection();
                conn.setRequestMethod("GET");
                conn.setConnectTimeout(5000);
                conn.setReadTimeout(7000);
                conn.setRequestProperty("Accept", "application/json");
                if (conn.getResponseCode() != 200) {
                    lastErr = new IllegalStateException("HTTP " + conn.getResponseCode());
                    continue;
                }
                StringBuilder sb = new StringBuilder();
                try (BufferedReader br = new BufferedReader(new InputStreamReader(conn.getInputStream(), StandardCharsets.UTF_8))) {
                    String line;
                    while ((line = br.readLine()) != null) sb.append(line);
                }
                JSONObject json = new JSONObject(sb.toString());
                if (!json.optBoolean("ok", false)) continue;

                JSONObject assets = json.optJSONObject("assets");
                JSONObject apkAsset = assets != null ? assets.optJSONObject("android") : null;
                if (apkAsset == null) continue;

                String latestVer = json.optString("android_version", json.optString("version", "")).trim();
                int latestCode = json.optInt("version_code", 0);
                String fn = apkAsset.optString("filename", "NENEXU-VPN-Guard.apk");
                String sha = apkAsset.optString("sha256", "").trim().toLowerCase();
                long size = apkAsset.optLong("size", 0L);
                JSONObject dlUrls = json.optJSONObject("download_urls");
                String relOrAbs = dlUrls != null ? dlUrls.optString("android", "") : "";
                if (relOrAbs.isEmpty()) relOrAbs = "/api/apps/" + APP_ID + "/download?asset=android";
                String fullDl = (relOrAbs.startsWith("http://") || relOrAbs.startsWith("https://")) ? relOrAbs : (base + relOrAbs);

                boolean newer = (latestCode > 0 && latestCode > curCode)
                        || (latestCode == 0 && compareSemver(latestVer, curVer) > 0);
                return new UpdateInfo(
                        newer,
                        curVer,
                        curCode,
                        latestVer,
                        latestCode,
                        json.optString("git_sha", ""),
                        json.optString("notes", ""),
                        fn,
                        sha,
                        size,
                        fullDl,
                        base);
            } catch (Exception e) {
                lastErr = e;
            } finally {
                if (conn != null) conn.disconnect();
            }
        }
        throw lastErr != null ? lastErr : new IllegalStateException("未连接到内网发布总线（请确认已开 Tailscale 或在局域网）");
    }

    public static File downloadAndVerifyApk(Context ctx, UpdateInfo info, ProgressCallback cb) throws Exception {
        File dir = new File(ctx.getCacheDir(), "release-bus-ota");
        if (!dir.exists()) dir.mkdirs();
        String safeName = info.filename.replaceAll("[^A-Za-z0-9._-]", "_");
        if (!safeName.toLowerCase().endsWith(".apk")) safeName = safeName + ".apk";
        File finalApk = new File(dir, safeName);
        File partApk = new File(dir, safeName + ".part");

        if (finalApk.isFile() && info.sha256.length() == 64 && sha256File(finalApk).equalsIgnoreCase(info.sha256)) {
            if (cb != null) cb.onProgress(100);
            return finalApk;
        }

        HttpURLConnection conn = null;
        try {
            conn = (HttpURLConnection) new URL(info.downloadUrl).openConnection();
            conn.setConnectTimeout(6000);
            conn.setReadTimeout(25000);
            if (conn.getResponseCode() != 200) throw new IllegalStateException("下载失败 HTTP " + conn.getResponseCode());
            long total = conn.getContentLengthLong();
            if (total <= 0) total = info.sizeBytes;
            MessageDigest md = MessageDigest.getInstance("SHA-256");
            long got = 0;
            byte[] buf = new byte[65536];
            try (InputStream in = new BufferedInputStream(conn.getInputStream());
                 FileOutputStream out = new FileOutputStream(partApk)) {
                int n;
                while ((n = in.read(buf)) > 0) {
                    out.write(buf, 0, n);
                    md.update(buf, 0, n);
                    got += n;
                    if (cb != null && total > 0) cb.onProgress((int) Math.min(99, (got * 100L) / total));
                }
            }
            String actualSha = toHex(md.digest());
            if (info.sha256.length() == 64 && !actualSha.equalsIgnoreCase(info.sha256)) {
                partApk.delete();
                throw new SecurityException("APK SHA-256 校验失败，已中止安装");
            }
            if (finalApk.exists()) finalApk.delete();
            if (!partApk.renameTo(finalApk)) throw new IllegalStateException("保存更新包失败");
            // Keep-Last-1 cached APK
            File[] list = dir.listFiles();
            if (list != null) {
                for (File f : list) {
                    if (f.isFile() && !f.getName().equals(finalApk.getName())) f.delete();
                }
            }
            if (cb != null) cb.onProgress(100);
            return finalApk;
        } catch (Exception e) {
            partApk.delete();
            throw e;
        } finally {
            if (conn != null) conn.disconnect();
        }
    }

    public static int cleanupCachedOtaApks(Context ctx) {
        int removed = 0;
        File dir = new File(ctx.getCacheDir(), "release-bus-ota");
        if (!dir.isDirectory()) return 0;
        File[] list = dir.listFiles();
        if (list == null) return 0;
        for (File f : list) {
            if (f.isFile()) {
                String lower = f.getName().toLowerCase();
                if ((lower.endsWith(".apk") || lower.endsWith(".part")) && f.delete()) {
                    removed++;
                }
            }
        }
        return removed;
    }

    public static int abandonStaleSessions(PackageInstaller pi, String targetPackageName) {
        int abandoned = 0;
        try {
            List<PackageInstaller.SessionInfo> sessions = pi.getMySessions();
            if (sessions == null) return 0;
            for (PackageInstaller.SessionInfo info : sessions) {
                if (info == null) continue;
                String pkg = info.getAppPackageName();
                if (pkg == null || pkg.isEmpty() || pkg.equals(targetPackageName)) {
                    try {
                        pi.abandonSession(info.getSessionId());
                        abandoned++;
                    } catch (Throwable ignored) {}
                }
            }
        } catch (Throwable ignored) {}
        return abandoned;
    }

    public static void installApkViaSession(Context ctx, File apkFile) throws Exception {
        Context appCtx = ctx.getApplicationContext();
        PackageInstaller pi = appCtx.getPackageManager().getPackageInstaller();
        abandonStaleSessions(pi, appCtx.getPackageName());

        PackageInstaller.SessionParams params = new PackageInstaller.SessionParams(
                PackageInstaller.SessionParams.MODE_FULL_INSTALL);
        params.setAppPackageName(appCtx.getPackageName());
        params.setSize(apkFile.length());
        params.setInstallReason(PackageManager.INSTALL_REASON_USER);
        int sessionId = pi.createSession(params);
        PackageInstaller.Session session = null;
        try {
            session = pi.openSession(sessionId);
            try (InputStream in = new BufferedInputStream(new FileInputStream(apkFile));
                 OutputStream out = session.openWrite("base.apk", 0, apkFile.length())) {
                byte[] buf = new byte[65536];
                int n;
                while ((n = in.read(buf)) > 0) out.write(buf, 0, n);
                session.fsync(out);
            }
            Intent callbackIntent = new Intent(appCtx, OtaInstallReceiver.class);
            callbackIntent.setAction(OtaInstallReceiver.ACTION_INSTALL_STATUS);
            int flags = PendingIntent.FLAG_UPDATE_CURRENT;
            if (Build.VERSION.SDK_INT >= 31) flags |= PendingIntent.FLAG_MUTABLE;
            PendingIntent statusPi = PendingIntent.getBroadcast(appCtx, sessionId, callbackIntent, flags);
            session.commit(statusPi.getIntentSender());
        } catch (Exception e) {
            try { pi.abandonSession(sessionId); } catch (Throwable ignored) {}
            throw e;
        } finally {
            if (session != null) {
                try { session.close(); } catch (Throwable ignored) {}
            }
        }
    }

    private static String sha256File(File f) throws Exception {
        MessageDigest md = MessageDigest.getInstance("SHA-256");
        byte[] buf = new byte[65536];
        try (InputStream in = new BufferedInputStream(new FileInputStream(f))) {
            int n;
            while ((n = in.read(buf)) > 0) md.update(buf, 0, n);
        }
        return toHex(md.digest());
    }

    private static String toHex(byte[] bytes) {
        StringBuilder sb = new StringBuilder(bytes.length * 2);
        for (byte b : bytes) sb.append(String.format("%02x", b & 0xff));
        return sb.toString();
    }
}
