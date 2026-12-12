package com.day.scaffold.auth

import androidx.lifecycle.SavedStateHandle
import com.day.scaffold.auth.data.CredentialManagerGoogleSignInProvider
import com.day.scaffold.auth.data.EncryptedSessionStore
import com.day.scaffold.auth.data.HttpAuthRepository
import com.day.scaffold.auth.data.InMemorySessionStore
import com.day.scaffold.auth.data.SavedStatePendingSessionRetention
import com.day.scaffold.auth.domain.AuthFailure
import com.day.scaffold.auth.domain.AuthResult
import com.day.scaffold.auth.domain.AuthStage
import com.day.scaffold.auth.domain.BackupMethod
import com.day.scaffold.auth.domain.DobValidation
import com.day.scaffold.auth.domain.GoogleSignInProvider
import com.day.scaffold.auth.domain.GoogleSignInResult
import com.day.scaffold.auth.domain.SessionReadResult
import com.day.scaffold.auth.domain.SessionStore
import com.day.scaffold.auth.domain.StoredAuthSession
import com.day.scaffold.auth.ui.AuthController
import com.day.scaffold.auth.ui.AuthUiState
import com.day.scaffold.auth.ui.phoneSafetyBanner
import com.day.scaffold.meetup.data.HttpMeetupRepository
import com.day.scaffold.meetup.data.SimpleJsonParser
import com.day.scaffold.meetup.data.TransportSessionConfig
import com.day.scaffold.meetup.domain.AccessGateReason
import com.day.scaffold.meetup.domain.DerivedPlanLifecycle
import com.day.scaffold.meetup.domain.InMemoryUnresolvedWithdrawalStore
import com.day.scaffold.meetup.domain.MeetupSummary
import com.day.scaffold.meetup.domain.ParticipationStatus
import com.day.scaffold.meetup.domain.unresolvedWithdrawalKey
import com.day.scaffold.meetup.ui.MeetupController
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.cancel
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test
import java.io.BufferedInputStream
import java.io.BufferedReader
import java.io.InputStreamReader
import java.net.InetAddress
import java.net.ServerSocket
import java.net.SocketException
import java.time.LocalDate
import java.util.concurrent.CopyOnWriteArrayList
import java.util.concurrent.Executors

class AuthControllerTest {
    private lateinit var serverSocket: ServerSocket
    private var port: Int = 0
    private val executor = Executors.newCachedThreadPool()
    private val recordedCalls = CopyOnWriteArrayList<Pair<String, String>>()
    private val authByPath = java.util.concurrent.ConcurrentHashMap<String, String>()

    @Volatile
    private var responder: (String, String, Map<String, Any?>) -> Pair<Int, String> = { _, _, _ -> 404 to "{}" }

    @Before
    fun setUp() {
        serverSocket = ServerSocket(0, 16, InetAddress.getByName("127.0.0.1"))
        port = serverSocket.localPort
        executor.submit {
            while (!serverSocket.isClosed) {
                val client = try {
                    serverSocket.accept()
                } catch (_: SocketException) {
                    break
                }
                executor.submit {
                    client.use { sock ->
                        val input = BufferedInputStream(sock.getInputStream())
                        val reader = BufferedReader(InputStreamReader(input, Charsets.UTF_8))
                        val requestLine = reader.readLine() ?: return@use
                        val parts = requestLine.split(" ")
                        if (parts.size < 2) return@use
                        val method = parts[0]
                        val path = parts[1].substringBefore("?")
                        var contentLength = 0
                        while (true) {
                            val line = reader.readLine() ?: break
                            if (line.isEmpty()) break
                            val idx = line.indexOf(':')
                            if (idx > 0 && line.substring(0, idx).trim().equals("Content-Length", ignoreCase = true)) {
                                contentLength = line.substring(idx + 1).trim().toIntOrNull() ?: 0
                            }
                            if (idx > 0 && line.substring(0, idx).trim().equals("Authorization", ignoreCase = true)) {
                                authByPath[path] = line.substring(idx + 1).trim()
                            }
                        }
                        val bodyObj = if (contentLength > 0) {
                            val buf = CharArray(contentLength)
                            var read = 0
                            while (read < contentLength) {
                                val n = reader.read(buf, read, contentLength - read)
                                if (n < 0) break
                                read += n
                            }
                            val text = String(buf, 0, read)
                            if (text.isNotBlank()) SimpleJsonParser.parseObject(text) else emptyMap()
                        } else emptyMap()

                        recordedCalls.add(method to path)
                        val (status, body) = responder(method, path, bodyObj)
                        val bodyBytes = body.toByteArray(Charsets.UTF_8)
                        val head = buildString {
                            append("HTTP/1.1 ").append(status).append(" Status\r\n")
                            append("Content-Type: application/json\r\n")
                            append("Content-Length: ").append(bodyBytes.size).append("\r\n")
                            append("Connection: close\r\n\r\n")
                        }.toByteArray(Charsets.UTF_8)
                        sock.getOutputStream().apply {
                            write(head)
                            write(bodyBytes)
                            flush()
                        }
                    }
                }
            }
        }
    }

    @After
    fun tearDown() {
        serverSocket.close()
        executor.shutdownNow()
    }

    private fun awaitAuth(ctrl: AuthController, predicate: (AuthUiState) -> Boolean) {
        val deadline = System.currentTimeMillis() + 3000
        while (System.currentTimeMillis() < deadline) {
            if (predicate(ctrl.uiState.value)) return
            Thread.sleep(15)
        }
        throw AssertionError("Timed out; latest=${ctrl.uiState.value}")
    }

    @Test
    fun `unconfigured store fails closed and local DOB rejects underage`() {
        val scope = CoroutineScope(SupervisorJob() + Dispatchers.Default)
        try {
            val emptyStore = InMemorySessionStore(null)
            val ctrl = AuthController(HttpAuthRepository(emptyStore), emptyStore, scope)
            ctrl.bootstrap()
            assertEquals(AuthStage.UNCONFIGURED, ctrl.uiState.value.stage)

            val today = LocalDate.of(2026, 6, 15)
            assertNotNull(DobValidation.validateLocalDob("2008-06-16", today))
            assertNull(DobValidation.validateLocalDob("2008-06-15", today))
            assertNotNull(DobValidation.validateLocalDob("2030-01-01", today))
        } finally {
            scope.cancel()
        }
    }

