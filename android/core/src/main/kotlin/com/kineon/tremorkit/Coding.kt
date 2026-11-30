// JSON coding that matches FastAPI. Kotlin twin of ios/TremorKit/Sources/TremorKit/Coding.swift.
// The backend writes datetimes with Python's isoformat(): microseconds ("2026-11-24T10:00:00.123456+00:00"),
// sometimes no fraction, sometimes no offset (treated as UTC).
package com.kineon.tremorkit

import kotlinx.serialization.ExperimentalSerializationApi
import kotlinx.serialization.KSerializer
import kotlinx.serialization.SerializationException
import kotlinx.serialization.builtins.ListSerializer
import kotlinx.serialization.builtins.serializer
import kotlinx.serialization.descriptors.PrimitiveKind
import kotlinx.serialization.descriptors.PrimitiveSerialDescriptor
import kotlinx.serialization.descriptors.SerialDescriptor
import kotlinx.serialization.encoding.Decoder
import kotlinx.serialization.encoding.Encoder
import kotlinx.serialization.json.Json
import java.time.Instant
import java.time.LocalDateTime
import java.time.ZoneOffset
import java.time.format.DateTimeFormatter
import java.time.format.DateTimeParseException
import java.time.temporal.ChronoUnit

object WireDate {
    private val offset = Regex("""[+-]\d{2}:?\d{2}$""")
    private val base = DateTimeFormatter.ofPattern("uuuu-MM-dd'T'HH:mm:ss")
    private val out = DateTimeFormatter.ofPattern("uuuu-MM-dd'T'HH:mm:ss.SSS'Z'").withZone(ZoneOffset.UTC)

    /** Parses ISO-8601 with any number of fractional digits, a `Z` or `±hh:mm` offset, or no offset (UTC). */
    fun parse(s: String): Instant? {
        var body = s
        var offsetSeconds = 0L
        if (body.endsWith("Z") || body.endsWith("z")) {
            body = body.dropLast(1)
        } else {
            val m = offset.find(body)
            if (m != null) {
                val tz = m.value.replace(":", "")
                val sign = if (tz.startsWith("-")) -1 else 1
                val digits = tz.drop(1)
                val h = digits.take(2).toIntOrNull() ?: return null
                val min = digits.takeLast(2).toIntOrNull() ?: return null
                offsetSeconds = sign * (h * 3600L + min * 60L)
                body = body.substring(0, m.range.first)
            }
        }
        var nanos = 0L
        val dot = body.indexOf('.')
        if (dot >= 0) {
            val digits = body.substring(dot + 1)
            if (digits.isEmpty() || !digits.all { it in '0'..'9' }) return null
            nanos = (digits + "000000000").take(9).toLong()
            body = body.substring(0, dot)
        }
        val t = try {
            LocalDateTime.parse(body, base)
        } catch (_: DateTimeParseException) {
            return null
        }
        return t.toInstant(ZoneOffset.UTC).plusNanos(nanos).minusSeconds(offsetSeconds)
    }

    /** UTC with millisecond precision, e.g. "2026-11-24T10:00:00.123Z". */
    fun format(i: Instant): String = out.format(i.truncatedTo(ChronoUnit.MILLIS))
}

object InstantSerializer : KSerializer<Instant> {
    override val descriptor = PrimitiveSerialDescriptor("com.kineon.tremorkit.Instant", PrimitiveKind.STRING)
    override fun serialize(encoder: Encoder, value: Instant) = encoder.encodeString(WireDate.format(value))
    override fun deserialize(decoder: Decoder): Instant {
        val s = decoder.decodeString()
        return WireDate.parse(s) ?: throw SerializationException("not an ISO-8601 datetime: $s")
    }
}

/** A reading as `[x, y, z]`, matching the schema's 3-tuple. */
object Vec3Serializer : KSerializer<Vec3> {
    private val list = ListSerializer(Double.serializer())

    @OptIn(ExperimentalSerializationApi::class)
    override val descriptor: SerialDescriptor = SerialDescriptor("com.kineon.tremorkit.Vec3", list.descriptor)

    override fun serialize(encoder: Encoder, value: Vec3) =
        encoder.encodeSerializableValue(list, listOf(value.x, value.y, value.z))

    override fun deserialize(decoder: Decoder): Vec3 {
        val v = decoder.decodeSerializableValue(list)
        if (v.size != 3) throw SerializationException("expected [x, y, z], got ${v.size} values")
        return Vec3(v[0], v[1], v[2])
    }
}

/** The one JSON configuration for the wire: optional fields are left out when null, unknown keys are ignored. */
@OptIn(ExperimentalSerializationApi::class)
val TremorJson: Json = Json {
    ignoreUnknownKeys = true
    explicitNulls = false
    encodeDefaults = true
}
