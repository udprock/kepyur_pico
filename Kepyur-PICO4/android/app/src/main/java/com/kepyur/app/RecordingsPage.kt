// Kepyur PICO 4 port (unofficial fork of gilankpam/kepyur v0.1.0), SPDX-License-Identifier: GPL-2.0-only
// Added 2026-12-26 for 0.1.0-pico.7 (auto-record, 1 GiB ring, in-app playback). See LICENSE and pico/NOTICE.txt.
package com.kepyur.app

import android.content.Context
import android.graphics.SurfaceTexture
import android.media.MediaPlayer
import android.util.TypedValue
import android.view.Gravity
import android.view.Surface
import android.view.TextureView
import android.view.View
import android.widget.Button
import android.widget.LinearLayout
import android.widget.TextView
import java.io.File

/**
 * Settings > 录像 (PICO 4 port v7, 0.1.0-pico.7): the auto-record switch, the saved segments (5 per page so the
 * whole page fits the headset's screen without scrolling) and a built-in player for the chosen file.
 */
class RecordingsPage(ctx: Context, private val prefs: Prefs, private val onChanged: (String) -> Unit) : LinearLayout(ctx) {
    private val d = { v: Float -> ctx.dpi(v) }
    private val isPico = ctx.packageName == "com.kepyur.pico"
    private val store = RecordingStore(recDir(ctx))
    private var files: List<RecFile> = emptyList()
    private var pageIdx = 0

    private val sw = Toggle(ctx, "Auto record") { prefs.autoRecord = it; onChanged("auto_record") }.also { it.checked = prefs.autoRecord }
    private val autoBlock = autoRow(sw)
    private val rule = View(ctx).apply { setBackgroundColor(K.ROW_LINE) }
    private val cap = label(ctx, "", 13f, 500, K.TEXT2, mono = true)
    private val pagerText = label(ctx, "", 12f, 500, K.TEXT3, mono = true)
    private val prev = small("上一页") { if (pageIdx > 0) { pageIdx--; refreshList() } }
    private val next = small("下一页") { if (pageIdx < pageCount() - 1) { pageIdx++; refreshList() } }
    private val list = LinearLayout(ctx).apply { orientation = VERTICAL }
    private val listBlock = LinearLayout(ctx).apply { orientation = VERTICAL }

    // player
    private val tex = TextureView(ctx)
    private val statusText = label(ctx, "", 12f, 500, K.TEXT2, mono = true).apply { maxLines = 1 }
    private val playPause = small("暂停") { togglePlay() }
    private val delPlaying = small("删除") { playing?.let { stopPlayer(); store.delete(it.name); refreshList() } }
    private val closePlayer = small("关闭") { stopPlayer() }
    private val playerBox = LinearLayout(ctx).apply {
        orientation = VERTICAL; gravity = Gravity.CENTER_HORIZONTAL; visibility = View.GONE
    }
    private var mp: MediaPlayer? = null
    private var playing: RecFile? = null
    private var texReady = false
    private var prepared = false
    private var finished = false   // v8: playback ran to the end; the frame stays on screen, 播放 restarts from 0

