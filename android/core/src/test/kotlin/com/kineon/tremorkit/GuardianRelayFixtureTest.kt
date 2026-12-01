package com.kineon.tremorkit

import java.io.File
import java.util.UUID
import java.util.concurrent.LinkedBlockingQueue
import java.util.concurrent.TimeUnit
import okhttp3.Response
import okhttp3.WebSocket
import okhttp3.WebSocketListener
import okio.ByteString
import okio.ByteString.Companion.toByteString
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertThrows
import org.junit.Assert.assertTrue
import org.junit.Assume.assumeNotNull
import org.junit.Test

class GuardianRelayFixtureTest {
    private val grant = UUID.fromString("11111111-2222-3333-4444-555555555555")
    private val message = UUID.fromString("aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee")

    @Test
    fun measurementMatchesRelayAllowlistAndReceiptLayout() {
        val frame = GuardianRelayFixture.measurement(grant, message)
        assertEquals("0211111111222233334444555555555555aaaaaaaabbbbccccddddeeeeeeeeeeee", frame.substring(0, 33).hex())
        assertEquals("bd04a73c5baef9e0e288b9f444c7637b70f7ad465ca47e771c42d6c1117f3d9f", frame.substring(33).sha256().hex())
        assertEquals(message, GuardianRelayFixture.receivedMeasurement(frame, grant))
        assertEquals("0411111111222233334444555555555555aaaaaaaabbbbccccddddeeeeeeeeeeee",
            GuardianRelayFixture.receipt(grant, message).hex())
    }

    @Test
    fun rejectsWrongGrantTruncationAndTampering() {
        val frame = GuardianRelayFixture.measurement(grant, message)
        val altered = frame.toByteArray().apply { this[lastIndex] = 0 }.toByteString()
        assertNull(GuardianRelayFixture.receivedMeasurement(frame, message))
        assertNull(GuardianRelayFixture.receivedMeasurement(frame.substring(0, 33), grant))
        assertNull(GuardianRelayFixture.receivedMeasurement(altered, grant))
    }

    @Test
    fun relayRequestKeepsCredentialsOnTheConfiguredSecureHost() {
        fun endpoint(url: String) =
            GuardianRelayFixture.Endpoint("patient", url, "token", "device", "credential", grant.toString())
        val configuration = endpoint("https://relay.example.com:8443")
        val request = configuration.request()
        assertEquals("https://relay.example.com:8443/v1/relay", request.url.toString())
        assertEquals("Bearer token", request.header("Authorization"))
        assertEquals("device", request.header("X-Kineon-Device"))
        assertEquals("credential", request.header("X-Kineon-Device-Credential"))
        assertEquals(false, configuration.client().followRedirects)
        assertThrows(IllegalArgumentException::class.java) { endpoint("http://10.42.0.1:8000").request() }
        assertThrows(IllegalArgumentException::class.java) { endpoint("https://user@relay.example.com").request() }
        assertEquals("http://127.0.0.1:8001/v1/relay", endpoint("http://127.0.0.1:8001").request().url.toString())
    }

    @Test
    fun exchangesMeasurementAndReceiptWithFastApi() {
        val directory = System.getenv("KINEON_ANDROID_RELAY_TEST_DIR")
        assumeNotNull(directory)
        fun endpoint(role: String) = TremorJson.decodeFromString<GuardianRelayFixture.Endpoint>(
            File(checkNotNull(directory), "$role-relay.json").readText(),
        )
        val patient = endpoint("patient")
        val guardian = endpoint("guardian")
        assertEquals(patient.grant, guardian.grant)
        Wire(guardian).use { recipient ->
            Wire(patient).use { sender ->
                assertEquals("open", recipient.next())
                assertEquals("open", sender.next())
                val id = UUID.randomUUID()
                assertTrue(sender.socket.send(GuardianRelayFixture.measurement(patient.grant, id)))
                assertTrue((sender.next() as String).contains("\"forwarded\""))
                assertEquals(id, GuardianRelayFixture.receivedMeasurement(recipient.next() as ByteString, guardian.grant))
                assertTrue(recipient.socket.send(GuardianRelayFixture.receipt(guardian.grant, id)))
                assertTrue((recipient.next() as String).contains("\"receipt_recorded\""))
            }
        }
    }

    private class Wire(endpoint: GuardianRelayFixture.Endpoint) : AutoCloseable {
        private val client = endpoint.client()
        private val events = LinkedBlockingQueue<Any>()
        val socket = client.newWebSocket(endpoint.request(), object : WebSocketListener() {
            override fun onOpen(webSocket: WebSocket, response: Response) { events.add("open") }
            override fun onMessage(webSocket: WebSocket, text: String) { events.add(text) }
            override fun onMessage(webSocket: WebSocket, bytes: ByteString) { events.add(bytes) }
            override fun onFailure(webSocket: WebSocket, t: Throwable, response: Response?) { events.add(t) }
        })

        fun next(): Any {
            val event = events.poll(5, TimeUnit.SECONDS)
            assertNotNull("Timed out waiting for the relay", event)
            if (event is Throwable) throw AssertionError("WebSocket failed", event)
            return checkNotNull(event)
        }

        override fun close() {
            socket.cancel()
            client.dispatcher.executorService.shutdown()
            client.connectionPool.evictAll()
        }
    }
}
