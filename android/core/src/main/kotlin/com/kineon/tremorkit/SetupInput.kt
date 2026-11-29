// Validation for what a patient or clinic staff member types during setup. Twin of SetupInput.swift.
// Patient IDs end up in URL paths and in the dashboard, so they are kept to a plain, URL-safe set of characters.
// That also catches the server address being typed into the patient field by mistake.
package com.kineon.tremorkit

import java.net.URI
import java.net.URISyntaxException

object SetupInput {
    private val allowed = ('a'..'z') + ('A'..'Z') + ('0'..'9') + listOf('-', '_', '.')

    /** A usable backend base URL: http or https, with a host and no path or query. Surrounding spaces are ignored. */
    fun serverUrl(text: String): String? {
        val trimmed = text.trim()
        val u = try {
            URI(trimmed)
        } catch (_: URISyntaxException) {
            return null
        }
        val scheme = u.scheme?.lowercase() ?: return null
        if (scheme != "http" && scheme != "https") return null
        if (u.host.isNullOrEmpty()) return null
        val path = u.rawPath ?: ""
        if (path.isNotEmpty() && path != "/") return null
        if (u.rawQuery != null || u.rawFragment != null) return null
        return trimmed
    }

    /** Why a patient ID is not acceptable, or null when it is fine. */
    fun patientIdProblem(text: String): String? {
        val id = text.trim()
        if (id.isEmpty()) return "Enter a patient ID."
        if (id.contains("://") || id.lowercase().startsWith("http")) {
            return "This looks like the server address. Enter the patient ID here instead."
        }
        if (id.length > 64) return "Use 64 characters or fewer."
        if (!id.all { it in allowed }) return "Use only letters, numbers, dashes, dots and underscores."
        return null
    }

    /** The patient ID as it will be sent: trimmed. Only call after `patientIdProblem` returns null. */
    fun patientId(text: String): String = text.trim()
}
