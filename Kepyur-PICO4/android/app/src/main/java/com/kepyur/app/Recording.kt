// Kepyur PICO 4 port (unofficial fork of gilankpam/kepyur v0.1.0), SPDX-License-Identifier: GPL-2.0-only
// Added 2026-12-26 for 0.1.0-pico.7 (auto-record, 1 GiB ring, in-app playback). See LICENSE and pico/NOTICE.txt.
package com.kepyur.app

import android.content.Context
import java.io.File
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale

/** PICO 4 port v7 (0.1.0-pico.7): the recorded video segments (auto-record while a picture is received). */
const val REC_MAX_BYTES = 1L shl 30        // 1 GiB for all recordings together
const val REC_SEGMENT_MS = 60_000L         // a new file every 60 s
const val REC_DIR = "recordings"
const val REC_PAGE_SIZE = 5                // files per page in Settings' 录像 page (fits on one screen)

data class RecFile(val name: String, val size: Long, val modified: Long)

/** Oldest first: the files to delete so that total(files) + incoming <= limit. Pure, unit-tested. */
fun planDeletions(files: List<RecFile>, incoming: Long, limit: Long): List<String> {
    val oldest = files.sortedWith(compareBy({ it.modified }, { it.name }))
    var total = files.sumOf { it.size } + incoming
    val out = ArrayList<String>()
    for (f in oldest) {
        if (total <= limit) break
        out.add(f.name); total -= f.size
    }
    return out
}

/** Newest first. */
fun sortNewestFirst(files: List<RecFile>): List<RecFile> =
    files.sortedWith(compareByDescending<RecFile> { it.modified }.thenByDescending { it.name })

fun recFileName(nowMs: Long): String =
    "rec-" + SimpleDateFormat("yyyyMMdd-HHmmss", Locale.US).format(Date(nowMs)) + ".mp4"

fun recDir(ctx: Context): File = File(ctx.getExternalFilesDir(null) ?: ctx.filesDir, REC_DIR)

fun recTimeText(modifiedMs: Long): String =
    SimpleDateFormat("MM-dd HH:mm:ss", Locale.US).format(Date(modifiedMs))

fun recSizeText(bytes: Long): String = "%.1f MB".format(Locale.US, bytes / 1048576.0)

/** The recordings folder: the list, room making (oldest deleted when the 1 GiB limit would be exceeded) and delete. */
class RecordingStore(val dir: File, val limit: Long = REC_MAX_BYTES) {
    fun list(): List<RecFile> =
        sortNewestFirst((dir.listFiles { f -> f.isFile && f.name.endsWith(".mp4") } ?: emptyArray())
            .map { RecFile(it.name, it.length(), it.lastModified()) })

    fun total(): Long = list().sumOf { it.size }

    /** Delete the oldest files (never [keep]) so that the folder leaves room for [incoming] more bytes. */
    fun prune(incoming: Long, keep: String? = null): List<String> {
        val victims = planDeletions(list().filter { it.name != keep }, incoming, limit)
        for (n in victims) File(dir, n).delete()
        return victims
    }

    /** A fresh, not yet existing file in the folder, named after [nowMs]. */
    fun newFile(nowMs: Long): File {
        dir.mkdirs()
        val base = recFileName(nowMs).removeSuffix(".mp4")
        var f = File(dir, "$base.mp4")
        var i = 1
        while (f.exists()) { f = File(dir, "$base-$i.mp4"); i++ }
        return f
    }

    fun delete(name: String): Boolean = File(dir, name).delete()
}