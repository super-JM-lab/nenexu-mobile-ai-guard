package com.nenexu.vpnguard;

import android.app.AlarmManager;
import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.app.Service;
import android.content.BroadcastReceiver;
import android.content.ComponentName;
import android.content.Context;
import android.content.Intent;
import android.content.IntentFilter;
import android.graphics.Color;
import android.graphics.PixelFormat;
import android.graphics.Typeface;
import android.graphics.drawable.GradientDrawable;
import android.media.AudioManager;
import android.media.ToneGenerator;
import android.net.ConnectivityManager;
import android.net.Network;
import android.net.NetworkCapabilities;
import android.net.NetworkRequest;
import android.os.Build;
import android.os.Handler;
import android.os.IBinder;
import android.os.Looper;
import android.os.SystemClock;
import android.os.VibrationEffect;
import android.os.Vibrator;
import android.provider.Settings;
import android.service.notification.NotificationListenerService;
import android.util.Log;
import android.util.TypedValue;
import android.view.Gravity;
import android.view.View;
import android.view.WindowManager;
import android.widget.Button;
import android.widget.LinearLayout;
import android.widget.TextView;
import java.io.File;

public class VpnGuardService extends Service {
    private static final String TAG = "NENEXU_GUARD";
    public static final String ACTION_PAUSE_GUARD = "com.nenexu.vpnguard.PAUSE_60S";
    public static final String ACTION_PAUSE_3MIN = "com.nenexu.vpnguard.PAUSE_180S";
    public static final String ACTION_TEST_SHIELD = "com.nenexu.vpnguard.TEST_SHIELD";
    private static final String CH_GUARD = "nenexu_vpn_guard_status";
    private static final String CH_ALARM = "nenexu_vpn_guard_alarm";
    private static final int NOTIF_ID = 1001;
    private static final int ALARM_ID = 1002;

    public static volatile boolean isVpnOnline = false;
    public static volatile long pausedUntilMs = 0;

    private ConnectivityManager cm;
    private ConnectivityManager.NetworkCallback defaultCallback;
    private ConnectivityManager.NetworkCallback vpnCallback;
    private BroadcastReceiver screenReceiver;
    private Handler mainHandler;
    private WindowManager wm;
    private View shieldView;
    private TextView shieldTitle;
    private TextView shieldBody;
    private Button reconnectBtn;
    private Button dismissBtn;
    private boolean wasEverOnline = false;
    private boolean protectionActive = false;

    private long lastTrafficPollMs = 0L;

    private final Runnable pollWatchdog = new Runnable() {
        @Override
        public void run() {
            evaluateVpnState("poll");
            long now = SystemClock.elapsedRealtime();
            if (isVpnOnline && now - lastTrafficPollMs >= 2000L) {
                lastTrafficPollMs = now;
                final Context appCtx = getApplicationContext();
                new Thread(() -> MainActivity.pollClashLiveTraffic(appCtx, false)).start();
            }
            mainHandler.postDelayed(this, 1500);
        }
    };

    @Override
    public void onCreate() {
        super.onCreate();
        mainHandler = new Handler(Looper.getMainLooper());
        cm = (ConnectivityManager) getSystemService(Context.CONNECTIVITY_SERVICE);
        wm = (WindowManager) getSystemService(Context.WINDOW_SERVICE);
        createChannels();
        GuardJobService.schedulePeriodic(this);
        requestSystemBinderRebind();
        isVpnOnline = checkCurrentVpn();
        if (isVpnOnline) wasEverOnline = true;
        startForeground(NOTIF_ID, buildStatusNotif(isVpnOnline));
        registerVpnMonitor();
        mainHandler.postDelayed(pollWatchdog, 1500);
    }

    private void requestSystemBinderRebind() {
        try {
            if (KeepAliveNotificationService.isEnabled(this)) {
                NotificationListenerService.requestRebind(
                        new ComponentName(this, KeepAliveNotificationService.class));
            }
        } catch (Throwable ignored) {}
    }

