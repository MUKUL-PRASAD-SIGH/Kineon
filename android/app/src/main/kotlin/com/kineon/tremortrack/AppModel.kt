// The app's state: setup, the latest reading, the patient's usual level, and the upload queue. Twin of AppModel.swift.
// There is no watch on Android yet (Wear OS is planned), so readings come from the phone test and live recording only.
// Scored readings are kept in an on-phone history per server and patient, so history shows offline.
package com.kineon.tremortrack

import android.content.Context
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import com.kineon.tremorkit.ApiClient
import com.kineon.tremorkit.ApiException
import com.kineon.tremorkit.ApprovedLink
import com.kineon.tremorkit.Baseline
import com.kineon.tremorkit.DoseEvent
import com.kineon.tremorkit.InstantSerializer
import com.kineon.tremorkit.MotionWindow
import com.kineon.tremorkit.Outbox
import com.kineon.tremorkit.ScoreResult
import com.kineon.tremorkit.ScoreStatus
import com.kineon.tremorkit.SetupInput
import com.kineon.tremorkit.Source
import com.kineon.tremorkit.SyntheticSignal
import com.kineon.tremorkit.Timeline
import com.kineon.tremorkit.TimelinePoint
import com.kineon.tremorkit.TremorJson
import com.kineon.tremorkit.SyntheticMotionSource
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Job
import kotlinx.coroutines.async
import kotlinx.coroutines.coroutineScope
import kotlinx.coroutines.delay
import kotlinx.coroutines.isActive
import kotlinx.coroutines.launch
import kotlinx.serialization.Serializable
import kotlinx.serialization.builtins.ListSerializer
import java.io.File
import java.io.IOException
import java.security.MessageDigest
import java.time.Instant
import java.util.UUID

class AppModel(context: Context, private val scope: CoroutineScope) {
    private val app = context.applicationContext
    private val prefs = app.getSharedPreferences("kineon", Context.MODE_PRIVATE)
    private val files: File = app.filesDir
    private val outboxFile = File(files, "outbox.json")
    private val approvalsFile = File(files, "doctor-approvals.json")
    private val medicalFile = File(files, "medical.json")

    // Setup (persisted)

    var serverText by mutableStateOf(prefs.getString("serverURL", null) ?: "http://192.168.1.10:8000"); private set
    var patientIdText by mutableStateOf(prefs.getString("patientId", null) ?: ""); private set
    /** "system" (follow the phone, the default), "light" or "dark". */
    var themeMode by mutableStateOf(prefs.getString("themeMode", null) ?: "system"); private set
    fun updateThemeMode(v: String) { themeMode = v; prefs.edit().putString("themeMode", v).apply() }
    var isSetUp by mutableStateOf(prefs.getBoolean("setupDone", false)); private set
    /** The signed-in person. Demo sign-in: kept on this phone only, nothing is verified. */
    var account by mutableStateOf(prefs.getString("account", null)?.let {
        runCatching { TremorJson.decodeFromString(Account.serializer(), it) }.getOrNull()
    }); private set
    /** A guardian (carer) signed in on this phone instead of a patient. Same demo sign-in, kept separately. */
    var guardianAccount by mutableStateOf(prefs.getString("guardianAccount", null)?.let {
        runCatching { TremorJson.decodeFromString(Account.serializer(), it) }.getOrNull()
    }); private set
    /** Who the guardian looks after. Null until the guardian's setup is done. */
    var guardianProfile by mutableStateOf(prefs.getString("guardianProfile", null)?.let {
        runCatching { TremorJson.decodeFromString(GuardianProfile.serializer(), it) }.getOrNull()
    }); private set
    /** Which signed-in role the app opens on: "patient" or "guardian". Both can stay signed in on one phone. */
    var activeRole by mutableStateOf(prefs.getString("activeRole", null)); private set
    /** The role whose sign-in screen is open (the landing page, or "Switch to ..."). Not saved. */
    var pickedRole by mutableStateOf<String?>(null)
    private fun setActive(role: String?) {
        activeRole = role
        prefs.edit().putString("activeRole", role).apply()
        guardianRelayDemo.setActive(appInForeground, role)
    }

    /** Switches to a role that is already signed in, or opens its sign-in screen. */
    fun switchRole(role: String) {
        val signedIn = if (role == "patient") account != null else guardianAccount != null
        if (signedIn) { pickedRole = null; setActive(role) } else pickedRole = role
    }