    @Test
    fun `onboarding with recovery codes requires explicit acknowledgment before meetup access`() {
        val scope = CoroutineScope(SupervisorJob() + Dispatchers.Default)
        try {
            val store = InMemorySessionStore(StoredAuthSession("http://127.0.0.1:$port", ""))
            var acked = false
            responder = { method, path, body ->
                when {
                    method == "POST" && path == "/auth/v1/onboarding/start" ->
                        201 to """{"account_id":"acc-1","session_token":"sid.sec","session_id":"sid","calculated_age":27,"next_step":"phone_verification"}"""
                    method == "POST" && path == "/auth/v1/onboarding/phone/request-otp" ->
                        200 to """{"challenge_id":"ch-1","expires_in_seconds":600,"otp_length":6}"""
                    method == "POST" && path == "/auth/v1/onboarding/phone/verify-otp" ->
                        200 to """{"phone_verified":true,"next_step":"backup_setup"}"""
                    method == "POST" && path == "/auth/v1/onboarding/backup/recovery-codes/generate" ->
                        200 to """{"set_id":"set-1","recovery_codes":["ABCD-EFGH-JKLM","2345-6789-PQRS"],"acknowledged":false}"""
                    method == "POST" && path == "/auth/v1/onboarding/backup/recovery-codes/acknowledge" -> {
                        if (body["set_id"] == "set-1") {
                            acked = true
                            200 to """{"method":"recovery_codes","onboarding_complete":true}"""
                        } else {
                            404 to """{"code":"no_active_recovery_set","message":"Missing set_id"}"""
                        }
                    }
                    method == "GET" && path == "/auth/v1/account/status" ->
                        200 to """{"account_id":"acc-1","session_id":"sid","display_name":"Riya","declared_age":27,"mobile_verified":true,"backup_established":$acked,"backup_method":"recovery_codes","backup_verified":$acked,"session_scope":"full","verification_state":"eligible","access_eligible":$acked}"""
                    else -> 404 to """{"code":"not_found","message":"Not found"}"""
                }
            }

            val ctrl = AuthController(HttpAuthRepository(store), store, scope)
            ctrl.bootstrap()
            assertEquals(AuthStage.WELCOME, ctrl.uiState.value.stage)

            ctrl.startCreateAccount()
            ctrl.updateDisplayName("Riya")
            ctrl.updateDobInput("1999-01-10")
            ctrl.updateAdultDeclaration(true)
            ctrl.submitDobAndDeclaration()
            awaitAuth(ctrl) { it.stage == AuthStage.PHONE_ENTRY }

            ctrl.updatePhoneNumber("9876543210")
            ctrl.submitOnboardingPhone()
            awaitAuth(ctrl) { it.stage == AuthStage.OTP_ENTRY }

            ctrl.updateOtpCode("123456")
            ctrl.submitOtpVerification()
            awaitAuth(ctrl) { it.stage == AuthStage.BACKUP_SETUP }

            ctrl.chooseRecoveryCodesBackup()
            awaitAuth(ctrl) { it.stage == AuthStage.RECOVERY_CODE_SETUP }
            assertEquals(2, ctrl.uiState.value.generatedRecoveryCodes.size)

            // Cannot continue without acknowledgment
            ctrl.acknowledgeRecoveryCodesDone()
            assertFalse(acked)
            assertEquals(AuthStage.RECOVERY_CODE_SETUP, ctrl.uiState.value.stage)

            ctrl.updateRecoveryCodesAcknowledged(true)
            ctrl.acknowledgeRecoveryCodesDone()
            awaitAuth(ctrl) { it.stage == AuthStage.AUTHENTICATED_MEETUPS }
            assertTrue(acked)
        } finally {
            scope.cancel()
        }
    }

    @Test
    fun `new device sign-in gates on backup verification and preserves account-scoped withdrawal guard`() {
        val scope = CoroutineScope(SupervisorJob() + Dispatchers.Default)
        try {
            val store = InMemorySessionStore(StoredAuthSession("http://127.0.0.1:$port", ""))
            var verifiedBackup = false
            responder = { method, path, _ ->
                when {
                    method == "POST" && path == "/auth/v1/signin/request-otp" ->
                        200 to """{"challenge_id":"ch-2","expires_in_seconds":600,"otp_length":6}"""
                    method == "POST" && path == "/auth/v1/signin/verify-otp" ->
                        200 to """{"account_id":"acc-1","session_token":"sid2.sec","session_id":"sid2","backup_verification_required":true,"backup_method":"google","next_step":"verify_backup"}"""
                    method == "POST" && path == "/auth/v1/auth/nonce" ->
                        200 to """{"nonce":"srv-nonce-1","expires_in_seconds":300}"""
                    method == "POST" && path == "/auth/v1/signin/new-device/verify-backup" -> {
                        verifiedBackup = true
                        200 to """{"status":"verified"}"""
                    }
                    method == "GET" && path == "/auth/v1/account/status" ->
                        200 to """{"account_id":"acc-1","session_id":"sid2","display_name":"Riya","declared_age":27,"mobile_verified":true,"backup_established":true,"backup_method":"google","backup_verified":$verifiedBackup,"session_scope":"full","verification_state":"eligible","access_eligible":$verifiedBackup}"""
                    else -> 404 to """{"code":"not_found","message":"Not found"}"""
                }
            }
            val googleProvider = object : GoogleSignInProvider {
                override suspend fun acquireIdToken(nonce: String) = GoogleSignInResult.Token("ok:sub-1:$nonce")
            }
            val ctrl = AuthController(HttpAuthRepository(store), store, scope, googleProvider)
            ctrl.bootstrap()
            ctrl.startSignIn()
            ctrl.updatePhoneNumber("9876543210")
            ctrl.submitSigninPhone()
            awaitAuth(ctrl) { it.stage == AuthStage.OTP_ENTRY }

            ctrl.updateOtpCode("654321")
            ctrl.submitOtpVerification()
            awaitAuth(ctrl) { it.stage == AuthStage.NEW_DEVICE_BACKUP }
            assertEquals(BackupMethod.GOOGLE, ctrl.uiState.value.expectedBackupMethod)

            ctrl.verifyNewDeviceWithGoogle()
            awaitAuth(ctrl) { it.stage == AuthStage.AUTHENTICATED_MEETUPS }

            // Account-scoped unresolved withdrawal guard survives sign-out & account switching
            val guardStore = InMemoryUnresolvedWithdrawalStore()
            val keyA = unresolvedWithdrawalKey("plan-1", "req-1", accountId = "acc-A")
            val keyB = unresolvedWithdrawalKey("plan-1", "req-1", accountId = "acc-B")
            guardStore.markUnresolved(keyA)
            assertTrue(keyA in guardStore.unresolvedKeys())
            assertFalse(keyB in guardStore.unresolvedKeys())

            val meetupCtrl = MeetupController(
                repository = HttpMeetupRepository({ TransportSessionConfig("http://127.0.0.1:$port", "t") }),
                scope = scope,
                unresolvedStore = guardStore,
                accountId = "acc-A",
            )
            meetupCtrl.resetForSignedOutAccount()
            // Resetting on sign-out MUST NOT wipe Account A's persisted guard
            assertTrue(keyA in guardStore.unresolvedKeys())
        } finally {
            scope.cancel()
        }
    }

