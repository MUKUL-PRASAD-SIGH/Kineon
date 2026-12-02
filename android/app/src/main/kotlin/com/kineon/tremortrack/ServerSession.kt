// Sign-in to the Kineon server (backend /v2/auth), separate from the local demo account used for onboarding.
// A patient signs in to invite guardians; a guardian signs in to link patients and answer tremor alerts.
// While the guardian's alert list is on screen it refreshes every 30 s and shows a local notification for each
// new alert. Push from the server needs a Firebase project (FCM); without one, this in-app check is what works.
package com.kineon.tremortrack

import android.Manifest
import android.app.NotificationChannel
import android.app.NotificationManager
import android.content.Context
import android.content.SharedPreferences
import android.os.SystemClock
import android.content.pm.PackageManager
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.core.app.NotificationCompat
import androidx.core.app.NotificationManagerCompat
import androidx.core.content.ContextCompat
import com.kineon.tremorkit.AccountRole
import com.kineon.tremorkit.AlertState
import com.kineon.tremorkit.AlertVerdict
import com.kineon.tremorkit.ApiClient
import com.kineon.tremorkit.ApiException
import com.kineon.tremorkit.ClinicalReplay
import com.kineon.tremorkit.DailySummary
import com.kineon.tremorkit.DoctorInvite
import com.kineon.tremorkit.DoctorInviteRequest
import com.kineon.tremorkit.DoctorShare
import com.kineon.tremorkit.GuardianEvent
import com.kineon.tremorkit.GuardianLive
import com.kineon.tremorkit.GuardianText
import com.kineon.tremorkit.GuardianWatch
import com.kineon.tremorkit.GuardianInvite
import com.kineon.tremorkit.LivePhoneDay
import com.kineon.tremorkit.LivePhoneReading
import com.kineon.tremorkit.MonitorStatus
import com.kineon.tremorkit.RegisterRequest
import com.kineon.tremorkit.ServerAccount
import com.kineon.tremorkit.TremorAlert
import java.io.IOException
import kotlinx.serialization.json.Json

class ServerSession(private val app: Context, private val prefs: SharedPreferences, private val api: () -> ApiClient?) {
    var token by mutableStateOf(prefs.getString("serverToken", null)); private set
    var account by mutableStateOf<ServerAccount?>(null); private set
    var alerts by mutableStateOf<List<TremorAlert>>(emptyList()); private set
    var status by mutableStateOf<MonitorStatus?>(null); private set
    var daily by mutableStateOf<DailySummary?>(null); private set
    /** A clinical replay into this patient (a real patient's recording): screens must say so while it shows. */
    var replay by mutableStateOf<ClinicalReplay?>(null); private set
    /** Doctors the patient shares with now (the patient's own, or the guardian's chosen patient's). */
    var doctors by mutableStateOf<List<DoctorShare>>(emptyList()); private set
    var liveReading by mutableStateOf<LivePhoneReading?>(null); private set
    var liveTrends by mutableStateOf<List<LivePhoneDay>?>(null); private set
    var liveReadingAccess by mutableStateOf<Boolean?>(null); private set
    var liveReadingError by mutableStateOf(false); private set
    var patientId by mutableStateOf(prefs.getString("guardianPatient", null)); private set
    /** The guardian's live view of the patient's watch (GET /v2/patients/{pid}/live): newest reading, emergency. */
    var live by mutableStateOf<GuardianLive?>(null); private set
    var liveUpdatedAt by mutableStateOf<java.time.Instant?>(null); private set
    var liveUnreachable by mutableStateOf(false); private set
    private var watch: GuardianWatch = prefs.getString("guardianWatch", null)
        ?.let { runCatching { Json.decodeFromString(GuardianWatch.serializer(), it) }.getOrNull() } ?: GuardianWatch()
    var error by mutableStateOf<String?>(null)
    private val notified = (prefs.getStringSet("notifiedAlerts", emptySet()) ?: emptySet()).toMutableSet()
    private var lastTrendCheck: Long? = null

    val signedIn: Boolean get() = token != null

    private fun client(): ApiClient = api() ?: throw IOException("Set the server address in Account first.")

    private fun message(e: Throwable): String = when (e) {
        is ApiException.Http -> Regex("\"detail\"\\s*:\\s*\"([^\"]+)\"").find(e.body)?.groupValues?.get(1)
            ?: "The server answered ${e.status}."
        else -> e.message ?: "Cannot reach the Kineon server."
    }

    private suspend fun <T> attempt(block: suspend () -> T): T? = try {
        block().also { error = null }
    } catch (e: IOException) {
        if (e is ApiException.Http && e.status == 401 && token != null) signOutLocally()
        error = message(e)
        null
    }

