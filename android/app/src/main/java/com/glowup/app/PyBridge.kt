package com.glowup.app

import android.content.Context
import com.chaquo.python.PyObject
import com.chaquo.python.Python
import com.chaquo.python.android.AndroidPlatform
import java.io.File
import java.security.SecureRandom
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale

/** Everything that talks to the Python side (glowup_mobile.py). All calls block: never call on the UI thread. */
object PyBridge {
    @Volatile private var port = 0

    /** Random per process: only this app's WebView (which gets it as a cookie) can use the local server. */
    val token: String by lazy {
        val bytes = ByteArray(24)
        SecureRandom().nextBytes(bytes)
        bytes.joinToString("") { "%02x".format(it) }
    }

    fun dataDir(ctx: Context): File = File(ctx.filesDir, "glowup").apply { mkdirs() }

    @Synchronized
    private fun module(ctx: Context): PyObject {
        if (!Python.isStarted()) Python.start(AndroidPlatform(ctx.applicationContext))
        return Python.getInstance().getModule("glowup_mobile")
    }

    @Synchronized
    fun startServer(ctx: Context): Int {
        if (port == 0) {
            port = module(ctx).callAttr("start", dataDir(ctx).absolutePath, token).toInt()
        }
        return port
    }

    fun baseUrl(ctx: Context): String = "http://127.0.0.1:${startServer(ctx)}"

    private fun nowIso(): String = SimpleDateFormat("yyyy-MM-dd'T'HH:mm:ss", Locale.US).format(Date())

    fun tick(ctx: Context): String =
        module(ctx).callAttr("tick", dataDir(ctx).absolutePath, nowIso()).toString()

    fun preview(ctx: Context): String =
        module(ctx).callAttr("preview", dataDir(ctx).absolutePath, nowIso()).toString()

    fun action(ctx: Context, name: String): String =
        module(ctx).callAttr("action", dataDir(ctx).absolutePath, name).toString()

    fun stepsGoal(ctx: Context): Int =
        try { module(ctx).callAttr("steps_goal", dataDir(ctx).absolutePath).toInt() } catch (e: Exception) { 7500 }
}
