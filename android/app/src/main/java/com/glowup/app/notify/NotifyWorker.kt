package com.glowup.app.notify

import android.content.Context
import androidx.work.ExistingPeriodicWorkPolicy
import androidx.work.PeriodicWorkRequestBuilder
import androidx.work.WorkManager
import androidx.work.Worker
import androidx.work.WorkerParameters
import com.glowup.app.PyBridge
import com.glowup.app.steps.StepStore
import java.util.concurrent.TimeUnit

/** Every ~15 minutes (Android's minimum): ask GlowUp whether something is worth a notification right now. */
class NotifyWorker(ctx: Context, params: WorkerParameters) : Worker(ctx, params) {
    override fun doWork(): Result = try {
        if (StepStore.isEnabled(applicationContext)) StepStore.writeFile(applicationContext)
        Notifier.postAll(applicationContext, PyBridge.tick(applicationContext))
        Result.success()
    } catch (e: Exception) {
        Result.retry()
    }

    companion object {
        fun schedule(ctx: Context) {
            val req = PeriodicWorkRequestBuilder<NotifyWorker>(15, TimeUnit.MINUTES).build()
            WorkManager.getInstance(ctx).enqueueUniquePeriodicWork("glowup-notify", ExistingPeriodicWorkPolicy.KEEP, req)
        }
    }
}