    private fun keep(t: String, a: ServerAccount) {
        token = t
        account = a
        prefs.edit().putString("serverToken", t).apply()
        if (patientId == null || patientId !in a.patients) choosePatient(a.patients.firstOrNull())
    }

    suspend fun signIn(email: String, password: String): Boolean =
        attempt { client().login(email.trim(), password) }?.also { keep(it.token, it.account) } != null

    suspend fun register(email: String, password: String, role: AccountRole, patientId: String?): Boolean =
        attempt { client().register(RegisterRequest(email.trim(), password, role, patientId)) }
            ?.also { keep(it.token, it.account) } != null

    suspend fun loadAccount() {
        val t = token ?: return
        attempt { client().me(t) }?.let { keep(t, it) }
    }

    suspend fun signOut() {
        token?.let { t -> runCatching { client().logout(t) } }
        signOutLocally()
    }

    private fun signOutLocally() {
        token = null
        account = null
        alerts = emptyList()
        status = null
        replay = null
        doctors = emptyList()
        daily = null
        live = null
        liveUpdatedAt = null
        clearLiveReading()
        prefs.edit().remove("serverToken").apply()
    }

    fun choosePatient(id: String?) {
        if (patientId != id) { clearLiveReading(); live = null; liveUpdatedAt = null }
        patientId = id
        prefs.edit().putString("guardianPatient", id).apply()
    }

    // Patient side
    suspend fun invite(): GuardianInvite? {
        val t = token ?: return null
        val pid = account?.patientId ?: return null
        return attempt { client().inviteGuardian(t, pid) }
    }

    // Guardian side
    suspend fun link(code: String): Boolean {
        val t = token ?: return false
        val a = attempt { client().linkPatient(t, code.trim()) } ?: return false
        keep(t, a)
        choosePatient(a.patients.lastOrNull())
        return true
    }

    /** Patient: consent to share with a doctor. Returns the one-time code to give them. */
    suspend fun inviteDoctor(accessDays: Int, shareRecord: Boolean): DoctorInvite? {
        val t = token ?: return null
        val pid = account?.patientId ?: return null
        return attempt { client().inviteDoctor(t, pid, DoctorInviteRequest(accessDays, shareRecord)) }
    }

    suspend fun loadDoctors() {
        val t = token ?: return
        val a = account ?: return
        val pid = (if (a.role == AccountRole.PATIENT) a.patientId else patientId) ?: return
        attempt { client().doctors(t, pid) }?.let { doctors = it }
    }

    suspend fun stopSharing(doctorId: String) {
        val t = token ?: return
        val pid = account?.patientId ?: return
        attempt { client().stopSharing(t, pid, doctorId) } ?: return
        loadDoctors()
    }

    /** Daily totals: a patient sees their own days, a guardian the linked patient's. */
    suspend fun loadDaily(days: Int = 14) {
        val t = token ?: return
        val a = account ?: return
        val pid = (if (a.role == AccountRole.PATIENT) a.patientId else patientId) ?: return
        val offset = java.util.TimeZone.getDefault().getOffset(System.currentTimeMillis()) / 60_000
        attempt { client().daily(t, pid, days, offset) }?.let { daily = it }
        loadReplay(pid)
    }

    /** Errors here never hide other cards: an old server without the route just shows no banner. */
    private suspend fun loadReplay(pid: String) {
        val t = token ?: return
        replay = try { client().clinicalReplay(t, pid) } catch (_: IOException) { null }
    }

    suspend fun refreshAlerts() {
        val t = token ?: return
        val pid = patientId ?: return
        alerts = attempt { client().alerts(t, pid) } ?: return
        status = attempt { client().monitorStatus(t, pid) }
        loadReplay(pid)
        loadDoctors()
        for (a in alerts.filter { it.status == AlertState.OPEN && it.id !in notified }) {
            showNotification(a)
            notified += a.id
        }
        prefs.edit().putStringSet("notifiedAlerts", notified.toSet()).apply()
    }

    suspend fun refreshLiveReading() {
        val t = token ?: return
        val pid = patientId ?: return
        try {
            val apiClient = client()
            val reading = apiClient.latestLivePhoneReading(t, pid)
            if (token != t || patientId != pid) return
            val changed = reading != liveReading
            liveReading = reading
            liveReadingAccess = true
            liveReadingError = false
            val now = SystemClock.elapsedRealtime()
            if (changed || lastTrendCheck?.let { now - it >= 60_000 } != false) {
                lastTrendCheck = now
                val trends = try {
                    apiClient.livePhoneTrends(t, pid)
                } catch (_: ApiException.NotFound) {
                    null
                }
                if (token == t && patientId == pid) liveTrends = trends
            }
        } catch (e: IOException) {
            if (token != t || patientId != pid) return
            when {
                e is ApiException.Http && e.status == 401 -> signOutLocally()
                e is ApiException.NotFound || (e is ApiException.Http && e.status == 403) -> {
                    clearLiveReading()
                    liveReadingAccess = false
                }
                else -> liveReadingError = true
            }
        }
    }

