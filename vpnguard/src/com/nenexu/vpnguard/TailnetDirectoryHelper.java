package com.nenexu.vpnguard;

import android.content.Context;
import android.content.Intent;
import android.content.SharedPreferences;
import android.graphics.Color;
import android.graphics.Typeface;
import android.graphics.drawable.GradientDrawable;
import android.net.Uri;
import android.util.TypedValue;
import android.view.Gravity;
import android.view.View;
import android.view.ViewGroup;
import android.widget.BaseAdapter;
import android.widget.LinearLayout;
import android.widget.TextView;
import android.widget.Toast;
import java.io.ByteArrayOutputStream;
import java.io.InputStream;
import java.net.Inet4Address;
import java.net.InetAddress;
import java.net.NetworkInterface;
import java.nio.charset.StandardCharsets;
import java.util.ArrayList;
import java.util.Enumeration;
import java.util.HashSet;
import java.util.List;
import java.util.Locale;
import java.util.Set;
import java.util.regex.Matcher;
import java.util.regex.Pattern;
import org.json.JSONArray;
import org.json.JSONObject;

final class TailnetDirectoryHelper {
    static final String KEY_TAILNET_TEXT = "tailnet_devices_text";
    static final String KEY_LIVE_NAV_APPS_JSON = "tailnet_live_nav_apps_v22";
    static final String KEY_LIVE_NAV_DEVS_JSON = "tailnet_live_nav_devs_v22";
    static final String KEY_LIVE_NAV_SYNC_TIME = "tailnet_live_nav_sync_time";

    private TailnetDirectoryHelper() {}

    static final class NavRowItem {
        final String title;
        final String badge;
        final String copyValue;
        final String openUrl;
        final String accentHex;
        final boolean core;
        final String searchBlob;

        NavRowItem(String title, String badge, String copyValue, String openUrl, String accentHex, boolean core) {
            this.title = title;
            this.badge = badge;
            this.copyValue = copyValue;
            this.openUrl = openUrl;
            this.accentHex = accentHex;
            this.core = core;
            this.searchBlob = (title + " " + badge + " " + copyValue + " " + (openUrl == null ? "" : openUrl))
                    .toLowerCase(Locale.US);
        }
    }

    interface CopyCallback {
        void onCopy(String label, String value);
    }

    static final class NavListAdapter extends BaseAdapter {
        private final Context ctx;
        private final CopyCallback copyCb;
        private final List<NavRowItem> items = new ArrayList<>();

        NavListAdapter(Context ctx, CopyCallback copyCb) {
            this.ctx = ctx;
            this.copyCb = copyCb;
        }

        void submitList(List<NavRowItem> next) {
            items.clear();
            if (next != null) items.addAll(next);
            notifyDataSetChanged();
        }

        @Override
        public int getCount() {
            return items.size();
        }

        @Override
        public NavRowItem getItem(int position) {
            return items.get(position);
        }

        @Override
        public long getItemId(int position) {
            return position;
        }

        private int dp(int v) {
            return (int) TypedValue.applyDimension(TypedValue.COMPLEX_UNIT_DIP, v, ctx.getResources().getDisplayMetrics());
        }

        private static final class ViewHolder {
            LinearLayout root;
            TextView tvTitle;
            TextView tvBadge;
            TextView btnOpen;
        }

