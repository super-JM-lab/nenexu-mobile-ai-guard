package com.nenexu.vpnguard;

import android.content.ComponentName;
import android.content.Context;
import android.content.Intent;
import android.os.Build;
import android.provider.Settings;
import android.service.notification.NotificationListenerService;
import android.service.notification.StatusBarNotification;
import android.util.Log;

/**
 * Pure keep-alive anchor bound by Android system_server (uid 1000).
 * Never reads, parses, or stores any notification content.
 */
public class KeepAliveNotificationService extends NotificationListenerService {
    private static final String TAG = "NENEXU_GUARD";

    @Override
    public void onCreate() {
        super.onCreate();
        ensureGuardRunning("nls_onCreate");
    }

    @Override
    public void onListenerConnected() {
        super.onListenerConnected();
        Log.i(TAG, "KeepAliveNotificationService connected to system_server");
        ensureGuardRunning("nls_connected");
    }

    @Override
    public void onListenerDisconnected() {
        super.onListenerDisconnected();
        try {
            requestRebind(new ComponentName(this, KeepAliveNotificationService.class));
        } catch (Throwable ignored) {}
    }

    @Override
    public void onNotificationPosted(StatusBarNotification sbn) {
        // Intentional no-op: never reads or touches notification content.
    }

    @Override
    public void onNotificationRemoved(StatusBarNotification sbn) {
        // Intentional no-op.
    }

    private void ensureGuardRunning(String source) {
        try {
            GuardJobService.schedulePeriodic(this);
            Intent svc = new Intent(this, VpnGuardService.class);
            svc.putExtra("source", source);
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
                startForegroundService(svc);
            } else {
                startService(svc);
            }
        } catch (Throwable t) {
            Log.e(TAG, "ensureGuardRunning failed", t);
        }
    }

    public static boolean isEnabled(Context ctx) {
        try {
            String flat = Settings.Secure.getString(ctx.getContentResolver(), "enabled_notification_listeners");
            if (flat == null || flat.isEmpty()) return false;
            return flat.contains(ctx.getPackageName() + "/");
        } catch (Throwable ignored) {
            return false;
        }
    }
}