    @Override
    public int onStartCommand(Intent intent, int flags, int startId) {
        GuardJobService.schedulePeriodic(this);
        if (intent != null && ACTION_PAUSE_GUARD.equals(intent.getAction())) {
            pausedUntilMs = System.currentTimeMillis() + 60_000L;
            protectionActive = false;
            hideShield();
        } else if (intent != null && ACTION_PAUSE_3MIN.equals(intent.getAction())) {
            pausedUntilMs = System.currentTimeMillis() + 180_000L;
            protectionActive = false;
            hideShield();
        } else if (intent != null && ACTION_TEST_SHIELD.equals(intent.getAction())) {
            showShield(true);
        } else {
            evaluateVpnState("onStartCommand");
        }
        return START_STICKY;
    }

    @Override
    public void onTaskRemoved(Intent rootIntent) {
        scheduleImmediateSelfHeal();
        super.onTaskRemoved(rootIntent);
    }

    private void scheduleImmediateSelfHeal() {
        try {
            AlarmManager am = (AlarmManager) getSystemService(Context.ALARM_SERVICE);
            if (am == null) return;
            Intent restart = new Intent(getApplicationContext(), VpnGuardService.class);
            PendingIntent pi;
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
                pi = PendingIntent.getForegroundService(
                        getApplicationContext(), 99, restart,
                        PendingIntent.FLAG_ONE_SHOT | PendingIntent.FLAG_IMMUTABLE);
            } else {
                pi = PendingIntent.getService(
                        getApplicationContext(), 99, restart,
                        PendingIntent.FLAG_ONE_SHOT | PendingIntent.FLAG_IMMUTABLE);
            }
            am.set(AlarmManager.ELAPSED_REALTIME_WAKEUP, SystemClock.elapsedRealtime() + 800L, pi);
        } catch (Throwable ignored) {}
    }

    private boolean checkCurrentVpn() {
        try {
            if (cm != null) {
                Network active = cm.getActiveNetwork();
                if (active != null) {
                    NetworkCapabilities cap = cm.getNetworkCapabilities(active);
                    if (cap != null && cap.hasTransport(NetworkCapabilities.TRANSPORT_VPN)) {
                        return true;
                    }
                }
                for (Network n : cm.getAllNetworks()) {
                    NetworkCapabilities cap = cm.getNetworkCapabilities(n);
                    if (cap != null && cap.hasTransport(NetworkCapabilities.TRANSPORT_VPN)) {
                        return true;
                    }
                }
            }
            if (new File("/sys/class/net/tun0").exists()) {
                return true;
            }
        } catch (Throwable ignored) {}
        return false;
    }

    private synchronized void evaluateVpnState(String reason) {
        boolean nowUp = checkCurrentVpn();
        if (nowUp) {
            boolean changed = !isVpnOnline || protectionActive;
            isVpnOnline = true;
            wasEverOnline = true;
            if (changed) {
                protectionActive = false;
                updateStatusNotif(true);
                onVpnRestored();
            }
        } else {
            boolean wasUp = isVpnOnline;
            isVpnOnline = false;
            if (wasUp) {
                updateStatusNotif(false);
            }
            if (wasEverOnline && !protectionActive && System.currentTimeMillis() >= pausedUntilMs) {
                protectionActive = true;
                triggerEmergencyProtection();
            }
        }
    }

    private void registerVpnMonitor() {
        defaultCallback = new ConnectivityManager.NetworkCallback() {
            @Override
            public void onAvailable(Network network) {
                mainHandler.post(() -> evaluateVpnState("onAvailable"));
            }

            @Override
            public void onCapabilitiesChanged(Network network, NetworkCapabilities caps) {
                mainHandler.post(() -> evaluateVpnState("onCapabilitiesChanged"));
            }

            @Override
            public void onLost(Network network) {
                mainHandler.post(() -> evaluateVpnState("onLost"));
            }
        };
        try { cm.registerDefaultNetworkCallback(defaultCallback); } catch (Throwable ignored) {}

        vpnCallback = new ConnectivityManager.NetworkCallback() {
            @Override
            public void onAvailable(Network network) {
                mainHandler.post(() -> evaluateVpnState("vpn_onAvailable"));
            }

            @Override
            public void onLost(Network network) {
                mainHandler.post(() -> evaluateVpnState("vpn_onLost"));
            }
        };
        try {
            NetworkRequest vpnReq = new NetworkRequest.Builder()
                    .addTransportType(NetworkCapabilities.TRANSPORT_VPN)
                    .removeCapability(NetworkCapabilities.NET_CAPABILITY_NOT_VPN)
                    .build();
            cm.registerNetworkCallback(vpnReq, vpnCallback);
        } catch (Throwable ignored) {}

        screenReceiver = new BroadcastReceiver() {
            @Override
            public void onReceive(Context context, Intent intent) {
                mainHandler.post(() -> {
                    evaluateVpnState("screen_wakeup");
                    if (protectionActive && !isVpnOnline) {
                        tryReconnectClashMeta();
                    }
                });
            }
        };
        try {
            IntentFilter f = new IntentFilter();
            f.addAction(Intent.ACTION_SCREEN_ON);
            f.addAction(Intent.ACTION_USER_PRESENT);
            registerReceiver(screenReceiver, f);
        } catch (Throwable ignored) {}
    }

    private void triggerEmergencyProtection() {
        showShield(false);

        try {
            Vibrator vib = (Vibrator) getSystemService(Context.VIBRATOR_SERVICE);
            if (vib != null) {
                vib.vibrate(VibrationEffect.createWaveform(new long[]{0, 450, 150, 450, 150, 600}, -1));
            }
            ToneGenerator tg = new ToneGenerator(AudioManager.STREAM_ALARM, 95);
            tg.startTone(ToneGenerator.TONE_CDMA_ALERT_CALL_GUARD, 600);
        } catch (Throwable ignored) {}

        try {
            NotificationManager nm = (NotificationManager) getSystemService(Context.NOTIFICATION_SERVICE);
            Intent openMain = new Intent(this, MainActivity.class);
            PendingIntent pi = PendingIntent.getActivity(this, 10, openMain, PendingIntent.FLAG_IMMUTABLE);
            Notification alarm = new Notification.Builder(this, CH_ALARM)
                    .setSmallIcon(android.R.drawable.stat_sys_warning)
                    .setContentTitle("🚨 警告：美国住宅 VPN 已断开！")
                    .setContentText("已拦截屏幕防误触 Claude，正在自动重连 Clash Meta…")
                    .setContentIntent(pi)
                    .setAutoCancel(true)
                    .build();
            nm.notify(ALARM_ID, alarm);
        } catch (Throwable ignored) {}

        mainHandler.postDelayed(this::tryReconnectClashMeta, 120);
    }

    public void tryReconnectClashMeta() {
        try {
            Intent startClash = new Intent("com.github.metacubex.clash.meta.action.START_CLASH");
            startClash.setClassName("com.github.metacubex.clash.meta", "com.github.kr328.clash.ExternalControlActivity");
            startClash.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
            startActivity(startClash);
        } catch (Throwable t) {
            Log.e(TAG, "START_CLASH failed", t);
        }
    }

    private int dp(int v) {
        return (int) TypedValue.applyDimension(TypedValue.COMPLEX_UNIT_DIP, v, getResources().getDisplayMetrics());
    }

    private void showShield(boolean isTest) {
        if (!Settings.canDrawOverlays(this)) return;
        if (shieldView != null) {
            setShieldDisconnectedStyle(isTest);
            return;
        }

        LinearLayout root = new LinearLayout(this);
        root.setOrientation(LinearLayout.VERTICAL);
        root.setGravity(Gravity.CENTER);
        root.setPadding(dp(28), dp(48), dp(28), dp(48));
        root.setClickable(true);
        root.setFocusable(true);

        shieldTitle = new TextView(this);
        shieldTitle.setTextSize(TypedValue.COMPLEX_UNIT_SP, 24);
        shieldTitle.setTypeface(Typeface.DEFAULT_BOLD);
        shieldTitle.setTextColor(Color.WHITE);
        shieldTitle.setGravity(Gravity.CENTER);
        root.addView(shieldTitle);

        shieldBody = new TextView(this);
        shieldBody.setTextSize(TypedValue.COMPLEX_UNIT_SP, 16);
        shieldBody.setTextColor(Color.parseColor("#FFE4E6"));
        shieldBody.setGravity(Gravity.CENTER);
        LinearLayout.LayoutParams bodyLp = new LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT);
        bodyLp.topMargin = dp(18);
        bodyLp.bottomMargin = dp(32);
        root.addView(shieldBody, bodyLp);

        reconnectBtn = new Button(this);
        reconnectBtn.setText("⚡ 立即重连美国住宅 VPN (Clash Meta)");
        reconnectBtn.setTextSize(TypedValue.COMPLEX_UNIT_SP, 16);
        reconnectBtn.setTypeface(Typeface.DEFAULT_BOLD);
        reconnectBtn.setTextColor(Color.parseColor("#991B1B"));
        GradientDrawable btnBg = new GradientDrawable();
        btnBg.setColor(Color.WHITE);
        btnBg.setCornerRadius(dp(14));
        reconnectBtn.setBackground(btnBg);
        reconnectBtn.setPadding(dp(20), dp(16), dp(20), dp(16));
        reconnectBtn.setOnClickListener(v -> tryReconnectClashMeta());
        LinearLayout.LayoutParams btnLp = new LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT);
        btnLp.bottomMargin = dp(16);
        root.addView(reconnectBtn, btnLp);

        dismissBtn = new Button(this);
        dismissBtn.setText("我知道了，暂停拦截 60 秒（请先关掉 Claude）");
        dismissBtn.setTextSize(TypedValue.COMPLEX_UNIT_SP, 14);
        dismissBtn.setTextColor(Color.WHITE);
        GradientDrawable disBg = new GradientDrawable();
        disBg.setColor(Color.parseColor("#44000000"));
        disBg.setStroke(dp(1), Color.parseColor("#88FFFFFF"));
        disBg.setCornerRadius(dp(12));
        dismissBtn.setBackground(disBg);
        dismissBtn.setPadding(dp(16), dp(12), dp(16), dp(12));
        dismissBtn.setOnClickListener(v -> {
            if (!isTest) {
                pausedUntilMs = System.currentTimeMillis() + 60_000L;
            }
            protectionActive = false;
            hideShield();
        });
        root.addView(dismissBtn, new LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT));

        shieldView = root;
        setShieldDisconnectedStyle(isTest);

        WindowManager.LayoutParams lp = new WindowManager.LayoutParams(
                WindowManager.LayoutParams.MATCH_PARENT,
                WindowManager.LayoutParams.MATCH_PARENT,
                WindowManager.LayoutParams.TYPE_APPLICATION_OVERLAY,
                WindowManager.LayoutParams.FLAG_LAYOUT_IN_SCREEN
                        | WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON,
                PixelFormat.TRANSLUCENT);
        lp.gravity = Gravity.CENTER;
        try {
            wm.addView(shieldView, lp);
        } catch (Throwable t) {
            shieldView = null;
        }
    }

    private void setShieldDisconnectedStyle(boolean isTest) {
        if (shieldView == null) return;
        shieldView.setBackgroundColor(Color.parseColor("#EE991B1B"));
        shieldTitle.setText(isTest ? "🛡️ 演习测试：防误触护盾工作正常" : "🛑 美国住宅 VPN 刚刚断开！");
        shieldBody.setText(isTest
                ? "当意外断触或第三方加速器抢槽位导致 Clash Meta 断开时，本红色护盾在 0.016 秒内遮挡全屏，物理阻止误点 Claude 发送按钮，并自动重连 Clash Meta。\n\n点击下方按钮关闭演习画面。"
                : "为保护您的 Claude / ChatGPT / Gemini 账号不暴露本地真实 IP，全屏防误触护盾已立即锁定屏幕点击，并正在自动重连 Clash Meta…\n\n若未自动恢复，请点下方白色按钮一键重连。");
        reconnectBtn.setVisibility(isTest ? View.GONE : View.VISIBLE);
        dismissBtn.setText(isTest ? "✅ 结束演习，返回使用" : "我知道了，暂停拦截 60 秒（请先关掉 Claude）");
    }

    private void onVpnRestored() {
        try {
            NotificationManager nm = (NotificationManager) getSystemService(Context.NOTIFICATION_SERVICE);
            nm.cancel(ALARM_ID);
        } catch (Throwable ignored) {}

        if (shieldView != null) {
            shieldView.setBackgroundColor(Color.parseColor("#EE065F46"));
            shieldTitle.setText("✅ 美国住宅 VPN 已恢复连接！");
            shieldBody.setText("港陆三车道加密隧道已重新接管流量，现在可以安全继续使用 Claude / ChatGPT / Gemini。");
            reconnectBtn.setVisibility(View.GONE);
            dismissBtn.setText("✅ 立即返回继续对话");
            mainHandler.postDelayed(this::hideShield, 1800);
        }
    }

    private void hideShield() {
        if (shieldView != null) {
            try { wm.removeView(shieldView); } catch (Throwable ignored) {}
            shieldView = null;
        }
    }

    private void createChannels() {
        NotificationManager nm = (NotificationManager) getSystemService(Context.NOTIFICATION_SERVICE);
        NotificationChannel ch1 = new NotificationChannel(CH_GUARD, "VPN 实时守护状态", NotificationManager.IMPORTANCE_LOW);
        ch1.setDescription("静默监听 VPN 隧道在线状态，零耗电不死守护");
        nm.createNotificationChannel(ch1);

        NotificationChannel ch2 = new NotificationChannel(CH_ALARM, "VPN 意外断线紧急警报", NotificationManager.IMPORTANCE_HIGH);
        ch2.enableVibration(true);
        nm.createNotificationChannel(ch2);
    }

    private String resolveAppVersion() {
        try {
            String vn = getPackageManager().getPackageInfo(getPackageName(), 0).versionName;
            if (vn != null && !vn.isEmpty()) return vn;
        } catch (Throwable ignored) {}
        return "2.2.0";
    }

    private Notification buildStatusNotif(boolean online) {
        Intent i = new Intent(this, MainActivity.class);
        PendingIntent pi = PendingIntent.getActivity(this, 0, i, PendingIntent.FLAG_IMMUTABLE);
        String ver = resolveAppVersion();
        Notification.Builder nb = new Notification.Builder(this, CH_GUARD)
                .setSmallIcon(online ? android.R.drawable.ic_lock_idle_lock : android.R.drawable.stat_sys_warning)
                .setContentTitle(online ? "🛡️ NENEXU 专线守卫 v" + ver + "：实时防漏守护中" : "⚠️ NENEXU 专线守卫 v" + ver + "：当前未开启 VPN")
                .setContentText(online ? "住宅专线防烧穿 + 美区 9TB 容灾与秒级分应用统计已就绪" : "打开 Claude / Muse 前请确保 Clash Meta 运行中")
                .setCategory(Notification.CATEGORY_SERVICE)
                .setOngoing(true)
                .setContentIntent(pi);
        if (Build.VERSION.SDK_INT >= 31) {
            nb.setForegroundServiceBehavior(Notification.FOREGROUND_SERVICE_IMMEDIATE);
        }
        return nb.build();
    }

    private void updateStatusNotif(boolean online) {
        NotificationManager nm = (NotificationManager) getSystemService(Context.NOTIFICATION_SERVICE);
        nm.notify(NOTIF_ID, buildStatusNotif(online));
    }

    @Override
    public void onDestroy() {
        mainHandler.removeCallbacks(pollWatchdog);
        if (cm != null && defaultCallback != null) {
            try { cm.unregisterNetworkCallback(defaultCallback); } catch (Throwable ignored) {}
        }
        if (cm != null && vpnCallback != null) {
            try { cm.unregisterNetworkCallback(vpnCallback); } catch (Throwable ignored) {}
        }
        if (screenReceiver != null) {
            try { unregisterReceiver(screenReceiver); } catch (Throwable ignored) {}
        }
        hideShield();
        scheduleImmediateSelfHeal();
        super.onDestroy();
    }

    @Override
    public IBinder onBind(Intent intent) {
        return null;
    }
}