        @Override
        public View getView(int position, View convertView, ViewGroup parent) {
            ViewHolder vh;
            if (convertView == null) {
                vh = new ViewHolder();
                LinearLayout wrap = new LinearLayout(ctx);
                wrap.setOrientation(LinearLayout.VERTICAL);
                wrap.setPadding(0, dp(3), 0, dp(3));

                LinearLayout row = new LinearLayout(ctx);
                row.setOrientation(LinearLayout.HORIZONTAL);
                row.setGravity(Gravity.CENTER_VERTICAL);
                row.setPadding(dp(11), dp(8), dp(11), dp(8));
                GradientDrawable bg = new GradientDrawable();
                bg.setColor(Color.parseColor("#131E33"));
                bg.setStroke(dp(1), Color.parseColor("#1E293B"));
                bg.setCornerRadius(dp(10));
                row.setBackground(bg);

                LinearLayout textCol = new LinearLayout(ctx);
                textCol.setOrientation(LinearLayout.VERTICAL);
                LinearLayout.LayoutParams tclp = new LinearLayout.LayoutParams(
                        0, LinearLayout.LayoutParams.WRAP_CONTENT, 1.0f);

                TextView tvTitle = new TextView(ctx);
                tvTitle.setTextSize(TypedValue.COMPLEX_UNIT_SP, 12.5f);
                tvTitle.setTypeface(Typeface.DEFAULT_BOLD);
                tvTitle.setTextColor(Color.parseColor("#F1F5F9"));
                tvTitle.setSingleLine(true);
                textCol.addView(tvTitle);

                TextView tvBadge = new TextView(ctx);
                tvBadge.setTextSize(TypedValue.COMPLEX_UNIT_SP, 11.5f);
                tvBadge.setTypeface(Typeface.MONOSPACE, Typeface.BOLD);
                tvBadge.setSingleLine(true);
                textCol.addView(tvBadge);

                row.addView(textCol, tclp);

                TextView btnOpen = new TextView(ctx);
                btnOpen.setText("🌐 打开");
                btnOpen.setTextSize(TypedValue.COMPLEX_UNIT_SP, 11f);
                btnOpen.setTypeface(Typeface.DEFAULT_BOLD);
                btnOpen.setTextColor(Color.WHITE);
                btnOpen.setPadding(dp(10), dp(6), dp(10), dp(6));
                GradientDrawable obg = new GradientDrawable();
                obg.setColor(Color.parseColor("#0284C7"));
                obg.setCornerRadius(dp(8));
                btnOpen.setBackground(obg);
                LinearLayout.LayoutParams olp = new LinearLayout.LayoutParams(
                        LinearLayout.LayoutParams.WRAP_CONTENT, LinearLayout.LayoutParams.WRAP_CONTENT);
                olp.leftMargin = dp(8);
                row.addView(btnOpen, olp);

                wrap.addView(row, new LinearLayout.LayoutParams(
                        LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT));
                vh.root = row;
                vh.tvTitle = tvTitle;
                vh.tvBadge = tvBadge;
                vh.btnOpen = btnOpen;
                convertView = wrap;
                convertView.setTag(vh);
            } else {
                vh = (ViewHolder) convertView.getTag();
            }

            final NavRowItem item = getItem(position);
            vh.tvTitle.setText(item.title);
            vh.tvBadge.setText(item.badge + " 📋");
            vh.tvBadge.setTextColor(Color.parseColor(item.accentHex));

            vh.root.setOnClickListener(v -> {
                if (copyCb != null) copyCb.onCopy(item.title, item.copyValue);
            });

            if (item.openUrl != null && (item.openUrl.startsWith("http://") || item.openUrl.startsWith("https://"))) {
                vh.btnOpen.setVisibility(View.VISIBLE);
                vh.btnOpen.setOnClickListener(v -> {
                    try {
                        Intent bi = new Intent(Intent.ACTION_VIEW, Uri.parse(item.openUrl));
                        bi.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
                        ctx.startActivity(bi);
                    } catch (Throwable e) {
                        Toast.makeText(ctx, "无法打开：" + item.openUrl, Toast.LENGTH_SHORT).show();
                    }
                });
            } else {
                vh.btnOpen.setVisibility(View.GONE);
                vh.btnOpen.setOnClickListener(null);
            }
            return convertView;
        }
    }

    static String parseAnyTailnetInput(String raw) {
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
        Pattern linePat = Pattern.compile("^(.+?)[=:：\\s]+(\\d+\\.\\d+\\.\\d+\\.\\d+)$");
        for (String line : trimmed.split("\n")) {
            String l = line.trim();
            if (l.isEmpty() || l.startsWith("#")) continue;
            Matcher m = linePat.matcher(l);
            if (m.find()) {
                String n = m.group(1).replaceAll("[|=:：]+$", "").trim();
                String ip = m.group(2).trim();
                sb.append(n).append("=").append(ip).append("\n");
            }
        }
        return sb.toString().trim();
    }

