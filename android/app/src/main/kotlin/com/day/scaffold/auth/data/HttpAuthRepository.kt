package com.day.scaffold.auth.data

import com.day.scaffold.auth.domain.AccountStatus
import com.day.scaffold.auth.domain.AuthFailure
import com.day.scaffold.auth.domain.AuthRepository
import com.day.scaffold.auth.domain.AuthResult
import com.day.scaffold.auth.domain.BackupMethod
import com.day.scaffold.auth.domain.DobCorrectionOutcome
import com.day.scaffold.auth.domain.DobCorrectionStatusSummary
import com.day.scaffold.auth.domain.OnboardingStartOutcome
import com.day.scaffold.auth.domain.OtpDispatchOutcome
import com.day.scaffold.auth.domain.PhoneReplaceOutcome
import com.day.scaffold.auth.domain.RecoveryCodesOutcome
import com.day.scaffold.auth.domain.RecoveryStartOutcome
import com.day.scaffold.auth.domain.SessionInfo
import com.day.scaffold.auth.domain.SessionReadResult
import com.day.scaffold.auth.domain.SessionStore
import com.day.scaffold.auth.domain.SigninVerifyOutcome
import com.day.scaffold.auth.domain.StoredAuthSession
import com.day.scaffold.meetup.data.SimpleJsonParser
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import java.io.IOException
import java.net.HttpURLConnection
import java.net.URL

