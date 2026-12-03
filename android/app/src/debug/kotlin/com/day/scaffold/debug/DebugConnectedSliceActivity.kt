package com.day.scaffold.debug

import android.app.Activity
import android.app.Application
import android.content.Context
import android.graphics.Color
import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.SystemBarStyle
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.compose.foundation.layout.defaultMinSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import androidx.lifecycle.AndroidViewModel
import androidx.lifecycle.SavedStateHandle
import androidx.lifecycle.ViewModelProvider
import androidx.lifecycle.viewModelScope
import com.day.scaffold.auth.data.CredentialManagerGoogleSignInProvider
import com.day.scaffold.auth.data.EncryptedSessionStore
import com.day.scaffold.auth.data.HttpAuthRepository
import com.day.scaffold.auth.data.SavedStatePendingSessionRetention
import com.day.scaffold.auth.domain.AuthStage
import com.day.scaffold.auth.domain.GoogleSignInProvider
import com.day.scaffold.auth.domain.GoogleSignInResult
import com.day.scaffold.auth.domain.StoredAuthSession
import com.day.scaffold.auth.ui.AuthController
import com.day.scaffold.auth.ui.AuthScreenHost
import com.day.scaffold.meetup.data.HttpMeetupRepository
import com.day.scaffold.meetup.data.SharedPrefsUnresolvedWithdrawalStore
import com.day.scaffold.meetup.data.SimpleJsonParser
import com.day.scaffold.meetup.data.TransportSessionConfig
import com.day.scaffold.meetup.ui.ConnectedMeetupApp
import com.day.scaffold.meetup.ui.DaySliceTheme
import com.day.scaffold.meetup.ui.DayTypography
import com.day.scaffold.meetup.ui.MeetupController
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import java.lang.ref.WeakReference
import java.net.HttpURLConnection
import java.net.URL
import java.net.URLEncoder

private class DevGoogleSignInProvider(private val devSub: String = "dev-google-user-1") : GoogleSignInProvider {
    override suspend fun acquireIdToken(nonce: String): GoogleSignInResult =
        GoogleSignInResult.Token("dev-google:$devSub:$nonce")
}

class DebugHostViewModel(
    application: Application,
    private val savedStateHandle: SavedStateHandle,
) : AndroidViewModel(application) {
    val directPrefs = application.getSharedPreferences(DIRECT_PREFS_NAME, Context.MODE_PRIVATE)
    val sessionStore = EncryptedSessionStore(application, prefsName = DEBUG_AUTH_PREFS_NAME)
    val unresolvedStore = SharedPrefsUnresolvedWithdrawalStore(application)

    private var initialized = false
    private var activityRef: WeakReference<Activity?> = WeakReference(null)
    var useDirectTokenMode: Boolean = false
        private set

    fun bindActivity(activity: Activity?) {
        activityRef = WeakReference(activity)
    }

    lateinit var authController: AuthController
        private set
    lateinit var meetupController: MeetupController
        private set

    fun initIfNeeded(
        extraUrl: String?,
        extraToken: String?,
        clearSession: Boolean,
        forceAuthJourney: Boolean,
        devGoogleSub: String,
        googleClientId: String?,
        userName: String?,
        userAge: Int,
    ) {
        if (initialized) return
        initialized = true

        if (clearSession) {
            directPrefs.edit().clear().commit()
            sessionStore.clearAll()
            unresolvedStore.clearAll()
        }

        useDirectTokenMode = !forceAuthJourney &&
            (!extraToken.isNullOrBlank() || !directPrefs.getString(KEY_BEARER_TOKEN, null).isNullOrBlank())

        if (useDirectTokenMode) {
            if (!extraUrl.isNullOrBlank() && !extraToken.isNullOrBlank()) {
                directPrefs.edit()
                    .putString(KEY_BASE_URL, extraUrl)
                    .putString(KEY_BEARER_TOKEN, extraToken)
                    .commit()
            }
            val repository = HttpMeetupRepository(
                sessionProvider = {
                    val url = directPrefs.getString(KEY_BASE_URL, null)
                    val token = directPrefs.getString(KEY_BEARER_TOKEN, null)
                    if (url.isNullOrBlank() || token.isNullOrBlank()) null
                    else TransportSessionConfig(baseUrl = url, bearerToken = token)
                }
            )
            meetupController = MeetupController(
                repository = repository,
                scope = viewModelScope,
                profileName = userName ?: "Aarav Mehta",
                profileAge = userAge,
                unresolvedStore = unresolvedStore,
            )
            meetupController.loadMeetups()
            return
        }

        if (!extraUrl.isNullOrBlank()) {
            val prev = sessionStore.currentSession()
            sessionStore.saveSession(
                StoredAuthSession(
                    baseUrl = extraUrl,
                    sessionToken = prev?.sessionToken.orEmpty(),
                    accountId = prev?.accountId,
                    sessionId = prev?.sessionId,
                )
            )
        }

        val googleProvider: GoogleSignInProvider = if (!googleClientId.isNullOrBlank()) {
            CredentialManagerGoogleSignInProvider(
                activityProvider = { activityRef.get() },
                serverClientId = googleClientId,
            )
        } else {
            DevGoogleSignInProvider(devGoogleSub)
        }

        authController = AuthController(
            repository = HttpAuthRepository(sessionStore),
            sessionStore = sessionStore,
            scope = viewModelScope,
            googleSignInProvider = googleProvider,
            pendingRetention = SavedStatePendingSessionRetention(savedStateHandle),
        )
        meetupController = MeetupController(
            repository = HttpMeetupRepository(
                sessionProvider = {
                    val s = sessionStore.currentSession()
                    if (s == null || s.baseUrl.isBlank() || s.sessionToken.isBlank()) null
                    else TransportSessionConfig(baseUrl = s.baseUrl, bearerToken = s.sessionToken)
                }
            ),
            scope = viewModelScope,
            unresolvedStore = unresolvedStore,
        )
        authController.bootstrap()
    }

    companion object {
        private const val DIRECT_PREFS_NAME = "day_debug_connected_session"
        private const val DEBUG_AUTH_PREFS_NAME = "day_debug_encrypted_auth_session"
        private const val KEY_BASE_URL = "base_url"
        private const val KEY_BEARER_TOKEN = "bearer_token"
    }
}

