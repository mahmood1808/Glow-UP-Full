package com.glowup.app.notify

import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import com.glowup.app.PyBridge

/** A button on a notification (e.g. "شربت كوباية"): runs it in GlowUp and shows the result for a moment. */
class ActionReceiver : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent) {
        val action = intent.getStringExtra(EXTRA_ACTION) ?: return
        val id = intent.getIntExtra(EXTRA_ID, 100)
        val cat = intent.getStringExtra(EXTRA_CAT) ?: "plan"
        val pending = goAsync()
        Thread {
            try {
                val text = PyBridge.action(context.applicationContext, action)
                if (text.isNotBlank()) Notifier.showText(context, id, cat, text)
            } catch (_: Exception) {
            } finally {
                pending.finish()
            }
        }.start()
    }

    companion object {
        const val EXTRA_ACTION = "action"
        const val EXTRA_ID = "id"
        const val EXTRA_CAT = "cat"
    }
}
