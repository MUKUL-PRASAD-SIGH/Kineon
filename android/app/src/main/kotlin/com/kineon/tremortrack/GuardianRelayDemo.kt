package com.kineon.tremortrack

import android.content.SharedPreferences
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import com.kineon.tremorkit.GuardianRelayFixture
import com.kineon.tremorkit.TremorJson
import java.io.File
import java.time.Instant
import java.util.UUID
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import kotlinx.serialization.json.contentOrNull
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.JsonPrimitive
import okhttp3.Response
import okhttp3.WebSocket
import okhttp3.WebSocketListener
import okio.ByteString

/** Debug-only endpoint for the fixed illustrative fixture. The capture path supplies no reading data. */
class GuardianRelayDemo(
    config: File,
    private val prefs: SharedPreferences,
    private val scope: CoroutineScope,
) {
    private val endpoint = if (BuildConfig.DEBUG && config.isFile) runCatching {
        TremorJson.decodeFromString<GuardianRelayFixture.Endpoint>(config.readText()).also {
            require(it.role == "patient" || it.role == "guardian")
            it.grant
            it.request()
        }
    }.getOrNull() else null
    private val client by lazy { endpoint?.let { runCatching { it.client() }.getOrNull() } }
    private var socket: WebSocket? = null
    private var retry: Job? = null
    private var foreground = false
    private var role: String? = null
    private var connected = false
    private var sending: UUID? = null
    private val receiptKey get() = "relayFixtureReceipt:${endpoint?.grantId}"

    var status by mutableStateOf("Disconnected"); private set
    var receivedAt by mutableStateOf(
        prefs.getString(receiptKey, null)?.substringAfter('|')?.let { runCatching { Instant.parse(it) }.getOrNull() },
    ); private set

    fun visibleFor(role: String): Boolean = endpoint?.role == role

    fun setActive(foreground: Boolean, role: String?) {
        if (this.foreground == foreground && this.role == role) return
        this.foreground = foreground
        this.role = role
        retry?.cancel()
        socket?.close(1000, null)
        socket = null
        connected = false
        sending = null
        status = "Disconnected"
        connect()
    }

    fun sendSample() {
        val config = endpoint ?: return
        if (role != "patient" || !connected || sending != null) return
        val id = UUID.randomUUID()
        if (socket?.send(GuardianRelayFixture.measurement(config.grant, id)) == true) sending = id
    }

    private fun connect() {
        val config = endpoint ?: return
        if (!foreground || role != config.role) return
        val transport = client
        if (transport == null) {
            status = "Invalid relay trust configuration"
            return
        }
        status = "Connecting…"
        socket = transport.newWebSocket(config.request(), object : WebSocketListener() {
            override fun onOpen(webSocket: WebSocket, response: Response) {
                scope.launch {
                    if (socket != webSocket) return@launch
                    connected = true
                    status = "Connected"
                }
            }

            override fun onMessage(webSocket: WebSocket, bytes: ByteString) {
                if (config.role != "guardian") return
                val id = GuardianRelayFixture.receivedMeasurement(bytes, config.grant) ?: return
                scope.launch {
                    if (socket != webSocket) return@launch
                    val previousId = prefs.getString(receiptKey, null)?.substringBefore('|')
                    if (previousId != id.toString()) {
                        val now = Instant.now()
                        val stored = withContext(Dispatchers.IO) {
                            prefs.edit().putString(receiptKey, "$id|$now").commit()
                        }
                        if (!stored) {
                            status = "Could not save the sample"
                            return@launch
                        }
                        receivedAt = now
                    }
                    if (socket == webSocket) webSocket.send(GuardianRelayFixture.receipt(config.grant, id))
                }
            }

            override fun onMessage(webSocket: WebSocket, text: String) {
                val result = runCatching { TremorJson.parseToJsonElement(text).jsonObject }.getOrNull() ?: return
                val outcome = (result["status"] as? JsonPrimitive)?.contentOrNull ?: return
                val id = (result["message_id"] as? JsonPrimitive)?.contentOrNull
                scope.launch {
                    if (socket != webSocket) return@launch
                    if (config.role == "guardian" && outcome == "receipt_recorded") {
                        status = "Receipt recorded"
                    } else if (id != null && id == sending?.toString()) {
                        sending = null
                        status = when (outcome) {
                            "forwarded" -> "Sample forwarded"
                            "recipient_unavailable" -> "Guardian is offline"
                            "backpressure" -> "Relay busy. The next window can send a new sample."
                            else -> "Sample delivery failed"
                        }
                    }
                }
            }

            override fun onClosing(webSocket: WebSocket, code: Int, reason: String) {
                webSocket.close(code, null)
            }

            override fun onClosed(webSocket: WebSocket, code: Int, reason: String) {
                disconnected(webSocket, code != 4401 && code != 4403)
            }

            override fun onFailure(webSocket: WebSocket, t: Throwable, response: Response?) {
                disconnected(webSocket, response?.code !in setOf(401, 403))
            }
        })
    }

    private fun disconnected(webSocket: WebSocket, reconnect: Boolean) {
        scope.launch {
            if (socket != webSocket) return@launch
            socket = null
            connected = false
            sending = null
            status = if (reconnect) "Disconnected" else "Relay credentials or grant no longer valid"
            if (reconnect) {
                retry = scope.launch {
                    delay(3_000)
                    connect()
                }
            }
        }
    }
}
