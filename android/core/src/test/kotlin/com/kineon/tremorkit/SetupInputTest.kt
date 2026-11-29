// Port of ios/TremorKit/Tests/TremorKitTests/SetupInputTests.swift.
package com.kineon.tremorkit

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class SetupInputTest {
    @Test
    fun acceptsServerUrls() {
        for (s in listOf("http://10.20.167.77:8000", " http://10.20.167.77:8000 ", "http://172.20.10.2:8000/", "https://clinic.example.org")) {
            assertNotNull(s, SetupInput.serverUrl(s))
        }
    }

    @Test
    fun rejectsServerUrls() {
        for (s in listOf("", "10.20.167.77:8000", "ftp://host", "http://", "http://host:8000/v1", "aniket-test")) {
            assertNull(s, SetupInput.serverUrl(s))
        }
    }

    @Test
    fun trimsServerUrl() {
        assertEquals("http://10.0.0.5:8000", SetupInput.serverUrl("  http://10.0.0.5:8000\n"))
    }

    @Test
    fun acceptsPatientIds() {
        for (s in listOf("aniket-test", "demo-patient", "P_001.a", " padded ")) assertNull(s, SetupInput.patientIdProblem(s))
    }

    @Test
    fun rejectsPatientIds() {
        for (s in listOf("", "http://10.20.167.77:8000", "http://10.20.167.77:8000.", "http://172.20.10:8000",
            "has space", "slash/id", "हिंदी")) {
            assertNotNull(s, SetupInput.patientIdProblem(s))
        }
    }

    @Test
    fun serverAddressInPatientFieldGetsSpecificMessage() {
        assertTrue(SetupInput.patientIdProblem("http://10.20.167.77:8000")!!.contains("server address"))
    }
}
