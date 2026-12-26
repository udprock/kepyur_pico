// PICO port 2026-12-19. SPDX-License-Identifier: GPL-2.0-only
package com.kepyur.app

import org.json.JSONObject

/** Detect a stalled sample counter even if a stale frame still says locked. */
class SampleGuard {
    private var count = -1L
    private var changed = 0L
    fun stale(watching: Boolean, banks: Long, now: Long): Boolean {
        if (!watching || banks < 0) { count = -1L; return false }
        if (banks != count) { count = banks; changed = now }
        return now - changed >= 500L
    }
}

fun testSummary(rows: List<String>): String = rows.joinToString("\n") {
    val row = JSONObject(it)
    "${row.optInt("rate_msps")} MS/s   gaps ${row.optLong("seq_gaps")}   restarts ${row.optLong("restarts")}   dropped ${row.optLong("queue_dropped")}"
}