    @Test
    fun `logout preserves local credentials when server revocation fails and clears on 2xx or 401`() {
        val scope = CoroutineScope(SupervisorJob() + Dispatchers.Default)
        try {
            val initial = StoredAuthSession("http://127.0.0.1:$port", "sid.secret", "acc-1", "sid")
            val store = InMemorySessionStore(initial)
            var logoutStatus = 500
            responder = { method, path, _ ->
                when {
                    method == "GET" && path == "/auth/v1/account/status" ->
                        200 to """{"account_id":"acc-1","session_id":"sid","display_name":"Riya","declared_age":27,"mobile_verified":true,"backup_established":true,"backup_method":"google","backup_verified":true,"session_scope":"full","verification_state":"eligible","access_eligible":true}"""
                    method == "GET" && path == "/auth/v1/account/sessions" ->
                        200 to """{"sessions":[{"session_id":"sid","session_scope":"full","backup_verified":true,"created_at":"2026-06-01T10:00:00Z","expires_at":"2026-09-01T10:00:00Z","is_current":true}]}"""
                    method == "POST" && path == "/auth/v1/account/logout" ->
                        if (logoutStatus == 200) 200 to """{"status":"logged_out"}"""
                        else logoutStatus to """{"code":"server_error","message":"Database offline"}"""
                    else -> 404 to """{"code":"not_found","message":"Not found"}"""
                }
            }

            val ctrl = AuthController(HttpAuthRepository(store), store, scope)
            ctrl.bootstrap()
            awaitAuth(ctrl) { it.stage == AuthStage.AUTHENTICATED_MEETUPS }
            ctrl.openSessionManagement()
            awaitAuth(ctrl) { it.stage == AuthStage.SESSION_MANAGEMENT && !it.isBusy }

            // Server 500 -> transition to recoverable SIGNING_OUT state, keep local credentials, allow cancel & force-local
            ctrl.logout()
            awaitAuth(ctrl) { !it.isBusy && it.stage == AuthStage.SIGNING_OUT && it.logoutUncertain }
            assertEquals("sid.secret", store.currentSession()?.sessionToken)
            assertNotNull(ctrl.uiState.value.errorMessage)

            // Cancelling returns cleanly to origin stage (SESSION_MANAGEMENT)
            ctrl.cancelFailedSignOut()
            assertEquals(AuthStage.SESSION_MANAGEMENT, ctrl.uiState.value.stage)
            assertEquals("sid.secret", store.currentSession()?.sessionToken)

            // Failed sign-out can also explicitly choose local sign-out anyway
            ctrl.logout()
            awaitAuth(ctrl) { !it.isBusy && it.stage == AuthStage.SIGNING_OUT && it.logoutUncertain }
            ctrl.forceLocalSignOut()
            assertEquals(AuthStage.WELCOME, ctrl.uiState.value.stage)
            assertEquals("", store.currentSession()?.sessionToken)

            // Server 200 -> local credentials cleared & WELCOME shown
            store.saveSession(initial)
            ctrl.bootstrap()
            awaitAuth(ctrl) { it.stage == AuthStage.AUTHENTICATED_MEETUPS }
            logoutStatus = 200
            ctrl.logout()
            awaitAuth(ctrl) { it.stage == AuthStage.WELCOME }
            assertEquals("", store.currentSession()?.sessionToken)

            // Server 401 on already-expired token -> still clears local credentials cleanly
            store.saveSession(initial)
            logoutStatus = 401
            val directRepo = HttpAuthRepository(store)
            val res401 = kotlinx.coroutines.runBlocking { directRepo.logout() }
            assertTrue(res401 is AuthResult.Success)
            assertEquals("", store.currentSession()?.sessionToken)
        } finally {
            scope.cancel()
        }
    }

    @Test
    fun `local session store write failure returns controlled failure without throwing`() {
        val scope = CoroutineScope(SupervisorJob() + Dispatchers.Default)
        try {
            val failingStore = object : SessionStore {
                override fun currentSession(): StoredAuthSession? =
                    StoredAuthSession("http://127.0.0.1:$port", "")

                override fun saveSession(session: StoredAuthSession): Boolean = false
                override fun clearAuthCredentials(): Boolean = false
            }
            responder = { method, path, _ ->
                when {
                    method == "POST" && path == "/auth/v1/onboarding/start" ->
                        201 to """{"account_id":"acc-1","session_token":"sid.sec","session_id":"sid","calculated_age":27,"next_step":"phone_verification"}"""
                    else -> 404 to """{"code":"not_found","message":"Not found"}"""
                }
            }

            val repo = HttpAuthRepository(failingStore)
            val res = kotlinx.coroutines.runBlocking { repo.startOnboarding("Riya", "1999-01-10", true) }
            assertTrue(res is AuthResult.Failure && res.error is AuthFailure.LocalStorageFailure)

            val ctrl = AuthController(repo, failingStore, scope)
            ctrl.bootstrap()
            ctrl.startCreateAccount()
            ctrl.updateDisplayName("Riya")
            ctrl.updateDobInput("1999-01-10")
            ctrl.updateAdultDeclaration(true)
            ctrl.submitDobAndDeclaration()
            awaitAuth(ctrl) { !it.isBusy && it.errorMessage != null }
            assertEquals(AuthStage.DOB_DECLARATION, ctrl.uiState.value.stage)
            assertTrue(ctrl.uiState.value.hasPendingSessionSave)
        } finally {
            scope.cancel()
        }
    }

    @Test
    fun `configurable otp_length 8 works without 6-digit truncation`() {
        val scope = CoroutineScope(SupervisorJob() + Dispatchers.Default)
        try {
            val store = InMemorySessionStore(StoredAuthSession("http://127.0.0.1:$port", ""))
            var verifiedCode = ""
            responder = { method, path, body ->
                when {
                    method == "POST" && path == "/auth/v1/signin/request-otp" ->
                        200 to """{"challenge_id":"ch-8","expires_in_seconds":600,"otp_length":8}"""
                    method == "POST" && path == "/auth/v1/signin/verify-otp" -> {
                        verifiedCode = body["otp_code"] as? String ?: ""
                        200 to """{"account_id":"acc-8","session_token":"sid8.sec","session_id":"sid8","backup_verification_required":true,"backup_method":"recovery_codes","next_step":"verify_backup"}"""
                    }
                    else -> 404 to """{"code":"not_found","message":"Not found"}"""
                }
            }

            val ctrl = AuthController(HttpAuthRepository(store), store, scope)
            ctrl.bootstrap()
            ctrl.startSignIn()
            ctrl.updatePhoneNumber("9876543210")
            ctrl.submitSigninPhone()
            awaitAuth(ctrl) { it.stage == AuthStage.OTP_ENTRY }
            assertEquals(8, ctrl.uiState.value.otpLength)

            // Typing 6 digits fails client length check against configured otpLength=8
            ctrl.updateOtpCode("123456")
            ctrl.submitOtpVerification()
            assertTrue(ctrl.uiState.value.errorMessage?.contains("8-digit") == true)

            // Typing 10 digits keeps 8 digits (not truncated to 6!) and verifies cleanly
            ctrl.updateOtpCode("1234567890")
            assertEquals("12345678", ctrl.uiState.value.otpCodeInput)
            ctrl.submitOtpVerification()
            awaitAuth(ctrl) { it.stage == AuthStage.NEW_DEVICE_BACKUP }
            assertEquals("12345678", verifiedCode)
        } finally {
            scope.cancel()
        }
    }