    private fun clearLiveReading() {
        liveReading = null
        liveTrends = null
        lastTrendCheck = null
        liveReadingAccess = null
        liveReadingError = false
    }

    suspend fun illustrativeLiveTrends(pid: String): List<LivePhoneDay> {
        val t = token ?: return emptyList()
        val trends = client().livePhoneTrends(t, pid, illustrative = true)
        return if (token == t) trends else emptyList()
    }

    /**
     * One poll of the patient's live state (every 5 s while the guardian home is on screen). Each new emergency, and
     * its "all clear", raises one notification, remembered across restarts. [patientName] is the guardian's name for
     * the patient, used in the text.
     */
    suspend fun refreshLive(patientName: String) {
        val t = token ?: return
        val pid = patientId ?: return
        try {
            val l = client().guardianLive(t, pid)
            if (token != t || patientId != pid) return
            live = l
            liveUpdatedAt = java.time.Instant.now()
            liveUnreachable = false
            val (events, next) = watch.events(l)
            if (next != watch) {
                watch = next
                prefs.edit().putString("guardianWatch", Json.encodeToString(GuardianWatch.serializer(), next)).apply()
            }
            events.forEach { showEmergencyNotification(it, patientName) }
        } catch (e: IOException) {
            if (e is ApiException.Http && e.status == 401) signOutLocally() else liveUnreachable = true
        }
    }

    /** The guardian checked on the patient: "confirmed" (it was tremor) or "false_alarm". */
    suspend fun answerEmergency(emergencyId: String, verdict: String, note: String?, patientName: String): Boolean {
        val t = token ?: return false
        attempt { client().answerEmergency(t, emergencyId, verdict, note?.takeIf { it.isNotBlank() }) } ?: return false
        refreshLive(patientName)
        return true
    }

    private fun showEmergencyNotification(event: GuardianEvent, patientName: String) {
        if (android.os.Build.VERSION.SDK_INT >= 33 &&
            ContextCompat.checkSelfPermission(app, Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED
        ) return
        val nm = app.getSystemService(NotificationManager::class.java)
        if (nm.getNotificationChannel(EMERGENCY_CHANNEL) == null) {
            nm.createNotificationChannel(NotificationChannel(EMERGENCY_CHANNEL, "Tremor emergencies", NotificationManager.IMPORTANCE_HIGH))
        }
        val (title, body) = GuardianText.notification(event, patientName)
        val id = when (event) { is GuardianEvent.EmergencyStarted -> event.emergency.id; is GuardianEvent.AllClear -> event.emergency.id }
        val n = NotificationCompat.Builder(app, EMERGENCY_CHANNEL)
            .setSmallIcon(android.R.drawable.stat_notify_error)
            .setContentTitle(title)
            .setContentText(body)
            .setStyle(NotificationCompat.BigTextStyle().bigText(body))
            .setPriority(NotificationCompat.PRIORITY_HIGH)
            .setAutoCancel(true)
            .build()
        runCatching { NotificationManagerCompat.from(app).notify(("emergency-" + id).hashCode(), n) }
    }

    suspend fun answer(alertId: String, verdict: AlertVerdict): Boolean {
        val t = token ?: return false
        attempt { client().answerAlert(t, alertId, verdict) } ?: return false
        refreshAlerts()
        return true
    }

    private fun showNotification(a: TremorAlert) {
        if (android.os.Build.VERSION.SDK_INT >= 33 &&
            ContextCompat.checkSelfPermission(app, Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED
        ) return
        val nm = app.getSystemService(NotificationManager::class.java)
        if (nm.getNotificationChannel(CHANNEL) == null) {  // minSdk is 26, so channels always exist
            nm.createNotificationChannel(NotificationChannel(CHANNEL, "Tremor alerts", NotificationManager.IMPORTANCE_HIGH))
        }
        val n = NotificationCompat.Builder(app, CHANNEL)
            .setSmallIcon(android.R.drawable.stat_notify_more)
            .setContentTitle("Kineon alert")
            .setContentText("Tremor-like movement has lasted a while. Open Kineon to answer.")
            .setPriority(NotificationCompat.PRIORITY_HIGH)
            .setAutoCancel(true)
            .build()
        runCatching { NotificationManagerCompat.from(app).notify(a.id.hashCode(), n) }
    }

    companion object {
        private const val CHANNEL = "tremor-alerts"
        private const val EMERGENCY_CHANNEL = "tremor-emergencies"
    }
}
