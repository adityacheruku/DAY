package com.day.scaffold.auth

import com.day.scaffold.auth.data.EncryptedSessionStore
import com.day.scaffold.auth.data.HttpAuthRepository
import com.day.scaffold.auth.data.InMemorySessionStore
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
}
