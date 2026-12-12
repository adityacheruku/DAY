package com.day.scaffold.auth.ui

import androidx.compose.runtime.Immutable
import com.day.scaffold.auth.domain.AccountStatus
import com.day.scaffold.auth.domain.AuthFailure
import com.day.scaffold.auth.domain.AuthRepository
import com.day.scaffold.auth.domain.AuthResult
import com.day.scaffold.auth.domain.AuthStage
import com.day.scaffold.auth.domain.BackupMethod
import com.day.scaffold.auth.domain.DobValidation
import com.day.scaffold.auth.domain.GoogleSignInProvider
import com.day.scaffold.auth.domain.GoogleSignInResult
import com.day.scaffold.auth.domain.InMemoryPendingSessionRetention
import com.day.scaffold.auth.domain.OtpPurpose
import com.day.scaffold.auth.domain.PendingSessionRetention
import com.day.scaffold.auth.domain.SessionInfo
import com.day.scaffold.auth.domain.SessionReadResult
import com.day.scaffold.auth.domain.SessionStore
import com.day.scaffold.auth.domain.StoredAuthSession
import com.day.scaffold.auth.domain.UnconfiguredGoogleSignInProvider
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Job
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch

@Immutable
data class AuthUiState(
    val stage: AuthStage = AuthStage.CHECKING_SESSION,
    val isBusy: Boolean = false,
    val errorMessage: String? = null,
    val infoBanner: String? = null,

    // Set when the server refuses Google sign-in (phone verification on); shows the phone start.
    val googleSigninDisabled: Boolean = false,

    // Onboarding state (no DOB persisted locally)
    val displayNameInput: String = "",
    val dobInput: String = "",
    val adultDeclarationAccepted: Boolean = false,

    // Phone & OTP
    val countryCodeInput: String = "+91",
    val phoneNumberInput: String = "",
    val activeE164Phone: String = "",
    val otpCodeInput: String = "",
    val otpLength: Int = 6,
    val otpChannel: String = "whatsapp",
    val otpPurpose: OtpPurpose = OtpPurpose.ONBOARDING_PHONE,
    val resendCooldownSeconds: Int = 0,
    val hasPendingSessionSave: Boolean = false,
    val pendingSessionOneTimeWarning: Boolean = false,
    val logoutOriginStage: AuthStage = AuthStage.SESSION_MANAGEMENT,
    val logoutUncertain: Boolean = false,

    // Backup & recovery codes
    val generatedRecoverySetId: String? = null,
    val generatedRecoveryCodes: List<String> = emptyList(),
    val recoveryCodesAcknowledged: Boolean = false,
    val expectedBackupMethod: BackupMethod? = null,
    val recoveryCodeInput: String = "",

    // Recovery flow
    val recoveryMethodChoice: BackupMethod = BackupMethod.GOOGLE,
    val recoveryOldPhoneInput: String = "",
    val recoveryOtpRequested: Boolean = false,

    // Authenticated account status
    val accountStatus: AccountStatus? = null,
    val sessions: List<SessionInfo> = emptyList(),
    val dobCorrectionInput: String = "",
    val dobCorrectionReasonInput: String = "",
    val dobCorrectionSubmittedId: String? = null,
)

/** Text-only notice; the button that opens the phone step arrives with issue #66. */
fun phoneSafetyBanner(verificationState: String?): String? =
    if (verificationState == "phone_unverified") {
        "New safety step: verify your phone to keep joining meetups"
    } else {
        null
    }

private fun stageFor(status: AccountStatus): AuthStage = when {
    status.sessionScope == "recovery_restricted" -> AuthStage.RESTRICTED_RECOVERY
    status.sessionScope == "new_device_pending_backup" -> AuthStage.NEW_DEVICE_BACKUP
    status.verificationState == "age_restricted" -> AuthStage.AGE_RESTRICTED
    // Browse without a profile; the server refuses join and create until it is saved.
    status.verificationState == "profile_incomplete" -> AuthStage.AUTHENTICATED_MEETUPS
    // An account that already has a backup signed up before the phone step existed.
    status.verificationState == "phone_unverified" && status.backupEstablished ->
        AuthStage.AUTHENTICATED_MEETUPS
    status.verificationState == "eligible" && status.accessEligible -> AuthStage.AUTHENTICATED_MEETUPS
    !status.mobileVerified -> AuthStage.PHONE_ENTRY
    !status.backupEstablished -> AuthStage.BACKUP_SETUP
    !status.backupVerified -> AuthStage.NEW_DEVICE_BACKUP
    status.accessEligible -> AuthStage.AUTHENTICATED_MEETUPS
    else -> AuthStage.WELCOME
}