    /** The code a guardian types to add this patient, made once per patient account on this phone. */
    var patientCode by mutableStateOf<String?>(null); private set
    /** The original medical details remain on this phone. */
    var medical by mutableStateOf(MedicalInfo.load(medicalFile)); private set
    private var approvals by mutableStateOf(loadApprovals())
    init { syncPatientRef() }

    var lastDoseLabel: String
        get() = prefs.getString("lastDoseLabel", null) ?: "Levodopa"
        set(v) = prefs.edit().putString("lastDoseLabel", v).apply()

    val server: String? get() = SetupInput.serverUrl(serverText)
    val patientProblem: String? get() = SetupInput.patientIdProblem(patientIdText)
    val patientId: String? get() = if (patientProblem == null) SetupInput.patientId(patientIdText) else null
    val onDeviceDemo = BuildConfig.ON_DEVICE_DEMO
    val api: ApiClient? get() =
        if (onDeviceDemo) null else server?.let { runCatching { ApiClient(it, patientDeviceKey) }.getOrNull() }

    /** Sign-in to the Kineon server for guardian invites and tremor alerts (ServerSession.kt). */
    val serverSession = ServerSession(app, prefs) { api }
    val guardianRelayDemo = GuardianRelayDemo(File(files, "guardian-relay-demo.json"), prefs, scope)
    var appInForeground by mutableStateOf(false); private set

    // Live state

    var latest by mutableStateOf<ScoreResult?>(null); private set
    var latestAt by mutableStateOf<Instant?>(null); private set
    var latestSource by mutableStateOf<Source?>(null); private set
    var baseline by mutableStateOf<Baseline?>(null); private set
    var timeline by mutableStateOf<Timeline?>(null); private set
    /** Null until the first request; then whether the last request reached the server. */
    var serverReachable by mutableStateOf<Boolean?>(null); private set
    var historyStorageFailed by mutableStateOf(false); private set
    private val outbox = Outbox.load(outboxFile)
    private var outboxCount by mutableIntStateOf(outbox.count)

    val simulated: Boolean = !PhoneMotionSource.isAvailable(app)

    /** Live accelerometer recording on the Tremor tab. */
    val live = LiveTremor(
        source = { if (simulated) LiveSyntheticSource() else PhoneMotionSource(app) },
        simulated = simulated, scope = scope,
        onCompletedWindow = guardianRelayDemo::sendSample,
    )

    /** The 30-second test's motion source. */
    fun testSource() = if (simulated) SyntheticMotionSource() else PhoneMotionSource(app)

    private val patientDeviceKey: String = prefs.getString("patientDeviceKey", null) ?: run {
        val key = UUID.randomUUID().toString() + UUID.randomUUID().toString()
        prefs.edit().putString("patientDeviceKey", key).apply()
        key
    }
    private var draining = false
    private var foreground: Job? = null

    init {
        loadReadingHistory()
        live.onWindow = { w -> ingestLive(w) }
    }

    val usual: Double? get() = baseline?.medianScore
    val pendingUploads: Int get() = outboxCount

    fun updateServerText(v: String) {
        if (v == serverText) return
        serverText = v
        prefs.edit().putString("serverURL", v).apply()
        loadReadingHistory()
    }

    fun updatePatientIdText(v: String) {
        if (v == patientIdText) return
        patientIdText = v
        prefs.edit().putString("patientId", v).apply()
        syncPatientRef()
        loadReadingHistory()
    }

    // App open: refresh, then retry queued readings every 30 seconds, as the iPhone app does.

    fun onForeground() {
        appInForeground = true
        guardianRelayDemo.setActive(true, activeRole)
        foreground?.cancel()
        foreground = scope.launch {
            if (!isSetUp || account == null) return@launch
            refresh()
            while (isActive && isSetUp && account != null) {
                delay(30_000)
                if (isSetUp && account != null) sendPending()
            }
        }
    }

    fun onBackground() {
        appInForeground = false
        guardianRelayDemo.setActive(false, activeRole)
        foreground?.cancel()
        foreground = null
    }

    // Setup

    data class ConnectionCheck(val ok: Boolean, val message: String)

