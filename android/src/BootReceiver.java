package com.drfixboi.desktodesk.wake;

import android.content.BroadcastReceiver;
import android.content.Context;
import android.content.Intent;

public final class BootReceiver extends BroadcastReceiver {
    @Override public void onReceive(Context context, Intent intent) {
        String action = intent.getAction();
        if ((!Intent.ACTION_BOOT_COMPLETED.equals(action) && !Intent.ACTION_MY_PACKAGE_REPLACED.equals(action))
                || !WakeService.settings(context).getBoolean("enabled", false)) return;
        try {
            context.startForegroundService(new Intent(context, WakeService.class));
        } catch (IllegalStateException ignored) {
            // Some Android devices require the app to be opened again after reboot.
        }
    }
}
