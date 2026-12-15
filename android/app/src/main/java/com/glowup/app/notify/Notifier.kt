package com.glowup.app.notify

import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.content.Context
import android.content.Intent
import android.os.Build
import androidx.core.app.NotificationCompat
import androidx.core.app.NotificationManagerCompat
import androidx.core.content.ContextCompat
import com.glowup.app.MainActivity
import com.glowup.app.R
import org.json.JSONArray
import org.json.JSONObject

/** Posts GlowUp's smart notifications. One Android channel per topic, so each can be muted in system settings too. */
object Notifier {
    const val STEPS_ID = 7
    const val CH_STEPS_LIVE = "steps_live"

    private val channels = linkedMapOf(
        "plan" to "خطة اليوم", "water" to "المية", "food" to "الأكل", "steps" to "الخطوات",
        "workout" to "التمرين", "weight" to "الوزن", "skin" to "روتين البشرة", "sleep" to "النوم",
        "checkin" to "تسجيل اليوم", "tasks" to "المهام", "money" to "الفلوس", "health" to "الصحة",
    )

    fun createChannels(ctx: Context) {
        if (Build.VERSION.SDK_INT < 26) return
        val nm = ctx.getSystemService(NotificationManager::class.java) ?: return
        channels.forEach { (id, name) ->
            val importance = if (id == "plan" || id == "health") NotificationManager.IMPORTANCE_DEFAULT
                             else NotificationManager.IMPORTANCE_HIGH
            nm.createNotificationChannel(NotificationChannel(id, name, importance).apply { enableVibration(true) })
        }
        nm.createNotificationChannel(NotificationChannel(CH_STEPS_LIVE, ctx.getString(R.string.steps_channel),
            NotificationManager.IMPORTANCE_LOW).apply { setShowBadge(false) })
    }

    /** items: JSON array from glowup_mobile.tick / preview. */
    fun postAll(ctx: Context, json: String) {
        val arr = try { JSONArray(json) } catch (e: Exception) { return }
        for (i in 0 until arr.length()) post(ctx, arr.getJSONObject(i))
    }

    private fun post(ctx: Context, item: JSONObject) {
        val id = item.optInt("id", 100)
        val cat = item.optString("cat", "plan").let { if (channels.containsKey(it)) it else "plan" }
        val open = PendingIntent.getActivity(ctx, id,
            Intent(ctx, MainActivity::class.java)
                .putExtra(MainActivity.EXTRA_PATH, item.optString("url", "/dashboard"))
                .addFlags(Intent.FLAG_ACTIVITY_SINGLE_TOP or Intent.FLAG_ACTIVITY_NEW_TASK),
            PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT)
        val body = item.optString("body")
        val b = NotificationCompat.Builder(ctx, cat)
            .setSmallIcon(R.drawable.ic_stat_glowup)
            .setColor(ContextCompat.getColor(ctx, R.color.accent))
            .setContentTitle(item.optString("title"))
            .setContentText(body)
            .setStyle(NotificationCompat.BigTextStyle().bigText(body))
            .setAutoCancel(true)
            .setContentIntent(open)
            .setPriority(NotificationCompat.PRIORITY_HIGH)
            .setCategory(NotificationCompat.CATEGORY_REMINDER)
        val actions = item.optJSONArray("actions")
        if (actions != null) {
            for (j in 0 until actions.length()) {
                val a = actions.getJSONObject(j)
                val pi = PendingIntent.getBroadcast(ctx, id * 10 + j,
                    Intent(ctx, ActionReceiver::class.java)
                        .putExtra(ActionReceiver.EXTRA_ACTION, a.optString("id"))
                        .putExtra(ActionReceiver.EXTRA_ID, id)
                        .putExtra(ActionReceiver.EXTRA_CAT, cat),
                    PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT)
                b.addAction(0, a.optString("label"), pi)
            }
        }
        show(ctx, id, b)
    }

    fun showText(ctx: Context, id: Int, cat: String, text: String) {
        val b = NotificationCompat.Builder(ctx, cat)
            .setSmallIcon(R.drawable.ic_stat_glowup)
            .setColor(ContextCompat.getColor(ctx, R.color.accent))
            .setContentTitle(text)
            .setOnlyAlertOnce(true)
            .setSilent(true)
            .setAutoCancel(true)
            .setTimeoutAfter(4000)
        show(ctx, id, b)
    }

    private fun show(ctx: Context, id: Int, b: NotificationCompat.Builder) {
        val nm = NotificationManagerCompat.from(ctx)
        if (!nm.areNotificationsEnabled()) return
        try { nm.notify(id, b.build()) } catch (_: SecurityException) {}
    }
}
