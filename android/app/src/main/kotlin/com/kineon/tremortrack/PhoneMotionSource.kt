// The phone accelerometer as a MotionSource. Twin of PhoneMotionSource.swift.
// Android reports m/s² with gravity included; the scorer expects g with gravity included, so each axis is divided
// by standard gravity. No runtime permission is needed for the accelerometer at 50 Hz.
package com.kineon.tremortrack

import android.content.Context
import android.hardware.Sensor
import android.hardware.SensorEvent
import android.hardware.SensorEventListener
import android.hardware.SensorManager
import android.os.Build
import android.os.Handler
import android.os.HandlerThread
import com.kineon.tremorkit.MotionSample
import com.kineon.tremorkit.MotionSource
import com.kineon.tremorkit.Vec3
import kotlinx.coroutines.channels.Channel
import kotlinx.coroutines.channels.awaitClose
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.buffer
import kotlinx.coroutines.flow.callbackFlow

class PhoneMotionSource(context: Context) : MotionSource {
    companion object {
        /** 50 Hz. Android treats this as a hint, so WindowBuffer measures the real rate from the timestamps. */
        const val REQUESTED_PERIOD_US = 20_000
        const val STANDARD_GRAVITY = 9.80665

        /**
         * False on emulators, whose virtual accelerometer reads a fixed value unless moved by hand in the extended
         * controls, and on devices with no accelerometer. The app then plays a synthetic signal labelled as such.
         */
        fun isAvailable(context: Context): Boolean =
            context.getSystemService(SensorManager::class.java)?.getDefaultSensor(Sensor.TYPE_ACCELEROMETER) != null &&
                !isEmulator()

        fun isEmulator(): Boolean =
            Build.FINGERPRINT.startsWith("generic") || Build.FINGERPRINT.contains("emulator") ||
                Build.MODEL.contains("sdk_gphone") || Build.MODEL.contains("Emulator") ||
                Build.MODEL.contains("Android SDK built for") || Build.HARDWARE == "goldfish" ||
                Build.HARDWARE == "ranchu" || Build.PRODUCT.contains("sdk")
    }

    private val sensors = context.applicationContext.getSystemService(SensorManager::class.java)

    override fun samples(): Flow<MotionSample> = callbackFlow {
        val sensor = sensors?.getDefaultSensor(Sensor.TYPE_ACCELEROMETER)
        if (sensor == null) {
            close(IllegalStateException("This phone has no accelerometer."))
            return@callbackFlow
        }
        val thread = HandlerThread("kineon-accelerometer").apply { start() }
        val listener = object : SensorEventListener {
            override fun onSensorChanged(e: SensorEvent) {
                val g = STANDARD_GRAVITY
                trySend(MotionSample(e.timestamp / 1e9, Vec3(e.values[0] / g, e.values[1] / g, e.values[2] / g)))
            }

            override fun onAccuracyChanged(s: Sensor?, accuracy: Int) {}
        }
        if (!sensors.registerListener(listener, sensor, REQUESTED_PERIOD_US, Handler(thread.looper))) {
            thread.quitSafely()
            close(IllegalStateException("The accelerometer could not be started."))
            return@callbackFlow
        }
        awaitClose {
            sensors.unregisterListener(listener)
            thread.quitSafely()
        }
    }.buffer(Channel.UNLIMITED)
}