    static String extractIpPortBadge(String urlStr) {
        if (urlStr == null || urlStr.isEmpty()) return "";
        try {
            Uri u = Uri.parse(urlStr);
            String h = u.getHost();
            int p = u.getPort();
            String path = u.getPath();
            if (h == null || h.isEmpty()) return urlStr;
            String base = p > 0 ? (h + ":" + p) : h;
            if (path != null && !path.isEmpty() && !"/".equals(path)) {
                if (path.length() <= 20) {
                    return base + path;
                }
                String[] segs = path.split("/");
                String first = segs.length > 1 ? segs[1] : "";
                String last = segs[segs.length - 1];
                if (last.length() > 8) last = last.substring(last.length() - 6);
                return base + "/" + first + "/…" + last;
            }
            return base;
        } catch (Throwable ignored) {
            return urlStr;
        }
    }

    private static JSONObject readBundledTailnetAsset(Context ctx) {
        try {
            InputStream is = ctx.getAssets().open("tailnet_directory.json");
            ByteArrayOutputStream bos = new ByteArrayOutputStream();
            byte[] buf = new byte[4096];
            int n;
            while ((n = is.read(buf)) != -1) bos.write(buf, 0, n);
            is.close();
            return new JSONObject(new String(bos.toByteArray(), StandardCharsets.UTF_8));
        } catch (Throwable ignored) {
            return null;
        }
    }

