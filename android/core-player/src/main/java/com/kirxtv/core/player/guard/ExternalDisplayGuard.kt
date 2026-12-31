package com.kirxtv.core.player.guard

import android.app.Activity
import android.content.Context
import android.hardware.display.DisplayManager
import android.os.Handler
import android.os.Looper
import android.view.Display
import android.view.WindowManager

/**
 * Enforces Spec Section 3B:
 * 1. FLAG_SECURE on Player Activity (blocks screenshots & black-screens recorders).
 * 2. DisplayManager.DisplayListener on Main Looper blocking non-default / presentation / virtual displays
 *    (Miracast, Smart View, Chromecast mirror, USB-C HDMI, Scrcpy) when allowExternalDisplay == false.
 */
class ExternalDisplayGuard(
    private val context: Context,
    private val allowExternalDisplay: Boolean,
    private val onBlockedDisplayDetected: () -> Unit
) {
    private val displayManager =
        context.getSystemService(Context.DISPLAY_SERVICE) as DisplayManager
    private val mainHandler = Handler(Looper.getMainLooper())
    private var registered = false

    private val listener = object : DisplayManager.DisplayListener {
        override fun onDisplayAdded(displayId: Int) = checkDisplays()
        override fun onDisplayRemoved(displayId: Int) = Unit
        override fun onDisplayChanged(displayId: Int) = checkDisplays()
    }

    fun start() {
        if (allowExternalDisplay) return
        checkDisplays()
        if (!registered) {
            displayManager.registerDisplayListener(listener, mainHandler)
            registered = true
        }
    }

    fun stop() {
        if (registered) {
            displayManager.unregisterDisplayListener(listener)
            registered = false
        }
    }

    fun hasBlockedExternalDisplay(): Boolean {
        if (allowExternalDisplay) return false
        return displayManager.displays.any { display ->
            display.displayId != Display.DEFAULT_DISPLAY ||
                (display.flags and Display.FLAG_PRESENTATION) != 0
        }
    }

    private fun checkDisplays() {
        if (hasBlockedExternalDisplay()) {
            onBlockedDisplayDetected()
        }
    }

    companion object {
        fun applyFlagSecure(activity: Activity) {
            activity.window.setFlags(
                WindowManager.LayoutParams.FLAG_SECURE,
                WindowManager.LayoutParams.FLAG_SECURE
            )
        }

        fun clearFlagSecure(activity: Activity) {
            activity.window.clearFlags(WindowManager.LayoutParams.FLAG_SECURE)
        }
    }
}
