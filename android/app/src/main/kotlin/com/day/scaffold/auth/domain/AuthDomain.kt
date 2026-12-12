package com.day.scaffold.auth.domain

import java.time.LocalDate

enum class AuthStage {
    CHECKING_SESSION,
    UNCONFIGURED,
    WELCOME,
    PROFILE,
    DOB_DECLARATION,
    PHONE_ENTRY,
    OTP_ENTRY,
    BACKUP_SETUP,
    GOOGLE_LINK,
    RECOVERY_CODE_SETUP,
    SIGN_IN,
    NEW_DEVICE_BACKUP,
    RESTRICTED_RECOVERY,
    AUTHENTICATED_MEETUPS,
    AGE_RESTRICTED,
    DOB_CORRECTION,
    SESSION_MANAGEMENT,
    SIGNING_OUT,
}

enum class OtpPurpose {
    ONBOARDING_PHONE,
    SIGN_IN,
    RECOVERY_PHONE_REPLACE,
}

enum class BackupMethod {
    GOOGLE,
    RECOVERY_CODES,
}

data class StoredAuthSession(
    val baseUrl: String,
    val sessionToken: String,
    val accountId: String? = null,
    val sessionId: String? = null,
)

interface PendingSessionRetention {
    fun savePending(session: StoredAuthSession?, oneTimeCredentialConsumed: Boolean)
    fun readPending(): Pair<StoredAuthSession?, Boolean>
    fun clear()
}

class InMemoryPendingSessionRetention : PendingSessionRetention {
    @Volatile
    private var snapshot: StoredAuthSession? = null
    @Volatile
    private var oneTime: Boolean = false

    override fun savePending(session: StoredAuthSession?, oneTimeCredentialConsumed: Boolean) {
        snapshot = session
        oneTime = oneTimeCredentialConsumed && session != null
    }

    override fun readPending(): Pair<StoredAuthSession?, Boolean> = snapshot to oneTime

    override fun clear() {
        snapshot = null
        oneTime = false
    }
}

sealed interface SessionReadResult {
    data class Loaded(val session: StoredAuthSession?) : SessionReadResult
    data class Failed(val message: String) : SessionReadResult
}

interface SessionStore {
    fun readSession(): SessionReadResult = SessionReadResult.Loaded(currentSession())
    fun currentSession(): StoredAuthSession?
    fun saveSession(session: StoredAuthSession): Boolean
    fun clearAuthCredentials(): Boolean
}

data class DobCorrectionStatusSummary(
    val requestId: String,
    val status: String,
    val createdAt: String,
    val reviewedAt: String?,
    val outcomeMessage: String,
)

data class AccountStatus(
    val accountId: String,
    val sessionId: String?,
    val displayName: String,
    val declaredAge: Int?,
    val mobileVerified: Boolean,
    val backupEstablished: Boolean,
    val backupMethod: BackupMethod?,
    val backupVerified: Boolean,
    val sessionScope: String,
    val accessEligible: Boolean,
    val verificationState: String = "eligible",
    val latestDobCorrection: DobCorrectionStatusSummary? = null,
)

data class OnboardingStartOutcome(
    val accountId: String,
    val sessionToken: String,
    val sessionId: String,
    val calculatedAge: Int,
)

data class OtpDispatchOutcome(
    val challengeId: String,
    val expiresInSeconds: Int,
    val otpLength: Int = 6,
    val channel: String = "whatsapp",
)

data class SigninVerifyOutcome(
    val accountId: String,
    val sessionToken: String,
    val sessionId: String,
    val backupVerificationRequired: Boolean,
    val backupMethod: BackupMethod?,
    val nextStep: String,
)

data class RecoveryCodesOutcome(
    val setId: String,
    val codes: List<String>,
)

data class RecoveryStartOutcome(
    val sessionToken: String,
    val sessionId: String,
)

data class PhoneReplaceOutcome(
    val sessionToken: String,
    val sessionId: String,
)

data class SessionInfo(
    val sessionId: String,
    val sessionScope: String,
    val backupVerified: Boolean,
    val createdAt: String,
    val expiresAt: String,
    val isCurrent: Boolean,
)

data class DobCorrectionOutcome(
    val requestId: String,
    val status: String,
)

sealed interface AuthFailure {
    data class Offline(val message: String) : AuthFailure
    data class Unconfigured(val message: String) : AuthFailure
    data class Unauthorized(val code: String, val message: String) : AuthFailure
    data class Forbidden(val code: String, val message: String) : AuthFailure
    data class Conflict(val code: String, val message: String) : AuthFailure
    data class RateLimited(val message: String) : AuthFailure
    data class Validation(val code: String, val message: String) : AuthFailure
    data class ServerError(val code: String, val message: String) : AuthFailure
    data class LocalStorageFailure(
        val message: String,
        val serverCommitted: Boolean = false,
        val pendingSession: StoredAuthSession? = null,
    ) : AuthFailure
}