    private static List<String[]> collectLocalInterfaceIps() {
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
                                : (name.startsWith("wlan") ? ("本机 Wi-Fi 网卡 (" + name + ")")
                                : ("本机蜂窝网卡 (" + name + ")"));
                        out.add(new String[]{label, a.getHostAddress()});
                    }
                }
            }
        } catch (Throwable ignored) {}
        return out;
    }

    /**
     * Populates countsOut = [coreAppsCount, allAppsCount, devicesPlusNicsCount, totalAppsCount, totalDevsCount]
     */
    static List<NavRowItem> buildFilteredRows(Context ctx, int subTab, String query, int[] countsOut) {
        JSONObject bundled = readBundledTailnetAsset(ctx);
        SharedPreferences sp = ctx.getSharedPreferences(GuardLedgerTracker.PREFS, Context.MODE_PRIVATE);

        List<NavRowItem> allApps = new ArrayList<>();
        Set<String> seenNormUrls = new HashSet<>();

        String liveJson = sp.getString(KEY_LIVE_NAV_APPS_JSON, "");
        if (liveJson != null && !liveJson.isEmpty()) {
            appendAppsFromJsonArray(liveJson, allApps, seenNormUrls);
        }
        if (bundled != null) {
            JSONArray bApps = bundled.optJSONArray("apps");
            if (bApps != null) {
                appendAppsFromArrayObj(bApps, allApps, seenNormUrls);
            }
        }

        List<NavRowItem> devAndNics = new ArrayList<>();
        for (String[] nic : collectLocalInterfaceIps()) {
            devAndNics.add(new NavRowItem("📡 " + nic[0], nic[1], nic[1], null, "#34D399", true));
        }

        Set<String> seenDevIps = new HashSet<>();
        int pureDevCount = 0;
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
                        devAndNics.add(new NavRowItem("💻 " + nm, ip, ip, null, "#C4B5FD", false));
                        pureDevCount++;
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
                        devAndNics.add(new NavRowItem("🔹 " + nm, ip, ip, null, "#C4B5FD", false));
                        pureDevCount++;
                    }
                }
            } catch (Throwable ignored) {}
        }
        String saved = sp.getString(KEY_TAILNET_TEXT, "");
        if (saved != null && !saved.trim().isEmpty()) {
            for (String line : saved.split("\n")) {
                int eq = line.indexOf('=');
                if (eq > 0) {
                    String nm = line.substring(0, eq).trim();
                    String ip = line.substring(eq + 1).trim();
                    if (!ip.isEmpty() && !seenDevIps.contains(ip)) {
                        seenDevIps.add(ip);
                        devAndNics.add(new NavRowItem("📌 " + nm, ip, ip, null, "#FDE68A", false));
                        pureDevCount++;
                    }
                }
            }
        }

        List<NavRowItem> coreApps = new ArrayList<>();
        for (NavRowItem a : allApps) {
            if (a.core) coreApps.add(a);
        }
        if (coreApps.isEmpty()) {
            for (int i = 0; i < Math.min(12, allApps.size()); i++) {
                coreApps.add(allApps.get(i));
            }
        }

        if (countsOut != null && countsOut.length >= 5) {
            countsOut[0] = coreApps.size();
            countsOut[1] = allApps.size();
            countsOut[2] = devAndNics.size();
            countsOut[3] = allApps.size();
            countsOut[4] = pureDevCount;
        }

        String q = query == null ? "" : query.trim().toLowerCase(Locale.US);
        List<NavRowItem> source;
        if (!q.isEmpty()) {
            // When searching, search across ALL apps + ALL devices/NICs globally so user finds anything instantly
            source = new ArrayList<>(allApps.size() + devAndNics.size());
            source.addAll(allApps);
            source.addAll(devAndNics);
        } else if (subTab == 0) {
            source = coreApps;
        } else if (subTab == 1) {
            source = allApps;
        } else {
            source = devAndNics;
        }

        if (q.isEmpty()) return source;

        List<NavRowItem> matched = new ArrayList<>();
        for (NavRowItem it : source) {
            if (it.searchBlob.contains(q)) {
                matched.add(it);
            }
        }
        return matched;
    }

    private static void appendAppsFromJsonArray(String jsonStr, List<NavRowItem> out, Set<String> seen) {
        try {
            appendAppsFromArrayObj(new JSONArray(jsonStr), out, seen);
        } catch (Throwable ignored) {}
    }

    private static void appendAppsFromArrayObj(JSONArray arr, List<NavRowItem> out, Set<String> seen) {
        for (int i = 0; i < arr.length(); i++) {
            JSONObject o = arr.optJSONObject(i);
            if (o == null) continue;
            String nm = o.optString("name", "").trim();
            String ur = o.optString("url", "").trim();
            boolean cr = o.optBoolean("core", false);
            String norm = ur.replaceAll("/+$", "").toLowerCase(Locale.US);
            if (!nm.isEmpty() && !ur.isEmpty() && !seen.contains(norm)) {
                seen.add(norm);
                out.add(new NavRowItem(nm, extractIpPortBadge(ur), ur, ur, "#38BDF8", cr));
            }
        }
    }

    static int syncLiveNavBlocking(Context ctx) {
        List<String> candidateUrls = new ArrayList<>();
        JSONObject bundled = readBundledTailnetAsset(ctx);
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

        for (String api : candidateUrls) {
            try {
                String raw = GuardLedgerTracker.httpGetQuick(api, 3500);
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
                            if (hIp != null && hIp.matches("^\\d+\\.\\d+\\.\\d+\\.\\d+$") && !seenHosts.contains(hIp)) {
                                seenHosts.add(hIp);
                                JSONObject dv = new JSONObject();
                                dv.put("name", hLabel.isEmpty() ? ("组网节点 " + hIp) : ("组网节点 · " + hLabel));
                                dv.put("ip", hIp);
                                devs.put(dv);
                            }
                        } catch (Throwable ignored) {}
                    }
                    if (clean.length() > 0) {
                        SharedPreferences.Editor ed = ctx.getSharedPreferences(GuardLedgerTracker.PREFS, Context.MODE_PRIVATE)
                                .edit()
                                .putString(KEY_LIVE_NAV_APPS_JSON, clean.toString())
                                .putString(KEY_LIVE_NAV_SYNC_TIME, GuardLedgerTracker.nowClockStr());
                        if (devs.length() > 0) {
                            ed.putString(KEY_LIVE_NAV_DEVS_JSON, devs.toString());
                        }
                        ed.apply();
                        return clean.length();
                    }
                }
            } catch (Throwable ignored) {}
        }
        return -1;
    }
}
