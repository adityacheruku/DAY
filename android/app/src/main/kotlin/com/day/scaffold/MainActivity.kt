package com.day.scaffold

import android.app.Activity
import android.app.Application
import android.graphics.Color
import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.SystemBarStyle
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.lifecycle.AndroidViewModel
import androidx.lifecycle.SavedStateHandle
import androidx.lifecycle.ViewModelProvider
import androidx.lifecycle.viewModelScope
import com.day.scaffold.auth.data.CredentialManagerGoogleSignInProvider
import com.day.scaffold.auth.data.EncryptedSessionStore
import com.day.scaffold.auth.data.HttpAuthRepository
import com.day.scaffold.auth.data.SavedStatePendingSessionRetention
import com.day.scaffold.auth.domain.AuthStage
import com.day.scaffold.auth.ui.AuthController
import com.day.scaffold.auth.ui.AuthScreenHost
import com.day.scaffold.auth.ui.phoneSafetyBanner
import com.day.scaffold.meetup.data.HttpMeetupRepository
import com.day.scaffold.meetup.data.SharedPrefsUnresolvedWithdrawalStore
import com.day.scaffold.meetup.data.TransportSessionConfig
import com.day.scaffold.meetup.ui.ConnectedMeetupApp
import com.day.scaffold.meetup.ui.DaySliceTheme
import com.day.scaffold.meetup.ui.MeetupController
import java.lang.ref.WeakReference

class MainHostViewModel(
    application: Application,
    savedStateHandle: SavedStateHandle,
) : AndroidViewModel(application) {
    private var activityRef: WeakReference<Activity?> = WeakReference(null)

    fun bindActivity(activity: Activity?) {
        activityRef = WeakReference(activity)
    }

    val sessionStore = EncryptedSessionStore(application)
    val authController = AuthController(
        repository = HttpAuthRepository(sessionStore),
        sessionStore = sessionStore,
        scope = viewModelScope,
        googleSignInProvider = CredentialManagerGoogleSignInProvider(
            activityProvider = { activityRef.get() },
            serverClientId = null,
        ),
        pendingRetention = SavedStatePendingSessionRetention(savedStateHandle),
    )
    val unresolvedStore = SharedPrefsUnresolvedWithdrawalStore(application)
    val meetupController = MeetupController(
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

    private var bootstrapped = false

    fun ensureBootstrapped() {
        if (!bootstrapped) {
            bootstrapped = true
            authController.bootstrap()
        }
    }
}

/**
 * Release/default launcher activity wiring EncryptedSessionStore, persistent
 * server-authoritative AuthController, and account-scoped ConnectedMeetupApp.
 * Fails closed when server auth/provider configuration is absent; never ships
 * dev tokens, test SMS providers, or hardcoded cleartext URLs.
 */
class MainActivity : ComponentActivity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        enableEdgeToEdge(
            statusBarStyle = SystemBarStyle.light(Color.TRANSPARENT, Color.TRANSPARENT),
            navigationBarStyle = SystemBarStyle.light(Color.TRANSPARENT, Color.TRANSPARENT),
        )

        val vm = ViewModelProvider(this)[MainHostViewModel::class.java]
        vm.bindActivity(this)
        vm.ensureBootstrapped()

        setContent {
            val authState by vm.authController.uiState.collectAsState()
            val meetupState by vm.meetupController.uiState.collectAsState()

            LaunchedEffect(
                authState.stage,
                authState.accountStatus?.accountId,
                authState.accountStatus?.displayName,
                authState.accountStatus?.declaredAge,
            ) {
                val account = authState.accountStatus
                if (authState.stage == AuthStage.AUTHENTICATED_MEETUPS && account != null) {
                    vm.meetupController.setAuthenticatedAccount(
                        accountId = account.accountId,
                        profileName = account.displayName,
                        profileAge = account.declaredAge,
                    )
                    vm.meetupController.loadMeetups()
                } else if (authState.stage != AuthStage.AUTHENTICATED_MEETUPS &&
                    authState.stage != AuthStage.PROFILE &&
                    authState.stage != AuthStage.DOB_CORRECTION &&
                    authState.stage != AuthStage.SESSION_MANAGEMENT &&
                    authState.stage != AuthStage.SIGNING_OUT
                ) {
                    vm.meetupController.resetForSignedOutAccount()
                }
            }

            LaunchedEffect(meetupState.profileRequired) {
                if (meetupState.profileRequired) {
                    vm.meetupController.profileRequestHandled()
                    vm.authController.openProfile()
                }
            }

            DaySliceTheme {
                if (authState.stage == AuthStage.AUTHENTICATED_MEETUPS) {
                    val account = authState.accountStatus
                    if (account == null ||
                        meetupState.profileAccountId != account.accountId ||
                        meetupState.profileName != account.displayName ||
                        meetupState.profileAge != account.declaredAge
                    ) {
                        androidx.compose.material3.Text("Loading")
                    } else {
                        ConnectedMeetupApp(
                            uiState = meetupState,
                            onRefresh = vm.meetupController::loadMeetups,
                            onTabSelected = vm.meetupController::selectTab,
                            onOpenMeetup = vm.meetupController::openMeetup,
                            onBack = {
                                if (!vm.meetupController.navigateBack()) finish()
                            },
                            onExpressInterest = vm.meetupController::expressInterest,
                            onOpenWithdrawConfirmation = vm.meetupController::openWithdrawConfirmation,
                            onDismissWithdrawConfirmation = vm.meetupController::dismissWithdrawConfirmation,
                            onConfirmWithdrawal = vm.meetupController::confirmWithdrawal,
                            onCheckLatestStatus = vm.meetupController::checkLatestStatus,
                            onExitApp = { finish() },
                            onUnauthenticatedSession = {
                                vm.meetupController.resetForSignedOutAccount()
                                vm.authController.onSessionUnauthorized()
                            },
                            onAgeRestrictedSession = {
                                vm.meetupController.resetForSignedOutAccount()
                                vm.authController.refreshAccountStatus()
                            },
                            // Nothing to correct until a date of birth has been saved.
                            onOpenDobCorrection = if (account.verificationState == "profile_incomplete") {
                                null
                            } else {
                                vm.authController::openDobCorrection
                            },
                            onOpenSessionManagement = vm.authController::openSessionManagement,
                            onSignOut = vm.authController::logout,
                            safetyBanner = phoneSafetyBanner(account.verificationState),
                            onPhoneUnverifiedSession = vm.authController::refreshAccountStatus,
                        )
                    }
                } else {
                    AuthScreenHost(
                        state = authState,
                        controller = vm.authController,
                    )
                }
            }
        }
    }
}
