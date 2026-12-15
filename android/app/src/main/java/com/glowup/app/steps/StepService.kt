package com.glowup.app.steps

import android.app.Notification
import android.app.PendingIntent
import android.app.Service
import android.content.Intent
import android.content.pm.ServiceInfo
import android.hardware.Sensor
import android.hardware.SensorEvent
import android.hardware.SensorEventListener
import android.hardware.SensorManager
import android.os.Build
import android.os.IBinder
import android.os.SystemClock
import androidx.core.app.NotificationCompat
import androidx.core.app.NotificationManagerCompat
import androidx.core.app.ServiceCompat
import com.glowup.app.MainActivity
import com.glowup.app.R
import com.glowup.app.notify.Notifier
import java.util.Locale

/** Foreground service that listens to the step counter and keeps a small live notification with today's steps. */
class StepService : Service(), SensorEventListener {
    private var sensors: SensorManager? = null
    private var goal = 7500
    private var lastWrite = 0L
    private var lastShown = -1

    override fun onBind(intent: Intent?): IBinder? = null

    override fun onCreate() {
        super.onCreate()
        val notification = build(StepStore.today(this))
        try {
            ServiceCompat.startForeground(this, Notifier.STEPS_ID, notification,
                if (Build.VERSION.SDK_INT >= 34) ServiceInfo.FOREGROUND_SERVICE_TYPE_HEALTH else 0)
        } catch (e: Exception) {
            stopSelf()
            return
        }
        sensors = getSystemService(SensorManager::class.java)
        val counter = sensors?.getDefaultSensor(Sensor.TYPE_STEP_COUNTER)
        if (counter == null) {
            stopSelf()
            return
        }
        // batched readings save battery: up to one minute late is fine for a daily count
        sensors?.registerListener(this, counter, SensorManager.SENSOR_DELAY_NORMAL, 60_000_000)
        Thread { goal = com.glowup.app.PyBridge.stepsGoal(this).coerceAtLeast(1000) }.start()
    }

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int = START_STICKY

    override fun onSensorChanged(event: SensorEvent) {
        val steps = StepStore.onReading(this, event.values[0])
        val now = SystemClock.elapsedRealtime()
        if (now - lastWrite > 30_000) {
            StepStore.writeFile(this)
            lastWrite = now
        }
        if (steps - lastShown >= 25 || lastShown < 0) {
            lastShown = steps
            try {
                NotificationManagerCompat.from(this).notify(Notifier.STEPS_ID, build(steps))
            } catch (_: SecurityException) {
            }
        }
    }

    override fun onAccuracyChanged(sensor: Sensor?, accuracy: Int) {}

    override fun onDestroy() {
        sensors?.unregisterListener(this)
        StepStore.writeFile(this)
        super.onDestroy()
    }

    private fun build(steps: Int): Notification {
        val open = PendingIntent.getActivity(this, 1,
            Intent(this, MainActivity::class.java).putExtra(MainActivity.EXTRA_PATH, "/dashboard")
                .addFlags(Intent.FLAG_ACTIVITY_SINGLE_TOP),
            PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT)
        val pct = (steps * 100 / goal).coerceAtMost(100)
        return NotificationCompat.Builder(this, Notifier.CH_STEPS_LIVE)
            .setSmallIcon(R.drawable.ic_stat_glowup)
            .setContentTitle(String.format(Locale.US, "%,d خطوة النهارده", steps))
            .setContentText(if (steps >= goal) String.format(Locale.US, "وصلت هدفك (%,d)", goal) else String.format(Locale.US, "الهدف %,d · %d%%", goal, pct))
            .setProgress(100, pct, false)
            .setOngoing(true)
            .setOnlyAlertOnce(true)
            .setSilent(true)
            .setShowWhen(false)
            .setCategory(NotificationCompat.CATEGORY_STATUS)
            .setPriority(NotificationCompat.PRIORITY_LOW)
            .setContentIntent(open)
            .build()
    }
}
