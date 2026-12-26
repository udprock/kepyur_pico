// PICO 4 port v7 (0.1.0-pico.7), GPL-2.0-only.
package com.kepyur.app

import android.graphics.Bitmap
import android.graphics.SurfaceTexture
import android.media.MediaCodec
import android.media.MediaCodecInfo
import android.media.MediaFormat
import android.media.MediaMuxer
import android.opengl.EGL14
import android.opengl.EGLConfig
import android.opengl.EGLExt
import android.opengl.GLES11Ext
import android.opengl.GLES20
import android.opengl.GLUtils
import android.os.Handler
import android.os.HandlerThread
import android.os.Message
import android.os.SystemClock
import android.view.Surface
import java.io.File
import java.nio.ByteBuffer
import java.nio.ByteOrder
import java.nio.FloatBuffer

/**
 * PICO 4 port v7: sits between the receiver (libkepyur) and the OpenXR picture layer.
 *
 *   receiver -> inputSurface (SurfaceTexture) -> GL thread -> displaySurface (X4 picture layer)
 *                                                         \-> MediaCodec input surface -> 60 s mp4 segments in [store]
 *
 * The receiver writes into [inputSurface] (an ordinary Surface, same ANativeWindow path it used on the XR surface);
 * every frame is drawn once to the XR picture surface and, while recording, once more into the encoder. Only the
 * video frames are recorded (no UI overlay), at [w]x[h]. The oldest segments are deleted when the store would pass
 * its limit. showStill() draws a bitmap (the calibration pattern) into the picture layer when there is no video.
 */