class HttpAuthRepository(
    private val sessionStore: SessionStore,
    private val connectTimeoutMs: Int = 3000,
    private val readTimeoutMs: Int = 5000,
) : AuthRepository {

    private class MalformedAuthPayload(message: String) : IllegalArgumentException(message)

    override suspend fun getAccountStatus(): AuthResult<AccountStatus> =
        execute("GET", "/auth/v1/account/status", requireToken = true, payload = null) { body ->
            val rawDobCorr = body["latest_dob_correction"] as? Map<*, *>
            @Suppress("UNCHECKED_CAST")
            val dobMap = rawDobCorr as? Map<String, Any?>
            val dobSummary = dobMap?.let {
                DobCorrectionStatusSummary(
                    requestId = requireString(it, "request_id"),
                    status = requireString(it, "status"),
                    createdAt = requireString(it, "created_at"),
                    reviewedAt = optionalString(it, "reviewed_at"),
                    outcomeMessage = requireString(it, "outcome_message"),
                )
            }
            AccountStatus(
                accountId = requireString(body, "account_id"),
                sessionId = optionalString(body, "session_id"),
                // Null until a Google-first account completes its profile.
                displayName = optionalString(body, "display_name").orEmpty(),
                declaredAge = optionalInt(body, "declared_age"),
                mobileVerified = requireBool(body, "mobile_verified"),
                backupEstablished = requireBool(body, "backup_established"),
                backupMethod = parseBackupMethod(optionalString(body, "backup_method")),
                backupVerified = requireBool(body, "backup_verified"),
                sessionScope = requireString(body, "session_scope"),
                accessEligible = requireBool(body, "access_eligible"),
                verificationState = optionalString(body, "verification_state") ?: "eligible",
                latestDobCorrection = dobSummary,
            )
        }

    override suspend fun issueGoogleSigninNonce(): AuthResult<String> =
        execute("POST", "/auth/v1/signin/google/nonce", requireToken = false, payload = emptyMap()) { body ->
            requireString(body, "nonce")
        }

    override suspend fun signInWithGoogle(idToken: String, nonce: String): AuthResult<Boolean> {
        var requestSession: StoredAuthSession? = null
        var pending: StoredAuthSession? = null
        val res = execute(
            "POST",
            "/auth/v1/signin/google",
            requireToken = false,
            payload = mapOf("id_token" to idToken, "nonce" to nonce),
            onSession = { requestSession = it },
        ) { body ->
            pending = StoredAuthSession(
                baseUrl = checkNotNull(requestSession).baseUrl,
                sessionToken = requireString(body, "session_token"),
                accountId = requireString(body, "account_id"),
                sessionId = requireString(body, "session_id"),
            )
            requireString(body, "next_step") == "profile"
        }
        if (res is AuthResult.Success && !sessionStore.saveSession(checkNotNull(pending))) {
            return AuthResult.Failure(
                AuthFailure.LocalStorageFailure(
                    "Signed in on server, but encrypted storage failed to save your session. Tap Retry saving session.",
                    serverCommitted = true,
                    pendingSession = pending,
                )
            )
        }
        return res
    }

    override suspend fun completeProfile(
        displayName: String,
        declaredDobIso: String,
        adultDeclarationAccepted: Boolean,
    ): AuthResult<Unit> = execute(
        "POST",
        "/auth/v1/profile/complete",
        requireToken = true,
        payload = mapOf(
            "display_name" to displayName,
            "declared_dob" to declaredDobIso,
            "adult_declaration_accepted" to adultDeclarationAccepted,
        ),
    ) { Unit }

    override suspend fun startOnboarding(
        displayName: String,
        declaredDobIso: String,
        adultDeclarationAccepted: Boolean,
    ): AuthResult<OnboardingStartOutcome> {
        val req = mapOf(
            "display_name" to displayName,
            "declared_dob" to declaredDobIso,
            "adult_declaration_accepted" to adultDeclarationAccepted,
        )
        var requestSession: StoredAuthSession? = null
        val res = execute("POST", "/auth/v1/onboarding/start", requireToken = false, payload = req, onSession = { requestSession = it }) { body ->
            OnboardingStartOutcome(
                accountId = requireString(body, "account_id"),
                sessionToken = requireString(body, "session_token"),
                sessionId = requireString(body, "session_id"),
                calculatedAge = requireInt(body, "calculated_age"),
            )
        }
        if (res is AuthResult.Success) {
            val base = checkNotNull(requestSession).baseUrl
            val pending = StoredAuthSession(
                baseUrl = base,
                sessionToken = res.value.sessionToken,
                accountId = res.value.accountId,
                sessionId = res.value.sessionId,
            )
            if (!sessionStore.saveSession(pending)) {
                return AuthResult.Failure(
                    AuthFailure.LocalStorageFailure(
                        "Onboarding started on server, but encrypted storage failed to save your session. Tap Retry saving session.",
                        serverCommitted = true,
                        pendingSession = pending,
                    )
                )
            }
        }
        return res
    }

    override suspend fun requestOnboardingOtp(phoneE164: String): AuthResult<OtpDispatchOutcome> =
        execute(
            "POST",
            "/auth/v1/onboarding/phone/request-otp",
            requireToken = true,
            payload = mapOf("phone_e164" to phoneE164),
        ) { body ->
            OtpDispatchOutcome(
                challengeId = requireString(body, "challenge_id"),
                expiresInSeconds = requireInt(body, "expires_in_seconds"),
                otpLength = requireOtpLength(body),
                channel = optionalString(body, "channel") ?: "whatsapp",
            )
        }

    override suspend fun verifyOnboardingOtp(phoneE164: String, otpCode: String): AuthResult<Unit> =
        execute(
            "POST",
            "/auth/v1/onboarding/phone/verify-otp",
            requireToken = true,
            payload = mapOf("phone_e164" to phoneE164, "otp_code" to otpCode),
        ) { Unit }

    override suspend fun issueNonce(purpose: String): AuthResult<String> =
        execute(
            "POST",
            "/auth/v1/auth/nonce",
            requireToken = purpose != "recovery_start",
            payload = mapOf("purpose" to purpose),
        ) { body ->
            requireString(body, "nonce")
        }

    override suspend fun linkGoogleBackup(idToken: String, nonce: String): AuthResult<Unit> =
        execute(
            "POST",
            "/auth/v1/onboarding/backup/link-google",
            requireToken = true,
            payload = mapOf("id_token" to idToken, "nonce" to nonce),
        ) { Unit }

    override suspend fun generateRecoveryCodes(): AuthResult<RecoveryCodesOutcome> =
        execute(
            "POST",
            "/auth/v1/onboarding/backup/recovery-codes/generate",
            requireToken = true,
            payload = emptyMap(),
        ) { body ->
            val rawList = body["recovery_codes"] as? List<*>
                ?: throw MalformedAuthPayload("missing recovery_codes")
            val codes = rawList.map { item ->
                (item as? String)?.takeIf { it.isNotBlank() }
                    ?: throw MalformedAuthPayload("invalid recovery code item")
            }
            RecoveryCodesOutcome(
                setId = requireString(body, "set_id"),
                codes = codes,
            )
        }

    override suspend fun acknowledgeRecoveryCodes(setId: String): AuthResult<Unit> =
        execute(
            "POST",
            "/auth/v1/onboarding/backup/recovery-codes/acknowledge",
            requireToken = true,
            payload = mapOf("set_id" to setId),
        ) { Unit }

    override suspend fun requestSigninOtp(phoneE164: String): AuthResult<OtpDispatchOutcome> =
        execute(
            "POST",
            "/auth/v1/signin/request-otp",
            requireToken = false,
            payload = mapOf("phone_e164" to phoneE164),
        ) { body ->
            OtpDispatchOutcome(
                challengeId = requireString(body, "challenge_id"),
                expiresInSeconds = requireInt(body, "expires_in_seconds"),
                otpLength = requireOtpLength(body),
                channel = optionalString(body, "channel") ?: "whatsapp",
            )
        }

    override suspend fun verifySigninOtp(
        phoneE164: String,
        otpCode: String,
    ): AuthResult<SigninVerifyOutcome> {
        var requestSession: StoredAuthSession? = null
        val res = execute(
            "POST",
            "/auth/v1/signin/verify-otp",
            requireToken = false,
            payload = mapOf("phone_e164" to phoneE164, "otp_code" to otpCode),
            onSession = { requestSession = it },
        ) { body ->
            SigninVerifyOutcome(
                accountId = requireString(body, "account_id"),
                sessionToken = requireString(body, "session_token"),
                sessionId = requireString(body, "session_id"),
                backupVerificationRequired = requireBool(body, "backup_verification_required"),
                backupMethod = parseBackupMethod(optionalString(body, "backup_method")),
                nextStep = requireString(body, "next_step"),
            )
        }
        if (res is AuthResult.Success) {
            val base = checkNotNull(requestSession).baseUrl
            val pending = StoredAuthSession(
                baseUrl = base,
                sessionToken = res.value.sessionToken,
                accountId = res.value.accountId,
                sessionId = res.value.sessionId,
            )
            if (!sessionStore.saveSession(pending)) {
                return AuthResult.Failure(
                    AuthFailure.LocalStorageFailure(
                        "Signed in on server, but encrypted storage failed to save your session. Tap Retry saving session.",
                        serverCommitted = true,
                        pendingSession = pending,
                    )
                )
            }
        }
        return res
    }

    override suspend fun verifyNewDeviceBackup(
        googleIdToken: String?,
        nonce: String?,
        recoveryCode: String?,
    ): AuthResult<Unit> = execute(
        "POST",
        "/auth/v1/signin/new-device/verify-backup",
        requireToken = true,
        payload = mapOf(
            "google_id_token" to googleIdToken,
            "nonce" to nonce,
            "recovery_code" to recoveryCode,
        ),
    ) { Unit }

    override suspend fun startRecovery(
        method: BackupMethod,
        googleIdToken: String?,
        nonce: String?,
        phoneE164: String?,
        recoveryCode: String?,
    ): AuthResult<RecoveryStartOutcome> {
        var requestSession: StoredAuthSession? = null
        val res = execute(
            "POST",
            "/auth/v1/recovery/start",
            requireToken = false,
            payload = mapOf(
                "method" to if (method == BackupMethod.GOOGLE) "google" else "recovery_codes",
                "google_id_token" to googleIdToken,
                "nonce" to nonce,
                "phone_e164" to phoneE164,
                "recovery_code" to recoveryCode,
            ),
            onSession = { requestSession = it },
        ) { body ->
            RecoveryStartOutcome(
                sessionToken = requireString(body, "session_token"),
                sessionId = requireString(body, "session_id"),
            )
        }
        if (res is AuthResult.Success) {
            val base = checkNotNull(requestSession).baseUrl
            val pending = StoredAuthSession(
                baseUrl = base,
                sessionToken = res.value.sessionToken,
                accountId = null,
                sessionId = res.value.sessionId,
            )
            if (!sessionStore.saveSession(pending)) {
                return AuthResult.Failure(
                    AuthFailure.LocalStorageFailure(
                        "Recovery session created on server, but failed to persist locally. Tap Retry saving session without re-entering your recovery code.",
                        serverCommitted = true,
                        pendingSession = pending,
                    )
                )
            }
        }
        return res
    }

    override suspend fun requestPhoneReplaceOtp(newPhoneE164: String): AuthResult<OtpDispatchOutcome> =
        execute(
            "POST",
            "/auth/v1/recovery/phone-replace/request-otp",
            requireToken = true,
            payload = mapOf("new_phone_e164" to newPhoneE164),
        ) { body ->
            OtpDispatchOutcome(
                challengeId = requireString(body, "challenge_id"),
                expiresInSeconds = requireInt(body, "expires_in_seconds"),
                otpLength = requireOtpLength(body),
                channel = optionalString(body, "channel") ?: "whatsapp",
            )
        }

    override suspend fun completePhoneReplace(
        newPhoneE164: String,
        otpCode: String,
    ): AuthResult<PhoneReplaceOutcome> {
        var requestSession: StoredAuthSession? = null
        val res = execute(
            "POST",
            "/auth/v1/recovery/phone-replace",
            requireToken = true,
            payload = mapOf("new_phone_e164" to newPhoneE164, "otp_code" to otpCode),
            onSession = { requestSession = it },
        ) { body ->
            PhoneReplaceOutcome(
                sessionToken = requireString(body, "session_token"),
                sessionId = requireString(body, "session_id"),
            )
        }
        if (res is AuthResult.Success) {
            val current = checkNotNull(requestSession)
            val pending = StoredAuthSession(
                baseUrl = current.baseUrl,
                sessionToken = res.value.sessionToken,
                accountId = current.accountId,
                sessionId = res.value.sessionId,
            )
            if (!sessionStore.saveSession(pending)) {
                return AuthResult.Failure(
                    AuthFailure.LocalStorageFailure(
                        "Phone number updated on server, but encrypted storage failed to save your new session. Tap Retry saving session.",
                        serverCommitted = true,
                        pendingSession = pending,
                    )
                )
            }
        }
        return res
    }

    override suspend fun submitDobCorrectionRequest(
        requestedDobIso: String,
        reason: String,
    ): AuthResult<DobCorrectionOutcome> = execute(
        "POST",
        "/auth/v1/account/dob-correction-request",
        requireToken = true,
        payload = mapOf("requested_dob" to requestedDobIso, "reason" to reason),
    ) { body ->
        DobCorrectionOutcome(
            requestId = requireString(body, "request_id"),
            status = requireString(body, "status"),
        )
    }

    override suspend fun listSessions(): AuthResult<List<SessionInfo>> =
        execute("GET", "/auth/v1/account/sessions", requireToken = true, payload = null) { body ->
            val raw = body["sessions"] as? List<*>
                ?: throw MalformedAuthPayload("missing sessions")
            raw.map { item ->
                val obj = item as? Map<*, *> ?: throw MalformedAuthPayload("invalid session item")
                @Suppress("UNCHECKED_CAST")
                val m = obj as Map<String, Any?>
                SessionInfo(
                    sessionId = requireString(m, "session_id"),
                    sessionScope = requireString(m, "session_scope"),
                    backupVerified = requireBool(m, "backup_verified"),
                    createdAt = requireString(m, "created_at"),
                    expiresAt = requireString(m, "expires_at"),
                    isCurrent = requireBool(m, "is_current"),
                )
            }
        }

    override suspend fun revokeOtherSessions(): AuthResult<Unit> =
        execute(
            "POST",
            "/auth/v1/account/revoke-session",
            requireToken = true,
            payload = mapOf("revoke_all_other" to true),
        ) { Unit }

    override suspend fun logout(): AuthResult<Unit> {
        val res = execute("POST", "/auth/v1/account/logout", requireToken = true, payload = emptyMap()) { Unit }
        val serverInvalidated = res is AuthResult.Success ||
            (res is AuthResult.Failure && res.error is AuthFailure.Unauthorized)
        if (!serverInvalidated) {
            return res
        }
        if (!sessionStore.clearAuthCredentials()) {
            return AuthResult.Failure(
                AuthFailure.LocalStorageFailure(
                    "Signed out on server, but failed to clear local session credentials. Retry clearing.",
                    serverCommitted = true,
                )
            )
        }
        return AuthResult.Success(Unit)
    }

    override suspend fun deleteAccount(): AuthResult<Unit> {
        val res = execute("POST", "/auth/v1/account/delete", requireToken = true, payload = emptyMap()) { Unit }
        if (res is AuthResult.Success) {
            if (!sessionStore.clearAuthCredentials()) {
                return AuthResult.Failure(
                    AuthFailure.LocalStorageFailure(
                        "Account deleted on server, but failed to clear local credentials.",
                        serverCommitted = true,
                    )
                )
            }
        }
        return res
    }

    private suspend fun <T> execute(
        method: String,
        path: String,
        requireToken: Boolean,
        payload: Map<String, Any?>?,
        onSession: (StoredAuthSession) -> Unit = {},
        mapper: (Map<String, Any?>) -> T,
    ): AuthResult<T> = withContext(Dispatchers.IO) {
        val stored = when (val read = sessionStore.readSession()) {
            is SessionReadResult.Failed -> return@withContext AuthResult.Failure(
                AuthFailure.LocalStorageFailure(read.message, serverCommitted = false)
            )
            is SessionReadResult.Loaded -> read.session
        }
        if (stored == null || stored.baseUrl.isBlank()) {
            return@withContext AuthResult.Failure(
                AuthFailure.Unconfigured("Authentication server URL is not configured for this build.")
            )
        }
        if (requireToken && stored.sessionToken.isBlank()) {
            return@withContext AuthResult.Failure(
                AuthFailure.Unauthorized("authentication_required", "Please sign in to continue.")
            )
        }

        onSession(stored)
        val base = stored.baseUrl.trimEnd('/')
        var connection: HttpURLConnection? = null
        try {
            connection = (URL("$base$path").openConnection() as HttpURLConnection).apply {
                requestMethod = method
                connectTimeout = connectTimeoutMs
                readTimeout = readTimeoutMs
                setRequestProperty("Accept", "application/json")
                if (stored.sessionToken.isNotBlank() && requireToken) {
                    setRequestProperty("Authorization", "Bearer ${stored.sessionToken}")
                }
                if (method == "POST") {
                    doOutput = true
                    setRequestProperty("Content-Type", "application/json")
                    val encoded = SimpleJsonParser.encodeObject(payload ?: emptyMap())
                    outputStream.use { it.write(encoded.toByteArray(Charsets.UTF_8)) }
                }
            }
            val code = connection.responseCode
            val stream = if (code in 200..299) connection.inputStream else connection.errorStream
            val rawBody = stream?.bufferedReader(Charsets.UTF_8)?.use { it.readText() }.orEmpty()
            val parsed = if (rawBody.isNotBlank()) SimpleJsonParser.parseObject(rawBody) else emptyMap()
            if (code in 200..299) {
                AuthResult.Success(mapper(parsed))
            } else {
                AuthResult.Failure(mapHttpFailure(code, parsed))
            }
        } catch (_: IOException) {
            AuthResult.Failure(AuthFailure.Offline("Unable to reach the Day server. Check your connection."))
        } catch (err: IllegalArgumentException) {
            AuthResult.Failure(
                AuthFailure.Validation("malformed_response", err.message ?: "Unexpected server response.")
            )
        } finally {
            connection?.disconnect()
        }
    }

    private fun mapHttpFailure(statusCode: Int, body: Map<String, Any?>): AuthFailure {
        val code = body["code"] as? String ?: "request_error"
        val message = body["message"] as? String ?: "Request failed."
        return when (statusCode) {
            401 -> AuthFailure.Unauthorized(code, message)
            403 -> AuthFailure.Forbidden(code, message)
            409 -> AuthFailure.Conflict(code, message)
            429 -> AuthFailure.RateLimited(message)
            400, 422 -> AuthFailure.Validation(code, message)
            503 -> if (code == "authentication_unavailable") {
                AuthFailure.Unconfigured(message)
            } else {
                AuthFailure.ServerError(code, message)
            }
            else -> AuthFailure.ServerError(code, message)
        }
    }

    private fun parseBackupMethod(raw: String?): BackupMethod? = when (raw) {
        "google" -> BackupMethod.GOOGLE
        "recovery_codes" -> BackupMethod.RECOVERY_CODES
        else -> null
    }

    private fun requireString(map: Map<String, Any?>, key: String): String {
        val value = map[key] as? String ?: throw MalformedAuthPayload("missing '$key'")
        if (value.isBlank()) throw MalformedAuthPayload("blank '$key'")
        return value
    }

    private fun optionalString(map: Map<String, Any?>, key: String): String? =
        map[key] as? String

    private fun requireBool(map: Map<String, Any?>, key: String): Boolean =
        map[key] as? Boolean ?: throw MalformedAuthPayload("missing bool '$key'")

    private fun requireOtpLength(map: Map<String, Any?>): Int {
        val length = requireInt(map, "otp_length")
        if (length !in 4..10) throw MalformedAuthPayload("invalid 'otp_length'")
        return length
    }

    private fun requireInt(map: Map<String, Any?>, key: String): Int {
        val n = when (val v = map[key]) {
            is Int -> v
            is Long -> v.toInt()
            else -> throw MalformedAuthPayload("missing int '$key'")
        }
        return n
    }

    private fun optionalInt(map: Map<String, Any?>, key: String): Int? = when (val v = map[key]) {
        is Int -> v
        is Long -> v.toInt()
        else -> null
    }
}
