// Kepyur PICO 4 port (unofficial fork of gilankpam/kepyur v0.1.0), SPDX-License-Identifier: GPL-2.0-only
// Added 2026-12-26 for 0.1.0-pico.7 (auto-record, 1 GiB ring, in-app playback). See LICENSE and pico/NOTICE.txt.
package com.kepyur.app

import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test

/** PICO 4 port v7: the 1 GiB ring of recordings. */
class RecordingTest {
    private fun m(mb: Int): Long = mb * 1_048_576L
    private fun f(name: String, mb: Int, t: Long) = RecFile(name, m(mb), t)
    private val limit = m(1000)   // 1000 MB for readable numbers

    @Test fun under_the_limit_deletes_nothing() {
        val files = listOf(f("a.mp4", 100, 1), f("b.mp4", 100, 2))
        assertEquals(emptyList<String>(), planDeletions(files, m(100), limit))
    }

    @Test fun oldest_are_deleted_first_until_it_fits() {
        val files = listOf(f("new.mp4", 300, 30), f("old.mp4", 300, 10), f("mid.mp4", 300, 20))
        // 900 + 300 incoming = 1200 -> drop old (600 + 300 = 900) fits
        assertEquals(listOf("old.mp4"), planDeletions(files, m(300), limit))
    }

    @Test fun several_oldest_deleted_when_needed() {
        val files = listOf(f("a.mp4", 300, 1), f("b.mp4", 300, 2), f("c.mp4", 300, 3))
        // 900 + 400 = 1300 -> drop a (600 + 400 = 1000 <= 1000 fits)
        assertEquals(listOf("a.mp4"), planDeletions(files, m(400), limit))
        // 900 + 700 = 1600 -> drop a and b (300 + 700 = 1000)
        assertEquals(listOf("a.mp4", "b.mp4"), planDeletions(files, m(700), limit))
    }

    @Test fun incoming_larger_than_limit_clears_all() {
        val files = listOf(f("a.mp4", 300, 1), f("b.mp4", 300, 2))
        assertEquals(listOf("a.mp4", "b.mp4"), planDeletions(files, limit + 1, limit))
    }

    @Test fun newest_first_and_file_names() {
        val files = sortNewestFirst(listOf(f("a.mp4", 1, 1), f("c.mp4", 1, 3), f("b.mp4", 1, 2)))
        assertEquals(listOf("c.mp4", "b.mp4", "a.mp4"), files.map { it.name })
        val name = recFileName(0)
        assertTrue(name.startsWith("rec-") && name.endsWith(".mp4") && name.length == "rec-20260101-000000.mp4".length)
        assertTrue(recSizeText(m(5)).startsWith("5.0 MB"))
    }
}