package com.glowup.app

import android.Manifest
import android.content.pm.PackageManager
import android.hardware.Sensor
import android.hardware.SensorManager
import android.os.Build
import android.view.HapticFeedbackConstants
import android.webkit.JavascriptInterface
import android.widget.Toast
import androidx.core.content.ContextCompat
import com.glowup.app.notify.Notifier
import com.glowup.app.steps.StepStore

/** window.AndroidApp in the pages. Same contract the Nutrition & Fitness pages were written for, plus extras. */
class WebBridge(private val activity: MainActivity) {

    private fun ui(block: () -> Unit) = activity.runOnUiThread(block)

    @JavascriptInterface
    fun haptic(kind: String) = ui {
        val c = when (kind) {
            "confirm" -> if (Build.VERSION.SDK_INT >= 30) HapticFeedbackConstants.CONFIRM else HapticFeedbackConstants.VIRTUAL_KEY
            "reject" -> if (Build.VERSION.SDK_INT >= 30) HapticFeedbackConstants.REJECT else HapticFeedbackConstants.LONG_PRESS
            "select" -> HapticFeedbackConstants.CLOCK_TICK
            else -> if (Build.VERSION.SDK_INT >= 27) HapticFeedbackConstants.KEYBOARD_TAP else HapticFeedbackConstants.VIRTUAL_KEY
        }
        activity.web.performHapticFeedback(c)
    }

    @JavascriptInterface
    fun setTheme(dark: Boolean, color: String) = ui { activity.applyTheme(dark, color) }

    // ------------------------------------------------------------------ steps
    @JavascriptInterface
    fun setStepCounter(on: Boolean) {
        StepStore.setEnabled(activity, on)
        if (on && !hasStepPermission()) askSteps() else ui { StepStore.applyEnabled(activity) }
    }

    @JavascriptInterface
    fun stepStatus(): String {
        val sm = activity.getSystemService(SensorManager::class.java)
        return when {
            sm?.getDefaultSensor(Sensor.TYPE_STEP_COUNTER) == null -> "nosensor"
            !StepStore.isEnabled(activity) -> "off"
            !hasStepPermission() -> "permission"
            else -> "ok"
        }
    }

    @JavascriptInterface
    fun askSteps() = ui {
        if (Build.VERSION.SDK_INT >= 29 && !hasStepPermission()) {
            val wanted = mutableListOf(Manifest.permission.ACTIVITY_RECOGNITION)
            if (Build.VERSION.SDK_INT >= 33) wanted += Manifest.permission.POST_NOTIFICATIONS
            activity.permissions.launch(wanted.toTypedArray())
        } else {
            StepStore.applyEnabled(activity)
        }
    }

    @JavascriptInterface
    fun stepsToday(): Int = StepStore.today(activity)

    private fun hasStepPermission() = Build.VERSION.SDK_INT < 29 ||
        ContextCompat.checkSelfPermission(activity, Manifest.permission.ACTIVITY_RECOGNITION) == PackageManager.PERMISSION_GRANTED

    // ------------------------------------------------------------------ notifications
    @JavascriptInterface
    fun askNotifications() = ui {
        if (Build.VERSION.SDK_INT >= 33) activity.permissions.launch(arrayOf(Manifest.permission.POST_NOTIFICATIONS))
    }

    @JavascriptInterface
    fun testNotification() {
        Thread {
            try {
                Notifier.postAll(activity, PyBridge.preview(activity))
            } catch (e: Exception) {
                ui { Toast.makeText(activity, e.message ?: "error", Toast.LENGTH_SHORT).show() }
            }
        }.start()
    }

    /** Older Nutrition pages: their own daily reminder is replaced by the smart notifications. */
    @JavascriptInterface
    fun setReminder(time: String) {}

    @JavascriptInterface
    fun testReminder() = testNotification()

    // ------------------------------------------------------------------ files
    @JavascriptInterface
    fun saveFile(name: String, text: String) {
        val ok = activity.saveToDownloads(name, text.toByteArray(Charsets.UTF_8), "application/json")
        ui {
            Toast.makeText(activity, if (ok) activity.getString(R.string.saved_download, name)
                else activity.getString(R.string.save_failed), Toast.LENGTH_LONG).show()
        }
    }
}
