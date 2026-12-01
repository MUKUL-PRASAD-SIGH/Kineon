// Windows and doses the phone could not post yet, kept on disk and retried oldest first. Twin of Outbox.swift.
// A reading is never dropped silently: it waits here until the server accepts it or the queue is full.
package com.kineon.tremorkit

import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable
import java.io.File
import kotlin.coroutines.cancellation.CancellationException

@Serializable
class Outbox(private val queued: MutableList<Item> = mutableListOf()) {
    @Serializable
    sealed interface Item {
        @Serializable @SerialName("window")
        data class Window(val window: MotionWindow) : Item

        @Serializable @SerialName("dose")
        data class Dose(val patientId: String, val dose: DoseEvent) : Item
    }

    companion object {
        /** About two hours of 10-second windows. Past this the oldest windows go first; doses are kept. */
        const val LIMIT = 720

        fun load(file: File): Outbox = try {
            TremorJson.decodeFromString(serializer(), file.readText())
        } catch (_: Exception) {
            Outbox()
        }
    }

    val items: List<Item> get() = queued
    val count: Int get() = queued.size
    val isEmpty: Boolean get() = queued.isEmpty()

    fun append(item: Item) {
        queued.add(item)
        while (queued.size > LIMIT) {
            val i = queued.indexOfFirst { it is Item.Window }
            if (i < 0) break
            queued.removeAt(i)
        }
    }

    /** Sends items oldest first and stops at the first failure, so order is kept. Returns how many were sent. */
    suspend fun drain(send: suspend (Item) -> Unit): Int {
        var sent = 0
        while (queued.isNotEmpty()) {
            try {
                send(queued.first())
            } catch (e: CancellationException) {
                throw e
            } catch (_: Exception) {
                break
            }
            queued.removeAt(0)
            sent++
        }
        return sent
    }

    /** Written to a temporary file and renamed, so a crash mid-write never leaves half a queue. */
    fun save(file: File) {
        try {
            file.parentFile?.mkdirs()
            val tmp = File(file.parentFile, file.name + ".tmp")
            tmp.writeText(TremorJson.encodeToString(serializer(), this))
            if (!tmp.renameTo(file)) {
                file.delete()
                tmp.renameTo(file)
            }
        } catch (_: Exception) {
        }
    }
}
