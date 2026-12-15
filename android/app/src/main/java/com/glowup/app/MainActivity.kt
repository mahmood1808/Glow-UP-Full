package com.glowup.app

import android.Manifest
import android.animation.ObjectAnimator
import android.animation.ValueAnimator
import android.annotation.SuppressLint
import android.content.ContentValues
import android.content.Intent
import android.content.pm.PackageManager
import android.graphics.Color
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.os.Environment
import android.os.Handler
import android.os.Looper
import android.os.SystemClock
import android.provider.MediaStore
import android.view.View
import android.view.animation.AccelerateDecelerateInterpolator
import android.webkit.CookieManager
import android.webkit.URLUtil
import android.webkit.ValueCallback
import android.webkit.WebChromeClient
import android.webkit.WebResourceError
import android.webkit.WebResourceRequest
import android.webkit.WebSettings
import android.webkit.WebView
import android.webkit.WebViewClient
import android.widget.Button
import android.widget.ImageView
import android.widget.ProgressBar
import android.widget.TextView
import android.widget.Toast
import androidx.activity.OnBackPressedCallback
import androidx.activity.result.contract.ActivityResultContracts
import androidx.appcompat.app.AppCompatActivity
import androidx.core.content.ContextCompat
import androidx.core.splashscreen.SplashScreen.Companion.installSplashScreen
import androidx.core.view.ViewCompat
import androidx.core.view.WindowCompat
import androidx.core.view.WindowInsetsCompat
import androidx.core.view.WindowInsetsControllerCompat
import androidx.swiperefreshlayout.widget.SwipeRefreshLayout
import java.io.File
import java.io.FileOutputStream
import java.net.HttpURLConnection
import java.net.URL

class MainActivity : AppCompatActivity() {

    lateinit var web: WebView
        private set
    private lateinit var swipe: SwipeRefreshLayout
    private lateinit var progress: ProgressBar
    private lateinit var loading: View
    private lateinit var errorView: View
    private var base = ""
    private var ready = false
    private var pendingPath: String? = null
    private var fileCallback: ValueCallback<Array<Uri>>? = null
    private var lastBack = 0L
    private val main = Handler(Looper.getMainLooper())
    private var pulse: ObjectAnimator? = null

    private val pickFile = registerForActivityResult(ActivityResultContracts.GetContent()) { uri ->
        fileCallback?.onReceiveValue(if (uri != null) arrayOf(uri) else null)
        fileCallback = null
    }

    val permissions = registerForActivityResult(ActivityResultContracts.RequestMultiplePermissions()) { result ->
        if (result[Manifest.permission.ACTIVITY_RECOGNITION] == true) {
            com.glowup.app.steps.StepStore.applyEnabled(this)
        }
        web.evaluateJavascript("document.dispatchEvent(new Event('steps-changed'))", null)
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        val splash = installSplashScreen()
        val started = SystemClock.uptimeMillis()
        splash.setKeepOnScreenCondition { SystemClock.uptimeMillis() - started < 450 }
        super.onCreate(savedInstanceState)
        WindowCompat.setDecorFitsSystemWindows(window, false)
        setContentView(R.layout.activity_main)

        val root = findViewById<View>(R.id.root)
        web = findViewById(R.id.web)
        swipe = findViewById(R.id.swipe)
        progress = findViewById(R.id.progress)
        loading = findViewById(R.id.loading)
        errorView = findViewById(R.id.error)

        // edge to edge: keep content clear of the status / navigation bars and the keyboard
        ViewCompat.setOnApplyWindowInsetsListener(root) { v, insets ->
            val bars = insets.getInsets(WindowInsetsCompat.Type.systemBars() or WindowInsetsCompat.Type.ime())
            v.setPadding(bars.left, bars.top, bars.right, bars.bottom)
            insets
        }

        startPulse()
        setupWebView()
        swipe.setColorSchemeColors(ContextCompat.getColor(this, R.color.accent))
        swipe.setOnRefreshListener { web.reload() }
        swipe.setOnChildScrollUpCallback { _, _ -> web.scrollY > 0 }
        findViewById<Button>(R.id.retry).setOnClickListener { boot() }

        onBackPressedDispatcher.addCallback(this, object : OnBackPressedCallback(true) {
            override fun handleOnBackPressed() {
                if (web.canGoBack()) {
                    web.goBack()
                } else if (SystemClock.uptimeMillis() - lastBack < 2000) {
                    finish()
                } else {
                    lastBack = SystemClock.uptimeMillis()
                    Toast.makeText(this@MainActivity, R.string.press_back_again, Toast.LENGTH_SHORT).show()
                }
            }
        })

        pendingPath = intent?.getStringExtra(EXTRA_PATH)
        boot()
    }

