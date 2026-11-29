// ApiClient against a local fake server (MockWebServer): paths, headers, bodies and how HTTP errors are mapped.
// No backend, emulator or network needed.
package com.kineon.tremorkit

import kotlinx.coroutines.test.runTest
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.jsonPrimitive
import okhttp3.mockwebserver.MockResponse
import okhttp3.mockwebserver.MockWebServer
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test
import java.time.Instant

class ApiClientTest {
    private lateinit var server: MockWebServer
    private lateinit var api: ApiClient

    @Before
    fun start() {
        server = MockWebServer().apply { start() }
        api = ApiClient(server.url("/").toString(), patientDeviceKey = "device-key-1")
    }

    @After
    fun stop() = server.shutdown()

    private fun reply(code: Int, body: String = "") = server.enqueue(MockResponse().setResponseCode(code).setBody(body))

    @Test
    fun postWindowSendsJsonAndDeviceKey() = runTest {
        reply(200, """{"status":"ok","tremor_score":12.5,"band_low":10,"band_high":15}""")
        val r = api.postWindow(SyntheticSignal.window("p1", startedAt = Instant.EPOCH, seconds = 0.1), uploadId = "u-1")
        assertEquals(12.5, r.tremorScore!!, 0.0)
        val req = server.takeRequest()
        assertEquals("POST", req.method)
        assertEquals("/v1/windows", req.path)
        assertEquals("device-key-1", req.getHeader("X-Patient-Device-Key"))
        assertEquals("u-1", req.getHeader("X-Watch-Upload-Id"))
        assertTrue(req.getHeader("Content-Type")!!.startsWith("application/json"))
        val body = TremorJson.parseToJsonElement(req.body.readUtf8()).jsonObject
        assertEquals("p1", body["patient_id"]!!.jsonPrimitive.content)
        assertEquals("1970-01-01T00:00:00.000Z", body["started_at"]!!.jsonPrimitive.content)
    }

    @Test
    fun patientRoutesUseThePatientIdInThePath() = runTest {
        reply(200, """{"patient_id":"demo-patient","illustrative":true,"points":[],"doses":[]}""")
        reply(200, """{"patient_id":"demo-patient","median_score":null,"windows_seen":0}""")
        reply(204)
        assertTrue(api.timeline("demo-patient").illustrative)
        assertNull(api.baseline("demo-patient").medianScore)
        api.postDose("demo-patient", DoseEvent(Instant.EPOCH, "Levodopa", listOf(DoseTag.SLEEP_POOR)))
        assertEquals("/v1/patients/demo-patient/timeline", server.takeRequest().path)
        assertEquals("/v1/patients/demo-patient/baseline", server.takeRequest().path)
        val dose = server.takeRequest()
        assertEquals("/v1/patients/demo-patient/doses", dose.path)
        assertTrue(dose.body.readUtf8().contains("\"sleep_poor\""))
    }

    @Test
    fun linkRoutesSendThePatientSecret() = runTest {
        reply(200, """{"link_id":"L1","patient_secret":"S1"}""")
        reply(204)
        reply(204)
        val link = api.approveLink("p1", "123456", MedicalRecord(notes = "hi"))
        assertEquals(ApprovedLink("L1", "S1"), link)
        api.updateLinkRecord(link.linkId, link.patientSecret, MedicalRecord())
        api.revokeLink(link.linkId, link.patientSecret)
        val approve = server.takeRequest()
        assertEquals("/v1/links/approve", approve.path)
        assertTrue(approve.body.readUtf8().contains("\"code\":\"123456\""))
        val put = server.takeRequest()
        assertEquals("PUT", put.method)
        assertEquals("/v1/links/L1/record", put.path)
        assertEquals("S1", put.getHeader("X-Patient-Secret"))
        val del = server.takeRequest()
        assertEquals("DELETE", del.method)
        assertEquals("S1", del.getHeader("X-Patient-Secret"))
    }

    @Test
    fun calmScriptAsksForTheLanguage() = runTest {
        server.enqueue(MockResponse().setResponseCode(200).setBody("mp3"))
        assertEquals("mp3", api.calmScript(Lang.KN).decodeToString())
        assertEquals("/v1/calm/script?lang=kn", server.takeRequest().path)
    }

    @Test
    fun errorsAreMapped() = runTest {
        reply(404)
        reply(503)
        reply(422, "bad")
        assertTrue(runCatching { api.timeline("nobody") }.exceptionOrNull() is ApiException.NotFound)
        assertTrue(runCatching { api.calmScript(Lang.EN) }.exceptionOrNull() is ApiException.VoiceUnavailable)
        val e = runCatching { api.postPhoneTest(SyntheticSignal.window("p1", seconds = 0.1)) }.exceptionOrNull()
        assertTrue(e is ApiException.Http && e.status == 422 && e.body == "bad")
    }

    @Test
    fun unreachableServerIsAnIoErrorNotAnApiError() = runTest {
        server.shutdown()
        val e = runCatching { api.timeline("p1") }.exceptionOrNull()
        assertTrue("got $e", e is java.io.IOException && e !is ApiException)
    }
}
