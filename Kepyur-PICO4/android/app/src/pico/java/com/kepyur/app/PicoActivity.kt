// PICO 4 OpenXR port, 2026-12-19, GPL-2.0-only. Derived from Kepyur's QuestActivity.
// No Horizon windows: the controller dispatches touch events into the same view tree as the flat app.
package com.kepyur.app

import android.app.Activity
import android.app.Presentation
import android.content.Context
import android.content.res.Configuration
import android.graphics.*
import android.graphics.drawable.ColorDrawable
import android.hardware.display.DisplayManager
import android.hardware.display.VirtualDisplay
import android.os.*
import android.util.TypedValue
import android.view.*
import android.widget.*
import java.util.concurrent.atomic.AtomicBoolean
import kotlin.math.abs

// PICO 4 port v4 (0.1.0-pico.4): the UI's VirtualDisplay is 1280x720 at 240 dpi (853x480 dp) instead of
// 1920x1080 (1280x720 dp). Same pixels per dp, so every view, font and 1 px stroke keeps its pixel size while
// the whole UI is 1.5x larger in view and the overlay texture is no longer minified 2.8x by the compositor.
// Must match kOvW/kOvH in native/pico/xr_screen.cpp (the overlay swapchain size).
// PICO 4 port v7 (0.1.0-pico.7): 840 instead of 720 - the bottom 120 px strip lies below the XR picture quad
// (the picture quad is shifted down 5 deg) and holds the readout and Stats, clear of the video's own OSD.
private const val W = 1280
private const val H = 840
private const val BAND = 120
private const val DPI = 240

object PicoXr {
    init { System.loadLibrary("openxr_loader"); System.loadLibrary("pico_xr") }
    @JvmStatic external fun start(a: Activity): Boolean
    @JvmStatic external fun stop()
    @JvmStatic external fun setView(flip: Boolean, deg: Float, distance: Float)
    @JvmStatic external fun followVideo(fps: Int)
    /** PICO 4 port v2/v3 (P0-3): true while the runtime offers the layer-side flip
     *  (XR_FB_composition_layer_image_layout); before OpenXR is up it answers true (too early to know).
     *  Diagnostic only: PICO 4 advertises it, yet its VERTICAL_FLIP bit turns the layers upside down, so the
     *  layer flip is off by default there (see applyView). */
    @JvmStatic external fun layout(): Boolean
}

class PicoActivity : MainActivity() {
    private val main = Handler(Looper.getMainLooper())
    private var vd: VirtualDisplay? = null
    private var screen: Presentation? = null
    private var startedXr = false
    private var lastFps = -1
    private var lastKeys = 0
    private var downTime = 0L
    private var live = true
    private lateinit var pointer: View
    private lateinit var hint: TextView
    private var x = W * .5f
    private var y = H * .5f
    private var stickUntil = 0L
    private var lastMove = 0L
    private var preview = false
    private var xrUp = false   // P0-3: the XR session is initialised, PicoXr.layout() is meaningful
    // PICO 4 port v7: the video pipe (receiver -> SurfaceTexture -> picture layer + MediaCodec recorder)
    private var pipe: PicoVideoPipe? = null
    private lateinit var recTag: TextView
    private var lastVideoAt = 0L
    private val queued = AtomicBoolean()
    private val failure = Runnable {
        if (live && screen == null) xrError("OpenXR 初始化超时，请检查 PICO OS 版本")
    }

    override fun attachBaseContext(base: Context) {
        val c = Configuration(base.resources.configuration).apply { densityDpi = DPI }
        super.attachBaseContext(base.createConfigurationContext(c))
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        // Keep the first run at 20 MS/s with antenna selection. Respect all later changes.
        if (!getSharedPreferences("settings", MODE_PRIVATE).contains("diversity")) prefs.diversity="best"
        super.onCreate(savedInstanceState)
        try {
            applyView()
            startedXr = PicoXr.start(this)
            if (!startedXr) xrError("已有 OpenXR 会话") else main.postDelayed(failure, 15000)
        } catch (e: LinkageError) { xrError("OpenXR 加载失败 $e") }
    }

    private fun xrError(msg: String) {
        if (!live || isFinishing) return
        Native.log("PICO: $msg")
        Toast.makeText(this, "$msg。可使用 Kepyur 2D 检查接收。", Toast.LENGTH_LONG).show()
        finish()
    }