    /** Scores one simulated window under a throwaway ID. Proves the network path and the contract end to end. */
    suspend fun testConnection(): ConnectionCheck {
        val api = api ?: return ConnectionCheck(false, "Enter the full address, starting with http://")
        val window = SyntheticSignal.window("setup-check", source = Source.PHONE, tremorHz = 6.0, tremorAmp = 0.1)
        return try {
            api.postPhoneTest(window)
            serverReachable = true
            ConnectionCheck(true, "Connected to the server.")
        } catch (e: CancellationException) {
            throw e
        } catch (e: Exception) {
            serverReachable = false
            ConnectionCheck(false, "Could not reach the server: ${e.message ?: e.javaClass.simpleName}")
        }
    }

    suspend fun finishSetup() {
        isSetUp = true
        prefs.edit().putBoolean("setupDone", true).apply()
        refresh()
        onForeground()
    }

    fun resetSetup() {
        isSetUp = false
        prefs.edit().putBoolean("setupDone", false).apply()
        latest = null; latestAt = null; latestSource = null; baseline = null; timeline = null
    }

    // Account

    fun signIn(a: Account) {
        remember("patient", a)
        account = a
        setActive("patient")
        prefs.edit().putString("account", TremorJson.encodeToString(Account.serializer(), a)).apply()
        if (patientIdText.isEmpty()) updatePatientIdText(a.suggestedPatientId)
        syncPatientRef()
    }

    // Accounts made on this phone, kept after log out so "Log in" can find them again. Demo only: no password,
    // and nothing leaves the phone.
    @Serializable
    private data class Registered(val role: String, val account: Account)

    private fun registry(): List<Registered> = runCatching {
        TremorJson.decodeFromString(ListSerializer(Registered.serializer()), prefs.getString("registry", null) ?: "[]")
    }.getOrDefault(emptyList())

    private fun remember(role: String, a: Account) {
        val rest = registry().filterNot { it.role == role && it.account.key == a.key }
        prefs.edit().putString("registry", TremorJson.encodeToString(ListSerializer(Registered.serializer()), rest + Registered(role, a))).apply()
    }

    /** The account made on this phone with this email or phone number, for "patient" or "guardian". */
    fun findAccount(role: String, contact: String): Account? {
        val k = Account.key(contact)
        return registry().firstOrNull { it.role == role && it.account.key == k }?.account
    }

    fun signInGuardian(a: Account) {
        remember("guardian", a)
        guardianAccount = a
        setActive("guardian")
        prefs.edit().putString("guardianAccount", TremorJson.encodeToString(Account.serializer(), a)).apply()
    }

    // Adding a patient by code, all on this phone. Demo only: the code is not a secret and no server is involved.
    @Serializable
    data class PatientRef(val code: String, val key: String, val name: String, val patientId: String)

    private fun patientRefs(): List<PatientRef> = runCatching {
        TremorJson.decodeFromString(ListSerializer(PatientRef.serializer()), prefs.getString("patientRefs", null) ?: "[]")
    }.getOrDefault(emptyList())

    /** Keeps this patient's code, name and patient ID current so a guardian who added them sees changes. */
    private fun syncPatientRef() {
        val a = account ?: return
        val refs = patientRefs()
        val code = refs.firstOrNull { it.key == a.key }?.code
            ?: generateSequence { "%06d".format(java.security.SecureRandom().nextInt(1_000_000)) }.first { c -> refs.none { it.code == c } }
        val rest = refs.filter { it.key != a.key }
        prefs.edit().putString("patientRefs",
            TremorJson.encodeToString(ListSerializer(PatientRef.serializer()), rest + PatientRef(code, a.key, a.name, patientId ?: ""))).apply()
        patientCode = code
    }

    /** The patient a guardian added, as the patient last saved their details. */
    fun linkedPatient(): PatientRef? = guardianProfile?.patientCode?.let { c -> patientRefs().firstOrNull { it.code == c } }

    /** Adds the patient with this code to the guardian. False when no patient on this phone has it. */
    fun linkPatient(code: String): Boolean {
        val ref = patientRefs().firstOrNull { it.code == code.trim() } ?: return false
        saveGuardianProfile((guardianProfile ?: GuardianProfile(ref.name)).copy(patientName = ref.name, patientCode = ref.code))
        return true
    }

    fun unlinkPatient() { guardianProfile?.let { saveGuardianProfile(it.copy(patientCode = null)) } }

