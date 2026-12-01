// Sign-in, guardian linking and alert answers against a local fake server (MockWebServer).
package com.kineon.tremorkit

import kotlinx.coroutines.test.runTest
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.jsonPrimitive
import okhttp3.mockwebserver.MockResponse
import okhttp3.mockwebserver.MockWebServer
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Before
import org.junit.Test

class GuardianApiTest {
    private lateinit var server: MockWebServer
    private lateinit var api: ApiClient

    @Before
    fun start() {
        server = MockWebServer().apply { start() }
        api = ApiClient(server.url("/").toString())
    }

    @After
    fun stop() = server.shutdown()

    private fun reply(body: String, code: Int = 200) =
        server.enqueue(MockResponse().setResponseCode(code).setBody(body))

    private val account = """{"id":"g1","email":"ravi@example.com","role":"guardian","patients":["p1"]}"""

    @Test
    fun loginThenLinkUsesTheBearerToken() = runTest {
        reply("""{"token":"tok-1","expires_at":"2026-12-31T00:00:00Z","account":$account}""")
        val s = api.login("ravi@example.com", "correct-horse")
        assertEquals("tok-1", s.token)
        assertEquals(AccountRole.GUARDIAN, s.account.role)
        val login = server.takeRequest()
        assertEquals("/v2/auth/login", login.path)
        assertFalse(login.headers.names().contains("Authorization"))

        reply(account)
        assertEquals(listOf("p1"), api.linkPatient(s.token, "ABCD-EFGH").patients)
        val link = server.takeRequest()
        assertEquals("/v2/guardian/links", link.path)
        assertEquals("Bearer tok-1", link.getHeader("Authorization"))
        assertEquals("ABCD-EFGH", TremorJson.parseToJsonElement(link.body.readUtf8()).jsonObject["code"]!!.jsonPrimitive.content)
    }

    @Test
    fun alertsAndAnswers() = runTest {
        val alert = """{"id":"a1","patient_id":"p1","started_at":"2026-12-01T09:00:00Z","ended_at":"2026-12-01T09:00:20Z",
            "tremor_windows":3,"mean_score":44.1,"threshold":20.0,"status":"open"}"""
        reply("[$alert]")
        val (a) = api.alerts("tok-1", "p1")
        assertEquals(AlertState.OPEN, a.status)
        assertEquals("/v2/patients/p1/alerts", server.takeRequest().path)

        reply(alert.replace("\"open\"", "\"false_positive\"").replace("}", ",\"cause\":\"vehicle\",\"reported_by\":\"guardian\"}"))
        val done = api.answerAlert("tok-1", "a1", AlertVerdict(AlertState.FALSE_POSITIVE, cause = "vehicle", note = "auto ride"))
        assertEquals(AlertState.FALSE_POSITIVE, done.status)
        val req = server.takeRequest()
        assertEquals("/v2/alerts/a1/verdict", req.path)
        val body = TremorJson.parseToJsonElement(req.body.readUtf8()).jsonObject
        assertEquals("false_positive", body["verdict"]!!.jsonPrimitive.content)
        assertEquals("vehicle", body["cause"]!!.jsonPrimitive.content)
    }

    @Test
    fun livePhoneReadingUsesTheGuardianTokenAndAllowsMissingReadings() = runTest {
        reply("null")
        assertNull(api.latestLivePhoneReading("tok-1", "p1"))
        val request = server.takeRequest()
        assertEquals("/v2/patients/p1/live-phone-reading", request.path)
        assertEquals("Bearer tok-1", request.getHeader("Authorization"))

        reply("""{"at":"2026-12-01T09:00:00Z","result":{"status":"ok","tremor_score":22.5}}""")
        val reading = requireNotNull(api.latestLivePhoneReading("tok-1", "p1"))
        assertEquals(ScoreDisplay.Score(22.5, null, null), ScoreDisplay.of(reading.result, Source.PHONE))
    }

    @Test(expected = ApiException.Http::class)
    fun aWrongPasswordIsAnHttpError() = runTest {
        reply("""{"detail":"Wrong email or password"}""", code = 401)
        api.login("ravi@example.com", "nope")
    }
}