    override fun onDestroy() {
        live = false
        main.removeCallbacksAndMessages(null)
        Native.setSurface(null, false)
        pipe?.let { it.stopRecord(); it.release() }
        pipe = null
        Native.setLayerStrips(false)
        screen?.dismiss()
        vd?.release()
        if (startedXr) PicoXr.stop()
        super.onDestroy()
    }

    override fun makeVideo() = View(this)
    override fun showRoot(root: FrameLayout) {
        root.setBackgroundColor(Color.TRANSPARENT)
        hint = TextView(this).apply {
            setTextColor(Color.WHITE)
            setBackgroundColor(0xDD142535.toInt())
            setPadding(28,12,28,12)
            textSize = 16f
            text = "右手指向 / 摇杆移动     扳机 / A 确认     B 返回     X 设置     Y 测试画面"
        }
        root.addView(hint, FrameLayout.LayoutParams(-2,-2,Gravity.BOTTOM or Gravity.CENTER_HORIZONTAL).apply { bottomMargin=24 })
        pointer = View(this).apply {
            background = android.graphics.drawable.GradientDrawable().apply {
                shape = android.graphics.drawable.GradientDrawable.OVAL
                setColor(0xFF56F6CE.toInt()); setStroke(4, Color.BLACK)
            }
            elevation = 18f
            visibility = View.GONE
        }
        root.addView(pointer, FrameLayout.LayoutParams(28,28))
        // v7: recording mark, in the bottom band at the right edge (below the picture)
        recTag = TextView(this).apply {
            text = "● REC"
            typeface = Fonts.mono(this@PicoActivity, 600)
            setTextSize(TypedValue.COMPLEX_UNIT_SP, 11f)
            setTextColor(0xFFFF6B57.toInt())
            setPadding(14, 4, 14, 4)
            background = box(0xCC142535.toInt(), 6f, this@PicoActivity, 0xFFFF6B57.toInt(), 1f)
            visibility = View.GONE
        }
        root.addView(recTag, FrameLayout.LayoutParams(-2, -2, Gravity.BOTTOM or Gravity.END).apply {
            bottomMargin = dpi(10f); marginEnd = dpi(14f)
        })
    }

    // Draw the test pattern at the bitmap's own size; no RF is synthesized.
    private fun paintCalibration(c: Canvas) {
        c.drawColor(0xFF081823.toInt())
        val p = Paint(Paint.ANTI_ALIAS_FLAG)
        c.scale(c.width / 1440f,c.height / 1080f)
        p.color=0xFF365565.toInt(); p.strokeWidth=2f
        for (i in 0..16) c.drawLine(i*90f,0f,i*90f,1080f,p)
        for (i in 0..12) c.drawLine(0f,i*90f,1440f,i*90f,p)
        p.textAlign=Paint.Align.CENTER; p.color=Color.WHITE; p.textSize=48f
        c.drawText("PICO 4    /    4 : 3    /    TOP ↑",720f,115f,p)
        p.color=0xFF56F6CE.toInt(); p.style=Paint.Style.STROKE; p.strokeWidth=6f
        c.drawCircle(720f,540f,285f,p)
        c.drawRect(8f,8f,1432f,1072f,p)
        p.style=Paint.Style.FILL; p.textSize=54f
        c.drawText("TEST",720f,560f,p)
        p.color=Color.WHITE; p.textSize=35f
        c.drawText("NO LIVE VIDEO     /     Y  BACK",720f,951f,p)
    }

    private fun calibrationBitmap(): Bitmap {
        val b = Bitmap.createBitmap(960, 540, Bitmap.Config.ARGB_8888)
        paintCalibration(Canvas(b))
        return b
    }

    // Fallback (no pipe): draw into the picture surface before attaching the native decoder.
    private fun calibrate(surface: Surface) {
        val c = surface.lockCanvas(null)
        try { paintCalibration(c) } finally { surface.unlockCanvasAndPost(c) }
    }

