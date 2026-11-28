package com.day.scaffold.meetup

import com.day.scaffold.meetup.data.HttpMeetupRepository
import com.day.scaffold.meetup.data.TransportSessionConfig
import com.day.scaffold.meetup.domain.AccessGateReason
import com.day.scaffold.meetup.domain.MeetupFailure
import com.day.scaffold.meetup.domain.MeetupResult
import com.day.scaffold.meetup.domain.ParticipationStatus
import com.day.scaffold.meetup.ui.MeetupController
import com.day.scaffold.meetup.ui.MeetupUiState
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.cancel
import kotlinx.coroutines.runBlocking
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
import java.util.concurrent.CopyOnWriteArrayList
import java.util.concurrent.Executors

class MeetupControllerTest {
    private lateinit var serverSocket: ServerSocket
    private var port: Int = 0
    private val executor = Executors.newCachedThreadPool()
    private val recordedCalls = CopyOnWriteArrayList<Pair<String, String>>()
    private val recordedHeaders = CopyOnWriteArrayList<Map<String, String>>()

    @Volatile
    private var responder: (String, String) -> Pair<Int, String> = { _, _ -> 200 to """{"meetups":[]}""" }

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
                        val headers = linkedMapOf<String, String>()
                        var contentLength = 0
                        while (true) {
                            val line = reader.readLine() ?: break
                            if (line.isEmpty()) break
                            val idx = line.indexOf(':')
                            if (idx > 0) {
                                val k = line.substring(0, idx).trim()
                                val v = line.substring(idx + 1).trim()
                                headers[k] = v
                                if (k.equals("Content-Length", ignoreCase = true)) {
                                    contentLength = v.toIntOrNull() ?: 0
                                }
                            }
                        }
                        if (contentLength > 0) {
                            val buf = CharArray(contentLength)
                            var read = 0
                            while (read < contentLength) {
                                val n = reader.read(buf, read, contentLength - read)
                                if (n < 0) break
                                read += n
                            }
                        }
                        recordedCalls.add(method to path)
                        recordedHeaders.add(headers)
                        val (status, body) = responder(method, path)
                        val bodyBytes = body.toByteArray(Charsets.UTF_8)
                        val head = buildString {
                            append("HTTP/1.1 ").append(status).append(" Status\r\n")
                            append("Content-Type: application/json\r\n")
                            append("Content-Length: ").append(bodyBytes.size).append("\r\n")
                            append("Connection: close\r\n\r\n")
                        }.toByteArray(Charsets.UTF_8)
                        val out = sock.getOutputStream()
                        out.write(head)
                        out.write(bodyBytes)
                        out.flush()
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

    private fun newRepo(token: String = "tok-test-1", customPort: Int = port): HttpMeetupRepository =
        HttpMeetupRepository(
            sessionProvider = { TransportSessionConfig("http://127.0.0.1:$customPort", token) },
            connectTimeoutMs = 500,
            readTimeoutMs = 1500,
        )

    private fun awaitState(controller: MeetupController, predicate: (MeetupUiState) -> Boolean) {
        val deadline = System.currentTimeMillis() + 3000
        while (System.currentTimeMillis() < deadline) {
            if (predicate(controller.uiState.value)) return
            Thread.sleep(15)
        }
        throw AssertionError("Timed out waiting for state; latest=${controller.uiState.value}")
    }