class PicoVideoPipe(private val display: Surface, private val store: RecordingStore,
                    private val w: Int = 960, private val h: Int = 540) {
    /** The Surface the receiver must be given (Native.setSurface). */
    val inputSurface: Surface
    /** True when GL set up and the picture layer's window surface exists; false: the caller keeps the old direct path. */
    var ok = false; private set
    @Volatile var recording = false; private set    // true while an mp4 segment is being written
    @Volatile var wantRecord = false; private set   // what the UI asked for

    private val thread = HandlerThread("pico-video").apply { start() }
    private val handler = Handler(thread.looper) { msg -> onMsg(msg); true }
    private val st = SurfaceTexture(false)   // attached to oesTex in initGl()

    // GL, shared by the init (constructor thread, then released) and the pipe thread
    private var dpy = EGL14.EGL_NO_DISPLAY
    private var cfg: EGLConfig? = null
    private var ctx = EGL14.EGL_NO_CONTEXT
    private var pbuffer = EGL14.EGL_NO_SURFACE
    private var displayEgl = EGL14.EGL_NO_SURFACE
    private var encEgl = EGL14.EGL_NO_SURFACE
    private var oesTex = 0
    private var progOes = 0
    private var prog2d = 0
    private var aPosOes = 0
    private var aTexOes = 0
    private var aPos2d = 0
    private var aTex2d = 0
    private var uMatOes = -1
    private var uMat2d = -1
    private var verts: FloatBuffer? = null
    private var texMatrix = FloatArray(16)
    private val identity = floatArrayOf(1f, 0f, 0f, 0f, 0f, 1f, 0f, 0f, 0f, 0f, 1f, 0f, 0f, 0f, 0f, 1f)
    private var bitmapTex = 0
    private var glThread = false
    private var swapErrLogged = false

    // recorder (pipe thread only)
    private var codec: MediaCodec? = null
    private var muxer: MediaMuxer? = null
    private var track = -1
    private var muxStarted = false
    private var segFile: File? = null
    private var segStartMs = 0L

    init {
        st.setDefaultBufferSize(w, h)
        st.setOnFrameAvailableListener({ handler.sendEmptyMessage(MSG_FRAME) }, handler)
        inputSurface = Surface(st)
        initGl()
    }

    /** Ask to record (from any thread). Idempotent; the segment starts on the pipe thread. */
    fun startRecord() {
        if (wantRecord) return
        wantRecord = true
        handler.sendEmptyMessage(MSG_START)
    }

    /** Ask to stop (from any thread). Idempotent; the segment is finished and muxed on the pipe thread. */
    fun stopRecord() {
        if (!wantRecord) return
        wantRecord = false
        handler.sendEmptyMessage(MSG_STOP)
    }

    /** Draw [bmp] (e.g. the calibration pattern) into the picture layer, scaled to the whole surface. */
    fun showStill(bmp: Bitmap) {
        handler.sendMessage(handler.obtainMessage(MSG_STILL, bmp))
    }

    /** Stop recording and free GL, the SurfaceTexture and the thread. */
    fun release() {
        wantRecord = false
        handler.sendEmptyMessage(MSG_RELEASE)
    }

    // -------------------------------------------------------------------------------------- GL setup
    private fun initGl() {
        try {
            dpy = EGL14.eglGetDisplay(EGL14.EGL_DEFAULT_DISPLAY)
            check(dpy != EGL14.EGL_NO_DISPLAY) { "no EGL display" }
            val ver = IntArray(2)
            check(EGL14.eglInitialize(dpy, ver, 0, ver, 1)) { "eglInitialize" }
            val c = chooseConfig(true) ?: chooseConfig(false) ?: error("eglChooseConfig")
            cfg = c
            ctx = EGL14.eglCreateContext(dpy, c, EGL14.EGL_NO_CONTEXT,
                intArrayOf(EGL14.EGL_CONTEXT_CLIENT_VERSION, 2, EGL14.EGL_NONE), 0)
            check(ctx != EGL14.EGL_NO_CONTEXT) { "eglCreateContext ${EGL14.eglGetError()}" }
            pbuffer = EGL14.eglCreatePbufferSurface(dpy, c,
                intArrayOf(EGL14.EGL_WIDTH, 16, EGL14.EGL_HEIGHT, 16, EGL14.EGL_NONE), 0)
            check(pbuffer != EGL14.EGL_NO_SURFACE) { "pbuffer ${EGL14.eglGetError()}" }
            check(EGL14.eglMakeCurrent(dpy, pbuffer, pbuffer, ctx)) { "makeCurrent pbuffer ${EGL14.eglGetError()}" }

            val t = IntArray(1)
            GLES20.glGenTextures(1, t, 0); oesTex = t[0]
            GLES20.glBindTexture(GLES11Ext.GL_TEXTURE_EXTERNAL_OES, oesTex)
            GLES20.glTexParameteri(GLES11Ext.GL_TEXTURE_EXTERNAL_OES, GLES20.GL_TEXTURE_MIN_FILTER, GLES20.GL_LINEAR)
            GLES20.glTexParameteri(GLES11Ext.GL_TEXTURE_EXTERNAL_OES, GLES20.GL_TEXTURE_MAG_FILTER, GLES20.GL_LINEAR)
            GLES20.glTexParameteri(GLES11Ext.GL_TEXTURE_EXTERNAL_OES, GLES20.GL_TEXTURE_WRAP_S, GLES20.GL_CLAMP_TO_EDGE)
            GLES20.glTexParameteri(GLES11Ext.GL_TEXTURE_EXTERNAL_OES, GLES20.GL_TEXTURE_WRAP_T, GLES20.GL_CLAMP_TO_EDGE)
            st.attachToGLContext(oesTex)

            progOes = buildProgram(FS_OES)
            prog2d = buildProgram(FS_2D)
            check(progOes != 0 && prog2d != 0) { "shaders" }
            aPosOes = GLES20.glGetAttribLocation(progOes, "aPos")
            aTexOes = GLES20.glGetAttribLocation(progOes, "aTex")
            uMatOes = GLES20.glGetUniformLocation(progOes, "uTexMatrix")
            aPos2d = GLES20.glGetAttribLocation(prog2d, "aPos")
            aTex2d = GLES20.glGetAttribLocation(prog2d, "aTex")
            uMat2d = GLES20.glGetUniformLocation(prog2d, "uTexMatrix")

            val buf = ByteBuffer.allocateDirect(16 * 4).order(ByteOrder.nativeOrder()).asFloatBuffer()
            buf.put(floatArrayOf(-1f, -1f, 0f, 0f, 1f, -1f, 1f, 0f, -1f, 1f, 0f, 1f, 1f, 1f, 1f, 1f)).position(0)
            verts = buf

            displayEgl = EGL14.eglCreateWindowSurface(dpy, c, display, intArrayOf(EGL14.EGL_NONE), 0)
            if (displayEgl == EGL14.EGL_NO_SURFACE) error("display surface ${EGL14.eglGetError()}")
            ok = true
            Native.log("PICO pipe: GL ready (${w}x$h, display surface ok)")
        } catch (e: Throwable) {
            Native.log("PICO pipe: init failed: $e")
            ok = false
        } finally {
            // hand the context over to the pipe thread: leave nothing current on the thread that built the pipe
            if (dpy != EGL14.EGL_NO_DISPLAY) {
                EGL14.eglMakeCurrent(dpy, EGL14.EGL_NO_SURFACE, EGL14.EGL_NO_SURFACE, EGL14.EGL_NO_CONTEXT)
            }
        }
    }

    private fun chooseConfig(recordable: Boolean): EGLConfig? {
        val base = intArrayOf(
            EGL14.EGL_RED_SIZE, 8, EGL14.EGL_GREEN_SIZE, 8, EGL14.EGL_BLUE_SIZE, 8,
            EGL14.EGL_RENDERABLE_TYPE, EGL14.EGL_OPENGL_ES2_BIT,
            EGL14.EGL_SURFACE_TYPE, EGL14.EGL_WINDOW_BIT or EGL14.EGL_PBUFFER_BIT)
        val attrs = if (recordable) base + intArrayOf(EGLExt.EGL_RECORDABLE_ANDROID, 1, EGL14.EGL_NONE)
                    else base + intArrayOf(EGL14.EGL_NONE)
        val out = arrayOfNulls<EGLConfig>(1)
        val n = IntArray(1)
        EGL14.eglChooseConfig(dpy, attrs, 0, out, 0, 1, n, 0)
        return if (n[0] > 0) out[0] else null
    }

    private fun buildProgram(fs: String): Int {
        val vs = GLES20.glCreateShader(GLES20.GL_VERTEX_SHADER)
        GLES20.glShaderSource(vs, "attribute vec2 aPos;\nattribute vec2 aTex;\nuniform mat4 uTexMatrix;\nvarying vec2 vTex;\n" +
            "void main() { gl_Position = vec4(aPos, 0.0, 1.0); vTex = (uTexMatrix * vec4(aTex, 0.0, 1.0)).xy; }\n")
        GLES20.glCompileShader(vs)
        val f = GLES20.glCreateShader(GLES20.GL_FRAGMENT_SHADER)
        GLES20.glShaderSource(f, fs)
        GLES20.glCompileShader(f)
        val p = GLES20.glCreateProgram()
        GLES20.glAttachShader(p, vs); GLES20.glAttachShader(p, f); GLES20.glLinkProgram(p)
        val ok = IntArray(1); GLES20.glGetProgramiv(p, GLES20.GL_LINK_STATUS, ok, 0)
        if (ok[0] == 0) {
            Native.log("PICO pipe: link failed ${GLES20.glGetProgramInfoLog(p)}")
            return 0
        }
        return p
    }

    // -------------------------------------------------------------------------------------- messages
    private fun onMsg(m: Message) {
        when (m.what) {
            MSG_FRAME -> if (ok) onFrame()
            MSG_START -> if (ok && wantRecord && !recording) startSegment()
            MSG_STOP -> if (recording && !wantRecord) finishSegment()
            MSG_STILL -> if (ok) showStillNow(m.obj as Bitmap)
            MSG_RELEASE -> {
                if (recording) finishSegment()
                try {
                    if (dpy != EGL14.EGL_NO_DISPLAY) {
                        if (glThread) runCatching { st.detachFromGLContext() }
                        EGL14.eglMakeCurrent(dpy, EGL14.EGL_NO_SURFACE, EGL14.EGL_NO_SURFACE, EGL14.EGL_NO_CONTEXT)
                        if (encEgl != EGL14.EGL_NO_SURFACE) EGL14.eglDestroySurface(dpy, encEgl)
                        if (displayEgl != EGL14.EGL_NO_SURFACE) EGL14.eglDestroySurface(dpy, displayEgl)
                        if (pbuffer != EGL14.EGL_NO_SURFACE) EGL14.eglDestroySurface(dpy, pbuffer)
                        encEgl = EGL14.EGL_NO_SURFACE; displayEgl = EGL14.EGL_NO_SURFACE; pbuffer = EGL14.EGL_NO_SURFACE
                        if (ctx != EGL14.EGL_NO_CONTEXT) { EGL14.eglDestroyContext(dpy, ctx); ctx = EGL14.EGL_NO_CONTEXT }
                        EGL14.eglTerminate(dpy); dpy = EGL14.EGL_NO_DISPLAY
                    }
                } catch (e: Throwable) { Native.log("PICO pipe: release $e") }
                runCatching { st.release() }
                runCatching { inputSurface.release() }
                ok = false
                thread.quitSafely()
            }
        }
    }

    // -------------------------------------------------------------------------------------- frames
    private fun onFrame() {
        if (!glThread) glThread = true
        if (!EGL14.eglMakeCurrent(dpy, displayEgl, displayEgl, ctx)) {
            logSwapError("makeCurrent display")
            return
        }
        try {
            st.updateTexImage()
            st.getTransformMatrix(texMatrix)
        } catch (e: Throwable) { Native.log("PICO pipe: updateTexImage $e"); return }
        GLES20.glViewport(0, 0, w, h)
        draw(progOes, aPosOes, aTexOes, uMatOes, GLES11Ext.GL_TEXTURE_EXTERNAL_OES, oesTex, texMatrix)
        if (!EGL14.eglSwapBuffers(dpy, displayEgl)) logSwapError("display swap")

        if (recording) {
            val es = encEgl
            if (es != EGL14.EGL_NO_SURFACE && EGL14.eglMakeCurrent(dpy, es, es, ctx)) {
                draw(progOes, aPosOes, aTexOes, uMatOes, GLES11Ext.GL_TEXTURE_EXTERNAL_OES, oesTex, texMatrix)
                EGLExt.eglPresentationTimeANDROID(dpy, es, System.nanoTime())
                if (!EGL14.eglSwapBuffers(dpy, es)) logSwapError("encoder swap")
                drain(false)
            }
            if (recording && SystemClock.elapsedRealtime() - segStartMs >= REC_SEGMENT_MS) {
                // rotate: finish this file, open the next one if recording is still wanted
                finishSegment()
                if (wantRecord) startSegment()
            }
        }
    }

    private fun showStillNow(bmp: Bitmap) {
        if (!EGL14.eglMakeCurrent(dpy, displayEgl, displayEgl, ctx)) { logSwapError("makeCurrent still"); return }
        try {
            if (bitmapTex == 0) { val t = IntArray(1); GLES20.glGenTextures(1, t, 0); bitmapTex = t[0] }
            GLES20.glBindTexture(GLES20.GL_TEXTURE_2D, bitmapTex)
            GLES20.glTexParameteri(GLES20.GL_TEXTURE_2D, GLES20.GL_TEXTURE_MIN_FILTER, GLES20.GL_LINEAR)
            GLES20.glTexParameteri(GLES20.GL_TEXTURE_2D, GLES20.GL_TEXTURE_MAG_FILTER, GLES20.GL_LINEAR)
            GLES20.glTexParameteri(GLES20.GL_TEXTURE_2D, GLES20.GL_TEXTURE_WRAP_S, GLES20.GL_CLAMP_TO_EDGE)
            GLES20.glTexParameteri(GLES20.GL_TEXTURE_2D, GLES20.GL_TEXTURE_WRAP_T, GLES20.GL_CLAMP_TO_EDGE)
            GLUtils.texImage2D(GLES20.GL_TEXTURE_2D, 0, bmp, 0)
            GLES20.glViewport(0, 0, w, h)
            GLES20.glClearColor(0f, 0f, 0f, 1f)
            GLES20.glClear(GLES20.GL_COLOR_BUFFER_BIT)
            draw(prog2d, aPos2d, aTex2d, uMat2d, GLES20.GL_TEXTURE_2D, bitmapTex, identity)
            if (!EGL14.eglSwapBuffers(dpy, displayEgl)) logSwapError("still swap")
        } catch (e: Throwable) { Native.log("PICO pipe: still $e") }
        finally { runCatching { bmp.recycle() } }
    }

    private fun draw(prog: Int, aPos: Int, aTex: Int, uMat: Int, target: Int, tex: Int, matrix: FloatArray) {
        GLES20.glDisable(GLES20.GL_BLEND)
        GLES20.glUseProgram(prog)
        GLES20.glActiveTexture(GLES20.GL_TEXTURE0)
        GLES20.glBindTexture(target, tex)
        GLES20.glUniform1i(GLES20.glGetUniformLocation(prog, "uTex"), 0)
        GLES20.glUniformMatrix4fv(uMat, 1, false, matrix, 0)
        val v = verts ?: return
        v.position(0)
        GLES20.glEnableVertexAttribArray(aPos); GLES20.glEnableVertexAttribArray(aTex)
        GLES20.glVertexAttribPointer(aPos, 2, GLES20.GL_FLOAT, false, 16, v)
        v.position(2)
        GLES20.glVertexAttribPointer(aTex, 2, GLES20.GL_FLOAT, false, 16, v)
        GLES20.glDrawArrays(GLES20.GL_TRIANGLE_STRIP, 0, 4)
        GLES20.glDisableVertexAttribArray(aPos); GLES20.glDisableVertexAttribArray(aTex)
    }

    private fun logSwapError(what: String) {
        if (swapErrLogged) return
        swapErrLogged = true
        Native.log("PICO pipe: $what failed, egl 0x${Integer.toHexString(EGL14.eglGetError())}")
    }

    // -------------------------------------------------------------------------------------- recorder
    private fun startSegment() {
        try {
            // a 60 s segment at 3 Mbit/s is about 22 MB: keep room for 32 MB before opening the file
            for (n in store.prune(32L * 1048576L)) Native.log("PICO rec: removed oldest $n (1 GB limit)")
            val now = System.currentTimeMillis()
            val f = store.newFile(now)
            val fmt = MediaFormat.createVideoFormat("video/avc", w, h)
            fmt.setInteger(MediaFormat.KEY_COLOR_FORMAT, MediaCodecInfo.CodecCapabilities.COLOR_FormatSurface)
            fmt.setInteger(MediaFormat.KEY_BIT_RATE, 3_000_000)
            fmt.setInteger(MediaFormat.KEY_FRAME_RATE, 60)
            fmt.setInteger(MediaFormat.KEY_I_FRAME_INTERVAL, 1)
            val c = MediaCodec.createEncoderByType("video/avc")
            c.configure(fmt, null, null, MediaCodec.CONFIGURE_FLAG_ENCODE)
            val inSurf = c.createInputSurface()
            c.start()
            val es = EGL14.eglCreateWindowSurface(dpy, cfg, inSurf, intArrayOf(EGL14.EGL_NONE), 0)
            check(es != EGL14.EGL_NO_SURFACE) { "encoder surface 0x${Integer.toHexString(EGL14.eglGetError())}" }
            val mx = MediaMuxer(f.absolutePath, MediaMuxer.OutputFormat.MUXER_OUTPUT_MPEG_4)
            codec = c; encEgl = es; muxer = mx; track = -1; muxStarted = false
            segFile = f; segStartMs = SystemClock.elapsedRealtime()
            recording = true
            Native.log("PICO rec: start ${f.name}")
        } catch (e: Throwable) {
            Native.log("PICO rec: start failed: $e")
            cleanupSegment()
        }
    }

    private fun finishSegment() {
        val f = segFile
        try { drain(true) } catch (e: Throwable) { Native.log("PICO rec: drain $e") }
        cleanupSegment()
        segFile = null
        if (f != null) Native.log("PICO rec: stop ${f.name} ${f.length() / 1024} KB, total ${store.total() / 1048576} MB")
        try { for (n in store.prune(0)) Native.log("PICO rec: removed oldest $n (1 GB limit)") } catch (_: Throwable) {}
    }

    private fun cleanupSegment() {
        recording = false
        try { if (encEgl != EGL14.EGL_NO_SURFACE) EGL14.eglDestroySurface(dpy, encEgl) } catch (_: Throwable) {}
        encEgl = EGL14.EGL_NO_SURFACE
        try { codec?.stop() } catch (_: Throwable) {}
        try { codec?.release() } catch (_: Throwable) {}
        codec = null
        if (muxStarted) { try { muxer?.stop() } catch (_: Throwable) {} }
        muxStarted = false
        try { muxer?.release() } catch (_: Throwable) {}
        muxer = null; track = -1
    }

    private fun drain(eos: Boolean) {
        val c = codec ?: return
        if (eos) runCatching { c.signalEndOfInputStream() }
        val info = MediaCodec.BufferInfo()
        var guard = 0
        while (guard++ < 500) {
            val idx = try {
                c.dequeueOutputBuffer(info, if (eos) 10_000 else 0)
            } catch (e: Throwable) { return }
            if (idx == MediaCodec.INFO_TRY_AGAIN_LATER) {
                if (!eos) return
                continue
            }
            if (idx == MediaCodec.INFO_OUTPUT_FORMAT_CHANGED) {
                val m = muxer
                if (!muxStarted && m != null) {
                    try {
                        track = m.addTrack(c.outputFormat)
                        m.start()
                        muxStarted = true
                    } catch (e: Throwable) { Native.log("PICO rec: muxer start $e"); return }
                }
                continue
            }
            if (idx < 0) continue
            val buf = c.getOutputBuffer(idx)
            if (info.flags and MediaCodec.BUFFER_FLAG_CODEC_CONFIG != 0) info.size = 0
            if (info.size > 0 && muxStarted && buf != null) {
                try {
                    buf.position(info.offset); buf.limit(info.offset + info.size)
                    muxer?.writeSampleData(track, buf, info)
                } catch (e: Throwable) { Native.log("PICO rec: write $e") }
            }
            c.releaseOutputBuffer(idx, false)
            if (info.flags and MediaCodec.BUFFER_FLAG_END_OF_STREAM != 0) return
        }
    }

    companion object {
        private const val MSG_FRAME = 1
        private const val MSG_START = 2
        private const val MSG_STOP = 3
        private const val MSG_STILL = 4
        private const val MSG_RELEASE = 5

        private const val FS_OES =
            "#extension GL_OES_EGL_image_external : require\n" +
            "precision mediump float;\nvarying vec2 vTex;\nuniform samplerExternalOES uTex;\n" +
            "void main() { gl_FragColor = texture2D(uTex, vTex); }\n"
        private const val FS_2D =
            "precision mediump float;\nvarying vec2 vTex;\nuniform sampler2D uTex;\n" +
            "void main() { gl_FragColor = texture2D(uTex, vTex); }\n"
    }
}