    // JNI callbacks run on the render thread. Never wait for the UI thread in the frame loop.
    fun onXrSurfaces(picture: Surface, overlay: Surface) {
        main.post {
            if (!live || isFinishing) return@post
            try {
                val v = checkNotNull(getSystemService(DisplayManager::class.java)
                    .createVirtualDisplay("Kepyur PICO UI", W,H,DPI,overlay,0))
                vd = v
                screen = Presentation(this,v.display).apply {
                    window?.apply {
                        setBackgroundDrawable(ColorDrawable(Color.TRANSPARENT))
                        setFormat(PixelFormat.TRANSLUCENT)
                        clearFlags(WindowManager.LayoutParams.FLAG_DIM_BEHIND)
                    }
                    setContentView(root)
                    show()
                }
                xrUp = true
                applyView()   // P0-3: re-evaluate the flip now that PicoXr.layout() is known
                Native.setLayerStrips(true)
                // PICO 4 port v7: the receiver draws into the pipe's SurfaceTexture; the pipe draws the XR picture
                // layer (960x540 video) and records 60 s mp4 segments while a picture is received. If the pipe
                // cannot be set up, the old direct path stays (picture without recording).
                val store = RecordingStore(recDir(this@PicoActivity))
                val p = try { PicoVideoPipe(picture, store) } catch (e: Throwable) { Native.log("PICO pipe: $e"); null }
                if (p != null && p.ok) {
                    pipe = p
                    if (state == AppState.NO_ADAPTER) runCatching { p.showStill(calibrationBitmap()) }
                        .onFailure { Native.log("PICO: calibration skipped $it") }
                    Native.setSurface(p.inputSurface, false)
                    Native.log("PICO: video pipe active (960x540, recordings in ${store.dir})")
                } else {
                    p?.release()
                    if (state == AppState.NO_ADAPTER) runCatching { calibrate(picture) }
                        .onFailure { Native.log("PICO: calibration skipped $it") }
                    Native.setSurface(picture, false)
                    Native.log("PICO: video pipe unavailable, direct picture surface")
                }
                main.removeCallbacks(failure)
                Native.log("PICO: overlay and picture attached (layer flip ext ${if (PicoXr.layout()) "available" else "NOT available"}, layerFlip=${prefs.picoFlip}, cpuFlip=${prefs.picoFlipCpu})")
            } catch (e: Exception) { xrError("初始化图层失败 $e") }
        }
    }

    fun onXrEnded() {
        main.post { if (screen == null) xrError("无法建立 OpenXR 会话") else finish() }
    }

    // PICO 4 port v3 (0.1.0-pico.3). Measured on a PICO 4 (A8110, OS 5.13.7): the compositor already shows the
    // Android Surface layers upright and XR_FB_composition_layer_image_layout's VERTICAL_FLIP bit turns them upside
    // down. So the layer flip is off by default on PICO ("垂直翻转" is only for a runtime that shows them upside down).
    // If that switch does nothing, the fallback is "CPU 翻转（兜底）": the self-built receiver library flips the
    // picture's rows (Native.setRowFlip) and the overlay view tree is mirrored vertically, so both still read upright.
    private fun cpuFlipWanted(): Boolean = xrUp && prefs.picoFlipCpu

    private fun applyView() {
        val cpu = cpuFlipWanted()
        PicoXr.setView(prefs.picoFlip && !cpu, prefs.pictureDeg.toFloat(), prefs.distanceCm / 100f)
        var flipped = false
        if (cpu) {
            flipped = try { Native.setRowFlip(true); true } catch (e: UnsatisfiedLinkError) {
                Native.log("PICO: CPU 翻转需要自编接收库（pico/patches/kepyur-rowflip.patch），当前 libkepyur.so 不支持")
                false
            }
        } else {
            runCatching { Native.setRowFlip(false) }   // stock library: throws UnsatisfiedLinkError, harmless
        }
        // Mirrored root: root-local coordinates still equal what the viewer sees, so the pointer and injected
        // touches keep working unchanged.
        root.scaleY = if (cpu && flipped) -1f else 1f
        root.pivotY = H / 2f
    }

