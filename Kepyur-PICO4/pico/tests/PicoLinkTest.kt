package com.kepyur.app

import org.junit.Assert.*
import org.junit.Test

class PicoLinkTest {
    @Test fun flagsHalfSecondStallAndClearsOnData() {
        val g = SampleGuard()
        assertFalse(g.stale(true, 900, 2000))
        assertFalse(g.stale(true, 900, 2499))
        assertTrue(g.stale(true, 900, 2500))
        assertFalse(g.stale(true, 901, 2501))
    }
    @Test fun ignoresIdleMissingCountersAndReconnects() {
        val g = SampleGuard()
        assertFalse(g.stale(true, 2, 0))
        assertFalse(g.stale(false, 2, 9000))
        assertFalse(g.stale(true, 2, 12000))
        assertFalse(g.stale(true, -1, 15000))
        assertFalse(g.stale(true, 2, 16000))
    }
    @Test fun reportsEachRate() {
        val r=testSummary(listOf("""{"rate_msps":40,"seq_gaps":6,"restarts":1,"queue_dropped":4}""",
            """{"rate_msps":20,"seq_gaps":0,"restarts":1,"queue_dropped":4}"""))
        assertEquals("40 MS/s   gaps 6   restarts 1   dropped 4\n20 MS/s   gaps 0   restarts 1   dropped 4", r)
    }
}

