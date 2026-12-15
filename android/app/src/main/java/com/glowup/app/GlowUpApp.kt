package com.glowup.app

import android.app.Application
import com.glowup.app.notify.Notifier
import com.glowup.app.notify.NotifyWorker

class GlowUpApp : Application() {
    override fun onCreate() {
        super.onCreate()
        Notifier.createChannels(this)
        NotifyWorker.schedule(this)
    }
}