    override fun settingChanged(key: String) {
        super.settingChanged(key)
        if (key == "picture_size" || key == "distance_cm" || key == "flip" || key == "cpu_flip") applyView()
    }
    override fun rendered(rs: RadioStatus) {
        val fps = videoFps(rs)
        if (fps != lastFps) { lastFps = fps; PicoXr.followVideo(fps) }
        if (state == AppState.RUNNING) {
            hint.visibility = View.GONE
            preview = false
        }
        autoRecord(fps)
    }
    // v7: record while a picture is received (watch locked with a frame rate); stop 3 s after it is gone.
    // v8: only on the picture itself - Settings, Tune, the test picture and any other non-picture page stop the
    // recording at once and hide the REC mark; coming back to the picture starts a new segment.
    private fun autoRecord(fps: Int) {
        val p = pipe ?: return
        val now = SystemClock.elapsedRealtime()
        val picturePage = settings == null && tune == null && !preview
        val receiving = state == AppState.RUNNING && fps > 0 && picturePage
        if (receiving) lastVideoAt = now
        if (prefs.autoRecord && picturePage) {
            if (receiving) p.startRecord()
            else if (p.wantRecord && now - lastVideoAt > 3000) p.stopRecord()
        } else if (p.wantRecord) p.stopRecord()
        val vis = if (picturePage && p.recording) View.VISIBLE else View.GONE
        if (recTag.visibility != vis) recTag.visibility = vis
    }
    // v7: the readout and Stats live in the bottom band, below the picture (never over the video's own OSD).
    override val bottomBandPx: Int get() = BAND
    override fun readoutPlacement(letterboxDp: Float): Placement = Placement.BOTTOM_LINE
    override fun showCard(c: CardSpec) {
        super.showCard(c)
        preview = false
        hint.visibility = if (state == AppState.NO_ADAPTER) View.VISIBLE else View.GONE
    }
    override fun openSettings() {
        if (settings != null) return
        val s = newSettings(this,QuestOptions(false,statsOn) { statsOn=it })
        settings = s
        s.refresh(state == AppState.RUNNING,testLine)
        root.addView(s,root.indexOfChild(pointer),FrameLayout.LayoutParams(-1,-1))
    }
    private fun switchMenu() {
        if (settings != null) { closeSettings(); return }
        if (tune != null) { closeTune(); showPanel(true); return }
        if (preview) { preview=false; card.visibility=View.VISIBLE; return }
        if (state == AppState.RUNNING) showPanel(panelHeld || !panelShown)
    }
    private fun touch(action: Int, now: Long) {
        val ev = MotionEvent.obtain(downTime,now,action,x,y,0)
        try { root.dispatchTouchEvent(ev) } finally { ev.recycle() }
    }
    fun onXrInput(rx: Float, ry: Float, dx: Float, dy: Float, keys: Int) {
        if (!queued.compareAndSet(false,true)) return
        main.post {
            queued.set(false)
            if (!live || screen == null) return@post
            val now = SystemClock.uptimeMillis()
            val edge = keys and lastKeys.inv()
            val stick = abs(dx) > .17f || abs(dy) > .17f
            val oldX=x; val oldY=y
            if (stick) {
                stickUntil=now+2500
                x=(x+dx*abs(dx)*22).coerceIn(1f,W-1f)
                y=(y+dy*abs(dy)*22).coerceIn(1f,H-1f)
            } else if (now>=stickUntil && rx>=0 && ry>=0) {
                x=rx*W; y=ry*H
            }
            val visible = rx>=0 || now<stickUntil
            if (stick || keys!=0 || abs(x-oldX)+abs(y-oldY)>6f) lastMove=now
            val active = visible && (panelShown || settings!=null || tune!=null || state!=AppState.RUNNING || now-lastMove<2500)
            val vis=if (active) View.VISIBLE else View.GONE
            if (pointer.visibility!=vis) pointer.visibility=vis
            if (active) { pointer.x=x-14; pointer.y=y-14 }
            if (edge and 2!=0) switchMenu()
            if (edge and 4!=0) { if (settings==null) openSettings() else closeSettings() }
            if (edge and 8!=0) {
                closeSettings(); closeTune()
                if (state==AppState.RUNNING) showPanel(true)
                else if (state==AppState.NO_ADAPTER && (card.visibility==View.VISIBLE || preview)) {
                    preview=!preview
                    card.visibility=if (preview) View.GONE else View.VISIBLE
                }
            }
            if (edge and 1!=0 && visible) {
                downTime=now; touch(MotionEvent.ACTION_DOWN,now)
            } else if (downTime!=0L) {
                when {
                    !visible -> { touch(MotionEvent.ACTION_CANCEL,now); downTime=0 }
                    keys and 1==0 -> { touch(MotionEvent.ACTION_UP,now); downTime=0 }
                    else -> touch(MotionEvent.ACTION_MOVE,now)
                }
            }
            lastKeys=keys
        }
    }
}