sealed interface AuthResult<out T> {
    data class Success<T>(val value: T) : AuthResult<T>
    data class Failure(val error: AuthFailure) : AuthResult<Nothing>
}

sealed interface GoogleSignInResult {
    data class Token(val idToken: String) : GoogleSignInResult
    data class Unavailable(val message: String) : GoogleSignInResult
    data class Failed(val message: String) : GoogleSignInResult
    data object Cancelled : GoogleSignInResult
}

interface GoogleSignInProvider {
    suspend fun acquireIdToken(nonce: String): GoogleSignInResult
}

class UnconfiguredGoogleSignInProvider : GoogleSignInProvider {
    override suspend fun acquireIdToken(nonce: String): GoogleSignInResult =
        GoogleSignInResult.Unavailable(
            "Google Sign-In is not configured for this build.",
        )
}

interface AuthRepository {
    suspend fun getAccountStatus(): AuthResult<AccountStatus>
    suspend fun issueGoogleSigninNonce(): AuthResult<String>
    /** Saves the returned session; success value is true when the profile is still needed. */
    suspend fun signInWithGoogle(idToken: String, nonce: String): AuthResult<Boolean>
    suspend fun completeProfile(
        displayName: String,
        declaredDobIso: String,
        adultDeclarationAccepted: Boolean,
    ): AuthResult<Unit>
    suspend fun startOnboarding(
        displayName: String,
        declaredDobIso: String,
        adultDeclarationAccepted: Boolean,
    ): AuthResult<OnboardingStartOutcome>
    suspend fun requestOnboardingOtp(phoneE164: String): AuthResult<OtpDispatchOutcome>
    suspend fun verifyOnboardingOtp(phoneE164: String, otpCode: String): AuthResult<Unit>
    suspend fun issueNonce(purpose: String): AuthResult<String>
    suspend fun linkGoogleBackup(idToken: String, nonce: String): AuthResult<Unit>
    suspend fun generateRecoveryCodes(): AuthResult<RecoveryCodesOutcome>
    suspend fun acknowledgeRecoveryCodes(setId: String): AuthResult<Unit>
    suspend fun requestSigninOtp(phoneE164: String): AuthResult<OtpDispatchOutcome>
    suspend fun verifySigninOtp(phoneE164: String, otpCode: String): AuthResult<SigninVerifyOutcome>
    suspend fun verifyNewDeviceBackup(
        googleIdToken: String? = null,
        nonce: String? = null,
        recoveryCode: String? = null,
    ): AuthResult<Unit>
    suspend fun startRecovery(
        method: BackupMethod,
        googleIdToken: String? = null,
        nonce: String? = null,
        phoneE164: String? = null,
        recoveryCode: String? = null,
    ): AuthResult<RecoveryStartOutcome>
    suspend fun requestPhoneReplaceOtp(newPhoneE164: String): AuthResult<OtpDispatchOutcome>
    suspend fun completePhoneReplace(newPhoneE164: String, otpCode: String): AuthResult<PhoneReplaceOutcome>
    suspend fun submitDobCorrectionRequest(requestedDobIso: String, reason: String): AuthResult<DobCorrectionOutcome>
    suspend fun listSessions(): AuthResult<List<SessionInfo>>
    suspend fun revokeOtherSessions(): AuthResult<Unit>
    suspend fun logout(): AuthResult<Unit>
    suspend fun deleteAccount(): AuthResult<Unit>
}

/**
 * Pure pre-submit validation for DOB string (YYYY-MM-DD) and minimum age 18.
 * The backend remains authoritative using the database UTC clock.
 */
object DobValidation {
    fun validateLocalDob(dobIso: String, today: LocalDate = LocalDate.now()): String? {
        val trimmed = dobIso.trim()
        val parsed = try {
            LocalDate.parse(trimmed)
        } catch (_: Exception) {
            return "Enter date of birth as YYYY-MM-DD."
        }
        if (parsed.isAfter(today)) {
            return "Date of birth cannot be in the future."
        }
        if (parsed.year < 1900) {
            return "Enter a valid date of birth."
        }
        val eighteenYearsAgo = today.minusYears(18)
        if (parsed.isAfter(eighteenYearsAgo)) {
            return "You must be 18 or older to use Day."
        }
        return null
    }
}
