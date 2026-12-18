package com.nenexu.vpnguard;

import android.app.ActivityManager;
import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.content.BroadcastReceiver;
import android.content.Context;
import android.content.Intent;
import android.content.pm.PackageInfo;
import android.content.pm.PackageInstaller;
import android.content.pm.PackageManager;
import android.os.Build;
import android.widget.Toast;

/**
 * Handles PackageInstaller.Session callbacks with Android 14-16 BAL-safe notification fallback
 * and post-upgrade heads-up completion notice for Honor MagicOS.
 */
public class OtaInstallReceiver extends BroadcastReceiver {
    public static final String ACTION_INSTALL_STATUS = "com.nenexu.vpnguard.OTA_INSTALL_STATUS";
    private static final String CH_OTA = "nenexu_vpnguard_ota";
    private static final int NOTIF_ID_CONFIRM = 9201;
    private static final int NOTIF_ID_COMPLETE = 9202;

    private static NotificationManager ensureChannel(Context context) {
        NotificationManager nm = (NotificationManager) context.getSystemService(Context.NOTIFICATION_SERVICE);
        if (nm == null) return null;
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            NotificationChannel ch = new NotificationChannel(
                    CH_OTA,
                    "NENEXU 专线守卫更新提醒",
                    NotificationManager.IMPORTANCE_HIGH);
            nm.createNotificationChannel(ch);
        }
        return nm;
    }

    private static boolean canPostNotifications(Context context) {
        if (Build.VERSION.SDK_INT >= 33) {
            return context.checkSelfPermission("android.permission.POST_NOTIFICATIONS")
                    == PackageManager.PERMISSION_GRANTED;
        }
        return true;
    }

    private static void cancelConfirmNotification(Context context) {
        try {
            NotificationManager nm = (NotificationManager) context.getSystemService(Context.NOTIFICATION_SERVICE);
            if (nm != null) nm.cancel(NOTIF_ID_CONFIRM);
        } catch (Throwable ignored) {}
    }

    private static void postConfirmNotification(Context context, Intent confirmIntent) {
        if (!canPostNotifications(context)) return;
        try {
            NotificationManager nm = ensureChannel(context);
            if (nm == null) return;
            Intent safeConfirm = new Intent(confirmIntent);
            safeConfirm.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
            int flags = PendingIntent.FLAG_UPDATE_CURRENT;
            if (Build.VERSION.SDK_INT >= 23) flags |= PendingIntent.FLAG_IMMUTABLE;
            PendingIntent pi = PendingIntent.getActivity(context, NOTIF_ID_CONFIRM, safeConfirm, flags);
            Notification.Builder b = Build.VERSION.SDK_INT >= Build.VERSION_CODES.O
                    ? new Notification.Builder(context, CH_OTA)
                    : new Notification.Builder(context);
            Notification notif = b
                    .setSmallIcon(android.R.drawable.stat_sys_download_done)
                    .setContentTitle("请确认更新 NENEXU 专线守卫")
                    .setContentText("点击此处弹出系统安装确认框以完成覆盖更新")
                    .setAutoCancel(true)
                    .setContentIntent(pi)
                    .build();
            nm.notify(NOTIF_ID_CONFIRM, notif);
        } catch (Throwable ignored) {}
    }

    public static void postUpgradeCompleteNotification(Context context) {
        cancelConfirmNotification(context);
        if (!canPostNotifications(context)) return;
        try {
            NotificationManager nm = ensureChannel(context);
            if (nm == null) return;
            String ver = "";
            try {
                PackageInfo pi = context.getPackageManager().getPackageInfo(context.getPackageName(), 0);
                if (pi != null && pi.versionName != null) ver = " v" + pi.versionName;
            } catch (Throwable ignored) {}
            Intent open = new Intent(context, MainActivity.class);
            open.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK | Intent.FLAG_ACTIVITY_CLEAR_TOP | Intent.FLAG_ACTIVITY_SINGLE_TOP);
            int flags = PendingIntent.FLAG_UPDATE_CURRENT;
            if (Build.VERSION.SDK_INT >= 23) flags |= PendingIntent.FLAG_IMMUTABLE;
            PendingIntent pi = PendingIntent.getActivity(context, NOTIF_ID_COMPLETE, open, flags);
            Notification.Builder b = Build.VERSION.SDK_INT >= Build.VERSION_CODES.O
                    ? new Notification.Builder(context, CH_OTA)
                    : new Notification.Builder(context);
            Notification notif = b
                    .setSmallIcon(android.R.drawable.stat_sys_download_done)
                    .setContentTitle("✓ NENEXU 专线守卫已更新完成" + ver)
                    .setContentText("底层安装已完成并重启守护，点击立即打开新版")
                    .setAutoCancel(true)
                    .setContentIntent(pi)
                    .build();
            nm.notify(NOTIF_ID_COMPLETE, notif);
        } catch (Throwable ignored) {}
    }

    @Override
    public void onReceive(Context context, Intent intent) {
        if (intent == null || !ACTION_INSTALL_STATUS.equals(intent.getAction())) return;
        int status = intent.getIntExtra(PackageInstaller.EXTRA_STATUS, PackageInstaller.STATUS_FAILURE);
        if (status == PackageInstaller.STATUS_PENDING_USER_ACTION) {
            Intent confirm = Build.VERSION.SDK_INT >= 33
                    ? intent.getParcelableExtra(Intent.EXTRA_INTENT, Intent.class)
                    : intent.getParcelableExtra(Intent.EXTRA_INTENT);
            if (confirm != null) {
                boolean inForeground = false;
                try {
                    ActivityManager.RunningAppProcessInfo info = new ActivityManager.RunningAppProcessInfo();
                    ActivityManager.getMyMemoryState(info);
                    inForeground = info.importance == ActivityManager.RunningAppProcessInfo.IMPORTANCE_FOREGROUND
                            || info.importance == ActivityManager.RunningAppProcessInfo.IMPORTANCE_VISIBLE;
                } catch (Throwable ignored) {}
                boolean started = false;
                if (inForeground) {
                    try {
                        Intent safeConfirm = new Intent(confirm);
                        safeConfirm.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
                        context.startActivity(safeConfirm);
                        started = true;
                    } catch (Throwable ignored) {}
                }
                if (!started) {
                    postConfirmNotification(context, confirm);
                }
            }
            return;
        }
        cancelConfirmNotification(context);
        if (status == PackageInstaller.STATUS_SUCCESS) {
            ReleaseBusOta.cleanupCachedOtaApks(context);
            postUpgradeCompleteNotification(context);
            Toast.makeText(context, "✅ NENEXU 专线守卫已覆盖更新成功", Toast.LENGTH_LONG).show();
        } else {
            String msg = intent.getStringExtra(PackageInstaller.EXTRA_STATUS_MESSAGE);
            String friendly;
            if (status == PackageInstaller.STATUS_FAILURE_ABORTED) {
                friendly = "已取消本次更新";
            } else if (status == PackageInstaller.STATUS_FAILURE_CONFLICT
                    || status == PackageInstaller.STATUS_FAILURE_INCOMPATIBLE) {
                friendly = "安装包签名或版本冲突：" + (msg != null ? msg : ("code=" + status));
            } else if (status == PackageInstaller.STATUS_FAILURE_STORAGE) {
                friendly = "存储空间不足，无法完成覆盖更新";
            } else {
                friendly = "覆盖更新未完成：" + (msg != null ? msg : ("code=" + status));
            }
            Toast.makeText(context, friendly, Toast.LENGTH_LONG).show();
        }
    }
}
