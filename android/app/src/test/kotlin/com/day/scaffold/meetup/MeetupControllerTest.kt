package com.day.scaffold.meetup

import com.day.scaffold.meetup.data.HttpMeetupRepository
import com.day.scaffold.meetup.data.SharedPrefsUnresolvedWithdrawalStore
import android.content.SharedPreferences
import java.lang.reflect.Proxy
import com.day.scaffold.meetup.data.TransportSessionConfig
import com.day.scaffold.meetup.domain.AccessGateReason
import com.day.scaffold.meetup.domain.DerivedPlanLifecycle
import com.day.scaffold.meetup.domain.MeetupRepository
import com.day.scaffold.meetup.domain.MeetupSummary
import com.day.scaffold.meetup.domain.UnresolvedWithdrawalStore
import com.day.scaffold.meetup.domain.InMemoryUnresolvedWithdrawalStore
import com.day.scaffold.meetup.domain.MeetupFailure
import com.day.scaffold.meetup.domain.MeetupResult
import com.day.scaffold.meetup.domain.ParticipationStatus
import com.day.scaffold.meetup.domain.OrganizerRequest
import com.day.scaffold.meetup.domain.OrganizerRequests
import com.day.scaffold.meetup.domain.unresolvedWithdrawalKey
import com.day.scaffold.meetup.ui.MeetupController
import com.day.scaffold.meetup.ui.MeetupUiState
import kotlinx.coroutines.CompletableDeferred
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
    private fun hostMeetup() = MeetupSummary("plan-1", "Film", "Hall", "Tomorrow", 1, 0, 1,
        DerivedPlanLifecycle.UPCOMING, "Host", 30, 1L, null, ParticipationStatus.NO_REQUEST,
        isOrganizer = true)

    private fun inbox(status: ParticipationStatus = ParticipationStatus.PENDING) = OrganizerRequests(
        "plan-1", 1, if (status == ParticipationStatus.APPROVED) 1 else 0,
        if (status == ParticipationStatus.APPROVED) 0 else 1, DerivedPlanLifecycle.UPCOMING,
        if (status == ParticipationStatus.APPROVED) 3L else 2L,
        listOf(OrganizerRequest("req-1", "Guest", 25, status)))

    private open class HostRepo : MeetupRepository {
        override suspend fun fetchMeetups() = MeetupResult.Success(listOf(MeetupSummary(
            "plan-1", "Film", "Hall", "Tomorrow", 1, 0, 1, DerivedPlanLifecycle.UPCOMING,
            "Host", 30, 1L, null, ParticipationStatus.NO_REQUEST, isOrganizer = true)))
        override suspend fun fetchMeetupDetail(planId: String) = fetchMeetups().value.single().let { MeetupResult.Success(it) }
        override suspend fun fetchOrganizerRequests(planId: String): MeetupResult<OrganizerRequests> = error("override")
        override suspend fun approveRequest(planId: String, requestId: String): MeetupResult<OrganizerRequests> = error("override")
        override suspend fun expressInterest(planId: String) = error("host must not express interest")
        override suspend fun checkLatestRequestStatus(planId: String) = error("unused")
        override suspend fun withdrawRequest(planId: String, requestId: String) = error("unused")
    }

    @Test
    fun `accept waits for server and repeated taps send once then confirm one place`() = runBlocking {
        val gate = CompletableDeferred<Unit>()
        val started = CompletableDeferred<Unit>()
        var calls = 0
        val repo = object : HostRepo() {
            override suspend fun fetchOrganizerRequests(planId: String) = MeetupResult.Success(inbox())
            override suspend fun approveRequest(planId: String, requestId: String): MeetupResult<OrganizerRequests> {
                calls++
                started.complete(Unit)
                gate.await()
                return MeetupResult.Success(inbox(ParticipationStatus.APPROVED))
            }
        }
        val scope = CoroutineScope(SupervisorJob() + Dispatchers.Default)
        try {
            val ctrl = MeetupController(repo, scope, accountId = "host")
            ctrl.loadMeetups()
            awaitState(ctrl) { !it.isLoading }
            ctrl.openMeetup("plan-1")
            ctrl.openOrganizerRequests("plan-1")
            awaitState(ctrl) { it.organizerRequests != null }
            ctrl.approveGuestRequest("plan-1", "req-1")
            started.await()
            repeat(10) { ctrl.approveGuestRequest("plan-1", "req-1") }
            assertEquals(ParticipationStatus.PENDING, ctrl.uiState.value.organizerRequests!!.requests.single().status)
            assertEquals(0, ctrl.uiState.value.activeMeetup!!.approvedCount)
            gate.complete(Unit)
            awaitState(ctrl) { it.approvingRequestId == null && it.activeMeetup?.approvedCount == 1 }
            ctrl.approveGuestRequest("plan-1", "req-1")
            assertEquals(1, calls)
            assertEquals(0, ctrl.uiState.value.activeMeetup!!.placesAvailable)
        } finally { scope.cancel() }
    }

    @Test
    fun `failed acceptance clears stale inbox and requires refresh without optimistic seat`() {
        var calls = 0
        val repo = object : HostRepo() {
            override suspend fun fetchOrganizerRequests(planId: String) = MeetupResult.Success(inbox())
            override suspend fun approveRequest(planId: String, requestId: String): MeetupResult<OrganizerRequests> {
                calls++
                return MeetupResult.Failure(MeetupFailure.CommitUncertain("Unknown"))
            }
        }
        val scope = CoroutineScope(SupervisorJob() + Dispatchers.Default)
        try {
            val ctrl = MeetupController(repo, scope)
            ctrl.loadMeetups()
            awaitState(ctrl) { !it.isLoading }
            ctrl.openMeetup("plan-1")
            ctrl.openOrganizerRequests("plan-1")
            awaitState(ctrl) { it.organizerRequests != null }
            ctrl.approveGuestRequest("plan-1", "req-1")
            awaitState(ctrl) { it.organizerRefreshRequired }
            ctrl.approveGuestRequest("plan-1", "req-1")
            assertNull(ctrl.uiState.value.organizerRequests)
            assertEquals(0, ctrl.uiState.value.activeMeetup!!.approvedCount)
            assertEquals(1, calls)
        } finally { scope.cancel() }
    }

    @Test
    fun `private inbox is cleared on account switch and late roster cannot return`() = runBlocking {
        val gate = CompletableDeferred<Unit>()
        val started = CompletableDeferred<Unit>()
        val repo = object : HostRepo() {
            override suspend fun fetchOrganizerRequests(planId: String): MeetupResult<OrganizerRequests> {
                started.complete(Unit)
                gate.await()
                return MeetupResult.Success(inbox())
            }
        }
        val scope = CoroutineScope(SupervisorJob() + Dispatchers.Default)
        try {
            val ctrl = MeetupController(repo, scope, accountId = "host")
            ctrl.loadMeetups()
            awaitState(ctrl) { !it.isLoading }
            ctrl.openMeetup("plan-1")
            ctrl.openOrganizerRequests("plan-1")
            started.await()
            ctrl.setAuthenticatedAccount("guest", "Guest", 25)
            assertNull(ctrl.uiState.value.organizerRequests)
            assertTrue(ctrl.uiState.value.meetups.isEmpty())
            gate.complete(Unit)
            Thread.sleep(80)
            assertFalse(ctrl.uiState.value.showOrganizerRequests)
            assertNull(ctrl.uiState.value.organizerRequests)
        } finally { scope.cancel() }
    }

    @Test
    fun `pending guest status refresh observes approval without withdrawal dispatch`() {
        val scope = CoroutineScope(SupervisorJob() + Dispatchers.Default)
        val pending = hostMeetup().copy(isOrganizer = false, status = ParticipationStatus.PENDING, myRequestId = "req-1")
        val repo = object : HostRepo() {
            override suspend fun fetchMeetups() = MeetupResult.Success(listOf(pending))
            override suspend fun fetchMeetupDetail(planId: String) = MeetupResult.Success(pending.copy(
                status = ParticipationStatus.APPROVED, approvedCount = 1, placesAvailable = 0, version = 3L))
        }
        try {
            val ctrl = MeetupController(repo, scope)
            ctrl.loadMeetups()
            awaitState(ctrl) { !it.isLoading }
            ctrl.checkLatestStatus("plan-1")
            awaitState(ctrl) { it.activeMeetup?.status == ParticipationStatus.APPROVED }
            ctrl.openOrganizerRequests("plan-1")
            assertFalse(ctrl.uiState.value.showOrganizerRequests)
        } finally { scope.cancel() }
    }

    @Test
    fun `organizer repository rejects cross-plan inbox and malformed approval instead of confirming`() = runBlocking {
        responder = { _, _ -> 200 to """{"plan_id":"someone-elses-plan"}""" }
        assertTrue(newRepo().fetchOrganizerRequests("plan-1") is MeetupResult.Failure)
        responder = { _, _ -> 200 to "{}" }
        assertTrue(newRepo().approveRequest("plan-1", "req-1") is MeetupResult.Failure)
    }

    @Test
    fun `HTTP organizer inbox and acceptance parse authoritative counts and 64 bit versions`() = runBlocking {
        var approved = false
        val version = 2147483650L
        fun request() = """{"request_id":"req-1","plan_id":"plan-1","requester_id":"guest-1","requester_name":"Guest","requester_age":25,"status":"${if (approved) "approved" else "pending"}","decided_at":null,"withdrawn_at":null,"created_at":"2026-12-01T10:00:00Z","updated_at":"2026-12-01T10:00:00Z"}"""
        responder = { method, path ->
            when {
                method == "GET" && path == "/slice/v1/organizer/meetups/plan-1/requests" ->
                    200 to """{"plan_id":"plan-1","capacity":1,"approved_count":${if (approved) 1 else 0},"available_seats":${if (approved) 0 else 1},"derived_status":"upcoming","version":$version,"requests":[${request()}]}"""
                method == "POST" && path.endsWith("/req-1/approve") -> {
                    approved = true
                    200 to """{"outcome":"applied","request":${request()},"plan_version":$version,"approved_count":1,"available_seats":0}"""
                }
                else -> 404 to """{"code":"not_found","message":"Not found"}"""
            }
        }
        val repo = newRepo()
        val pending = repo.fetchOrganizerRequests("plan-1") as MeetupResult.Success
        assertEquals(ParticipationStatus.PENDING, pending.value.requests.single().status)
        assertEquals(version, pending.value.version)
        val accepted = repo.approveRequest("plan-1", "req-1") as MeetupResult.Success
        assertEquals(ParticipationStatus.APPROVED, accepted.value.requests.single().status)
        assertEquals(1, accepted.value.approvedCount)
        assertEquals(0, accepted.value.placesAvailable)
        assertEquals(1, recordedCalls.count { it.first == "POST" && it.second.endsWith("/approve") })
        assertEquals(2, recordedCalls.count { it.first == "GET" && it.second.endsWith("/requests") })
    }

    @Test
    fun `delayed inbox cannot show confirmed guest after newer meetup version`() = runBlocking {
        val gate = CompletableDeferred<Unit>()
        val started = CompletableDeferred<Unit>()
        var version = 1L
        val repo = object : HostRepo() {
            override suspend fun fetchMeetups() = MeetupResult.Success(listOf(hostMeetup().copy(version = version)))
            override suspend fun fetchOrganizerRequests(planId: String): MeetupResult<OrganizerRequests> {
                started.complete(Unit)
                gate.await()
                return MeetupResult.Success(inbox(ParticipationStatus.APPROVED)) // v3, now obsolete
            }
        }
        val scope = CoroutineScope(SupervisorJob() + Dispatchers.Default)
        try {
            val ctrl = MeetupController(repo, scope)
            ctrl.loadMeetups()
            awaitState(ctrl) { !it.isLoading }
            ctrl.openMeetup("plan-1")
            ctrl.openOrganizerRequests("plan-1")
            started.await()
            version = 4L // A concurrent withdrawal/cancellation is already reflected in the list.
            ctrl.loadMeetups()
            awaitState(ctrl) { it.activeMeetup?.version == 4L }
            gate.complete(Unit)
            awaitState(ctrl) { it.organizerRefreshRequired }
            assertNull(ctrl.uiState.value.organizerRequests)
            assertEquals(0, ctrl.uiState.value.activeMeetup!!.approvedCount)
        } finally { scope.cancel() }
    }

    @Test
    fun `full and closed inboxes never dispatch acceptance`() {
        for (closed in listOf(false, true)) {
            val repo = object : HostRepo() {
                override suspend fun fetchOrganizerRequests(planId: String) = MeetupResult.Success(inbox().copy(
                    approvedCount = if (closed) 0 else 1, placesAvailable = if (closed) 1 else 0,
                    derivedLifecycle = if (closed) DerivedPlanLifecycle.CANCELLED else DerivedPlanLifecycle.UPCOMING))
            }
            val scope = CoroutineScope(SupervisorJob() + Dispatchers.Default)
            try {
                val ctrl = MeetupController(repo, scope)
                ctrl.loadMeetups()
                awaitState(ctrl) { !it.isLoading }
                ctrl.openMeetup("plan-1")
                ctrl.openOrganizerRequests("plan-1")
                awaitState(ctrl) { it.organizerRequests != null }
                ctrl.approveGuestRequest("plan-1", "req-1") // fake throws if dispatched
                assertNull(ctrl.uiState.value.approvingRequestId)
            } finally { scope.cancel() }
        }
    }

    @Test
    fun `newer meetup read invalidates already displayed older organizer roster`() {
        var version = 1L
        val repo = object : HostRepo() {
            override suspend fun fetchMeetups() = MeetupResult.Success(listOf(hostMeetup().copy(version = version)))
            override suspend fun fetchOrganizerRequests(planId: String) = MeetupResult.Success(inbox(ParticipationStatus.APPROVED))
        }
        val scope = CoroutineScope(SupervisorJob() + Dispatchers.Default)
        try {
            val ctrl = MeetupController(repo, scope)
            ctrl.loadMeetups()
            awaitState(ctrl) { !it.isLoading }
            ctrl.openMeetup("plan-1")
            ctrl.openOrganizerRequests("plan-1")
            awaitState(ctrl) { it.organizerRequests != null }
            version = 4L
            ctrl.loadMeetups()
            awaitState(ctrl) { it.activeMeetup?.version == 4L }
            assertNull(ctrl.uiState.value.organizerRequests)
            assertTrue(ctrl.uiState.value.organizerRefreshRequired)
        } finally { scope.cancel() }
    }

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
                        201 to """{"outcome":"applied","request":{"request_id":"req-1","plan_id":"plan-1","status":"pending","decided_at":null,"withdrawn_at":null,"created_at":"2026-12-01T10:00:00Z","updated_at":"2026-12-01T10:00:00Z"},"plan_version":2,"approved_count":6,"available_seats":2}"""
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

    @Test
    fun `meetup versions retain the PostgreSQL bigint range`() = runBlocking {
        for (version in listOf(2_147_483_648L, Long.MAX_VALUE)) {
            responder = { _, _ ->
                200 to """{"meetup":{"plan_id":"plan-1","title":"Film","venue":"Cinema","starts_at":"2030-06-15T18:30:00Z","theatre_timezone":"Asia/Kolkata","capacity":2,"approved_count":0,"available_seats":2,"derived_status":"upcoming","organizer_name":"Host","organizer_age":30,"version":$version,"my_request":null}}"""
            }
            val result = newRepo().fetchMeetupDetail("plan-1")
            assertTrue(result is MeetupResult.Success)
            assertEquals(version, (result as MeetupResult.Success).value.version)
        }
    }

    @Test
    fun `failed durable guard prevents withdrawal dispatch`() {
        val scope = CoroutineScope(SupervisorJob() + Dispatchers.Unconfined)
        try {
            val pending = MeetupSummary(
                planId = "plan-1", title = "Film", venue = "Cinema", dateTimeLabel = "Later",
                capacity = 2, approvedCount = 0, placesAvailable = 2,
                derivedLifecycle = DerivedPlanLifecycle.UPCOMING,
                organizerName = "Host", organizerAge = 30, version = 2,
                myRequestId = "req-1", status = ParticipationStatus.PENDING,
            )
            var withdrawalsSent = 0
            val repo = object : MeetupRepository {
                override suspend fun fetchOrganizerRequests(planId: String) = error("unused")
                override suspend fun approveRequest(planId: String, requestId: String) = error("unused")
                override suspend fun fetchMeetups() = MeetupResult.Success(listOf(pending))
                override suspend fun fetchMeetupDetail(planId: String) = MeetupResult.Success(pending)
                override suspend fun expressInterest(planId: String) = MeetupResult.Success(pending)
                override suspend fun checkLatestRequestStatus(planId: String) = MeetupResult.Success(pending)
                override suspend fun withdrawRequest(planId: String, requestId: String): MeetupResult<MeetupSummary> {
                    withdrawalsSent += 1
                    return MeetupResult.Failure(MeetupFailure.CommitUncertain("Unknown"))
                }
            }
            val editor = Proxy.newProxyInstance(
                SharedPreferences.Editor::class.java.classLoader,
                arrayOf(SharedPreferences.Editor::class.java),
            ) { proxy, method, _ ->
                when (method.name) {
                    "putStringSet" -> proxy
                    "commit" -> false
                    else -> error("Unexpected editor method: ${method.name}")
                }
            } as SharedPreferences.Editor
            val prefs = Proxy.newProxyInstance(
                SharedPreferences::class.java.classLoader,
                arrayOf(SharedPreferences::class.java),
            ) { _, method, _ ->
                when (method.name) {
                    "getStringSet" -> emptySet<String>()
                    "edit" -> editor
                    else -> error("Unexpected preferences method: ${method.name}")
                }
            } as SharedPreferences
            val failingStore = SharedPrefsUnresolvedWithdrawalStore(prefs)
            val ctrl = MeetupController(repo, scope, unresolvedStore = failingStore)
            ctrl.loadMeetups()
            ctrl.openWithdrawConfirmation("plan-1")
            ctrl.confirmWithdrawal("plan-1")
            assertEquals(0, withdrawalsSent)
            assertFalse(ctrl.uiState.value.isSubmittingAction)
            assertFalse(ctrl.uiState.value.showWithdrawConfirmation)
            assertEquals(ParticipationStatus.PENDING, ctrl.uiState.value.meetups.single().status)
            assertNotNull(ctrl.uiState.value.actionBanner)
        } finally {
            scope.cancel()
        }
    }

    @Test
    fun `unresolved guard survives process loss and clears only when original withdrawal commits later`() {
        val scope = CoroutineScope(SupervisorJob() + Dispatchers.Default)
        try {
            val savedGuards = InMemoryUnresolvedWithdrawalStore()
            var guardWrites = 0
            val sharedStore = object : UnresolvedWithdrawalStore by savedGuards {
                override fun markUnresolved(key: String) {
                    guardWrites += 1
                    check(guardWrites == 1) { "Storage became unavailable after dispatch" }
                    savedGuards.markUnresolved(key)
                }
            }
            var serverReqStatus = "pending"
            fun meetupJson(status: String) =
                """{"plan_id":"plan-1","title":"The Glass Comet","venue":"Lantern Hall","starts_at":"2026-12-06T14:00:00Z","theatre_timezone":"Asia/Kolkata","capacity":8,"approved_count":0,"available_seats":8,"derived_status":"upcoming","organizer_name":"Mira Sol","organizer_age":31,"version":2,"my_request":{"request_id":"req-late-1","plan_id":"plan-1","status":"$status","decided_at":null,"withdrawn_at":null,"created_at":"2026-12-01T10:00:00Z","updated_at":"2026-12-01T10:00:00Z"}}"""

            responder = { method, path ->
                when {
                    method == "GET" && path == "/slice/v1/meetups" ->
                        200 to """{"meetups":[${meetupJson(serverReqStatus)}]}"""
                    method == "GET" && path == "/slice/v1/meetups/plan-1" ->
                        200 to """{"meetup":${meetupJson(serverReqStatus)}}"""
                    method == "POST" && path == "/slice/v1/meetups/plan-1/requests/req-late-1/withdraw" ->
                        503 to """{"code":"commit_uncertain","message":"Uncertain"}"""
                    method == "GET" && path == "/slice/v1/meetups/plan-1/my-request" ->
                        200 to """{"plan_id":"plan-1","capacity":8,"approved_count":0,"available_seats":8,"derived_status":"upcoming","version":2,"request":{"request_id":"req-late-1","plan_id":"plan-1","status":"$serverReqStatus","decided_at":null,"withdrawn_at":null,"created_at":"2026-12-01T10:00:00Z","updated_at":"2026-12-01T10:00:00Z"}}"""
                    else -> 404 to """{"code":"not_found","message":"Not found"}"""
                }
            }

            val ctrl1 = MeetupController(newRepo(), scope, unresolvedStore = sharedStore)
            ctrl1.loadMeetups()
            awaitState(ctrl1) { !it.isLoading && it.meetups.size == 1 }
            ctrl1.openWithdrawConfirmation("plan-1")
            ctrl1.confirmWithdrawal("plan-1")
            awaitState(ctrl1) { !it.isSubmittingAction && it.meetups.first().status == ParticipationStatus.UNKNOWN_RESULT }
            assertEquals(1, recordedCalls.count { it.second.endsWith("/withdraw") })

            // Simulate process restart with new controller sharing the persisted store while server still reports pending.
            val ctrl2 = MeetupController(newRepo(), scope, unresolvedStore = sharedStore)
            ctrl2.loadMeetups()
            awaitState(ctrl2) { !it.isLoading && it.meetups.size == 1 }
            val reloaded = ctrl2.uiState.value.meetups.first()
            assertEquals(ParticipationStatus.PENDING, reloaded.status)
            assertTrue(reloaded.hasUnresolvedWithdrawal)

            // Pending alone after restart cannot authorize a second withdrawal.
            ctrl2.openWithdrawConfirmation("plan-1")
            assertFalse(ctrl2.uiState.value.showWithdrawConfirmation)
            ctrl2.confirmWithdrawal("plan-1")
            assertEquals(1, recordedCalls.count { it.second.endsWith("/withdraw") })

            // Status check while server still pending keeps guard; then original op commits later.
            ctrl2.checkLatestStatus("plan-1")
            awaitState(ctrl2) { !it.isSubmittingAction }
            assertTrue(ctrl2.uiState.value.meetups.first().hasUnresolvedWithdrawal)

            serverReqStatus = "withdrawn"
            ctrl2.checkLatestStatus("plan-1")
            awaitState(ctrl2) { !it.isSubmittingAction && it.meetups.first().status == ParticipationStatus.WITHDRAWN }
            assertFalse(ctrl2.uiState.value.meetups.first().hasUnresolvedWithdrawal)
            assertTrue(sharedStore.unresolvedKeys().isEmpty())
            assertEquals(1, guardWrites)
            assertEquals(1, recordedCalls.count { it.second.endsWith("/withdraw") })
        } finally {
            scope.cancel()
        }
    }

    @Test
    fun `delayed older responses cannot overwrite terminal state or newer access failures`() {
        val scope = CoroutineScope(SupervisorJob() + Dispatchers.Default)
        try {
            val releaseDelayedDetail = CompletableDeferred<Unit>()
            val delayedDetailStarted = CompletableDeferred<Unit>()
            val pendingMeetup =
                """{"plan_id":"plan-1","title":"The Glass Comet","venue":"Lantern Hall","starts_at":"2026-12-06T14:00:00Z","theatre_timezone":"Asia/Kolkata","capacity":8,"approved_count":0,"available_seats":8,"derived_status":"upcoming","organizer_name":"Mira Sol","organizer_age":31,"version":2,"my_request":{"request_id":"req-1","plan_id":"plan-1","status":"pending","decided_at":null,"withdrawn_at":null,"created_at":"2026-12-01T10:00:00Z","updated_at":"2026-12-01T10:00:00Z"}}"""
            val withdrawnMeetup =
                """{"plan_id":"plan-1","title":"The Glass Comet","venue":"Lantern Hall","starts_at":"2026-12-06T14:00:00Z","theatre_timezone":"Asia/Kolkata","capacity":8,"approved_count":0,"available_seats":8,"derived_status":"upcoming","organizer_name":"Mira Sol","organizer_age":31,"version":3,"my_request":{"request_id":"req-1","plan_id":"plan-1","status":"withdrawn","decided_at":null,"withdrawn_at":"2026-12-01T10:05:00Z","created_at":"2026-12-01T10:00:00Z","updated_at":"2026-12-01T10:05:00Z"}}"""
            var serverWithdrawn = false
            var delayFirstDetail = false
            var listStep = 0
            val releaseOldAuthList = CompletableDeferred<Unit>()
            val oldAuthListStarted = CompletableDeferred<Unit>()

            responder = { method, path ->
                when {
                    method == "GET" && path == "/slice/v1/meetups" -> {
                        listStep += 1
                        when (listStep) {
                            1 -> 200 to """{"meetups":[$pendingMeetup]}"""
                            2 -> {
                                oldAuthListStarted.complete(Unit)
                                runBlocking { releaseOldAuthList.await() }
                                401 to """{"code":"authentication_required","message":"Old 401"}"""
                            }
                            else -> 403 to """{"code":"verification_uncertain","message":"Appeal pending","retry_supported":true,"appeal_supported":true}"""
                        }
                    }
                    method == "GET" && path == "/slice/v1/meetups/plan-1" -> {
                        if (delayFirstDetail && !serverWithdrawn) {
                            delayFirstDetail = false
                            delayedDetailStarted.complete(Unit)
                            runBlocking { releaseDelayedDetail.await() }
                            200 to """{"meetup":$pendingMeetup}"""
                        } else {
                            200 to """{"meetup":${if (serverWithdrawn) withdrawnMeetup else pendingMeetup}}"""
                        }
                    }
                    method == "POST" && path == "/slice/v1/meetups/plan-1/requests/req-1/withdraw" -> {
                        serverWithdrawn = true
                        200 to """{"outcome":"applied","request":{"request_id":"req-1","plan_id":"plan-1","status":"withdrawn","decided_at":null,"withdrawn_at":"2026-12-01T10:05:00Z","created_at":"2026-12-01T10:00:00Z","updated_at":"2026-12-01T10:05:00Z"},"plan_version":3,"approved_count":0,"available_seats":8}"""
                    }
                    else -> 404 to """{"code":"not_found","message":"Not found"}"""
                }
            }

            val ctrl = MeetupController(newRepo(), scope)
            ctrl.loadMeetups()
            awaitState(ctrl) { !it.isLoading && it.meetups.size == 1 }

            // Start slow detail fetch returning pending, then complete withdrawal before delayed response returns.
            delayFirstDetail = true
            ctrl.openMeetup("plan-1")
            runBlocking { delayedDetailStarted.await() }
            ctrl.openWithdrawConfirmation("plan-1")
            ctrl.confirmWithdrawal("plan-1")
            awaitState(ctrl) { !it.isSubmittingAction && it.activeMeetup?.status == ParticipationStatus.WITHDRAWN }

            releaseDelayedDetail.complete(Unit)
            Thread.sleep(200)
            assertEquals(ParticipationStatus.WITHDRAWN, ctrl.uiState.value.activeMeetup?.status)
            assertFalse(ctrl.uiState.value.activeMeetup!!.hasUnresolvedWithdrawal)
            ctrl.openWithdrawConfirmation("plan-1")
            assertFalse(ctrl.uiState.value.showWithdrawConfirmation)

            // Delayed older 401 cannot overwrite newer 403 verification_uncertain.
            ctrl.loadMeetups()
            runBlocking { oldAuthListStarted.await() }
            ctrl.loadMeetups()
            awaitState(ctrl) { it.accessBlocked?.reason == AccessGateReason.VERIFICATION_UNCERTAIN }
            releaseOldAuthList.complete(Unit)
            Thread.sleep(200)
            assertEquals(AccessGateReason.VERIFICATION_UNCERTAIN, ctrl.uiState.value.accessBlocked?.reason)
        } finally {
            scope.cancel()
        }
    }

    @Test
    fun `malformed success bodies return controlled failures and preserve post-dispatch uncertainty`() {
        val repo = newRepo()
        val scope = CoroutineScope(SupervisorJob() + Dispatchers.Default)
        try {
            responder = { _, _ -> 200 to "{}" }
            val listRes = runBlocking { repo.fetchMeetups() }
            assertTrue(listRes is MeetupResult.Failure && listRes.error is MeetupFailure.Validation)

            val detailRes = runBlocking { repo.fetchMeetupDetail("plan-1") }
            assertTrue(detailRes is MeetupResult.Failure && detailRes.error is MeetupFailure.Validation)

            responder = { _, _ ->
                200 to """{"meetup":{"plan_id":"plan-1","title":"T","venue":"V","starts_at":"2026-12-06T14:00:00Z","theatre_timezone":"Asia/Kolkata","capacity":"8","approved_count":0,"available_seats":8,"derived_status":"upcoming","organizer_name":"M","organizer_age":31,"version":1,"my_request":null}}"""
            }
            val badTypeRes = runBlocking { repo.fetchMeetupDetail("plan-1") }
            assertTrue(badTypeRes is MeetupResult.Failure && badTypeRes.error is MeetupFailure.Validation)

            val validPending =
                """{"plan_id":"plan-1","title":"T","venue":"V","starts_at":"2026-12-06T14:00:00Z","theatre_timezone":"Asia/Kolkata","capacity":8,"approved_count":0,"available_seats":8,"derived_status":"upcoming","organizer_name":"M","organizer_age":31,"version":2,"my_request":{"request_id":"req-1","plan_id":"plan-1","status":"pending","decided_at":null,"withdrawn_at":null,"created_at":"2026-12-01T10:00:00Z","updated_at":"2026-12-01T10:00:00Z"}}"""
            responder = { method, path ->
                when {
                    method == "GET" && path == "/slice/v1/meetups" -> 200 to """{"meetups":[$validPending]}"""
                    method == "POST" && path == "/slice/v1/meetups/plan-1/requests/req-1/withdraw" -> 200 to "{}"
                    else -> 404 to """{"code":"not_found","message":"Not found"}"""
                }
            }
            val directWithdraw = runBlocking { repo.withdrawRequest("plan-1", "req-1") }
            assertTrue(directWithdraw is MeetupResult.Failure && directWithdraw.error is MeetupFailure.CommitUncertain)

            val ctrl = MeetupController(newRepo(), scope)
            ctrl.loadMeetups()
            awaitState(ctrl) { !it.isLoading && it.meetups.size == 1 }
            ctrl.openWithdrawConfirmation("plan-1")
            ctrl.confirmWithdrawal("plan-1")
            awaitState(ctrl) { !it.isSubmittingAction && it.meetups.first().status == ParticipationStatus.UNKNOWN_RESULT }
            assertTrue(ctrl.uiState.value.meetups.first().hasUnresolvedWithdrawal)
        } finally {
            scope.cancel()
        }
    }

    @Test
    fun `account switch discards in-flight responses from prior account`() {
        val scope = CoroutineScope(SupervisorJob() + Dispatchers.Default)
        try {
            val gateAccountAList = CompletableDeferred<Unit>()
            val gateAccountADetail = CompletableDeferred<Unit>()
            val summaryA = MeetupSummary(
                planId = "plan-a-private",
                title = "Account A Plan",
                venue = "Hall A",
                dateTimeLabel = "6 Dec 2026 · 7:30 PM",
                capacity = 4,
                approvedCount = 0,
                placesAvailable = 4,
                derivedLifecycle = DerivedPlanLifecycle.UPCOMING,
                organizerName = "Mira",
                organizerAge = 30,
                version = 5,
                myRequestId = "req-a-1",
                status = ParticipationStatus.APPROVED,
            )
            val summaryB = summaryA.copy(
                planId = "plan-b-clean",
                title = "Account B Plan",
                status = ParticipationStatus.NO_REQUEST,
                myRequestId = null,
                version = 1,
            )

            var activeRepoAccount = "A"
            val fakeRepo = object : MeetupRepository {
                override suspend fun fetchOrganizerRequests(planId: String) = error("unused")
                override suspend fun approveRequest(planId: String, requestId: String) = error("unused")
                override suspend fun fetchMeetups(): MeetupResult<List<MeetupSummary>> =
                    if (activeRepoAccount == "A") {
                        gateAccountAList.await()
                        MeetupResult.Success(listOf(summaryA))
                    } else {
                        MeetupResult.Success(listOf(summaryB))
                    }

                override suspend fun fetchMeetupDetail(planId: String): MeetupResult<MeetupSummary> =
                    if (planId == "plan-a-private") {
                        gateAccountADetail.await()
                        MeetupResult.Success(summaryA)
                    } else {
                        MeetupResult.Success(summaryB)
                    }

                override suspend fun expressInterest(planId: String) =
                    MeetupResult.Failure(MeetupFailure.Offline("unused"))

                override suspend fun withdrawRequest(planId: String, requestId: String) =
                    MeetupResult.Failure(MeetupFailure.Offline("unused"))

                override suspend fun checkLatestRequestStatus(planId: String) =
                    MeetupResult.Failure(MeetupFailure.Offline("unused"))
            }

            val ctrl = MeetupController(fakeRepo, scope, accountId = "acc-A")
            ctrl.loadMeetups()
            ctrl.openMeetup("plan-a-private")
            Thread.sleep(40)

            // Account A signs out and Account B signs in BEFORE Account A's slow responses complete
            activeRepoAccount = "B"
            ctrl.resetForSignedOutAccount()
            ctrl.setAuthenticatedAccount("acc-B", "Vikram", 29)
            ctrl.loadMeetups()
            awaitState(ctrl) { !it.isLoading && it.meetups.size == 1 }
            assertEquals("plan-b-clean", ctrl.uiState.value.meetups.single().planId)

            // Delayed Account A responses arrive now -> MUST be discarded cleanly!
            gateAccountAList.complete(Unit)
            gateAccountADetail.complete(Unit)
            Thread.sleep(80)

            val finalMeetups = ctrl.uiState.value.meetups
            assertEquals(1, finalMeetups.size)
            assertEquals("plan-b-clean", finalMeetups.single().planId)
            assertFalse(finalMeetups.any { it.planId == "plan-a-private" })
        } finally {
            scope.cancel()
        }
    }

    @Test
    fun `legacy unscoped withdrawal key keeps guard after upgrade and clears on terminal state`() {
        val scope = CoroutineScope(SupervisorJob() + Dispatchers.Default)
        try {
            val legacyKey = unresolvedWithdrawalKey("plan-1", "req-legacy", accountId = null)
            val store = InMemoryUnresolvedWithdrawalStore()
            store.markUnresolved(legacyKey)

            var statusOnServer = "pending"
            responder = { method, path ->
                val reqStatus = """{"plan_id":"plan-1","title":"Comet","venue":"Hall","starts_at":"2026-12-06T14:00:00Z","theatre_timezone":"Asia/Kolkata","capacity":4,"approved_count":0,"available_seats":4,"derived_status":"upcoming","organizer_name":"Mira","organizer_age":30,"version":2,"my_request":{"request_id":"req-legacy","plan_id":"plan-1","status":"$statusOnServer","decided_at":null,"withdrawn_at":null,"created_at":"2026-12-01T10:00:00Z","updated_at":"2026-12-01T10:00:00Z"}}"""
                when {
                    method == "GET" && path == "/slice/v1/meetups" -> 200 to """{"meetups":[$reqStatus]}"""
                    method == "GET" && path == "/slice/v1/meetups/plan-1" -> 200 to """{"meetup":$reqStatus}"""
                    method == "GET" && path == "/slice/v1/meetups/plan-1/my-request" ->
                        200 to """{"plan_id":"plan-1","capacity":4,"approved_count":0,"available_seats":4,"derived_status":"upcoming","version":2,"request":{"request_id":"req-legacy","plan_id":"plan-1","status":"$statusOnServer","decided_at":null,"withdrawn_at":null,"created_at":"2026-12-01T10:00:00Z","updated_at":"2026-12-01T10:00:00Z"}}"""
                    else -> 404 to """{"code":"not_found","message":"Not found"}"""
                }
            }

            val ctrl = MeetupController(newRepo(), scope, unresolvedStore = store, accountId = "acc-upgraded")
            ctrl.loadMeetups()
            awaitState(ctrl) { !it.isLoading && it.meetups.size == 1 }
            assertTrue(ctrl.uiState.value.meetups.single().hasUnresolvedWithdrawal)

            // Guard blocks confirmation and re-dispatch despite accountId namespace change
            ctrl.openWithdrawConfirmation("plan-1")
            assertFalse(ctrl.uiState.value.showWithdrawConfirmation)
            ctrl.confirmWithdrawal("plan-1")
            assertEquals(0, recordedCalls.count { it.second.endsWith("/withdraw") })

            // Terminal status clears the legacy guard key too
            statusOnServer = "withdrawn"
            ctrl.checkLatestStatus("plan-1")
            awaitState(ctrl) { !it.isSubmittingAction && it.meetups.single().status == ParticipationStatus.WITHDRAWN }
            assertFalse(ctrl.uiState.value.meetups.single().hasUnresolvedWithdrawal)
            assertFalse(legacyKey in store.unresolvedKeys())
        } finally {
            scope.cancel()
        }
    }
}
