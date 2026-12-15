package com.glowup.app.steps

import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import com.glowup.app.notify.NotifyWorker

/** After a reboot or an app update: restart step counting (if it was on) and the notification checks. */
class BootReceiver : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent) {
        NotifyWorker.schedule(context)
        if (StepStore.isEnabled(context) && StepStore.hasPermission(context)) {
            try { StepStore.applyEnabled(context) } catch (_: Exception) {}
        }
    }
}
