package com.day.scaffold.auth

import com.day.scaffold.auth.data.HttpAuthRepository
import com.day.scaffold.auth.data.InMemorySessionStore
import com.day.scaffold.auth.domain.AuthStage
import com.day.scaffold.auth.domain.BackupMethod
import com.day.scaffold.auth.domain.DobValidation
import com.day.scaffold.auth.domain.GoogleSignInProvider
import com.day.scaffold.auth.domain.GoogleSignInResult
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
            responder = { method, path, _ ->
                when {
                    method == "POST" && path == "/auth/v1/onboarding/start" ->
                        201 to """{"account_id":"acc-1","session_token":"sid.sec","session_id":"sid","calculated_age":27,"next_step":"phone_verification"}"""
                    method == "POST" && path == "/auth/v1/onboarding/phone/request-otp" ->
                        200 to """{"challenge_id":"ch-1","expires_in_seconds":600}"""
                    method == "POST" && path == "/auth/v1/onboarding/phone/verify-otp" ->
                        200 to """{"phone_verified":true,"next_step":"backup_setup"}"""
                    method == "POST" && path == "/auth/v1/onboarding/backup/recovery-codes/generate" ->
                        200 to """{"set_id":"set-1","recovery_codes":["ABCD-EFGH-JKLM","2345-6789-PQRS"],"acknowledged":false}"""
                    method == "POST" && path == "/auth/v1/onboarding/backup/recovery-codes/acknowledge" -> {
                        acked = true
                        200 to """{"method":"recovery_codes","onboarding_complete":true}"""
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
                        200 to """{"challenge_id":"ch-2","expires_in_seconds":600}"""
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
}
