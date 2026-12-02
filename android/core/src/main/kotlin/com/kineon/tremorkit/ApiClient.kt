// Client for the backend routes the app uses. Twin of APIClient.swift, on OkHttp.
// The patient API is intended for a trusted network.
package com.kineon.tremorkit

import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import kotlinx.serialization.KSerializer
import kotlinx.serialization.builtins.ListSerializer
import kotlinx.serialization.builtins.nullable
import okhttp3.HttpUrl
import okhttp3.HttpUrl.Companion.toHttpUrl
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody.Companion.toRequestBody
import java.io.IOException
import java.util.concurrent.TimeUnit

/** The server answered, but not with success. Network failures are plain IOExceptions. */
sealed class ApiException(message: String) : IOException(message) {
    /** The calm voice is not configured (HTTP 503). Fall back to haptic breathing alone. */
    class VoiceUnavailable : ApiException("The calm voice is not available.")
    class NotFound : ApiException("Not found.")
    class Http(val status: Int, val body: String) : ApiException("The server answered $status.")
}

class ApiClient(
    val baseUrl: String,
    private val patientDeviceKey: String? = null,
    private val http: OkHttpClient = shared,
) {
    companion object {
        private val json = "application/json".toMediaType()
        private val shared: OkHttpClient by lazy {
            OkHttpClient.Builder()
                .connectTimeout(15, TimeUnit.SECONDS)
                .readTimeout(15, TimeUnit.SECONDS)
                .writeTimeout(15, TimeUnit.SECONDS)
                .build()
        }
    }

    private val base: HttpUrl = baseUrl.trim().toHttpUrl()

    // Scoring

    /** Passive watch window, or a 10-second window from a live phone recording. */
    suspend fun postWindow(w: MotionWindow, uploadId: String? = null): ScoreResult =
        send("POST", url("v1", "windows"), MotionWindow.serializer(), w, ScoreResult.serializer(),
            headers = listOfNotNull(uploadId?.let { "X-Watch-Upload-Id" to it }))

    /** The 30-second phone test. Same scorer as `postWindow`. */
    suspend fun postPhoneTest(w: MotionWindow): ScoreResult =
        send("POST", url("v1", "phone-test"), MotionWindow.serializer(), w, ScoreResult.serializer())

    // Patient data

    suspend fun postDose(patientId: String, d: DoseEvent) {
        send<DoseEvent, Unit>("POST", url("v1", "patients", patientId, "doses"), DoseEvent.serializer(), d, null)
    }

    suspend fun timeline(patientId: String): Timeline =
        get(url("v1", "patients", patientId, "timeline"), Timeline.serializer())

    suspend fun baseline(patientId: String): Baseline =
        get(url("v1", "patients", patientId, "baseline"), Baseline.serializer())

    // Consent

    suspend fun giveConsent(patientId: String): Consent =
        send("POST", url("v1", "patients", patientId, "consent"), null, null, Consent.serializer())

    suspend fun withdrawConsent(patientId: String, consentId: String) {
        send<Unit, Unit>("DELETE", url("v1", "patients", patientId, "consent", consentId), null, null, null)
    }

    // Live sharing with a doctor

    suspend fun approveLink(patientId: String, code: String, record: MedicalRecord?): ApprovedLink =
        send("POST", url("v1", "links", "approve"), LinkApprove.serializer(), LinkApprove(patientId, code, record),
            ApprovedLink.serializer())

    suspend fun updateLinkRecord(linkId: String, patientSecret: String, record: MedicalRecord) {
        send<MedicalRecord, Unit>("PUT", url("v1", "links", linkId, "record"), MedicalRecord.serializer(), record, null,
            headers = listOf("X-Patient-Secret" to patientSecret))
    }

    suspend fun revokeLink(linkId: String, patientSecret: String) {
        send<Unit, Unit>("DELETE", url("v1", "links", linkId), null, null, null,
            headers = listOf("X-Patient-Secret" to patientSecret))
    }

    // Calm Mode

    suspend fun evaluateCalm(patientId: String, r: CalmEvaluateRequest): CalmDecision =
        send("POST", url("v1", "patients", patientId, "calm", "evaluate"), CalmEvaluateRequest.serializer(), r,
            CalmDecision.serializer())

    suspend fun postCalmOutcome(patientId: String, o: CalmOutcome) {
        send<CalmOutcome, Unit>("POST", url("v1", "patients", patientId, "calm", "outcome"), CalmOutcome.serializer(), o, null)
    }

    /** MP3 audio of the breathing guide. Throws VoiceUnavailable when the server has no voice key. */
    suspend fun calmScript(lang: Lang): ByteArray {
        val u = url("v1", "calm", "script").newBuilder().addQueryParameter("lang", lang.wire).build()
        return perform(Request.Builder().url(u).get().build())
    }

    // Sign-in, guardians and alerts (/v2). `token` is the bearer token from register or login.

    suspend fun register(r: RegisterRequest): AuthSession =
        send("POST", url("v2", "auth", "register"), RegisterRequest.serializer(), r, AuthSession.serializer())

    suspend fun login(email: String, password: String): AuthSession =
        send("POST", url("v2", "auth", "login"), LoginRequest.serializer(), LoginRequest(email, password),
            AuthSession.serializer())

    suspend fun me(token: String): ServerAccount =
        send<Unit, ServerAccount>("GET", url("v2", "auth", "me"), null, null, ServerAccount.serializer(), bearer(token))

    suspend fun logout(token: String) {
        send<Unit, Unit>("POST", url("v2", "auth", "logout"), null, null, null, bearer(token))
    }

    /** The patient creates a one-time code (24 h) for a guardian. */
    suspend fun inviteGuardian(token: String, patientId: String): GuardianInvite =
        send<Unit, GuardianInvite>("POST", url("v2", "patients", patientId, "guardian-invites"), null, null,
            GuardianInvite.serializer(), bearer(token))

    /** The guardian enters the patient's code. Returns the guardian's account with the linked patients. */
    suspend fun linkPatient(token: String, code: String): ServerAccount =
        send("POST", url("v2", "guardian", "links"), GuardianLinkRequest.serializer(), GuardianLinkRequest(code),
            ServerAccount.serializer(), bearer(token))

    /** The patient's consent to share with a doctor: a one-time code (24 h); access lasts the days chosen. */
    suspend fun inviteDoctor(token: String, patientId: String, r: DoctorInviteRequest): DoctorInvite =
        send("POST", url("v2", "patients", patientId, "doctor-invites"), DoctorInviteRequest.serializer(), r,
            DoctorInvite.serializer(), bearer(token))

    /** Doctors who can see the patient's data now (the patient and their guardians may ask). */
    suspend fun doctors(token: String, patientId: String): List<DoctorShare> =
        send<Unit, List<DoctorShare>>("GET", url("v2", "patients", patientId, "doctors"), null, null,
            ListSerializer(DoctorShare.serializer()), bearer(token))

    suspend fun stopSharing(token: String, patientId: String, doctorId: String) {
        send<Unit, Unit>("DELETE", url("v2", "patients", patientId, "doctors", doctorId), null, null, null, bearer(token))
    }

    suspend fun alerts(token: String, patientId: String): List<TremorAlert> =
        send<Unit, List<TremorAlert>>("GET", url("v2", "patients", patientId, "alerts"), null, null,
            ListSerializer(TremorAlert.serializer()), bearer(token))

    suspend fun monitorStatus(token: String, patientId: String): MonitorStatus =
        send<Unit, MonitorStatus>("GET", url("v2", "patients", patientId, "status"), null, null,
            MonitorStatus.serializer(), bearer(token))

    /** Daily totals for the last [days] days, newest first; [tzOffsetMinutes] makes the days local. */
    suspend fun daily(token: String, patientId: String, days: Int = 14, tzOffsetMinutes: Int = 0): DailySummary {
        val u = url("v2", "patients", patientId, "daily").newBuilder()
            .addQueryParameter("days", days.toString())
            .addQueryParameter("tz_offset_minutes", tzOffsetMinutes.toString()).build()
        return send<Unit, DailySummary>("GET", u, null, null, DailySummary.serializer(), bearer(token))
    }

    /** The clinical replay playing into this patient, or null when there is none (404). */
    suspend fun clinicalReplay(token: String, patientId: String): ClinicalReplay? = try {
        send<Unit, ClinicalReplay>("GET", url("v2", "patients", patientId, "clinical-replay"), null, null,
            ClinicalReplay.serializer(), bearer(token))
    } catch (_: ApiException.NotFound) {
        null
    }

    suspend fun latestLivePhoneReading(token: String, patientId: String): LivePhoneReading? =
        send<Unit, LivePhoneReading?>("GET", url("v2", "patients", patientId, "live-phone-reading"), null, null,
            LivePhoneReading.serializer().nullable, bearer(token))

    suspend fun livePhoneTrends(token: String, patientId: String, illustrative: Boolean = false): List<LivePhoneDay> {
        val endpoint = if (illustrative) url("v2", "patients", patientId, "illustrative-live-phone-trends")
            else url("v2", "patients", patientId, "live-phone-trends").newBuilder().addQueryParameter("months", "true").build()
        return send<Unit, List<LivePhoneDay>>("GET", endpoint, null, null,
            ListSerializer(LivePhoneDay.serializer()), bearer(token))
    }

    suspend fun answerAlert(token: String, alertId: String, v: AlertVerdict): TremorAlert =
        send("POST", url("v2", "alerts", alertId, "verdict"), AlertVerdict.serializer(), v, TremorAlert.serializer(),
            bearer(token))

    // Guardian live view and emergencies (docs/guardian-app.md)

    /** The guardian's one poll: newest watch reading (real or simulated), quiet / watching / emergency. */
    suspend fun guardianLive(token: String, patientId: String): GuardianLive =
        send<Unit, GuardianLive>("GET", url("v2", "patients", patientId, "live"), null, null,
            GuardianLive.serializer(), bearer(token))

    /** Past emergencies, newest first. */
    suspend fun emergencies(token: String, patientId: String): List<Emergency> =
        send<Unit, List<Emergency>>("GET", url("v2", "patients", patientId, "emergencies"), null, null,
            ListSerializer(Emergency.serializer()), bearer(token))

    /** The guardian checked on the patient: [verdict] is "confirmed" or "false_alarm". */
    suspend fun answerEmergency(token: String, emergencyId: String, verdict: String, note: String? = null): Emergency =
        send("POST", url("v2", "emergencies", emergencyId, "answer"), EmergencyAnswer.serializer(),
            EmergencyAnswer(verdict, note), Emergency.serializer(), bearer(token))

    /** Register this phone for alert pushes (an FCM registration token). */
    suspend fun registerPushToken(token: String, fcmToken: String) {
        send<PushTokenRequest, Unit>("POST", url("v2", "auth", "me", "push-tokens"), PushTokenRequest.serializer(),
            PushTokenRequest("fcm", fcmToken), null, bearer(token))
    }

    private fun bearer(token: String) = listOf("Authorization" to "Bearer $token")

    // Plumbing

    private fun url(vararg segments: String): HttpUrl {
        val b = base.newBuilder()
        for (s in segments) b.addPathSegment(s)
        return b.build()
    }

    private suspend fun <R> get(u: HttpUrl, out: KSerializer<R>): R =
        send<Unit, R>("GET", u, null, null, out)

    @Suppress("UNCHECKED_CAST")
    private suspend fun <B, R> send(
        method: String, u: HttpUrl, inSer: KSerializer<B>?, body: B?, out: KSerializer<R>?,
        headers: List<Pair<String, String>> = emptyList(),
    ): R {
        val rb = if (inSer != null && body != null) TremorJson.encodeToString(inSer, body).toRequestBody(json)
        else if (method == "POST" || method == "PUT") ByteArray(0).toRequestBody(null) else null
        val req = Request.Builder().url(u).method(method, rb)
        patientDeviceKey?.let { req.header("X-Patient-Device-Key", it) }
        for ((k, v) in headers) req.header(k, v)
        val bytes = perform(req.build())
        return if (out == null) Unit as R else TremorJson.decodeFromString(out, bytes.decodeToString())
    }

    private suspend fun perform(req: Request): ByteArray = withContext(Dispatchers.IO) {
        http.newCall(req).execute().use { resp ->
            val bytes = resp.body?.bytes() ?: ByteArray(0)
            when (resp.code) {
                in 200..299 -> bytes
                404 -> throw ApiException.NotFound()
                503 -> throw ApiException.VoiceUnavailable()
                else -> throw ApiException.Http(resp.code, bytes.decodeToString())
            }
        }
    }
}
