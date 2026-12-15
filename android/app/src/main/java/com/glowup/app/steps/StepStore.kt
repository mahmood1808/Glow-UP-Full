package com.glowup.app.steps

import android.Manifest
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.os.Build
import androidx.core.content.ContextCompat
import com.glowup.app.PyBridge
import org.json.JSONObject
import java.io.File
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale

/**
 * Daily steps from the phone's step-counter sensor (a running total since the phone booted).
 * Each new reading adds (reading - last reading) to today's count; after a reboot the total restarts from 0.
 * Days are written to <data>/phone_steps.json ({"2026-12-15": 6230, ...}), which GlowUp reads
 * (Nutrition & Fitness: app/modules/nutrition/engine/phone.py, Habits: lifestyle/link.py).
 */
object StepStore {
    private const val PREFS = "steps"
    private const val KEEP_DAYS = 45

    private fun prefs(ctx: Context) = ctx.getSharedPreferences(PREFS, Context.MODE_PRIVATE)
    fun day(): String = SimpleDateFormat("yyyy-MM-dd", Locale.US).format(Date())

    fun isEnabled(ctx: Context) = prefs(ctx).getBoolean("enabled", false)
    fun setEnabled(ctx: Context, on: Boolean) = prefs(ctx).edit().putBoolean("enabled", on).apply()

    fun hasPermission(ctx: Context) = Build.VERSION.SDK_INT < 29 ||
        ContextCompat.checkSelfPermission(ctx, Manifest.permission.ACTIVITY_RECOGNITION) == PackageManager.PERMISSION_GRANTED

    /** Start or stop the counting service to match the switch. */
    fun applyEnabled(ctx: Context) {
        val intent = Intent(ctx, StepService::class.java)
        if (isEnabled(ctx) && hasPermission(ctx)) {
            ContextCompat.startForegroundService(ctx, intent)
        } else {
            ctx.stopService(intent)
        }
    }

    private fun days(ctx: Context): JSONObject =
        try { JSONObject(prefs(ctx).getString("days", "{}") ?: "{}") } catch (e: Exception) { JSONObject() }

    fun today(ctx: Context): Int = days(ctx).optInt(day(), 0)

    /** Feed one sensor reading; returns today's steps. */
    @Synchronized
    fun onReading(ctx: Context, total: Float): Int {
        val p = prefs(ctx)
        val last = p.getFloat("last_total", -1f)
        val d = days(ctx)
        val today = day()
        if (last >= 0f) {
            var delta = total - last
            if (delta < 0f) delta = total          // the phone rebooted: the sensor started again from 0
            if (delta in 0f..60000f) d.put(today, d.optInt(today, 0) + delta.toInt())
        } else if (!d.has(today)) {
            d.put(today, 0)                        // counting starts now
        }
        // keep the last weeks only
        val keys = d.keys().asSequence().toList().sortedDescending()
        keys.drop(KEEP_DAYS).forEach { d.remove(it) }
        p.edit().putFloat("last_total", total).putString("days", d.toString()).apply()
        return d.optInt(today, 0)
    }

    /** Write the days for GlowUp (throttled by the caller). */
    fun writeFile(ctx: Context) {
        try {
            val f = File(PyBridge.dataDir(ctx), "phone_steps.json")
            val tmp = File(f.parentFile, "phone_steps.json.tmp")
            tmp.writeText(days(ctx).toString())
            tmp.renameTo(f)
        } catch (_: Exception) {
        }
    }
}
