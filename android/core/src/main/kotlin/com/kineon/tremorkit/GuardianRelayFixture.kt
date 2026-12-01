package com.kineon.tremorkit

import java.nio.ByteBuffer
import java.security.KeyStore
import java.security.cert.CertificateFactory
import java.util.UUID
import java.util.concurrent.TimeUnit
import javax.net.ssl.SSLContext
import javax.net.ssl.TrustManagerFactory
import javax.net.ssl.X509TrustManager
import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable
import okhttp3.HttpUrl.Companion.toHttpUrl
import okhttp3.OkHttpClient
import okhttp3.Request
import okio.Buffer
import okio.ByteString
import okio.ByteString.Companion.toByteString

/** Wire adapter for the control plane's allowlisted illustrative measurement. */
object GuardianRelayFixture {
    private const val MEASUREMENT: Byte = 2
    private const val RECEIPT: Byte = 4
    private const val HEADER_SIZE = 33
    private val envelope = (
        "gAAAAAAAAAAAz-G48JFYo1B93EfPm5c9pMCYo7s-gnNKXDj9HC3mQHe2tITpgKagZemx8UK3FLhkqdPCUxuySQCjVQ6o2T7vztyT92rbIRO90IhxtbitApCv2kkZvyuOCdMzQGQzk8xm"
    ).encodeToByteArray().toByteString()

    // This is the public score in the fixed fixture, after exact envelope matching.
    const val SAMPLE_SCORE = 1.25

    @Serializable
    class Endpoint(
        val role: String,
        val url: String,
        val token: String,
        @SerialName("device_id") val deviceId: String,
        val credential: String,
        @SerialName("grant_id") val grantId: String,
        @SerialName("ca_certificate") val caCertificate: String? = null,
    ) {
        val grant: UUID get() = UUID.fromString(grantId)

        fun request(): Request {
            val base = url.toHttpUrl()
            require(base.isHttps || base.host in setOf("127.0.0.1", "::1")) {
                "The relay requires HTTPS outside loopback."
            }
            require(base.username.isEmpty() && base.password.isEmpty())
            val relay = base.newBuilder().encodedPath("/v1/relay").query(null).fragment(null).build()
            return Request.Builder().url(relay)
                .header("Authorization", "Bearer $token")
                .header("X-Kineon-Device", deviceId)
                .header("X-Kineon-Device-Credential", credential)
                .build()
        }

        fun client(): OkHttpClient {
            val builder = OkHttpClient.Builder().followRedirects(false).pingInterval(20, TimeUnit.SECONDS)
            caCertificate?.let { pem ->
                val cert = CertificateFactory.getInstance("X.509").generateCertificate(pem.byteInputStream())
                val trustStore = KeyStore.getInstance(KeyStore.getDefaultType()).apply {
                    load(null)
                    setCertificateEntry("relay-demo", cert)
                }
                val manager = TrustManagerFactory.getInstance(TrustManagerFactory.getDefaultAlgorithm()).run {
                    init(trustStore)
                    trustManagers.filterIsInstance<X509TrustManager>().single()
                }
                val tls = SSLContext.getInstance("TLS").apply { init(null, arrayOf(manager), null) }
                builder.sslSocketFactory(tls.socketFactory, manager)
            }
            return builder.build()
        }
    }

    fun measurement(grant: UUID, message: UUID): ByteString =
        Buffer().write(header(MEASUREMENT, grant, message)).write(envelope).readByteString()

    fun receipt(grant: UUID, message: UUID): ByteString = header(RECEIPT, grant, message)

    fun receivedMeasurement(data: ByteString, grant: UUID): UUID? {
        if (data.size != HEADER_SIZE + envelope.size || data[0] != MEASUREMENT ||
            !data.rangeEquals(HEADER_SIZE, envelope, 0, envelope.size)
        ) return null
        val header = data.substring(1, HEADER_SIZE).asByteBuffer()
        if (UUID(header.long, header.long) != grant) return null
        return UUID(header.long, header.long)
    }

    private fun header(kind: Byte, grant: UUID, message: UUID): ByteString =
        ByteBuffer.allocate(HEADER_SIZE)
            .put(kind)
            .putLong(grant.mostSignificantBits).putLong(grant.leastSignificantBits)
            .putLong(message.mostSignificantBits).putLong(message.leastSignificantBits)
            .array().toByteString()
}