/**
 * Debug-only composition root preserving state across font-scale/orientation config changes.
 */
class DebugConnectedSliceActivity : ComponentActivity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        enableEdgeToEdge(
            statusBarStyle = SystemBarStyle.light(Color.TRANSPARENT, Color.TRANSPARENT),
            navigationBarStyle = SystemBarStyle.light(Color.TRANSPARENT, Color.TRANSPARENT),
        )

        val vm = ViewModelProvider(this)[DebugHostViewModel::class.java]
        vm.bindActivity(this)
        vm.initIfNeeded(
            extraUrl = intent.getStringExtra(EXTRA_BASE_URL),
            extraToken = intent.getStringExtra(EXTRA_BEARER_TOKEN),
            clearSession = intent.getBooleanExtra(EXTRA_CLEAR_SESSION, false),
            forceAuthJourney = intent.getBooleanExtra(EXTRA_AUTH_JOURNEY, false),
            devGoogleSub = intent.getStringExtra(EXTRA_DEV_GOOGLE_SUB) ?: "dev-google-user-1",
            googleClientId = intent.getStringExtra(EXTRA_GOOGLE_CLIENT_ID),
            userName = intent.getStringExtra(EXTRA_USER_NAME),
            userAge = intent.getIntExtra(EXTRA_USER_AGE, 28),
        )

        if (vm.useDirectTokenMode) {
            setContent {
                val state by vm.meetupController.uiState.collectAsState()
                DaySliceTheme {
                    ConnectedMeetupApp(
                        uiState = state,
                        onRefresh = vm.meetupController::loadMeetups,
                        onTabSelected = vm.meetupController::selectTab,
                        onOpenMeetup = vm.meetupController::openMeetup,
                        onBack = { if (!vm.meetupController.navigateBack()) finish() },
                        onExpressInterest = vm.meetupController::expressInterest,
                        onOpenWithdrawConfirmation = vm.meetupController::openWithdrawConfirmation,
                        onDismissWithdrawConfirmation = vm.meetupController::dismissWithdrawConfirmation,
                        onConfirmWithdrawal = vm.meetupController::confirmWithdrawal,
                        onCheckLatestStatus = vm.meetupController::checkLatestStatus,
                        onOpenOrganizerRequests = vm.meetupController::openOrganizerRequests,
                        onApproveRequest = vm.meetupController::approveGuestRequest,
                        onExitApp = { finish() },
                    )
                }
            }
            return
        }

        setContent {
            val authState by vm.authController.uiState.collectAsState()
            val meetupState by vm.meetupController.uiState.collectAsState()

            LaunchedEffect(authState.stage, authState.accountStatus?.accountId) {
                val account = authState.accountStatus
                if (authState.stage == AuthStage.AUTHENTICATED_MEETUPS && account != null) {
                    vm.meetupController.setAuthenticatedAccount(
                        accountId = account.accountId,
                        profileName = account.displayName,
                        profileAge = account.declaredAge ?: 18,
                    )
                    vm.meetupController.loadMeetups()
                } else if (authState.stage != AuthStage.AUTHENTICATED_MEETUPS &&
                    authState.stage != AuthStage.DOB_CORRECTION &&
                    authState.stage != AuthStage.SESSION_MANAGEMENT &&
                    authState.stage != AuthStage.SIGNING_OUT
                ) {
                    vm.meetupController.resetForSignedOutAccount()
                }
            }

            DaySliceTheme {
                if (authState.stage == AuthStage.AUTHENTICATED_MEETUPS) {
                    ConnectedMeetupApp(
                        uiState = meetupState,
                        onRefresh = vm.meetupController::loadMeetups,
                        onTabSelected = vm.meetupController::selectTab,
                        onOpenMeetup = vm.meetupController::openMeetup,
                        onBack = { if (!vm.meetupController.navigateBack()) finish() },
                        onExpressInterest = vm.meetupController::expressInterest,
                        onOpenWithdrawConfirmation = vm.meetupController::openWithdrawConfirmation,
                        onDismissWithdrawConfirmation = vm.meetupController::dismissWithdrawConfirmation,
                        onConfirmWithdrawal = vm.meetupController::confirmWithdrawal,
                        onCheckLatestStatus = vm.meetupController::checkLatestStatus,
                        onOpenOrganizerRequests = vm.meetupController::openOrganizerRequests,
                        onApproveRequest = vm.meetupController::approveGuestRequest,
                        onExitApp = { finish() },
                        onUnauthenticatedSession = {
                            vm.meetupController.resetForSignedOutAccount()
                            vm.authController.onSessionUnauthorized()
                        },
                        onAgeRestrictedSession = {
                            vm.meetupController.resetForSignedOutAccount()
                            vm.authController.refreshAccountStatus()
                        },
                        onOpenDobCorrection = vm.authController::openDobCorrection,
                        onOpenSessionManagement = vm.authController::openSessionManagement,
                        onSignOut = vm.authController::logout,
                    )
                } else {
                    AuthScreenHost(
                        state = authState,
                        controller = vm.authController,
                        devOtpHelperButton = {
                            TextButton(
                                onClick = {
                                    val base = vm.sessionStore.currentSession()?.baseUrl ?: return@TextButton
                                    val phone = authState.activeE164Phone
                                    if (phone.isNotBlank()) {
                                        vm.viewModelScope.launch {
                                            val otp = fetchDevLatestOtp(base, phone)
                                            if (!otp.isNullOrBlank()) {
                                                vm.authController.updateOtpCode(otp)
                                            }
                                        }
                                    }
                                },
                                modifier = Modifier
                                    .fillMaxWidth()
                                    .defaultMinSize(minHeight = 48.dp),
                            ) {
                                Text("Dev: Fill latest OTP", style = DayTypography.Secondary)
                            }
                        },
                    )
                }
            }
        }
    }

    private suspend fun fetchDevLatestOtp(baseUrl: String, phoneE164: String): String? =
        withContext(Dispatchers.IO) {
            var conn: HttpURLConnection? = null
            try {
                val encoded = URLEncoder.encode(phoneE164, "UTF-8")
                conn = (URL("${baseUrl.trimEnd('/')}/dev-only/auth/latest-otp?phone_e164=$encoded")
                    .openConnection() as HttpURLConnection).apply {
                    requestMethod = "GET"
                    connectTimeout = 2000
                    readTimeout = 2000
                }
                if (conn.responseCode in 200..299) {
                    val text = conn.inputStream.bufferedReader().use { it.readText() }
                    SimpleJsonParser.parseObject(text)["otp_code"] as? String
                } else {
                    null
                }
            } catch (_: Exception) {
                null
            } finally {
                conn?.disconnect()
            }
        }

    companion object {
        const val EXTRA_BASE_URL = "base_url"
        const val EXTRA_BEARER_TOKEN = "bearer_token"
        const val EXTRA_CLEAR_SESSION = "clear_session"
        const val EXTRA_AUTH_JOURNEY = "auth_journey"
        const val EXTRA_DEV_GOOGLE_SUB = "dev_google_sub"
        const val EXTRA_GOOGLE_CLIENT_ID = "google_client_id"
        const val EXTRA_USER_NAME = "user_name"
        const val EXTRA_USER_AGE = "user_age"
    }
}