    @Test
    fun `recovery token is retained for storage retry without re-consuming recovery code and read errors fail closed`() {
        val scope = CoroutineScope(SupervisorJob() + Dispatchers.Default)
        try {
            var recoveryCalls = 0
            var allowSave = false
            var backingSession: StoredAuthSession? = StoredAuthSession("http://127.0.0.1:$port", "")
            val flakeyStore = object : SessionStore {
                override fun readSession(): SessionReadResult = SessionReadResult.Loaded(backingSession)
                override fun currentSession(): StoredAuthSession? = backingSession
                override fun saveSession(session: StoredAuthSession): Boolean {
                    if (!allowSave) return false
                    backingSession = session
                    return true
                }
                override fun clearAuthCredentials(): Boolean = true
            }
            responder = { method, path, _ ->
                when {
                    method == "POST" && path == "/auth/v1/recovery/start" -> {
                        recoveryCalls += 1
                        200 to """{"session_token":"rec-sid.secret","session_id":"rec-sid","session_scope":"recovery_restricted","next_step":"phone_replace"}"""
                    }
                    method == "GET" && path == "/auth/v1/account/status" ->
                        200 to """{"account_id":"acc-rec","session_id":"rec-sid","display_name":"Riya","declared_age":27,"mobile_verified":true,"backup_established":true,"backup_method":"recovery_codes","backup_verified":true,"session_scope":"recovery_restricted","verification_state":"recovery_restricted","access_eligible":false}"""
                    else -> 404 to """{"code":"not_found","message":"Not found"}"""
                }
            }

            val ctrl = AuthController(HttpAuthRepository(flakeyStore), flakeyStore, scope)
            ctrl.bootstrap()
            ctrl.startAccountRecovery()
            ctrl.selectRecoveryMethod(BackupMethod.RECOVERY_CODES)
            ctrl.updateRecoveryOldPhone("9876543210")
            ctrl.updateRecoveryCodeInput("LAST-CODE-1234")
            ctrl.startRestrictedRecoverySession()
            awaitAuth(ctrl) { !it.isBusy && it.hasPendingSessionSave }
            assertEquals(1, recoveryCalls)

            // Storage recovers -> retrySavePendingSession persists the retained token WITHOUT calling /recovery/start again!
            allowSave = true
            ctrl.retrySavePendingSession()
            awaitAuth(ctrl) { !it.isBusy && !it.hasPendingSessionSave && it.stage == AuthStage.RESTRICTED_RECOVERY }
            assertEquals(1, recoveryCalls)
            assertEquals("rec-sid.secret", backingSession?.sessionToken)

            // Corrupted EncryptedSessionStore init/read fails closed cleanly without crashing startup
            val brokenEncryptedStore = EncryptedSessionStore(
                prefsProvider = { null },
                initErrorProvider = { "Keystore unavailable" },
            )
            assertTrue(brokenEncryptedStore.readSession() is SessionReadResult.Failed)
            val brokenCtrl = AuthController(HttpAuthRepository(brokenEncryptedStore), brokenEncryptedStore, scope)
            brokenCtrl.bootstrap()
            assertEquals(AuthStage.UNCONFIGURED, brokenCtrl.uiState.value.stage)
            assertEquals("Keystore unavailable", brokenCtrl.uiState.value.errorMessage)
        } finally {
            scope.cancel()
        }
    }