class AuthController(
    private val repository: AuthRepository,
    private val sessionStore: SessionStore,
    private val scope: CoroutineScope,
    private val googleSignInProvider: GoogleSignInProvider = UnconfiguredGoogleSignInProvider(),
    private val pendingRetention: PendingSessionRetention = InMemoryPendingSessionRetention(),
) {
    private val _uiState = MutableStateFlow(AuthUiState())
    val uiState: StateFlow<AuthUiState> = _uiState.asStateFlow()
    private var cooldownJob: Job? = null
    private var pendingSaveSession: StoredAuthSession? = null
    private var authEpoch: Long = 0L

    private fun advanceEpochAndClearPending(): Long {
        authEpoch += 1L
        pendingSaveSession = null
        pendingRetention.clear()
        return authEpoch
    }

    fun bootstrap() {
        val (retainedPending, retainedOneTime) = pendingRetention.readPending()
        if (retainedPending != null && retainedPending.baseUrl.isNotBlank() && retainedPending.sessionToken.isNotBlank()) {
            if (sessionStore.saveSession(retainedPending)) {
                pendingSaveSession = null
                pendingRetention.clear()
            } else {
                pendingSaveSession = retainedPending
                _uiState.update {
                    it.copy(
                        stage = AuthStage.WELCOME,
                        isBusy = false,
                        hasPendingSessionSave = true,
                        pendingSessionOneTimeWarning = retainedOneTime,
                        errorMessage = if (retainedOneTime) {
                            "A recovery session was restored after process recreation, but encrypted storage is unavailable. Tap Retry saving session to avoid losing this one-time session."
                        } else {
                            "A session was restored after process recreation, but encrypted storage is unavailable. Tap Retry saving session."
                        },
                    )
                }
                return
            }
        }

        val stored = when (val read = sessionStore.readSession()) {
            is SessionReadResult.Failed -> {
                _uiState.update {
                    it.copy(
                        stage = AuthStage.UNCONFIGURED,
                        isBusy = false,
                        errorMessage = read.message,
                    )
                }
                return
            }
            is SessionReadResult.Loaded -> read.session
        }
        if (stored == null || stored.baseUrl.isBlank()) {
            _uiState.update {
                it.copy(
                    stage = AuthStage.UNCONFIGURED,
                    isBusy = false,
                    errorMessage = "Authentication server is not configured for this build.",
                )
            }
            return
        }
        if (stored.sessionToken.isBlank()) {
            _uiState.update { it.copy(stage = AuthStage.WELCOME, isBusy = false, errorMessage = null) }
            return
        }

        val epoch = authEpoch
        _uiState.update { it.copy(stage = AuthStage.CHECKING_SESSION, isBusy = true, errorMessage = null) }
        scope.launch {
            val res = repository.getAccountStatus()
            if (epoch != authEpoch) return@launch
            when (res) {
                is AuthResult.Success -> applyServerAccountStatus(res.value)
                is AuthResult.Failure -> {
                    when (val err = res.error) {
                        is AuthFailure.Unconfigured -> _uiState.update {
                            it.copy(stage = AuthStage.UNCONFIGURED, isBusy = false, errorMessage = err.message)
                        }
                        is AuthFailure.Unauthorized -> {
                            sessionStore.clearAuthCredentials()
                            _uiState.update {
                                it.copy(stage = AuthStage.WELCOME, isBusy = false, errorMessage = null)
                            }
                        }
                        else -> _uiState.update {
                            it.copy(
                                stage = AuthStage.WELCOME,
                                isBusy = false,
                                errorMessage = failureMessage(err),
                            )
                        }
                    }
                }
            }
        }
    }

    private fun applyServerAccountStatus(status: AccountStatus) {
        _uiState.update {
            it.copy(
                stage = stageFor(status),
                isBusy = false,
                errorMessage = null,
                accountStatus = status,
                expectedBackupMethod = status.backupMethod,
            )
        }
    }

    fun goToWelcome() {
        advanceEpochAndClearPending()
        _uiState.update {
            it.copy(
                stage = AuthStage.WELCOME,
                errorMessage = null,
                infoBanner = null,
                hasPendingSessionSave = false,
                pendingSessionOneTimeWarning = false,
            )
        }
    }

    fun signInWithGoogle() {
        if (_uiState.value.isBusy) return
        val epoch = advanceEpochAndClearPending()
        _uiState.update {
            it.copy(
                isBusy = true,
                errorMessage = null,
                infoBanner = null,
                hasPendingSessionSave = false,
                pendingSessionOneTimeWarning = false,
            )
        }
        scope.launch {
            val nonceRes = repository.issueGoogleSigninNonce()
            if (epoch != authEpoch) return@launch
            if (nonceRes is AuthResult.Failure) {
                val error = nonceRes.error
                if (error is AuthFailure.Forbidden && error.code == "google_signin_disabled") {
                    _uiState.update {
                        it.copy(
                            isBusy = false,
                            googleSigninDisabled = true,
                            infoBanner = "Sign in with your mobile number.",
                        )
                    }
                } else {
                    handleOperationFailure(error)
                }
                return@launch
            }
            val nonce = (nonceRes as AuthResult.Success).value
            val idToken = when (val token = googleSignInProvider.acquireIdToken(nonce)) {
                is GoogleSignInResult.Token -> token.idToken
                is GoogleSignInResult.Unavailable -> return@launch showGoogleError(epoch, token.message)
                is GoogleSignInResult.Failed -> return@launch showGoogleError(epoch, token.message)
                GoogleSignInResult.Cancelled -> return@launch showGoogleError(epoch, "Google Sign-In was cancelled.")
            }
            if (epoch != authEpoch) return@launch
            val signin = repository.signInWithGoogle(idToken, nonce)
            if (epoch != authEpoch) return@launch
            when (signin) {
                is AuthResult.Failure -> handleOperationFailure(signin.error)
                is AuthResult.Success -> {
                    val status = repository.getAccountStatus()
                    if (epoch != authEpoch) return@launch
                    when (status) {
                        is AuthResult.Failure -> handleOperationFailure(status.error)
                        is AuthResult.Success -> {
                            applyServerAccountStatus(status.value)
                            if (signin.value && status.value.verificationState == "profile_incomplete") {
                                openProfile()
                            }
                        }
                    }
                }
            }
        }
    }

    private fun showGoogleError(epoch: Long, message: String) {
        if (epoch != authEpoch) return
        _uiState.update { it.copy(isBusy = false, errorMessage = message) }
    }

    fun openProfile() {
        // A late Join refusal must not take over sign-out or account settings.
        if (_uiState.value.stage != AuthStage.AUTHENTICATED_MEETUPS) return
        // Nor may it reopen a form the server already has.
        if (_uiState.value.accountStatus?.verificationState != "profile_incomplete") return
        _uiState.update { it.copy(stage = AuthStage.PROFILE, errorMessage = null, infoBanner = null) }
    }

    fun skipProfile() {
        if (_uiState.value.isBusy) return
        _uiState.update {
            it.copy(
                stage = AuthStage.AUTHENTICATED_MEETUPS,
                errorMessage = null,
                dobInput = "",
                adultDeclarationAccepted = false,
            )
        }
    }

    /** The server decides age, name and declaration rules; its message is shown as is. */
    fun submitProfile() {
        val st = _uiState.value
        if (st.isBusy) return
        val name = st.displayNameInput.trim()
        val dob = st.dobInput.trim()
        // A bad name length and an unreadable date only get a generic request error from the server.
        val localError = when {
            name.isEmpty() || name.length > 100 -> "Display name must be 1 to 100 characters."
            runCatching { java.time.LocalDate.parse(dob) }.isFailure -> "Choose your date of birth."
            else -> null
        }
        if (localError != null) {
            _uiState.update { it.copy(errorMessage = localError) }
            return
        }
        val epoch = authEpoch
        _uiState.update { it.copy(isBusy = true, errorMessage = null) }
        scope.launch {
            val res = repository.completeProfile(name, dob, st.adultDeclarationAccepted)
            if (epoch != authEpoch) return@launch
            // A retry after a lost response finds the profile already saved.
            val failure = (res as? AuthResult.Failure)?.error
                ?.takeUnless { it is AuthFailure.Conflict && it.code == "profile_already_complete" }
            if (failure is AuthFailure.Unauthorized) {
                onSessionUnauthorized()
                return@launch
            }
            if (failure != null) {
                handleOperationFailure(failure)
                return@launch
            }
            // The form is kept until the status read works, so Continue can retry it.
            val status = repository.getAccountStatus()
            if (epoch != authEpoch) return@launch
            when (status) {
                is AuthResult.Success -> {
                    _uiState.update { it.copy(dobInput = "", adultDeclarationAccepted = false) }
                    applyServerAccountStatus(status.value)
                }
                is AuthResult.Failure -> if (status.error is AuthFailure.Unauthorized) {
                    onSessionUnauthorized()
                } else {
                    handleOperationFailure(status.error)
                }
            }
        }
    }

    fun startCreateAccount() {
        advanceEpochAndClearPending()
        _uiState.update {
            it.copy(
                stage = AuthStage.DOB_DECLARATION,
                errorMessage = null,
                infoBanner = null,
                otpCodeInput = "",
                generatedRecoveryCodes = emptyList(),
                recoveryCodesAcknowledged = false,
                hasPendingSessionSave = false,
                pendingSessionOneTimeWarning = false,
            )
        }
    }

    fun startSignIn() {
        advanceEpochAndClearPending()
        _uiState.update {
            it.copy(
                stage = AuthStage.SIGN_IN,
                errorMessage = null,
                infoBanner = null,
                otpCodeInput = "",
                recoveryCodeInput = "",
                hasPendingSessionSave = false,
                pendingSessionOneTimeWarning = false,
            )
        }
    }

    fun startAccountRecovery() {
        advanceEpochAndClearPending()
        _uiState.update {
            it.copy(
                stage = AuthStage.RESTRICTED_RECOVERY,
                errorMessage = null,
                infoBanner = null,
                otpCodeInput = "",
                recoveryCodeInput = "",
                recoveryOtpRequested = false,
                hasPendingSessionSave = false,
                pendingSessionOneTimeWarning = false,
            )
        }
    }

    fun updateDisplayName(value: String) {
        _uiState.update { it.copy(displayNameInput = value, errorMessage = null) }
    }

    fun updateDobInput(value: String) {
        _uiState.update { it.copy(dobInput = value, errorMessage = null) }
    }

    fun updateAdultDeclaration(checked: Boolean) {
        _uiState.update { it.copy(adultDeclarationAccepted = checked, errorMessage = null) }
    }

    fun updateCountryCode(value: String) {
        _uiState.update { it.copy(countryCodeInput = value, errorMessage = null) }
    }

    fun updatePhoneNumber(value: String) {
        _uiState.update { it.copy(phoneNumberInput = value, errorMessage = null) }
    }

    fun updateOtpCode(value: String) {
        val maxLen = _uiState.value.otpLength.coerceIn(4, 10)
        val digitsOnly = value.filter { it.isDigit() }.take(maxLen)
        _uiState.update { it.copy(otpCodeInput = digitsOnly, errorMessage = null) }
    }

    fun updateRecoveryCodeInput(value: String) {
        _uiState.update { it.copy(recoveryCodeInput = value, errorMessage = null) }
    }

    fun updateRecoveryCodesAcknowledged(checked: Boolean) {
        _uiState.update { it.copy(recoveryCodesAcknowledged = checked, errorMessage = null) }
    }

    fun selectRecoveryMethod(method: BackupMethod) {
        _uiState.update { it.copy(recoveryMethodChoice = method, errorMessage = null) }
    }

    fun updateRecoveryOldPhone(value: String) {
        _uiState.update { it.copy(recoveryOldPhoneInput = value, errorMessage = null) }
    }

    fun updateDobCorrectionInput(value: String) {
        _uiState.update { it.copy(dobCorrectionInput = value, errorMessage = null) }
    }

    fun updateDobCorrectionReason(value: String) {
        _uiState.update { it.copy(dobCorrectionReasonInput = value, errorMessage = null) }
    }

    fun submitDobAndDeclaration() {
        val st = _uiState.value
        val name = st.displayNameInput.trim()
        if (name.isEmpty()) {
            _uiState.update { it.copy(errorMessage = "Enter your display name.") }
            return
        }
        val dobError = DobValidation.validateLocalDob(st.dobInput)
        if (dobError != null) {
            _uiState.update { it.copy(errorMessage = dobError) }
            return
        }
        if (!st.adultDeclarationAccepted) {
            _uiState.update { it.copy(errorMessage = "Confirm that you are 18 or older to continue.") }
            return
        }

        val epoch = authEpoch
        _uiState.update { it.copy(isBusy = true, errorMessage = null) }
        scope.launch {
            val res = repository.startOnboarding(name, st.dobInput.trim(), true)
            if (epoch != authEpoch) return@launch
            when (res) {
                is AuthResult.Success -> {
                    _uiState.update {
                        it.copy(
                            stage = AuthStage.PHONE_ENTRY,
                            isBusy = false,
                            errorMessage = null,
                        )
                    }
                }
                is AuthResult.Failure -> handleOperationFailure(res.error, oneTimeConsumed = false)
            }
        }
    }

    private fun composeE164(country: String, number: String): String {
        val cc = country.trim().let { if (it.startsWith("+")) it else "+$it" }
        val digits = number.filter { it.isDigit() }
        return "$cc$digits"
    }

    private fun channelLabel(channel: String): String =
        if (channel == "sms") "SMS" else "WhatsApp"

    fun submitOnboardingPhone() {
        val st = _uiState.value
        val e164 = composeE164(st.countryCodeInput, st.phoneNumberInput)
        if (e164.length < 8) {
            _uiState.update { it.copy(errorMessage = "Enter a valid mobile number with country code.") }
            return
        }
        val epoch = authEpoch
        _uiState.update { it.copy(isBusy = true, errorMessage = null) }
        scope.launch {
            val res = repository.requestOnboardingOtp(e164)
            if (epoch != authEpoch) return@launch
            when (res) {
                is AuthResult.Success -> {
                    startCooldown(60)
                    _uiState.update {
                        it.copy(
                            stage = AuthStage.OTP_ENTRY,
                            otpPurpose = OtpPurpose.ONBOARDING_PHONE,
                            activeE164Phone = e164,
                            otpCodeInput = "",
                            otpLength = res.value.otpLength,
                            otpChannel = res.value.channel,
                            isBusy = false,
                            infoBanner = "Enter the ${res.value.otpLength}-digit ${channelLabel(res.value.channel)} code sent to $e164.",
                        )
                    }
                }
                is AuthResult.Failure -> {
                    _uiState.update { it.copy(isBusy = false, errorMessage = failureMessage(res.error)) }
                }
            }
        }
    }

    fun submitSigninPhone() {
        val st = _uiState.value
        val e164 = composeE164(st.countryCodeInput, st.phoneNumberInput)
        if (e164.length < 8) {
            _uiState.update { it.copy(errorMessage = "Enter a valid mobile number with country code.") }
            return
        }
        val epoch = authEpoch
        _uiState.update { it.copy(isBusy = true, errorMessage = null) }
        scope.launch {
            val res = repository.requestSigninOtp(e164)
            if (epoch != authEpoch) return@launch
            when (res) {
                is AuthResult.Success -> {
                    startCooldown(60)
                    _uiState.update {
                        it.copy(
                            stage = AuthStage.OTP_ENTRY,
                            otpPurpose = OtpPurpose.SIGN_IN,
                            activeE164Phone = e164,
                            otpCodeInput = "",
                            otpLength = res.value.otpLength,
                            otpChannel = res.value.channel,
                            isBusy = false,
                            infoBanner = "Enter the ${res.value.otpLength}-digit ${channelLabel(res.value.channel)} sign-in code sent to $e164.",
                        )
                    }
                }
                is AuthResult.Failure -> {
                    _uiState.update { it.copy(isBusy = false, errorMessage = failureMessage(res.error)) }
                }
            }
        }
    }

    fun resendOtp() {
        val st = _uiState.value
        if (st.resendCooldownSeconds > 0 || st.isBusy) return
        val epoch = authEpoch
        _uiState.update { it.copy(isBusy = true, errorMessage = null) }
        scope.launch {
            val res = when (st.otpPurpose) {
                OtpPurpose.ONBOARDING_PHONE -> repository.requestOnboardingOtp(st.activeE164Phone)
                OtpPurpose.SIGN_IN -> repository.requestSigninOtp(st.activeE164Phone)
                OtpPurpose.RECOVERY_PHONE_REPLACE -> repository.requestPhoneReplaceOtp(st.activeE164Phone)
            }
            if (epoch != authEpoch) return@launch
            when (res) {
                is AuthResult.Success -> {
                    startCooldown(60)
                    _uiState.update {
                        it.copy(
                            isBusy = false,
                            otpCodeInput = "",
                            otpLength = res.value.otpLength,
                            otpChannel = res.value.channel,
                            infoBanner = "Resent the ${res.value.otpLength}-digit ${channelLabel(res.value.channel)} verification code.",
                        )
                    }
                }
                is AuthResult.Failure -> {
                    _uiState.update { it.copy(isBusy = false, errorMessage = failureMessage(res.error)) }
                }
            }
        }
    }

    fun submitOtpVerification() {
        val st = _uiState.value
        val code = st.otpCodeInput.trim()
        val expectedLength = st.otpLength.coerceIn(4, 10)
        if (code.length != expectedLength) {
            _uiState.update { it.copy(errorMessage = "Enter the $expectedLength-digit verification code.") }
            return
        }
        val epoch = authEpoch
        _uiState.update { it.copy(isBusy = true, errorMessage = null) }
        scope.launch {
            when (st.otpPurpose) {
                OtpPurpose.ONBOARDING_PHONE -> {
                    val res = repository.verifyOnboardingOtp(st.activeE164Phone, code)
                    if (epoch != authEpoch) return@launch
                    when (res) {
                        is AuthResult.Success -> _uiState.update {
                            it.copy(
                                stage = AuthStage.BACKUP_SETUP,
                                isBusy = false,
                                errorMessage = null,
                                infoBanner = null,
                            )
                        }
                        is AuthResult.Failure -> handleOperationFailure(res.error, oneTimeConsumed = false)
                    }
                }
                OtpPurpose.SIGN_IN -> {
                    val res = repository.verifySigninOtp(st.activeE164Phone, code)
                    if (epoch != authEpoch) return@launch
                    when (res) {
                        is AuthResult.Success -> {
                            val nextStage = if (res.value.nextStep == "backup_setup") {
                                AuthStage.BACKUP_SETUP
                            } else {
                                AuthStage.NEW_DEVICE_BACKUP
                            }
                            _uiState.update {
                                it.copy(
                                    stage = nextStage,
                                    expectedBackupMethod = res.value.backupMethod,
                                    isBusy = false,
                                    errorMessage = null,
                                    infoBanner = null,
                                    recoveryCodeInput = "",
                                )
                            }
                        }
                        is AuthResult.Failure -> handleOperationFailure(res.error, oneTimeConsumed = false)
                    }
                }
                OtpPurpose.RECOVERY_PHONE_REPLACE -> Unit
            }
        }
    }

    fun chooseGoogleBackup() {
        _uiState.update { it.copy(stage = AuthStage.GOOGLE_LINK, errorMessage = null, infoBanner = null) }
    }

    fun backToBackupSetup() {
        _uiState.update { it.copy(stage = AuthStage.BACKUP_SETUP, errorMessage = null, infoBanner = null) }
    }

    fun chooseRecoveryCodesBackup() {
        _uiState.update {
            it.copy(
                isBusy = true,
                errorMessage = null,
                generatedRecoverySetId = null,
                generatedRecoveryCodes = emptyList(),
                recoveryCodesAcknowledged = false,
            )
        }
        scope.launch {
            when (val res = repository.generateRecoveryCodes()) {
                is AuthResult.Success -> _uiState.update {
                    it.copy(
                        stage = AuthStage.RECOVERY_CODE_SETUP,
                        generatedRecoverySetId = res.value.setId,
                        generatedRecoveryCodes = res.value.codes,
                        recoveryCodesAcknowledged = false,
                        isBusy = false,
                    )
                }
                is AuthResult.Failure -> _uiState.update {
                    it.copy(isBusy = false, errorMessage = failureMessage(res.error))
                }
            }
        }
    }

    fun linkGoogleBackupNow() {
        _uiState.update { it.copy(isBusy = true, errorMessage = null) }
        scope.launch {
            val nonceRes = repository.issueNonce("link_google")
            if (nonceRes is AuthResult.Failure) {
                _uiState.update { it.copy(isBusy = false, errorMessage = failureMessage(nonceRes.error)) }
                return@launch
            }
            val nonce = (nonceRes as AuthResult.Success).value
            when (val tokenRes = googleSignInProvider.acquireIdToken(nonce)) {
                is GoogleSignInResult.Token -> {
                    when (val linkRes = repository.linkGoogleBackup(tokenRes.idToken, nonce)) {
                        is AuthResult.Success -> refreshStatusAndEnterMeetups()
                        is AuthResult.Failure -> _uiState.update {
                            it.copy(isBusy = false, errorMessage = failureMessage(linkRes.error))
                        }
                    }
                }
                is GoogleSignInResult.Unavailable -> _uiState.update {
                    it.copy(isBusy = false, errorMessage = tokenRes.message)
                }
                is GoogleSignInResult.Failed -> _uiState.update {
                    it.copy(isBusy = false, errorMessage = tokenRes.message)
                }
                GoogleSignInResult.Cancelled -> _uiState.update {
                    it.copy(isBusy = false, errorMessage = "Google Sign-In was cancelled.")
                }
            }
        }
    }

    fun acknowledgeRecoveryCodesDone() {
        val state = _uiState.value
        val setId = state.generatedRecoverySetId
        if (setId.isNullOrBlank()) {
            _uiState.update {
                it.copy(errorMessage = "Generate your recovery codes before confirming.")
            }
            return
        }
        if (!state.recoveryCodesAcknowledged) {
            _uiState.update {
                it.copy(errorMessage = "Confirm you have saved your recovery codes before continuing.")
            }
            return
        }
        _uiState.update { it.copy(isBusy = true, errorMessage = null) }
        scope.launch {
            when (val res = repository.acknowledgeRecoveryCodes(setId)) {
                is AuthResult.Success -> refreshStatusAndEnterMeetups()
                is AuthResult.Failure -> _uiState.update {
                    it.copy(isBusy = false, errorMessage = failureMessage(res.error))
                }
            }
        }
    }

    fun verifyNewDeviceWithGoogle() {
        val epoch = authEpoch
        _uiState.update { it.copy(isBusy = true, errorMessage = null) }
        scope.launch {
            val nonceRes = repository.issueNonce("new_device_backup")
            if (epoch != authEpoch) return@launch
            if (nonceRes is AuthResult.Failure) {
                _uiState.update { it.copy(isBusy = false, errorMessage = failureMessage(nonceRes.error)) }
                return@launch
            }
            val nonce = (nonceRes as AuthResult.Success).value
            when (val tokenRes = googleSignInProvider.acquireIdToken(nonce)) {
                is GoogleSignInResult.Token -> {
                    val res = repository.verifyNewDeviceBackup(googleIdToken = tokenRes.idToken, nonce = nonce)
                    if (epoch != authEpoch) return@launch
                    when (res) {
                        is AuthResult.Success -> refreshStatusAndEnterMeetups()
                        is AuthResult.Failure -> handleOperationFailure(res.error, oneTimeConsumed = false)
                    }
                }
                is GoogleSignInResult.Unavailable -> _uiState.update {
                    it.copy(isBusy = false, errorMessage = tokenRes.message)
                }
                is GoogleSignInResult.Failed -> _uiState.update {
                    it.copy(isBusy = false, errorMessage = tokenRes.message)
                }
                GoogleSignInResult.Cancelled -> _uiState.update {
                    it.copy(isBusy = false, errorMessage = "Google verification was cancelled.")
                }
            }
        }
    }

    fun verifyNewDeviceWithRecoveryCode() {
        val code = _uiState.value.recoveryCodeInput.trim()
        if (code.isEmpty()) {
            _uiState.update { it.copy(errorMessage = "Enter one of your saved recovery codes.") }
            return
        }
        val epoch = authEpoch
        _uiState.update { it.copy(isBusy = true, errorMessage = null) }
        scope.launch {
            val res = repository.verifyNewDeviceBackup(recoveryCode = code)
            if (epoch != authEpoch) return@launch
            when (res) {
                is AuthResult.Success -> refreshStatusAndEnterMeetups()
                is AuthResult.Failure -> _uiState.update {
                    it.copy(isBusy = false, errorMessage = failureMessage(res.error))
                }
            }
        }
    }

    fun startRestrictedRecoverySession() {
        val st = _uiState.value
        val epoch = authEpoch
        _uiState.update { it.copy(isBusy = true, errorMessage = null) }
        scope.launch {
            if (st.recoveryMethodChoice == BackupMethod.GOOGLE) {
                val nonceRes = repository.issueNonce("recovery_start")
                if (epoch != authEpoch) return@launch
                if (nonceRes is AuthResult.Failure) {
                    _uiState.update { it.copy(isBusy = false, errorMessage = failureMessage(nonceRes.error)) }
                    return@launch
                }
                val nonce = (nonceRes as AuthResult.Success).value
                when (val tokenRes = googleSignInProvider.acquireIdToken(nonce)) {
                    is GoogleSignInResult.Token -> {
                        val res = repository.startRecovery(
                            method = BackupMethod.GOOGLE,
                            googleIdToken = tokenRes.idToken,
                            nonce = nonce,
                        )
                        if (epoch != authEpoch) return@launch
                        when (res) {
                            is AuthResult.Success -> refreshStatusForRestrictedRecovery()
                            is AuthResult.Failure -> handleOperationFailure(res.error, oneTimeConsumed = false)
                        }
                    }
                    is GoogleSignInResult.Unavailable -> _uiState.update {
                        it.copy(isBusy = false, errorMessage = tokenRes.message)
                    }
                    is GoogleSignInResult.Failed -> _uiState.update {
                        it.copy(isBusy = false, errorMessage = tokenRes.message)
                    }
                    GoogleSignInResult.Cancelled -> _uiState.update {
                        it.copy(isBusy = false, errorMessage = "Google verification was cancelled.")
                    }
                }
            } else {
                val oldPhone = composeE164(st.countryCodeInput, st.recoveryOldPhoneInput)
                val code = st.recoveryCodeInput.trim()
                if (oldPhone.length < 8 || code.isEmpty()) {
                    _uiState.update {
                        it.copy(isBusy = false, errorMessage = "Enter your previous mobile number and a recovery code.")
                    }
                    return@launch
                }
                val res = repository.startRecovery(
                    method = BackupMethod.RECOVERY_CODES,
                    phoneE164 = oldPhone,
                    recoveryCode = code,
                )
                if (epoch != authEpoch) return@launch
                when (res) {
                    is AuthResult.Success -> refreshStatusForRestrictedRecovery()
                    is AuthResult.Failure -> handleOperationFailure(res.error, oneTimeConsumed = true)
                }
            }
        }
    }

    private suspend fun refreshStatusForRestrictedRecovery() {
        when (val statusRes = repository.getAccountStatus()) {
            is AuthResult.Success -> _uiState.update {
                it.copy(
                    stage = AuthStage.RESTRICTED_RECOVERY,
                    accountStatus = statusRes.value,
                    isBusy = false,
                    errorMessage = null,
                    recoveryOtpRequested = false,
                    otpCodeInput = "",
                )
            }
            is AuthResult.Failure -> _uiState.update {
                it.copy(isBusy = false, errorMessage = failureMessage(statusRes.error))
            }
        }
    }

    fun requestPhoneReplaceOtp() {
        val st = _uiState.value
        val newE164 = composeE164(st.countryCodeInput, st.phoneNumberInput)
        if (newE164.length < 8) {
            _uiState.update { it.copy(errorMessage = "Enter your new mobile number.") }
            return
        }
        val epoch = authEpoch
        _uiState.update { it.copy(isBusy = true, errorMessage = null) }
        scope.launch {
            val res = repository.requestPhoneReplaceOtp(newE164)
            if (epoch != authEpoch) return@launch
            when (res) {
                is AuthResult.Success -> {
                    startCooldown(60)
                    _uiState.update {
                        it.copy(
                            isBusy = false,
                            activeE164Phone = newE164,
                            recoveryOtpRequested = true,
                            otpPurpose = OtpPurpose.RECOVERY_PHONE_REPLACE,
                            otpCodeInput = "",
                            otpLength = res.value.otpLength,
                            otpChannel = res.value.channel,
                            infoBanner = "Enter the ${res.value.otpLength}-digit ${channelLabel(res.value.channel)} code sent to $newE164.",
                        )
                    }
                }
                is AuthResult.Failure -> _uiState.update {
                    it.copy(isBusy = false, errorMessage = failureMessage(res.error))
                }
            }
        }
    }

    fun submitPhoneReplace() {
        val st = _uiState.value
        val code = st.otpCodeInput.trim()
        val expectedLength = st.otpLength.coerceIn(4, 10)
        if (code.length != expectedLength) {
            _uiState.update { it.copy(errorMessage = "Enter the $expectedLength-digit verification code.") }
            return
        }
        val epoch = authEpoch
        _uiState.update { it.copy(isBusy = true, errorMessage = null) }
        scope.launch {
            val res = repository.completePhoneReplace(st.activeE164Phone, code)
            if (epoch != authEpoch) return@launch
            when (res) {
                is AuthResult.Success -> refreshStatusAndEnterMeetups()
                is AuthResult.Failure -> handleOperationFailure(res.error, oneTimeConsumed = true)
            }
        }
    }

    fun openDobCorrection() {
        _uiState.update {
            it.copy(
                stage = AuthStage.DOB_CORRECTION,
                errorMessage = null,
                dobCorrectionSubmittedId = null,
            )
        }
    }

    fun submitDobCorrection() {
        val st = _uiState.value
        val dobErr = DobValidation.validateLocalDob(st.dobCorrectionInput)
        if (dobErr != null) {
            _uiState.update { it.copy(errorMessage = dobErr) }
            return
        }
        val reason = st.dobCorrectionReasonInput.trim()
        if (reason.isEmpty()) {
            _uiState.update { it.copy(errorMessage = "Describe why you are requesting a date-of-birth correction.") }
            return
        }
        _uiState.update { it.copy(isBusy = true, errorMessage = null) }
        scope.launch {
            when (val res = repository.submitDobCorrectionRequest(st.dobCorrectionInput.trim(), reason)) {
                is AuthResult.Success -> {
                    val refreshed = repository.getAccountStatus()
                    val latestStatus = (refreshed as? AuthResult.Success)?.value ?: _uiState.value.accountStatus
                    _uiState.update {
                        it.copy(
                            isBusy = false,
                            accountStatus = latestStatus,
                            dobCorrectionSubmittedId = res.value.requestId,
                            infoBanner = "Correction request submitted for manual review. One request is allowed every 30 days.",
                        )
                    }
                }
                is AuthResult.Failure -> _uiState.update {
                    it.copy(isBusy = false, errorMessage = failureMessage(res.error))
                }
            }
        }
    }

    fun openSessionManagement() {
        _uiState.update { it.copy(stage = AuthStage.SESSION_MANAGEMENT, isBusy = true, errorMessage = null) }
        scope.launch {
            when (val res = repository.listSessions()) {
                is AuthResult.Success -> _uiState.update {
                    it.copy(isBusy = false, sessions = res.value)
                }
                is AuthResult.Failure -> _uiState.update {
                    it.copy(isBusy = false, errorMessage = failureMessage(res.error))
                }
            }
        }
    }

    fun revokeOtherSessions() {
        _uiState.update { it.copy(isBusy = true, errorMessage = null) }
        scope.launch {
            when (val res = repository.revokeOtherSessions()) {
                is AuthResult.Success -> {
                    val refreshed = repository.listSessions()
                    _uiState.update {
                        it.copy(
                            isBusy = false,
                            sessions = (refreshed as? AuthResult.Success)?.value ?: it.sessions,
                            infoBanner = "Other sessions have been signed out.",
                        )
                    }
                }
                is AuthResult.Failure -> _uiState.update {
                    it.copy(isBusy = false, errorMessage = failureMessage(res.error))
                }
            }
        }
    }

    fun returnToMeetups() {
        val target = _uiState.value.accountStatus?.let(::stageFor) ?: AuthStage.WELCOME
        _uiState.update {
            it.copy(
                stage = target,
                errorMessage = null,
                infoBanner = null,
            )
        }
    }

    fun refreshAccountStatus() {
        val epoch = authEpoch
        _uiState.update { it.copy(isBusy = true, errorMessage = null) }
        scope.launch {
            val res = repository.getAccountStatus()
            if (epoch != authEpoch) return@launch
            when (res) {
                is AuthResult.Success -> applyServerAccountStatus(res.value)
                is AuthResult.Failure -> handleOperationFailure(res.error, oneTimeConsumed = false)
            }
        }
    }

    fun logout() {
        val current = _uiState.value
        val origin = if (current.stage == AuthStage.SIGNING_OUT) {
            current.logoutOriginStage
        } else {
            current.stage
        }
        val epoch = advanceEpochAndClearPending()
        _uiState.update {
            it.copy(
                stage = AuthStage.SIGNING_OUT,
                isBusy = true,
                errorMessage = null,
                infoBanner = null,
                logoutOriginStage = origin,
                logoutUncertain = false,
                hasPendingSessionSave = false,
                pendingSessionOneTimeWarning = false,
            )
        }
        scope.launch {
            val res = repository.logout()
            if (epoch != authEpoch) return@launch
            when (res) {
                is AuthResult.Success -> {
                    _uiState.update {
                        AuthUiState(stage = AuthStage.WELCOME, isBusy = false, infoBanner = "Signed out.")
                    }
                }
                is AuthResult.Failure -> _uiState.update {
                    val msg = when (val err = res.error) {
                        is AuthFailure.LocalStorageFailure -> err.message
                        else -> "We could not confirm sign-out on the server (${failureMessage(err)}). You can retry sign out, sign out on this device anyway, or return."
                    }
                    it.copy(
                        stage = AuthStage.SIGNING_OUT,
                        isBusy = false,
                        logoutUncertain = true,
                        errorMessage = msg,
                    )
                }
            }
        }
    }

    fun forceLocalSignOut() {
        if (!sessionStore.clearAuthCredentials()) {
            _uiState.update {
                it.copy(
                    isBusy = false,
                    errorMessage = "Could not clear encrypted local credentials on this device.",
                )
            }
            return
        }
        advanceEpochAndClearPending()
        _uiState.update {
            AuthUiState(
                stage = AuthStage.WELCOME,
                isBusy = false,
                infoBanner = "Signed out on this device. Server session revocation could not be confirmed.",
            )
        }
    }

    fun cancelFailedSignOut() {
        val origin = _uiState.value.logoutOriginStage
        _uiState.update {
            it.copy(
                stage = origin,
                isBusy = false,
                logoutUncertain = false,
                errorMessage = null,
                infoBanner = "Sign-out was cancelled. Retry sign out when connected.",
            )
        }
        if (origin == AuthStage.AUTHENTICATED_MEETUPS || origin == AuthStage.SESSION_MANAGEMENT || origin == AuthStage.AGE_RESTRICTED) {
            val epoch = authEpoch
            scope.launch {
                val check = repository.getAccountStatus()
                if (epoch != authEpoch) return@launch
                if (check is AuthResult.Failure && check.error is AuthFailure.Unauthorized) {
                    onSessionUnauthorized()
                }
            }
        }
    }

    fun retrySavePendingSession() {
        val pending = pendingSaveSession ?: pendingRetention.readPending().first ?: return
        val epoch = authEpoch
        _uiState.update { it.copy(isBusy = true, errorMessage = null) }
        scope.launch {
            if (sessionStore.saveSession(pending)) {
                if (epoch != authEpoch) return@launch
                pendingSaveSession = null
                pendingRetention.clear()
                _uiState.update { it.copy(hasPendingSessionSave = false, pendingSessionOneTimeWarning = false) }
                refreshStatusAndEnterMeetups()
            } else {
                _uiState.update {
                    it.copy(
                        isBusy = false,
                        hasPendingSessionSave = true,
                        errorMessage = "Encrypted storage still could not save your session. Tap Retry saving session.",
                    )
                }
            }
        }
    }

    fun discardPendingSession() {
        advanceEpochAndClearPending()
        _uiState.update {
            it.copy(
                hasPendingSessionSave = false,
                pendingSessionOneTimeWarning = false,
                errorMessage = null,
                infoBanner = "Discarded unsaved session.",
            )
        }
    }

    private fun handleOperationFailure(failure: AuthFailure, oneTimeConsumed: Boolean = false) {
        if (failure is AuthFailure.LocalStorageFailure && failure.pendingSession != null) {
            pendingSaveSession = failure.pendingSession
            pendingRetention.savePending(failure.pendingSession, oneTimeCredentialConsumed = oneTimeConsumed)
        }
        _uiState.update {
            it.copy(
                isBusy = false,
                hasPendingSessionSave = pendingSaveSession != null,
                pendingSessionOneTimeWarning = (pendingSaveSession != null && oneTimeConsumed) || it.pendingSessionOneTimeWarning,
                errorMessage = failureMessage(failure),
            )
        }
    }

    fun deleteAccount() {
        val epoch = advanceEpochAndClearPending()
        _uiState.update { it.copy(isBusy = true, errorMessage = null) }
        scope.launch {
            val res = repository.deleteAccount()
            if (epoch != authEpoch) return@launch
            when (res) {
                is AuthResult.Success -> {
                    if (!sessionStore.clearAuthCredentials()) {
                        _uiState.update {
                            it.copy(
                                isBusy = false,
                                errorMessage = "Account deleted on server, but local credentials could not be cleared cleanly.",
                            )
                        }
                    } else {
                        _uiState.update { AuthUiState(stage = AuthStage.WELCOME, isBusy = false, infoBanner = "Account deleted.") }
                    }
                }
                is AuthResult.Failure -> _uiState.update {
                    it.copy(isBusy = false, errorMessage = failureMessage(res.error))
                }
            }
        }
    }

    fun onSessionUnauthorized() {
        advanceEpochAndClearPending()
        sessionStore.clearAuthCredentials()
        _uiState.update {
            AuthUiState(
                stage = AuthStage.WELCOME,
                isBusy = false,
                errorMessage = "Your session ended. Sign in to continue.",
            )
        }
    }

    private suspend fun refreshStatusAndEnterMeetups() {
        when (val statusRes = repository.getAccountStatus()) {
            is AuthResult.Success -> applyServerAccountStatus(statusRes.value)
            is AuthResult.Failure -> _uiState.update {
                it.copy(isBusy = false, errorMessage = failureMessage(statusRes.error))
            }
        }
    }

    private fun startCooldown(seconds: Int) {
        cooldownJob?.cancel()
        cooldownJob = scope.launch {
            var remaining = seconds
            while (remaining > 0) {
                _uiState.update { it.copy(resendCooldownSeconds = remaining) }
                delay(1000L)
                remaining -= 1
            }
            _uiState.update { it.copy(resendCooldownSeconds = 0) }
        }
    }

    private fun failureMessage(failure: AuthFailure): String = when (failure) {
        is AuthFailure.Offline -> failure.message
        is AuthFailure.Unconfigured -> failure.message
        is AuthFailure.Unauthorized -> failure.message
        is AuthFailure.Forbidden -> failure.message
        is AuthFailure.Conflict -> failure.message
        is AuthFailure.RateLimited -> failure.message
        is AuthFailure.Validation -> failure.message
        is AuthFailure.ServerError -> failure.message
        is AuthFailure.LocalStorageFailure -> failure.message
    }
}