    fun saveGuardianProfile(p: GuardianProfile) {
        guardianProfile = p
        prefs.edit().putString("guardianProfile", TremorJson.encodeToString(GuardianProfile.serializer(), p)).apply()
    }

    fun signOutGuardian() {
        guardianAccount = null
        guardianProfile = null
        prefs.edit().remove("guardianAccount").remove("guardianProfile").apply()
        setActive(if (account != null) "patient" else null)
    }

    fun rename(name: String) {
        val a = account ?: return
        if (name.isBlank()) return
        signIn(a.copy(name = name))
    }

    fun saveMedical(m: MedicalInfo) {
        val saved = m.copy(updatedAt = Instant.now())
        medical = saved
        saved.save(medicalFile)
    }

    /** Adds a contact, or replaces the one with the same id. */
    fun saveEmergencyContact(c: EmergencyContact) {
        val list = medical.emergencyContacts
        saveMedical(medical.copy(emergencyContacts = if (list.any { it.id == c.id }) list.map { if (it.id == c.id) c else it } else list + c))
    }

    fun removeEmergencyContacts(ids: Set<String>) {
        saveMedical(medical.copy(emergencyContacts = medical.emergencyContacts.filter { it.id !in ids }))
    }

    /** Signs out and clears this phone's setup and medical details. Readings and any clinic sharing stay on the server. */
    fun signOut() {
        live.stop()
        account = null
        prefs.edit().remove("account").apply()
        patientCode = null
        setActive(if (guardianAccount != null) "guardian" else null)
        medical = MedicalInfo()
        medicalFile.delete()
        resetSetup()
        updatePatientIdText("")
        onBackground()
    }

    // Live sharing with a doctor

    @Serializable
    data class DoctorApproval(
        val link: ApprovedLink,
        val server: String,
        val patientId: String,
        @Serializable(with = InstantSerializer::class) val approvedAt: Instant,
        val sharedRecord: Boolean,
    ) {
        val id: String get() = link.linkId
    }

    val doctorApprovals: List<DoctorApproval> get() = approvals.filter { it.patientId == patientId && it.server == server }

    suspend fun approveDoctor(code: String) {
        val api = api ?: throw IOException("Enter the server address first.")
        val pid = patientId ?: throw IOException("Enter a patient ID first.")
        val record = if (medical.isEmpty) null else medical.toRecord()
        val link = api.approveLink(pid, code, record)
        val approval = DoctorApproval(link, api.baseUrl, pid, Instant.now(), record != null)
        try {
            saveApprovals(approvals + approval)
        } catch (e: Exception) {
            runCatching { api.revokeLink(link.linkId, link.patientSecret) }
            throw e
        }
    }

    suspend fun updateDoctorRecord(approval: DoctorApproval) {
        if (doctorApprovals.none { it.id == approval.id }) throw IOException("This approval is not for the current patient.")
        ApiClient(approval.server).updateLinkRecord(approval.id, approval.link.patientSecret, medical.toRecord())
        saveApprovals(approvals.map { if (it.id == approval.id) it.copy(sharedRecord = true) else it })
    }

    suspend fun endDoctorAccess(approval: DoctorApproval) {
        try {
            ApiClient(approval.server).revokeLink(approval.id, approval.link.patientSecret)
        } catch (_: ApiException.NotFound) {
        }
        saveApprovals(approvals.filter { it.id != approval.id })
    }

    private fun loadApprovals(): List<DoctorApproval> = runCatching {
        TremorJson.decodeFromString(ListSerializer(DoctorApproval.serializer()), approvalsFile.readText())
    }.getOrDefault(emptyList())

    private fun saveApprovals(updated: List<DoctorApproval>) {
        val tmp = File(files, approvalsFile.name + ".tmp")
        tmp.writeText(TremorJson.encodeToString(ListSerializer(DoctorApproval.serializer()), updated))
        if (!tmp.renameTo(approvalsFile)) {
            approvalsFile.delete()
            if (!tmp.renameTo(approvalsFile)) throw IOException("Could not save the approval on this phone.")
        }
        approvals = updated
    }

    // Readings