    @Test
    fun `PR22-R8 blank baseUrl rejected, pending token stays in memory, and authEpoch discards stale in-flight auth response`() {
        val scope = CoroutineScope(SupervisorJob() + Dispatchers.Default)
        try {
            // 1. EncryptedSessionStore rejects blank baseUrl cleanly
            val blankRejectStore = EncryptedSessionStore(prefsProvider = { null })
            assertFalse(blankRejectStore.saveSession(StoredAuthSession("   ", "tok")))

            // 2. SavedStateHandle retains one-time pending session across recreated AuthController & supports Retry / Discard
            val savedStateHandle = SavedStateHandle()
            val retention1 = SavedStatePendingSessionRetention(savedStateHandle)
            var allowSave = false
            var failReadAfterRequest = false
            var backing: StoredAuthSession? = StoredAuthSession("http://127.0.0.1:$port", "")
            val store = object : SessionStore {
                override fun readSession(): SessionReadResult =
                    if (failReadAfterRequest) SessionReadResult.Failed("transient read glitch")
                    else SessionReadResult.Loaded(backing)

                override fun currentSession(): StoredAuthSession? = backing
                override fun saveSession(session: StoredAuthSession): Boolean {
                    if (!allowSave) return false
                    backing = session
                    return true
                }

                override fun clearAuthCredentials(): Boolean = true
            }
            responder = { method, path, _ ->
                when {
                    method == "POST" && path == "/auth/v1/recovery/start" -> {
                        // Even if storage reads start failing after HTTP start, baseUrl was captured cleanly!
                        failReadAfterRequest = true
                        200 to """{"session_token":"rec-one-time.secret","session_id":"rec-1","session_scope":"recovery_restricted","next_step":"phone_replace"}"""
                    }
                    method == "GET" && path == "/auth/v1/account/status" ->
                        200 to """{"account_id":"acc-rec","session_id":"rec-1","display_name":"Riya","declared_age":27,"mobile_verified":true,"backup_established":true,"backup_method":"recovery_codes","backup_verified":true,"session_scope":"recovery_restricted","verification_state":"recovery_restricted","access_eligible":false}"""
                    else -> 404 to """{"code":"not_found","message":"Not found"}"""
                }
            }

            val ctrl1 = AuthController(HttpAuthRepository(store), store, scope, pendingRetention = retention1)
            ctrl1.bootstrap()
            ctrl1.startAccountRecovery()
            ctrl1.selectRecoveryMethod(BackupMethod.RECOVERY_CODES)
            ctrl1.updateRecoveryOldPhone("9876543210")
            ctrl1.updateRecoveryCodeInput("LAST-CODE-9999")
            ctrl1.startRestrictedRecoverySession()
            awaitAuth(ctrl1) { !it.isBusy && it.hasPendingSessionSave }
            assertTrue(ctrl1.uiState.value.pendingSessionOneTimeWarning)

            // Instance state never contains the token, and a new retention object cannot recover it.
            assertNull(savedStateHandle.get<String>("day_pending_session_token"))
            assertNull(SavedStatePendingSessionRetention(savedStateHandle).readPending().first)
            failReadAfterRequest = false
            allowSave = true
            ctrl1.retrySavePendingSession()
            awaitAuth(ctrl1) { !it.isBusy && !it.hasPendingSessionSave && it.stage == AuthStage.RESTRICTED_RECOVERY }
            assertEquals("rec-one-time.secret", backing?.sessionToken)

            allowSave = false
            retention1.savePending(StoredAuthSession("http://127.0.0.1:$port", "temp.sec"), oneTimeCredentialConsumed = true)
            ctrl1.discardPendingSession()
            assertNull(retention1.readPending().first)
            assertFalse(ctrl1.uiState.value.hasPendingSessionSave)

            // 3. Stale in-flight /account/status response discarded when authEpoch advances (startCreateAccount)
            val delayLatch = java.util.concurrent.CountDownLatch(1)
            val releaseLatch = java.util.concurrent.CountDownLatch(1)
            val memStore = InMemorySessionStore(StoredAuthSession("http://127.0.0.1:$port", "old.sec"))
            val staleRepo = object : com.day.scaffold.auth.domain.AuthRepository by HttpAuthRepository(memStore) {
                override suspend fun getAccountStatus(): AuthResult<com.day.scaffold.auth.domain.AccountStatus> {
                    delayLatch.countDown()
                    releaseLatch.await(3, java.util.concurrent.TimeUnit.SECONDS)
                    return AuthResult.Success(
                        com.day.scaffold.auth.domain.AccountStatus(
                            accountId = "stale-acc",
                            sessionId = "stale-sid",
                            displayName = "Stale",
                            declaredAge = 25,
                            mobileVerified = true,
                            backupEstablished = true,
                            backupMethod = BackupMethod.GOOGLE,
                            backupVerified = true,
                            sessionScope = "full_access",
                            accessEligible = true,
                        )
                    )
                }
            }
            val ctrl3 = AuthController(staleRepo, memStore, scope)
            ctrl3.bootstrap()
            assertTrue(delayLatch.await(2, java.util.concurrent.TimeUnit.SECONDS))
            ctrl3.startCreateAccount()
            assertEquals(AuthStage.DOB_DECLARATION, ctrl3.uiState.value.stage)
            releaseLatch.countDown()
            Thread.sleep(150)
            // Prior stale response did NOT hijack the active DOB_DECLARATION flow!
            assertEquals(AuthStage.DOB_DECLARATION, ctrl3.uiState.value.stage)
        } finally {
            scope.cancel()
        }
    }

    @Test
    fun `credential manager fails closed when unconfigured and WhatsApp OTP + age-restricted + null organizer_age work end-to-end`() {
        val scope = CoroutineScope(SupervisorJob() + Dispatchers.Default)
        try {
            // CredentialManagerGoogleSignInProvider fails closed when client ID missing
            val unconfiguredGoogle = CredentialManagerGoogleSignInProvider(
                activityProvider = { null },
                serverClientId = "   ",
            )
            val googleRes = kotlinx.coroutines.runBlocking { unconfiguredGoogle.acquireIdToken("nonce-123") }
            assertTrue(googleRes is GoogleSignInResult.Unavailable)

            val store = InMemorySessionStore(StoredAuthSession("http://127.0.0.1:$port", "tok.sec"))
            var returnAgeRestricted = false
            var returnPendingBackup = false
            responder = { method, path, _ ->
                when {
                    method == "GET" && path == "/auth/v1/account/status" ->
                        if (returnPendingBackup) {
                            200 to """{"account_id":"acc-minor","session_id":"sid-m","display_name":"Min","declared_age":17,"mobile_verified":true,"backup_established":true,"backup_method":"recovery_codes","backup_verified":false,"session_scope":"new_device_pending_backup","verification_state":"age_restricted","access_eligible":false}"""
                        } else if (returnAgeRestricted) {
                            200 to """{"account_id":"acc-minor","session_id":"sid-m","display_name":"Min","declared_age":17,"mobile_verified":true,"backup_established":true,"backup_method":"recovery_codes","backup_verified":true,"session_scope":"full_access","verification_state":"age_restricted","access_eligible":false,"latest_dob_correction":{"request_id":"req-1","status":"approved","created_at":"2026-12-01T10:00:00Z","reviewed_at":"2026-12-02T10:00:00Z","outcome_message":"Confirmed under 18."}}"""
                        } else {
                            200 to """{"account_id":"acc-ok","session_id":"sid-ok","display_name":"Maya","declared_age":26,"mobile_verified":true,"backup_established":true,"backup_method":"recovery_codes","backup_verified":true,"session_scope":"full_access","verification_state":"eligible","access_eligible":true}"""
                        }
                    method == "POST" && path == "/auth/v1/signin/request-otp" ->
                        200 to """{"challenge_id":"ch-wa","expires_in_seconds":600,"otp_length":6,"channel":"whatsapp","cooldown_seconds":30,"is_resend":false}"""
                    method == "GET" && path == "/slice/v1/meetups" ->
                        200 to """{"meetups":[{"plan_id":"m-1","title":"Coffee Walk","venue":"Indiranagar","starts_at":"2026-12-10T09:00:00Z","theatre_timezone":"Asia/Kolkata","capacity":4,"approved_count":1,"available_seats":3,"derived_status":"upcoming","organizer_name":"Under Review Host","organizer_age":null,"version":1}]}"""
                    method == "POST" && path == "/slice/v1/meetups/m-1/interest" ->
                        403 to """{"code":"age_restricted","message":"Account restricted under 18+ requirement."}"""
                    else -> 404 to """{"code":"not_found","message":"Not found"}"""
                }
            }

            // WhatsApp channel propagates cleanly on OTP request
            val authCtrl = AuthController(HttpAuthRepository(store), store, scope)
            authCtrl.startSignIn()
            authCtrl.updatePhoneNumber("9876543210")
            authCtrl.submitSigninPhone()
            awaitAuth(authCtrl) { it.stage == AuthStage.OTP_ENTRY }
            assertEquals("whatsapp", authCtrl.uiState.value.otpChannel)

            // Even when age-restricted, finish backup verification first on a new device.
            returnPendingBackup = true
            authCtrl.refreshAccountStatus()
            awaitAuth(authCtrl) { !it.isBusy && it.stage == AuthStage.NEW_DEVICE_BACKUP }
            returnPendingBackup = false
            // A full age-restricted session routes to the restricted account screen.
            returnAgeRestricted = true
            authCtrl.refreshAccountStatus()
            awaitAuth(authCtrl) { !it.isBusy && it.stage == AuthStage.AGE_RESTRICTED }
            assertEquals("approved", authCtrl.uiState.value.accountStatus?.latestDobCorrection?.status)
            authCtrl.openDobCorrection()
            assertEquals(AuthStage.DOB_CORRECTION, authCtrl.uiState.value.stage)
            authCtrl.returnToMeetups()
            assertEquals(AuthStage.AGE_RESTRICTED, authCtrl.uiState.value.stage)

            // Nullable organizer_age parses cleanly & 403 age_restricted sets AccessGateReason.AGE_RESTRICTED
            val meetupRepo = HttpMeetupRepository(
                sessionProvider = { TransportSessionConfig("http://127.0.0.1:$port", "tok.sec") }
            )
            val meetupCtrl = MeetupController(
                repository = meetupRepo,
                scope = scope,
                unresolvedStore = InMemoryUnresolvedWithdrawalStore(),
            )
            meetupCtrl.setAuthenticatedAccount("acc-ok", "Maya", 26)
            meetupCtrl.loadMeetups()
            val deadline = System.currentTimeMillis() + 3000L
            while (System.currentTimeMillis() < deadline && meetupCtrl.uiState.value.meetups.isEmpty()) {
                Thread.sleep(20)
            }
            assertEquals(1, meetupCtrl.uiState.value.meetups.size)
            assertNull(meetupCtrl.uiState.value.meetups.first().organizerAge)

            meetupCtrl.expressInterest("m-1")
            val gateDeadline = System.currentTimeMillis() + 3000L
            while (System.currentTimeMillis() < gateDeadline && meetupCtrl.uiState.value.accessBlocked == null) {
                Thread.sleep(20)
            }
            assertEquals(AccessGateReason.AGE_RESTRICTED, meetupCtrl.uiState.value.accessBlocked?.reason)
        } finally {
            scope.cancel()
        }
    }