    init {
        orientation = VERTICAL
        setPadding(d(24f), d(if (isPico) 8f else 12f), d(24f), d(if (isPico) 8f else 12f))
        addView(label(context, "录像", 20f, 600, K.TEXT))
        addView(label(context, "收到图传画面就自动录像：每段 60 秒，总占用最多 1 GB，超出后自动删除最早的录像。录入的是纯画面，不含界面。",
            13f, 400, K.TEXT3).apply { maxLines = 2 }, LayoutParams(-2, -2).apply { topMargin = d(3f) })
        addView(autoBlock, LayoutParams(-1, -2))
        addView(rule, LayoutParams(-1, 1))

        val head = LinearLayout(context).apply { orientation = HORIZONTAL; gravity = Gravity.CENTER_VERTICAL }
        head.addView(cap, LayoutParams(0, -2, 1f))
        head.addView(prev, LayoutParams(-2, d(40f)))
        head.addView(pagerText, LayoutParams(-2, -2).apply { setMargins(d(8f), 0, d(8f), 0) })
        head.addView(next, LayoutParams(-2, d(40f)))
        listBlock.addView(head, LayoutParams(-1, d(44f)))
        listBlock.addView(list, LayoutParams(-1, -2))
        addView(listBlock, LayoutParams(-1, -2))

        val tvWrap = LinearLayout(context).apply {
            gravity = Gravity.CENTER
            background = box(K.CARD_GROUND, 10f, context, K.BUTTON_LINE)
        }
        tex.layoutParams = LayoutParams(d(480f), d(270f))
        tvWrap.addView(tex)
        playerBox.addView(tvWrap, LayoutParams(d(480f), d(270f)))
        playerBox.addView(statusText, LayoutParams(-2, -2).apply { topMargin = d(4f) })
        val btns = LinearLayout(context).apply { orientation = HORIZONTAL; gravity = Gravity.CENTER_VERTICAL }
        btns.addView(playPause, LayoutParams(-2, d(40f)))
        btns.addView(delPlaying, LayoutParams(-2, d(40f)).apply { marginStart = d(8f) })
        btns.addView(closePlayer, LayoutParams(-2, d(40f)).apply { marginStart = d(8f) })
        playerBox.addView(btns, LayoutParams(-2, -2).apply { topMargin = d(6f) })
        addView(playerBox, LayoutParams(-1, -2).apply { topMargin = d(4f) })

        tex.surfaceTextureListener = object : TextureView.SurfaceTextureListener {
            override fun onSurfaceTextureAvailable(st: SurfaceTexture, w: Int, h: Int) {
                texReady = true
                val f = playing
                if (f != null && !prepared) openOn(st, f)
            }
            override fun onSurfaceTextureSizeChanged(st: SurfaceTexture, w: Int, h: Int) {}
            override fun onSurfaceTextureDestroyed(st: SurfaceTexture): Boolean { texReady = false; return true }
            override fun onSurfaceTextureUpdated(st: SurfaceTexture) {}
        }
        refreshList()
    }

    /** Called by SettingsScreen each time this page is shown. */
    fun onShow() { stopPlayer(); refreshList() }

    /** Called by SettingsScreen when another page is chosen (or the sheet closes). */
    fun onHide() { stopPlayer() }

    // -------------------------------------------------------------------------------------- list
    private fun small(text: String, onClick: () -> Unit): Button = secondaryButton(context, text) { onClick() }.apply {
        minHeight = d(40f); minimumHeight = d(40f)
        setPadding(d(14f), 0, d(14f), 0)
        setTextSize(TypedValue.COMPLEX_UNIT_SP, 13f)
    }

    private fun autoRow(control: View) = LinearLayout(context).apply {
        gravity = Gravity.CENTER_VERTICAL
        setPadding(0, d(8f), 0, d(8f))
        val col = LinearLayout(context).apply {
            orientation = VERTICAL
            addView(label(context, "自动录像", 16f, 600, K.TEXT))
            addView(TextView(context).apply {
                text = "收到画面（频道锁定且有帧率）就开始录，信号断 3 秒后停止。仅 PICO OpenXR 版有效。"
                typeface = Fonts.sans(context, 400)
                setTextSize(TypedValue.COMPLEX_UNIT_SP, 13f)
                setTextColor(K.TEXT2); setLineSpacing(0f, 1.2f); setPadding(0, d(4f), 0, 0)
            })
        }
        addView(col, LayoutParams(0, -2, 1f))
        addView(control, LayoutParams(-2, -2).apply { marginStart = d(16f) })
    }

    private fun pageCount(): Int = ((files.size + REC_PAGE_SIZE - 1) / REC_PAGE_SIZE).coerceAtLeast(1)