    @Test
    fun `loading empty offline unauthorized and uncertain states are handled cleanly`() {
        val scope = CoroutineScope(SupervisorJob() + Dispatchers.Default)
        try {
            val ctrl = MeetupController(newRepo(), scope)
            assertTrue(ctrl.uiState.value.isLoading)

            // Empty discovery response
            responder = { _, _ -> 200 to """{"meetups":[]}""" }
            ctrl.loadMeetups()
            awaitState(ctrl) { !it.isLoading && it.offlineError == null && it.accessBlocked == null }
            assertEquals(0, ctrl.uiState.value.meetups.size)
            assertFalse(recordedHeaders.last().keys.any { it.equals("X-Actor-Id", ignoreCase = true) })
            assertEquals("Bearer tok-test-1", recordedHeaders.last().entries.first { it.key.equals("Authorization", ignoreCase = true) }.value)

            // 401 unauthorized
            responder = { _, _ -> 401 to """{"code":"authentication_required","message":"Bearer required"}""" }
            ctrl.loadMeetups()
            awaitState(ctrl) { it.accessBlocked?.reason == AccessGateReason.UNAUTHENTICATED }

            // 403 verification uncertainty -> retry & appeal flags preserved
            responder = { _, _ ->
                403 to """{"code":"verification_uncertain","message":"Retry or appeal","retry_supported":true,"appeal_supported":true}"""
            }
            ctrl.loadMeetups()
            awaitState(ctrl) { it.accessBlocked?.reason == AccessGateReason.VERIFICATION_UNCERTAIN }
            assertTrue(ctrl.uiState.value.accessBlocked!!.retrySupported)
            assertTrue(ctrl.uiState.value.accessBlocked!!.appealSupported)

            // 503 authentication_unavailable -> fail closed
            responder = { _, _ ->
                503 to """{"code":"authentication_unavailable","message":"Auth unconfigured"}"""
            }
            ctrl.loadMeetups()
            awaitState(ctrl) { it.accessBlocked?.reason == AccessGateReason.UNCONFIGURED_AUTH }

            // Offline connection refused
            val unusedPort = ServerSocket(0).use { it.localPort }
            val offlineCtrl = MeetupController(newRepo(customPort = unusedPort), scope)
            offlineCtrl.loadMeetups()
            awaitState(offlineCtrl) { !it.isLoading && it.offlineError != null }
        } finally {
            scope.cancel()
        }
    }

    @Test
    fun `full closed stale error mappings return actionable domain failures`() = runBlocking {
        val repo = newRepo()

        responder = { _, _ -> 409 to """{"code":"full","message":"Meetup full"}""" }
        val rFull = repo.expressInterest("p1")
        assertTrue(rFull is MeetupResult.Failure && rFull.error is MeetupFailure.Conflict)
        assertEquals("full", ((rFull as MeetupResult.Failure).error as MeetupFailure.Conflict).code)

        responder = { _, _ -> 409 to """{"code":"closed","message":"Meetup closed"}""" }
        val rClosed = repo.expressInterest("p1")
        assertTrue(rClosed is MeetupResult.Failure && rClosed.error is MeetupFailure.Conflict)
        assertEquals("closed", ((rClosed as MeetupResult.Failure).error as MeetupFailure.Conflict).code)

        responder = { _, _ -> 412 to """{"code":"stale_plan_version","message":"Stale version"}""" }
        val rStale = repo.expressInterest("p1")
        assertTrue(rStale is MeetupResult.Failure && rStale.error is MeetupFailure.Stale)
    }