    // --- Issue #69: Google-first sign-in and deferred profile (fake server) ---

    private class GoogleFirstServer {
        @Volatile var phoneVerificationOn = false
        @Volatile var profileName: String? = null
        @Volatile var profileRejection: Pair<String, String>? = null
        @Volatile var joined = false
        @Volatile var signinBody: Map<String, Any?> = emptyMap()
        @Volatile var profileBody: Map<String, Any?> = emptyMap()
        @Volatile var statusDown = false
        @Volatile var expiredAfterSave = false
        val holdNextStatus = java.util.concurrent.atomic.AtomicBoolean(false)
        val statusHeld = java.util.concurrent.CountDownLatch(1)
        val releaseStatus = java.util.concurrent.CountDownLatch(1)

        private val state: String
            get() = when {
                phoneVerificationOn -> "phone_unverified"
                profileName == null -> "profile_incomplete"
                else -> "eligible"
            }

        private fun meetup(): String {
            val request = if (joined) {
                ""","my_request":{"request_id":"r-1","plan_id":"m-1","status":"pending","created_at":"2026-12-01T00:00:00Z","updated_at":"2026-12-01T00:00:00Z"}"""
            } else ""
            return """{"plan_id":"m-1","title":"Film","venue":"Indiranagar","starts_at":"2026-12-20T09:00:00Z","theatre_timezone":"Asia/Kolkata","capacity":4,"approved_count":0,"available_seats":4,"derived_status":"upcoming","organizer_name":"Host","organizer_age":30,"version":1$request}"""
        }

        fun respond(method: String, path: String, body: Map<String, Any?>): Pair<Int, String> = when {
            path == "/auth/v1/signin/google/nonce" ->
                if (phoneVerificationOn) 403 to """{"code":"google_signin_disabled","message":"Google sign-in is not available in this environment."}"""
                else 200 to """{"nonce":"g-nonce","expires_in_seconds":300}"""
            path == "/auth/v1/signin/google" -> {
                signinBody = body
                val next = if (profileName == null) "profile" else "meetups"
                200 to """{"account_id":"acc-g","session_token":"gs.sec","session_id":"gs","new_account":true,"next_step":"$next"}"""
            }
            path == "/auth/v1/account/logout" ->
                503 to """{"code":"persistence_unavailable","message":"The service is temporarily unavailable."}"""
            path == "/auth/v1/account/status" && holdNextStatus.compareAndSet(true, false) -> {
                statusHeld.countDown()
                releaseStatus.await(2, java.util.concurrent.TimeUnit.SECONDS)
                401 to """{"code":"authentication_required","message":"Please sign in to continue."}"""
            }
            path == "/auth/v1/account/status" && expiredAfterSave && profileName != null ->
                401 to """{"code":"authentication_required","message":"Please sign in to continue."}"""
            path == "/auth/v1/account/status" && statusDown ->
                503 to """{"code":"persistence_unavailable","message":"The service is temporarily unavailable."}"""
            path == "/auth/v1/account/status" -> {
                val name = profileName?.let { "\"$it\"" } ?: "null"
                val age = if (profileName == null) "null" else "27"
                200 to """{"account_id":"acc-g","session_id":"gs","display_name":$name,"declared_age":$age,"mobile_verified":false,"backup_established":true,"backup_method":"google","backup_verified":true,"session_scope":"full","verification_state":"$state","access_eligible":${state == "eligible"}}"""
            }
            path == "/auth/v1/profile/complete" -> {
                profileBody = body
                val rejection = profileRejection
                if (rejection != null) {
                    400 to """{"code":"${rejection.first}","message":"${rejection.second}"}"""
                } else if (profileName != null) {
                    409 to """{"code":"profile_already_complete","message":"Your profile is already complete."}"""
                } else {
                    profileName = body["display_name"] as String
                    200 to """{"calculated_age":27}"""
                }
            }
            path.startsWith("/slice/") && phoneVerificationOn ->
                403 to """{"code":"mobile_verification_required","message":"Complete mobile verification before accessing meetups."}"""
            path == "/slice/v1/meetups" -> 200 to """{"meetups":[${meetup()}]}"""
            path == "/slice/v1/meetups/m-1" -> 200 to """{"meetup":${meetup()}}"""
            state != "eligible" && path.startsWith("/slice/") ->
                403 to """{"code":"profile_incomplete","message":"Add your name, date of birth and 18+ confirmation to join or create meetups."}"""
            path == "/slice/v1/meetups/m-1/interest" -> {
                joined = true
                200 to """{"outcome":"applied","request":{"request_id":"r-1","plan_id":"m-1","status":"pending","created_at":"2026-12-01T00:00:00Z","updated_at":"2026-12-01T00:00:00Z"},"plan_version":1,"approved_count":0,"available_seats":4}"""
            }
            else -> 404 to """{"code":"not_found","message":"Not found"}"""
        }
    }

