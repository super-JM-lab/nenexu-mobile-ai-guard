package com.nenexu.vpnguard;

import android.content.BroadcastReceiver;
import android.content.Context;
import android.content.Intent;
import android.os.Build;

public class BootReceiver extends BroadcastReceiver {
    @Override
    public void onReceive(Context context, Intent intent) {
        if (intent != null && Intent.ACTION_MY_PACKAGE_REPLACED.equals(intent.getAction())) {
            ReleaseBusOta.cleanupCachedOtaApks(context);
            OtaInstallReceiver.postUpgradeCompleteNotification(context);
        }
        GuardJobService.schedulePeriodic(context);
        Intent svc = new Intent(context, VpnGuardService.class);
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            context.startForegroundService(svc);
        } else {
            context.startService(svc);
        }
    }
}