    @Test
    fun `express interest dismissal unknown result unresolved guard and restart reload`() {
        val scope = CoroutineScope(SupervisorJob() + Dispatchers.Default)
        try {
            var requestStatus: String? = null
            fun meetupJson(reqStatus: String?): String {
                val myReq = if (reqStatus == null) "null" else """{"request_id":"req-1","plan_id":"plan-1","status":"$reqStatus","decided_at":null,"withdrawn_at":null,"created_at":"2026-12-01T10:00:00Z","updated_at":"2026-12-01T10:00:00Z"}"""
                return """{"plan_id":"plan-1","title":"The Glass Comet","venue":"Lantern Hall","starts_at":"2026-12-06T14:00:00Z","theatre_timezone":"Asia/Kolkata","capacity":8,"approved_count":6,"available_seats":2,"derived_status":"upcoming","organizer_name":"Mira Sol","organizer_age":31,"version":2,"my_request":$myReq}"""
            }

            responder = { method, path ->
                when {
                    method == "GET" && path == "/slice/v1/meetups" ->
                        200 to """{"meetups":[${meetupJson(requestStatus)}]}"""
                    method == "GET" && path == "/slice/v1/meetups/plan-1" ->
                        200 to """{"meetup":${meetupJson(requestStatus)}}"""
                    method == "POST" && path == "/slice/v1/meetups/plan-1/interest" -> {
                        requestStatus = "pending"
                        201 to """{"outcome":"applied"}"""
                    }
                    method == "POST" && path == "/slice/v1/meetups/plan-1/requests/req-1/withdraw" ->
                        503 to """{"code":"commit_uncertain","message":"Uncertain"}"""
                    method == "GET" && path == "/slice/v1/meetups/plan-1/my-request" ->
                        200 to """{"plan_id":"plan-1","capacity":8,"approved_count":6,"available_seats":2,"derived_status":"upcoming","version":3,"request":${if (requestStatus == null) "null" else """{"request_id":"req-1","plan_id":"plan-1","status":"$requestStatus","decided_at":null,"withdrawn_at":null,"created_at":"2026-12-01T10:00:00Z","updated_at":"2026-12-01T10:00:00Z"}"""}}"""
                    else -> 404 to """{"code":"not_found","message":"Not found"}"""
                }
            }

            val ctrl = MeetupController(newRepo(), scope)
            ctrl.loadMeetups()
            awaitState(ctrl) { !it.isLoading && it.meetups.size == 1 }
            assertEquals("Sun 6 Dec 2026 · 7:30 PM IST", ctrl.uiState.value.meetups.first().dateTimeLabel)

            // Express interest -> Pending
            ctrl.openMeetup("plan-1")
            ctrl.expressInterest("plan-1")
            awaitState(ctrl) { !it.isSubmittingAction && it.activeMeetup?.status == ParticipationStatus.PENDING }

            // Pre-confirmation dismissal sends zero withdraw POSTs
            val postsBeforeDismiss = recordedCalls.count { it.first == "POST" && it.second.endsWith("/withdraw") }
            ctrl.openWithdrawConfirmation("plan-1")
            assertTrue(ctrl.uiState.value.showWithdrawConfirmation)
            ctrl.dismissWithdrawConfirmation()
            assertFalse(ctrl.uiState.value.showWithdrawConfirmation)
            assertEquals(postsBeforeDismiss, recordedCalls.count { it.first == "POST" && it.second.endsWith("/withdraw") })

            // Confirm withdrawal -> 503 commit_uncertain -> UnknownResult + unresolved guard
            ctrl.openWithdrawConfirmation("plan-1")
            ctrl.confirmWithdrawal("plan-1")
            awaitState(ctrl) { !it.isSubmittingAction && it.activeMeetup?.status == ParticipationStatus.UNKNOWN_RESULT }
            assertTrue(ctrl.uiState.value.activeMeetup!!.hasUnresolvedWithdrawal)

            // Check latest status returning pending preserves unresolved guard (no blind re-withdraw!)
            ctrl.checkLatestStatus("plan-1")
            awaitState(ctrl) { !it.isSubmittingAction && it.activeMeetup?.status == ParticipationStatus.PENDING }
            assertTrue(ctrl.uiState.value.activeMeetup!!.hasUnresolvedWithdrawal)
            ctrl.openWithdrawConfirmation("plan-1")
            assertFalse(ctrl.uiState.value.showWithdrawConfirmation)

            // Check latest status once server reflects withdrawn -> ConfirmedWithdrawn & clears guard
            requestStatus = "withdrawn"
            ctrl.checkLatestStatus("plan-1")
            awaitState(ctrl) { !it.isSubmittingAction && it.activeMeetup?.status == ParticipationStatus.WITHDRAWN }
            assertFalse(ctrl.uiState.value.activeMeetup!!.hasUnresolvedWithdrawal)

            // App restart (brand-new MeetupController) reloads committed withdrawn status from server
            val restartedCtrl = MeetupController(newRepo(), scope)
            restartedCtrl.loadMeetups()
            awaitState(restartedCtrl) { !it.isLoading && it.meetups.firstOrNull()?.status == ParticipationStatus.WITHDRAWN }
            assertNotNull(restartedCtrl.uiState.value.meetups.first().myRequestId)
            assertNull(restartedCtrl.uiState.value.actionBanner)
        } finally {
            scope.cancel()
        }
    }
}