    private val fakeGoogle = object : GoogleSignInProvider {
        override suspend fun acquireIdToken(nonce: String) = GoogleSignInResult.Token("id-token:$nonce")
    }

    private fun googleFirst(
        server: GoogleFirstServer,
        token: String = "",
        block: (AuthController, InMemorySessionStore, CoroutineScope) -> Unit,
    ) {
        val scope = CoroutineScope(SupervisorJob() + Dispatchers.Default)
        try {
            responder = server::respond
            val store = InMemorySessionStore(StoredAuthSession("http://127.0.0.1:$port", token))
            val ctrl = AuthController(HttpAuthRepository(store), store, scope, fakeGoogle)
            ctrl.bootstrap()
            block(ctrl, store, scope)
        } finally {
            scope.cancel()
        }
    }

    private fun meetupsFor(store: InMemorySessionStore, scope: CoroutineScope) = MeetupController(
        repository = HttpMeetupRepository({
            store.currentSession()?.let { TransportSessionConfig(it.baseUrl, it.sessionToken) }
        }),
        scope = scope,
    )

    private fun awaitMeetup(ctrl: MeetupController, predicate: () -> Boolean) {
        val deadline = System.currentTimeMillis() + 3000
        while (System.currentTimeMillis() < deadline) {
            if (predicate()) return
            Thread.sleep(15)
        }
        throw AssertionError("Timed out; latest=${ctrl.uiState.value}")
    }

    private fun fillProfile(ctrl: AuthController, name: String = "Riya", dob: String = "1999-01-10", tick: Boolean = true) {
        ctrl.updateDisplayName(name)
        ctrl.updateDobInput(dob)
        ctrl.updateAdultDeclaration(tick)
        ctrl.submitProfile()
    }

    @Test
    fun `google sign-in stores a session and offers a skippable profile screen`() {
        val server = GoogleFirstServer()
        googleFirst(server) { ctrl, store, _ ->
            assertEquals(AuthStage.WELCOME, ctrl.uiState.value.stage)
            ctrl.signInWithGoogle()
            awaitAuth(ctrl) { it.stage == AuthStage.PROFILE && !it.isBusy }
            assertEquals("gs.sec", store.currentSession()?.sessionToken)
            assertEquals("acc-g", store.currentSession()?.accountId)
            assertEquals("id-token:g-nonce", server.signinBody["id_token"])
            assertEquals("g-nonce", server.signinBody["nonce"])

            ctrl.skipProfile()
            assertEquals(AuthStage.AUTHENTICATED_MEETUPS, ctrl.uiState.value.stage)
        }
    }

    @Test
    fun `relaunch with an incomplete profile browses without any phone screen`() {
        googleFirst(GoogleFirstServer(), token = "gs.sec") { ctrl, store, scope ->
            awaitAuth(ctrl) { it.stage == AuthStage.AUTHENTICATED_MEETUPS }
            val meetups = meetupsFor(store, scope)
            meetups.loadMeetups()
            awaitMeetup(meetups) { meetups.uiState.value.meetups.size == 1 }

            // Account settings round trip must not drop a browse-only user back to the welcome screen.
            ctrl.openSessionManagement()
            ctrl.returnToMeetups()
            assertEquals(AuthStage.AUTHENTICATED_MEETUPS, ctrl.uiState.value.stage)
        }
    }

    @Test
    fun `join with an incomplete profile opens the profile screen and works after saving`() {
        val server = GoogleFirstServer()
        googleFirst(server, token = "gs.sec") { ctrl, store, scope ->
            awaitAuth(ctrl) { it.stage == AuthStage.AUTHENTICATED_MEETUPS }
            val meetups = meetupsFor(store, scope)
            meetups.loadMeetups()
            awaitMeetup(meetups) { meetups.uiState.value.meetups.size == 1 }

            meetups.expressInterest("m-1")
            awaitMeetup(meetups) { meetups.uiState.value.profileRequired }
            assertFalse(meetups.uiState.value.isSubmittingAction)
            assertNull(meetups.uiState.value.accessBlocked)
            assertNull(meetups.uiState.value.actionBanner)
            meetups.profileRequestHandled()
            assertFalse(meetups.uiState.value.profileRequired)

            ctrl.openProfile()
            assertEquals(AuthStage.PROFILE, ctrl.uiState.value.stage)
            fillProfile(ctrl)
            awaitAuth(ctrl) { it.stage == AuthStage.AUTHENTICATED_MEETUPS && !it.isBusy }
            assertEquals("Bearer gs.sec", authByPath["/auth/v1/profile/complete"])
            assertEquals("Riya", ctrl.uiState.value.accountStatus?.displayName)

            // A late Join refusal must not reopen the finished form.
            ctrl.openProfile()
            assertEquals(AuthStage.AUTHENTICATED_MEETUPS, ctrl.uiState.value.stage)
            assertEquals("", ctrl.uiState.value.dobInput)
            assertEquals(
                mapOf("display_name" to "Riya", "declared_dob" to "1999-01-10", "adult_declaration_accepted" to true),
                server.profileBody,
            )

            meetups.expressInterest("m-1")
            awaitMeetup(meetups) { meetups.uiState.value.meetups.first().status == ParticipationStatus.PENDING }
        }
    }

    @Test
    fun `my-request refusing an incomplete profile asks for the profile and keeps the withdrawal guard`() {
        val server = GoogleFirstServer()
        server.joined = true
        googleFirst(server, token = "gs.sec") { ctrl, store, scope ->
            awaitAuth(ctrl) { it.stage == AuthStage.AUTHENTICATED_MEETUPS }
            val guards = InMemoryUnresolvedWithdrawalStore()
            guards.markUnresolved(unresolvedWithdrawalKey("m-1", "r-1", null))
            val meetups = MeetupController(
                repository = HttpMeetupRepository({ TransportSessionConfig("http://127.0.0.1:$port", "gs.sec") }),
                scope = scope,
                unresolvedStore = guards,
            )
            meetups.loadMeetups()
            awaitMeetup(meetups) { meetups.uiState.value.meetups.size == 1 }
            meetups.checkLatestStatus("m-1")
            awaitMeetup(meetups) { meetups.uiState.value.profileRequired }
            assertFalse(meetups.uiState.value.isSubmittingAction)
            assertTrue(meetups.uiState.value.meetups.first().hasUnresolvedWithdrawal)
            assertEquals(1, guards.unresolvedKeys().size)
        }
    }