    /**
     * A 10-second window from a live recording: scored like any other, queued if the server is down,
     * and the history reloaded so the live reading appears in it straight away.
     */
    suspend fun ingestLive(w: MotionWindow): Pair<ScoreResult?, Boolean> {
        val window = patientId?.let { w.copy(patientId = it) } ?: w
        if (onDeviceDemo) {
            val score = try {
                scoreLocally(window)
            } catch (e: IOException) {
                ScoreResult(status = ScoreStatus.INSUFFICIENT_DATA, reason = "scorer_unavailable")
            }
            return score to false
        }
        return try {
            val r = post(Outbox.Item.Window(window))
            show(r, window.startedAt, Source.PHONE)
            refreshTimeline()
            r to false
        } catch (e: CancellationException) {
            throw e
        } catch (_: Exception) {
            enqueue(Outbox.Item.Window(window))
            null to true
        }
    }

    suspend fun scorePhoneTest(window: MotionWindow): ScoreResult {
        if (onDeviceDemo) return scoreLocally(window)
        val score = (api ?: throw IOException("Enter the server address first.")).postPhoneTest(window)
        show(score, window.startedAt, Source.PHONE)
        scope.launch { refresh() }
        return score
    }

    private suspend fun scoreLocally(window: MotionWindow): ScoreResult {
        val current = readingScope
        val result = NeuroSense.score(window)
        if (current == null || current.patientId != window.patientId || current != readingScope || account == null) {
            return result
        }
        val history = timeline ?: Timeline(patientId = current.patientId)
        val points = history.points.filterNot { it.at == window.startedAt } + TimelinePoint(window.startedAt, result)
        saveLocalHistory(current, history.copy(points = points.sortedBy { it.at }))
        show(result, window.startedAt, Source.PHONE)
        return result
    }

    private fun saveLocalHistory(current: ReadingScope, history: Timeline) {
        timeline = history
        historyStorageFailed = !current.saveHistory(history)
    }

    /** Posts a dose, or queues it. Returns true if it reached the server now. */
    suspend fun logDose(d: DoseEvent): Boolean {
        val pid = patientId ?: return false
        if (onDeviceDemo) {
            val current = readingScope ?: return false
            val history = timeline ?: Timeline(patientId = pid)
            saveLocalHistory(current, history.copy(doses = (history.doses + d).sortedBy { it.takenAt }))
            return !historyStorageFailed
        }
        return try {
            post(Outbox.Item.Dose(pid, d))
            refreshTimeline()
            true
        } catch (e: CancellationException) {
            throw e
        } catch (_: Exception) {
            enqueue(Outbox.Item.Dose(pid, d))
            false
        }
    }

    suspend fun refresh() {
        if (onDeviceDemo) return
        sendPending()
        refreshTimeline()
    }

    suspend fun sendPending() = drain()

    /** Retries queued readings oldest first. */
    private suspend fun drain() {
        if (draining || outbox.isEmpty || api == null) return
        draining = true
        try {
            val sent = outbox.drain { post(it) }
            outboxCount = outbox.count
            if (sent > 0) outbox.save(outboxFile)
        } finally {
            draining = false
        }
    }

    private suspend fun refreshTimeline() {
        val scope = readingScope ?: return
        val api = ApiClient(scope.server, patientDeviceKey)
        try {
            val (newBaseline, fetched) = coroutineScope {
                val b = async { api.baseline(scope.patientId) }
                val t = async { api.timeline(scope.patientId) }
                b.await() to t.await()
            }
            if (readingScope != scope) return
            val serverPoints = fetched.points.map { it.at }.toSet()
            val cached = timeline?.points.orEmpty().filter { it.at !in serverPoints }
            val history = fetched.copy(points = (fetched.points + cached).sortedBy { it.at })
            baseline = newBaseline
            timeline = history
            historyStorageFailed = !scope.saveHistory(history)
            serverReachable = true
            if (latest == null) {
                history.points.maxByOrNull { it.at }?.let { latest = it.result; latestAt = it.at; latestSource = null }
            }
        } catch (e: CancellationException) {
            throw e
        } catch (_: ApiException.NotFound) {
            if (readingScope == scope) serverReachable = true
        } catch (_: Exception) {
            if (readingScope == scope) serverReachable = false
        }
    }

    private val readingScope: ReadingScope?
        get() {
            val s = if (onDeviceDemo) "neurosense-local" else server ?: return null
            val p = patientId ?: return null
            return ReadingScope(files, s, p)
        }

    private fun loadReadingHistory() {
        latest = null; latestAt = null; latestSource = null; baseline = null
        timeline = readingScope?.loadHistory()
        historyStorageFailed = false
        timeline?.points?.lastOrNull()?.let { latest = it.result; latestAt = it.at }
    }

