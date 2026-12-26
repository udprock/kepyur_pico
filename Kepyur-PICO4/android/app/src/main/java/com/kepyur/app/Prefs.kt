// Kepyur PICO 4 port (unofficial fork of gilankpam/kepyur v0.1.0), SPDX-License-Identifier: GPL-2.0-only.
// Modified 2026-12-19..2026-12-26 for the PICO 4 port (see PICO.md and the changelog).
package com.kepyur.app

import android.content.Context

/** Diversity as stored (anything unknown: combine), or before it was ever stored what v0.0.1's switch
 *  ("antennas2") meant: on = combine, off (then antenna A alone) = best. */
fun diversityFrom(stored: String?, antennas2: Boolean?): String = when {
    stored == "best" || (stored == null && antennas2 == false) -> "best"
    else -> "combine"
}

class Prefs(ctx: Context) {
    private val p = ctx.getSharedPreferences("settings", Context.MODE_PRIVATE)
    /** Layer-side vertical flip (XR_FB_composition_layer_image_layout, L1). Off by default on PICO: on a PICO 4
     *  (A8110, OS 5.13.7) the compositor shows Android Surface layers upright and the FB flip bit turns them upside
     *  down. Stored under a new key since 0.1.0-pico.3 so an old "pico_flip" value cannot keep it on. */
    var picoFlip: Boolean
        get() = p.getBoolean("pico_layer_flip", false)
        set(v) = p.edit().putBoolean("pico_layer_flip", v).apply()
    /** PICO 4 port v2/v3 (P0-3): flip the picture's rows in the receiver (CPU) and mirror the overlay view tree,
     *  for when the layer flip does nothing (runtime ignores the flag). Only works with a receiver library built
     *  with pico/patches/kepyur-rowflip.patch; logs a note and flips nothing otherwise. */
    var picoFlipCpu: Boolean
        get() = p.getBoolean("pico_flip_cpu", false)
        set(v) = p.edit().putBoolean("pico_flip_cpu", v).apply()

    var comb: Boolean
        get() = p.getBoolean("comb", false)
        set(v) = p.edit().putBoolean("comb", v).apply()
    /** Low latency: the picture in strips as it is decoded, where the phone draws straight to the screen */
    var strips: Boolean
        get() = p.getBoolean("strips", true)
        set(v) = p.edit().putBoolean("strips", v).apply()
    /** Analog at 40 MS/s, the chip tuned beside the channel (off: 20 MS/s) */
    var rate40: Boolean
        get() = p.getBoolean("rate40", false)
        set(v) = p.edit().putBoolean("rate40", v).apply()
    /** "combine" | "best": what a watch does with the adapter's two antennas */
    var diversity: String
        get() = diversityFrom(p.getString("diversity", null), if (p.contains("antennas2")) p.getBoolean("antennas2", true) else null)
        set(v) = p.edit().putString("diversity", v).apply()
    var readout: Boolean
        get() = p.getBoolean("readout", true)
        set(v) = p.edit().putBoolean("readout", v).apply()
    /** "left" | "right" | "top" | "bottom" */
    var readoutPos: String
        get() = p.getString("readout_pos", "left") ?: "left"
        set(v) = p.edit().putString("readout_pos", v).apply()
    /** PICO 4 port v7 (0.1.0-pico.7): record the received picture by itself (60 s mp4 segments, 1 GB ring). */
    var autoRecord: Boolean
        get() = p.getBoolean("auto_record", true)
        set(v) = p.edit().putBoolean("auto_record", v).apply()

    // Quest view (the quest build only)
    var passthrough: Boolean
        get() = p.getBoolean("passthrough", false)
        set(v) = p.edit().putBoolean("passthrough", v).apply()
    /** The picture's width in the view, degrees (sizeAt) */
    // PICO 4 port v4 (0.1.0-pico.4): default 45 deg (was 40) and a fresh key, so an older stored test value
    // (e.g. 36, which looked small and soft on PICO 4) does not override the new default.
    var pictureDeg: Int
        get() = p.getInt("picture_deg_v4", 45)
        set(v) = p.edit().putInt("picture_deg_v4", v).apply()
    var distanceCm: Int
        get() = p.getInt("distance_cm", 100)
        set(v) = p.edit().putInt("distance_cm", v).apply()

    val last: Tuned?
        get() = if (p.contains("last_hz")) Tuned(p.getLong("last_hz", 0).toDouble()) else null   // (an older "last_kind" is left unread)
    val recent: List<Tuned> get() = decodeRecent(p.getString("recent", "") ?: "")

    fun remember(t: Tuned) {
        p.edit().putString("recent", encodeRecent(pushRecent(recent, t)))
            .putLong("last_hz", t.hz.toLong()).apply()
    }
}