    override fun onPause() {
        super.onPause()
        CookieManager.getInstance().flush()
    }

    override fun onResume() {
        super.onResume()
        if (ready) web.evaluateJavascript("document.dispatchEvent(new Event('steps-changed'))", null)
    }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        val path = intent.getStringExtra(EXTRA_PATH) ?: return
        if (ready) web.loadUrl(base + path) else pendingPath = path
    }

    /** Start (or reuse) the local GlowUp server off the UI thread, then show the app. */
    private fun boot() {
        errorView.visibility = View.GONE
        loading.visibility = View.VISIBLE
        val firstRun = !File(PyBridge.dataDir(this), "glowup.db").exists()
        if (firstRun) findViewById<TextView>(R.id.loading_text).setText(R.string.loading_first)
        Thread {
            try {
                base = PyBridge.baseUrl(this)
                main.post {
                    val cookies = CookieManager.getInstance()
                    cookies.setAcceptCookie(true)
                    cookies.setCookie(base, "gu_app=${PyBridge.token}; path=/")
                    cookies.flush()
                    ready = true
                    web.loadUrl(base + (pendingPath ?: "/"))
                    pendingPath = null
                }
            } catch (e: Throwable) {
                main.post { showError(e.toString()) }
            }
        }.start()
    }

    @SuppressLint("SetJavaScriptEnabled")
    private fun setupWebView() {
        WebView.setWebContentsDebuggingEnabled(BuildConfig.DEBUG)
        web.setBackgroundColor(ContextCompat.getColor(this, R.color.bg))
        with(web.settings) {
            javaScriptEnabled = true
            domStorageEnabled = true
            mediaPlaybackRequiresUserGesture = true
            setSupportZoom(false)
            builtInZoomControls = false
            displayZoomControls = false
            textZoom = 100
            allowFileAccess = false
            allowContentAccess = true
            cacheMode = WebSettings.LOAD_DEFAULT
            userAgentString = "$userAgentString GlowUpApp/${BuildConfig.VERSION_NAME}"
        }
        web.isHapticFeedbackEnabled = true
        web.addJavascriptInterface(WebBridge(this), "AndroidApp")

        web.webViewClient = object : WebViewClient() {
            override fun shouldOverrideUrlLoading(view: WebView, request: WebResourceRequest): Boolean {
                val url = request.url
                if (url.host == "127.0.0.1" || url.host == "localhost") return false
                try { startActivity(Intent(Intent.ACTION_VIEW, url)) } catch (_: Exception) {}
                return true
            }

            override fun onPageStarted(view: WebView, url: String, favicon: android.graphics.Bitmap?) {
                main.postDelayed(showProgress, 180)
            }

            override fun onPageFinished(view: WebView, url: String) {
                main.removeCallbacks(showProgress)
                progress.visibility = View.GONE
                swipe.isRefreshing = false
                if (loading.visibility == View.VISIBLE && ready) reveal()
                askNotificationsOnce()
            }

            override fun onReceivedError(view: WebView, request: WebResourceRequest, error: WebResourceError) {
                if (request.isForMainFrame) showError(error.description?.toString() ?: "")
            }
        }

        web.webChromeClient = object : WebChromeClient() {
            override fun onShowFileChooser(view: WebView, callback: ValueCallback<Array<Uri>>,
                                           params: FileChooserParams): Boolean {
                fileCallback?.onReceiveValue(null)
                fileCallback = callback
                val type = params.acceptTypes.firstOrNull { it.isNotBlank() }?.let {
                    if (it.startsWith(".")) "*/*" else it
                } ?: "*/*"
                return try { pickFile.launch(type); true } catch (e: Exception) { fileCallback = null; false }
            }
        }

        // downloads (exports, CSV, backups): fetch with the session cookie and save to Downloads
        web.setDownloadListener { url, _, contentDisposition, mimeType, _ ->
            Thread {
                try {
                    val conn = URL(url).openConnection() as HttpURLConnection
                    conn.setRequestProperty("Cookie", CookieManager.getInstance().getCookie(url) ?: "")
                    val name = URLUtil.guessFileName(url, contentDisposition, mimeType)
                    val bytes = conn.inputStream.use { it.readBytes() }
                    val ok = saveToDownloads(name, bytes, mimeType ?: "application/octet-stream")
                    main.post {
                        Toast.makeText(this, if (ok) getString(R.string.saved_download, name) else getString(R.string.save_failed),
                            Toast.LENGTH_LONG).show()
                    }
                } catch (e: Exception) {
                    main.post { Toast.makeText(this, R.string.save_failed, Toast.LENGTH_SHORT).show() }
                }
            }.start()
        }
    }

    private val showProgress = Runnable { progress.visibility = View.VISIBLE }

    private fun startPulse() {
        val logo = findViewById<ImageView>(R.id.logo)
        pulse = ObjectAnimator.ofFloat(logo, View.SCALE_X, 1f, 1.08f).apply {
            duration = 900
            repeatMode = ValueAnimator.REVERSE
            repeatCount = ValueAnimator.INFINITE
            interpolator = AccelerateDecelerateInterpolator()
            addUpdateListener { logo.scaleY = logo.scaleX }
            start()
        }
    }

    private fun reveal() {
        web.animate().alpha(1f).setDuration(320).start()
        loading.animate().alpha(0f).setDuration(320).withEndAction {
            loading.visibility = View.GONE
            loading.alpha = 1f
            pulse?.cancel()
        }.start()
    }

    private fun showError(detail: String) {
        loading.visibility = View.GONE
        errorView.visibility = View.VISIBLE
        findViewById<TextView>(R.id.error_detail).text = detail.take(600)
    }

    private fun askNotificationsOnce() {
        if (Build.VERSION.SDK_INT < 33) return
        val prefs = getSharedPreferences("app", MODE_PRIVATE)
        if (prefs.getBoolean("asked_notifications", false)) return
        if (ContextCompat.checkSelfPermission(this, Manifest.permission.POST_NOTIFICATIONS) == PackageManager.PERMISSION_GRANTED) return
        prefs.edit().putBoolean("asked_notifications", true).apply()
        main.postDelayed({ permissions.launch(arrayOf(Manifest.permission.POST_NOTIFICATIONS)) }, 1500)
    }

    /** System bars follow the page theme (called from the page through WebBridge.setTheme). */
    fun applyTheme(dark: Boolean, color: String) {
        val c = try { Color.parseColor(color) } catch (e: Exception) { if (dark) 0xFF0C1424.toInt() else 0xFFEAF1FB.toInt() }
        findViewById<View>(R.id.root).setBackgroundColor(c)
        web.setBackgroundColor(c)
        val ctl = WindowInsetsControllerCompat(window, window.decorView)
        ctl.isAppearanceLightStatusBars = !dark
        ctl.isAppearanceLightNavigationBars = !dark
    }

    fun saveToDownloads(name: String, bytes: ByteArray, mime: String): Boolean = try {
        if (Build.VERSION.SDK_INT >= 29) {
            val values = ContentValues().apply {
                put(MediaStore.Downloads.DISPLAY_NAME, name)
                put(MediaStore.Downloads.MIME_TYPE, mime)
                put(MediaStore.Downloads.IS_PENDING, 1)
            }
            val uri = contentResolver.insert(MediaStore.Downloads.EXTERNAL_CONTENT_URI, values)!!
            contentResolver.openOutputStream(uri)!!.use { it.write(bytes) }
            values.clear()
            values.put(MediaStore.Downloads.IS_PENDING, 0)
            contentResolver.update(uri, values, null, null)
        } else {
            @Suppress("DEPRECATION")
            val dir = Environment.getExternalStoragePublicDirectory(Environment.DIRECTORY_DOWNLOADS)
            dir.mkdirs()
            FileOutputStream(File(dir, name)).use { it.write(bytes) }
        }
        true
    } catch (e: Exception) {
        false
    }

    companion object {
        const val EXTRA_PATH = "path"
    }
}
