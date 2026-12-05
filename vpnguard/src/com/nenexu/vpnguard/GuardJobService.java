package com.nenexu.vpnguard;

import android.app.job.JobInfo;
import android.app.job.JobParameters;
import android.app.job.JobScheduler;
import android.app.job.JobService;
import android.content.ComponentName;
import android.content.Context;
import android.content.Intent;
import android.os.Build;
import android.util.Log;

public class GuardJobService extends JobService {
    private static final String TAG = "NENEXU_GUARD";
    public static final int JOB_ID = 9001;

    @Override
    public boolean onStartJob(JobParameters params) {
        try {
            Intent svc = new Intent(this, VpnGuardService.class);
            svc.putExtra("source", "job_watchdog");
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
                startForegroundService(svc);
            } else {
                startService(svc);
            }
            Log.i(TAG, "GuardJobService watchdog heartbeat ensured VpnGuardService alive");
        } catch (Throwable t) {
            Log.e(TAG, "GuardJobService start failed", t);
        }
        jobFinished(params, false);
        return false;
    }

    @Override
    public boolean onStopJob(JobParameters params) {
        return true;
    }

    public static void schedulePeriodic(Context context) {
        try {
            JobScheduler js = (JobScheduler) context.getSystemService(Context.JOB_SCHEDULER_SERVICE);
            if (js == null) return;
            for (JobInfo existing : js.getAllPendingJobs()) {
                if (existing.getId() == JOB_ID) {
                    return;
                }
            }
            ComponentName cn = new ComponentName(context, GuardJobService.class);
            JobInfo info = new JobInfo.Builder(JOB_ID, cn)
                    .setPeriodic(15 * 60 * 1000L)
                    .setPersisted(true)
                    .build();
            js.schedule(info);
        } catch (Throwable t) {
            Log.e(TAG, "schedulePeriodic error", t);
        }
    }
}
