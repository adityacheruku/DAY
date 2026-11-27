package com.day.scaffold.debug

import android.graphics.Color
import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.SystemBarStyle
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.lightColorScheme

/**
 * Debug-only entrypoint hosting the complete synthetic D02 withdrawal journey.
 * Excluded from release builds via the `debug` source set.
 */
class DebugD02JourneyActivity : ComponentActivity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        enableEdgeToEdge(
            statusBarStyle = SystemBarStyle.light(Color.TRANSPARENT, Color.TRANSPARENT),
            navigationBarStyle = SystemBarStyle.light(Color.TRANSPARENT, Color.TRANSPARENT),
        )

        val cleanPreview = intent.getBooleanExtra(EXTRA_CLEAN_PREVIEW, false)
        val initialMeetupId = intent.getStringExtra(EXTRA_MEETUP_ID)
        val initialStatus = when (intent.getStringExtra(EXTRA_STATUS)) {
            "no_request" -> RequestParticipationState.NoRequest
            "pending" -> RequestParticipationState.Pending
            "submitting" -> RequestParticipationState.SubmittingWithdrawal
            "unknown" -> RequestParticipationState.UnknownResult
            "checking" -> RequestParticipationState.CheckingStatus
            "withdrawn" -> RequestParticipationState.ConfirmedWithdrawn
            else -> null
        }
        val initialGuard = intent.getBooleanExtra(EXTRA_UNRESOLVED_GUARD, false)

        setContent {
            MaterialTheme(colorScheme = lightColorScheme()) {
                D02JourneyApp(
                    onExitApp = { finish() },
                    initialCleanPreview = cleanPreview,
                    initialActiveMeetupId = initialMeetupId,
                    initialMeetupStatus = initialStatus,
                    initialUnresolvedGuard = initialGuard,
                )
            }
        }
    }

    companion object {
        const val EXTRA_CLEAN_PREVIEW = "clean_preview"
        const val EXTRA_MEETUP_ID = "meetup_id"
        const val EXTRA_STATUS = "status"
        const val EXTRA_UNRESOLVED_GUARD = "unresolved_guard"
    }
}
