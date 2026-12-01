package com.kineon.tremortrack

import com.kineon.tremorkit.ScoreStatus
import com.kineon.tremorkit.Source
import com.kineon.tremorkit.SyntheticSignal
import kotlinx.coroutines.runBlocking
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Assume.assumeTrue
import org.junit.Test

class NeuroSenseDeviceTest {
    @Test
    fun scoresRhythmicSignalAndRefusesShortWindowThroughJni() = runBlocking {
        assumeTrue(BuildConfig.ON_DEVICE_DEMO)
        val window = SyntheticSignal.window("local-test", source = Source.PHONE, tremorHz = 6.0, tremorAmp = 0.1)
        val scored = NeuroSense.score(window)
        assertEquals(ScoreStatus.OK, scored.status)
        assertEquals(6.0, requireNotNull(scored.dominantHz), 0.5)
        assertTrue(requireNotNull(scored.tremorScore) > 0)

        val refused = NeuroSense.score(window.copy(accel = window.accel.take(20)))
        assertEquals(ScoreStatus.INSUFFICIENT_DATA, refused.status)
        assertEquals(null, refused.tremorScore)
    }
}