    @Test
    fun `session ending right after the profile is saved returns to sign-in`() {
        val server = GoogleFirstServer()
        server.expiredAfterSave = true
        googleFirst(server, token = "gs.sec") { ctrl, store, _ ->
            awaitAuth(ctrl) { it.stage == AuthStage.AUTHENTICATED_MEETUPS }
            ctrl.openProfile()
            fillProfile(ctrl)
            awaitAuth(ctrl) { it.stage == AuthStage.WELCOME && !it.isBusy }
            assertTrue(store.currentSession()?.sessionToken.isNullOrEmpty())
        }
    }

    @Test
    fun `late sign-out check does not clear a newer Google session`() {
        val server = GoogleFirstServer()
        googleFirst(server, token = "gs.sec") { ctrl, store, _ ->
            awaitAuth(ctrl) { it.stage == AuthStage.AUTHENTICATED_MEETUPS }
            ctrl.logout()
            awaitAuth(ctrl) { it.logoutUncertain }
            server.holdNextStatus.set(true)
            ctrl.cancelFailedSignOut()
            assertTrue(server.statusHeld.await(2, java.util.concurrent.TimeUnit.SECONDS))

            ctrl.forceLocalSignOut()
            ctrl.signInWithGoogle()
            awaitAuth(ctrl) { it.stage == AuthStage.PROFILE && !it.isBusy }
            server.releaseStatus.countDown()
            Thread.sleep(300)

            assertEquals(AuthStage.PROFILE, ctrl.uiState.value.stage)
            assertEquals("gs.sec", store.currentSession()?.sessionToken)
        }
    }

    @Test
    fun `each profile rejection shows the server message and saves nothing`() {
        val server = GoogleFirstServer()
        googleFirst(server, token = "gs.sec") { ctrl, _, _ ->
            awaitAuth(ctrl) { it.stage == AuthStage.AUTHENTICATED_MEETUPS }
            ctrl.openProfile()

            fillProfile(ctrl, name = "   ")
            assertEquals("Display name must be 1 to 100 characters.", ctrl.uiState.value.errorMessage)

            val rejections = listOf(
                "underage" to "You must be 18 or older to create a Day account.",
                "future_dob" to "Date of birth cannot be in the future.",
                "adult_declaration_required" to "You must confirm that you are 18 or older.",
                "invalid_display_name" to "Display name must be 1 to 100 characters.",
            )
            fillProfile(ctrl, name = "a".repeat(101))
            assertEquals("Display name must be 1 to 100 characters.", ctrl.uiState.value.errorMessage)

            for (rejection in rejections) {
                server.profileRejection = rejection
                fillProfile(ctrl, tick = rejection.first != "adult_declaration_required")
                awaitAuth(ctrl) { !it.isBusy && it.errorMessage == rejection.second }
                assertEquals(AuthStage.PROFILE, ctrl.uiState.value.stage)
                assertEquals(rejection.first != "adult_declaration_required", server.profileBody["adult_declaration_accepted"])
            }
            assertNull(server.profileName)
        }
    }

    @Test
    fun `retrying a profile save that already landed carries on to meetups`() {
        val server = GoogleFirstServer()
        googleFirst(server, token = "gs.sec") { ctrl, _, _ ->
            awaitAuth(ctrl) { it.stage == AuthStage.AUTHENTICATED_MEETUPS }
            ctrl.openProfile()
            server.profileName = "Riya" // first save committed but its response was lost
            fillProfile(ctrl)
            awaitAuth(ctrl) { it.stage == AuthStage.AUTHENTICATED_MEETUPS && !it.isBusy }
            assertNull(ctrl.uiState.value.errorMessage)
        }
    }

    @Test
    fun `a failed status read after saving keeps the form so Continue can retry`() {
        val server = GoogleFirstServer()
        googleFirst(server, token = "gs.sec") { ctrl, _, _ ->
            awaitAuth(ctrl) { it.stage == AuthStage.AUTHENTICATED_MEETUPS }
            ctrl.openProfile()
            server.statusDown = true
            fillProfile(ctrl)
            awaitAuth(ctrl) { !it.isBusy && it.errorMessage != null }
            assertEquals("1999-01-10", ctrl.uiState.value.dobInput)

            server.statusDown = false
            ctrl.submitProfile()
            awaitAuth(ctrl) { it.stage == AuthStage.AUTHENTICATED_MEETUPS && !it.isBusy }
            assertEquals("", ctrl.uiState.value.dobInput)
        }
    }

    @Test
    fun `a late join refusal does not pull the user off another screen`() {
        googleFirst(GoogleFirstServer(), token = "gs.sec") { ctrl, _, _ ->
            awaitAuth(ctrl) { it.stage == AuthStage.AUTHENTICATED_MEETUPS }
            ctrl.openSessionManagement()
            ctrl.openProfile()
            assertEquals(AuthStage.SESSION_MANAGEMENT, ctrl.uiState.value.stage)
        }
    }

    @Test
    fun `phone_unverified shows the safety banner and no phone screen`() {
        val server = GoogleFirstServer()
        server.profileName = "Riya"
        server.phoneVerificationOn = true
        googleFirst(server, token = "gs.sec") { ctrl, store, scope ->
            awaitAuth(ctrl) { it.stage == AuthStage.AUTHENTICATED_MEETUPS }
            assertEquals(
                "New safety step: verify your phone to keep joining meetups",
                phoneSafetyBanner(ctrl.uiState.value.accountStatus?.verificationState),
            )
            assertNull(phoneSafetyBanner("eligible"))
            assertNull(phoneSafetyBanner("profile_incomplete"))

            val meetups = meetupsFor(store, scope)
            meetups.loadMeetups()
            awaitMeetup(meetups) { meetups.uiState.value.accessBlocked != null }
            assertEquals(AccessGateReason.MOBILE_VERIFICATION_REQUIRED, meetups.uiState.value.accessBlocked?.reason)
        }
    }

    @Test
    fun `server with phone verification on falls back to the phone start`() {
        val server = GoogleFirstServer()
        server.phoneVerificationOn = true
        googleFirst(server) { ctrl, store, _ ->
            assertFalse(ctrl.uiState.value.googleSigninDisabled)
            ctrl.signInWithGoogle()
            awaitAuth(ctrl) { it.googleSigninDisabled && !it.isBusy }
            assertEquals(AuthStage.WELCOME, ctrl.uiState.value.stage)
            assertEquals("", store.currentSession()?.sessionToken)
            ctrl.startSignIn()
            assertEquals(AuthStage.SIGN_IN, ctrl.uiState.value.stage)
        }
    }

    @Test
    fun `an ended session returns to the google welcome screen`() {
        googleFirst(GoogleFirstServer(), token = "gs.sec") { ctrl, _, _ ->
            awaitAuth(ctrl) { it.stage == AuthStage.AUTHENTICATED_MEETUPS }
            ctrl.onSessionUnauthorized()
            assertEquals(AuthStage.WELCOME, ctrl.uiState.value.stage)
        }
    }
}