    private fun refreshList() {
        files = store.list()
        if (pageIdx > pageCount() - 1) pageIdx = pageCount() - 1
        if (pageIdx < 0) pageIdx = 0
        cap.text = "已保存 ${files.size} 段 · ${recSizeText(store.total())} / 1.0 GB"
        pagerText.text = "${pageIdx + 1}/${pageCount()}"
        prev.isEnabled = pageIdx > 0; prev.alpha = if (prev.isEnabled) 1f else 0.4f
        next.isEnabled = pageIdx < pageCount() - 1; next.alpha = if (next.isEnabled) 1f else 0.4f
        list.removeAllViews()
        if (files.isEmpty()) {
            list.addView(label(context, "还没有录像。收到图传画面后会自动开始录制。", 13f, 400, K.TEXT3),
                LayoutParams(-1, d(48f)).apply { gravity = Gravity.CENTER_VERTICAL })
            return
        }
        val from = pageIdx * REC_PAGE_SIZE
        val to = minOf(from + REC_PAGE_SIZE, files.size)
        for (i in from until to) {
            list.addView(fileRow(files[i]), LayoutParams(-1, d(44f)).apply { topMargin = if (i > from) d(4f) else 0 })
        }
    }

    private fun fileRow(f: RecFile) = LinearLayout(context).apply {
        orientation = HORIZONTAL; gravity = Gravity.CENTER_VERTICAL
        background = box(0, 8f, context, K.ROW_LINE)
        setPadding(d(10f), 0, d(4f), 0)
        addView(label(context, recTimeText(f.modified), 14f, 500, K.TEXT, mono = true), LayoutParams(0, -2, 1f))
        addView(label(context, recSizeText(f.size), 13f, 500, K.TEXT2, mono = true), LayoutParams(d(76f), -2))
        addView(small("播放") { play(f) }, LayoutParams(-2, d(40f)))
        addView(small("删除") {
            if (playing?.name == f.name) stopPlayer()
            store.delete(f.name); refreshList()
        }, LayoutParams(-2, d(40f)).apply { marginStart = d(4f) })
    }

    // -------------------------------------------------------------------------------------- player
    private fun play(f: RecFile) {
        stopPlayer()
        playing = f
        prepared = false
        finished = false
        autoBlock.visibility = View.GONE
        listBlock.visibility = View.GONE
        playerBox.visibility = View.VISIBLE
        statusText.text = "打开 ${f.name} …"
        playPause.text = "暂停"
        if (texReady) tex.surfaceTexture?.let { openOn(it, f) }
    }

    private fun openOn(st: SurfaceTexture, f: RecFile) {
        try {
            val p = MediaPlayer()
            p.setDataSource(File(store.dir, f.name).absolutePath)
            p.setSurface(Surface(st))
            p.isLooping = false
            p.setOnPreparedListener {
                if (playing !== f) { runCatching { it.release() }; return@setOnPreparedListener }
                mp = it; prepared = true; finished = false
                try { it.start() } catch (_: Throwable) {}
                updatePlayUi()
            }
            p.setOnCompletionListener {
                // v8: do not exit or loop; hold the last frame and let 播放 replay from the start
                if (playing === f) { finished = true; updatePlayUi() }
            }
            p.setOnErrorListener { _, what, extra ->
                if (playing === f) { statusText.text = "无法播放（$what/$extra）"; stopPlayer() }
                true
            }
            p.prepareAsync()
            mp = p
        } catch (e: Throwable) {
            statusText.text = "无法播放：$e"
        }
    }

    private fun updatePlayUi() {
        val p = mp
        val f = playing ?: return
        if (finished) {
            playPause.text = "重播"
            statusText.text = "播放结束  " + f.name
            return
        }
        val on = p != null &&
            try { p.isPlaying } catch (_: Throwable) { false }
        playPause.text = if (on) "暂停" else "播放"
        statusText.text = (if (on) "正在播放  " else "已暂停  ") + f.name
    }

    private fun togglePlay() {
        val p = mp ?: return
        if (!prepared) return
        try {
            if (finished) {
                finished = false
                p.seekTo(0); p.start()
            } else if (p.isPlaying) p.pause() else p.start()
            updatePlayUi()
        } catch (_: Throwable) {}
    }

    private fun stopPlayer() {
        playing = null; prepared = false; finished = false
        try { mp?.release() } catch (_: Throwable) {}
        mp = null
        if (playerBox.visibility != View.GONE) {
            playerBox.visibility = View.GONE
            autoBlock.visibility = View.VISIBLE
            listBlock.visibility = View.VISIBLE
        }
        statusText.text = ""
    }
}