    private suspend fun post(item: Outbox.Item): ScoreResult? {
        val api = api ?: throw IOException("Enter the server address first.")
        try {
            return when (item) {
                is Outbox.Item.Window -> api.postWindow(item.window).also { serverReachable = true }
                is Outbox.Item.Dose -> { api.postDose(item.patientId, item.dose); serverReachable = true; null }
            }
        } catch (e: ApiException) {
            // The server answered. A rejected item would fail forever, so it is not retried.
            serverReachable = true
            if (e is ApiException.Http && e.status in 400..499) return null
            throw e
        } catch (e: CancellationException) {
            throw e
        } catch (e: Exception) {
            serverReachable = false
            throw e
        }
    }

    private fun enqueue(item: Outbox.Item) {
        outbox.append(item)
        outbox.save(outboxFile)
        outboxCount = outbox.count
    }

    private fun show(r: ScoreResult?, at: Instant, source: Source) {
        // Readings can arrive late and out of order; only a newer reading replaces the one shown.
        if (r == null) return
        val shown = latestAt
        if (shown != null && at.isBefore(shown)) return
        latest = r; latestAt = at; latestSource = source
    }
}

/** Scored history cached on the phone, one folder per server and patient. */
private data class ReadingScope(val root: File, val server: String, val patientId: String) {
    private val directory: File
        get() {
            val digest = MessageDigest.getInstance("SHA-256").digest("$server\n$patientId".toByteArray())
            return File(root, "readings/" + digest.joinToString("") { "%02x".format(it) })
        }
    private val historyFile get() = File(directory, "history.json")

    fun loadHistory(): Timeline? =
        runCatching { TremorJson.decodeFromString(Timeline.serializer(), historyFile.readText()) }.getOrNull()

    fun saveHistory(history: Timeline): Boolean = runCatching {
        directory.mkdirs()
        val tmp = File(directory, "history.json.tmp")
        tmp.writeText(TremorJson.encodeToString(Timeline.serializer(), history))
        if (!tmp.renameTo(historyFile)) { historyFile.delete(); check(tmp.renameTo(historyFile)) }
    }.isSuccess
}

/** A demo account: who is using the app and how they signed in. Not verified by any server. */
@Serializable
data class Account(
    val name: String,
    val contact: String,
    val method: Method,
    @Serializable(with = InstantSerializer::class) val since: Instant = Instant.now(),
) {
    enum class Method(val title: String) { EMAIL("Email"), PHONE("Phone"), APPLE("Apple"), GOOGLE("Google") }

    companion object {
        fun key(contact: String): String = contact.trim().let { if (it.contains("@")) it.lowercase() else it.filter(Char::isDigit) }
    }

    /** Email in lower case, or phone digits only, so "Log in" matches however it was typed. */
    val key: String get() = key(contact)

    val firstName: String get() = name.trim().split(" ").firstOrNull { it.isNotEmpty() } ?: name

    val initials: String
        get() {
            val parts = name.trim().split(" ").filter { it.isNotEmpty() }.take(2).map { it.first().uppercaseChar() }
            return if (parts.isEmpty()) "?" else parts.joinToString("")
        }

    /** A patient ID from the name, e.g. "Raghu Rao" → "raghu-rao". The user can change it in setup. */
    val suggestedPatientId: String
        get() = name.lowercase()
            .map { if (it.code < 128 && it.isLetterOrDigit()) it else '-' }
            .joinToString("")
            .split('-').filter { it.isNotEmpty() }.joinToString("-")
            .take(40)
}

/** The person a guardian looks after. Kept on this phone only. */
@Serializable
data class GuardianProfile(val patientName: String, val relationship: String = "", val patientCode: String? = null)

/** Sign-in field checks. Twin of `Validate` in LoginView.swift. */
object Validate {
    fun email(s: String): String? {
        val t = s.trim()
        val parts = t.split("@")
        val ok = parts.size == 2 && parts[0].isNotEmpty() && parts[1].contains(".") && !parts[1].endsWith(".") && !t.contains(" ")
        return if (ok) null else "Enter a valid email address."
    }

    fun phone(s: String): String? {
        val digits = s.count { it.isDigit() }
        return if (digits in 10..15) null else "Enter a phone number with 10 to 15 digits."
    }
}
