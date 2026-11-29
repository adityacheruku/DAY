package com.day.scaffold.debug

import android.content.Context
import android.graphics.Color
import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.SystemBarStyle
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import com.day.scaffold.meetup.data.HttpMeetupRepository
import com.day.scaffold.meetup.data.SharedPrefsUnresolvedWithdrawalStore
import com.day.scaffold.meetup.data.TransportSessionConfig
import com.day.scaffold.meetup.ui.ConnectedMeetupApp
import com.day.scaffold.meetup.ui.DaySliceTheme
import com.day.scaffold.meetup.ui.MeetupController
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.cancel

/**
 * Debug-only composition root wiring explicit dev-server URL and bearer token
 * into the reusable [ConnectedMeetupApp]. Persists only session connection config
 * (never caches meetup/request status locally) so app restarts reload live
 * server state. Excluded from release builds via the `debug` source set.
 */
class DebugConnectedSliceActivity : ComponentActivity() {
    private val activityScope = CoroutineScope(SupervisorJob() + Dispatchers.Main.immediate)

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        enableEdgeToEdge(
            statusBarStyle = SystemBarStyle.light(Color.TRANSPARENT, Color.TRANSPARENT),
            navigationBarStyle = SystemBarStyle.light(Color.TRANSPARENT, Color.TRANSPARENT),
        )

        val prefs = getSharedPreferences(PREFS_NAME, Context.MODE_PRIVATE)
        val unresolvedStore = SharedPrefsUnresolvedWithdrawalStore(applicationContext)
        val extraUrl = intent.getStringExtra(EXTRA_BASE_URL)
        val extraToken = intent.getStringExtra(EXTRA_BEARER_TOKEN)
        val clearSession = intent.getBooleanExtra(EXTRA_CLEAR_SESSION, false)

        if (clearSession) {
            prefs.edit().clear().commit()
            unresolvedStore.clearAll()
        }
        if (!extraUrl.isNullOrBlank() && !extraToken.isNullOrBlank()) {
            prefs.edit()
                .putString(KEY_BASE_URL, extraUrl)
                .putString(KEY_BEARER_TOKEN, extraToken)
                .commit()
        }

        val repository = HttpMeetupRepository(
            sessionProvider = {
                val url = prefs.getString(KEY_BASE_URL, null)
                val token = prefs.getString(KEY_BEARER_TOKEN, null)
                if (url.isNullOrBlank() || token.isNullOrBlank()) null
                else TransportSessionConfig(baseUrl = url, bearerToken = token)
            }
        )
        val controller = MeetupController(
            repository = repository,
            scope = activityScope,
            profileName = intent.getStringExtra(EXTRA_USER_NAME) ?: "Aarav Mehta",
            profileAge = intent.getIntExtra(EXTRA_USER_AGE, 28),
            unresolvedStore = unresolvedStore,
        )

        setContent {
            val state by controller.uiState.collectAsState()
            LaunchedEffect(Unit) {
                controller.loadMeetups()
            }
            DaySliceTheme {
                ConnectedMeetupApp(
                    uiState = state,
                    onRefresh = controller::loadMeetups,
                    onTabSelected = controller::selectTab,
                    onOpenMeetup = controller::openMeetup,
                    onBack = {
                        if (!controller.navigateBack()) finish()
                    },
                    onExpressInterest = controller::expressInterest,
                    onOpenWithdrawConfirmation = controller::openWithdrawConfirmation,
                    onDismissWithdrawConfirmation = controller::dismissWithdrawConfirmation,
                    onConfirmWithdrawal = controller::confirmWithdrawal,
                    onCheckLatestStatus = controller::checkLatestStatus,
                    onExitApp = { finish() },
                )
            }
        }
    }

    override fun onDestroy() {
        activityScope.cancel()
        super.onDestroy()
    }

    companion object {
        private const val PREFS_NAME = "day_debug_connected_session"
        private const val KEY_BASE_URL = "base_url"
        private const val KEY_BEARER_TOKEN = "bearer_token"

        const val EXTRA_BASE_URL = "base_url"
        const val EXTRA_BEARER_TOKEN = "bearer_token"
        const val EXTRA_CLEAR_SESSION = "clear_session"
        const val EXTRA_USER_NAME = "user_name"
        const val EXTRA_USER_AGE = "user_age"
    }
}
