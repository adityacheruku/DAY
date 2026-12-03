package com.day.scaffold.meetup.data

import com.day.scaffold.meetup.domain.AccessGateReason
import com.day.scaffold.meetup.domain.DerivedPlanLifecycle
import com.day.scaffold.meetup.domain.MeetupFailure
import com.day.scaffold.meetup.domain.MeetupRepository
import com.day.scaffold.meetup.domain.MeetupResult
import com.day.scaffold.meetup.domain.MeetupSummary
import com.day.scaffold.meetup.domain.ParticipationStatus
import com.day.scaffold.meetup.domain.OrganizerRequest
import com.day.scaffold.meetup.domain.OrganizerRequests
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import java.io.IOException
import java.net.HttpURLConnection
import java.net.URL
import java.time.Instant
import java.time.ZoneId
import java.time.format.DateTimeFormatter
import java.util.Locale

data class TransportSessionConfig(
    val baseUrl: String,
    val bearerToken: String,
)

fun interface SessionConfigProvider {
    fun currentSession(): TransportSessionConfig?
}

/**
 * HTTP repository talking strictly to the explicit FastAPI connected-slice API.
 * Uses Bearer authentication only and never emits caller-controlled actor headers.
 */
class HttpMeetupRepository(
    private val sessionProvider: SessionConfigProvider,
    private val connectTimeoutMs: Int = 3000,
    private val readTimeoutMs: Int = 5000,
) : MeetupRepository {

    private class MalformedResponseException(message: String) : IllegalArgumentException(message)

    override suspend fun fetchOrganizerRequests(planId: String): MeetupResult<OrganizerRequests> =
        executeJson("GET", "/slice/v1/organizer/meetups/$planId/requests") { body ->
            if (requireString(body, "plan_id") != planId) {
                throw MalformedResponseException("organizer inbox plan mismatch")
            }
            val capacity = requireInt(body, "capacity")
            val approved = requireInt(body, "approved_count")
            val available = requireInt(body, "available_seats")
            if (capacity !in 1..10 || approved !in 0..capacity || available != capacity - approved) {
                throw MalformedResponseException("invalid organizer seat counts")
            }
            val requests = requireObjectList(body, "requests").map { raw ->
                if (requireString(raw, "plan_id") != planId) {
                    throw MalformedResponseException("request plan mismatch")
                }
                val (id, status) = parseRequestRecord(raw)
                OrganizerRequest(id, requireString(raw, "requester_name"), optionalInt(raw, "requester_age"), status)
            }
            if (requests.map { it.requestId }.distinct().size != requests.size) {
                throw MalformedResponseException("duplicate organizer request")
            }
            OrganizerRequests(planId, capacity, approved, available,
                parseDerivedLifecycle(body["derived_status"]), requireVersion(body, "version"), requests)
        }

    override suspend fun approveRequest(planId: String, requestId: String): MeetupResult<OrganizerRequests> {
        val result = executeJson("POST", "/slice/v1/organizer/meetups/$planId/requests/$requestId/approve") { body ->
            validateMutationEnvelope(body)
            val request = requireObject(body, "request")
            if (requireString(request, "request_id") != requestId ||
                requireString(request, "plan_id") != planId || request["status"] != "approved") {
                throw MalformedResponseException("approval response mismatch")
            }
        }
        return when (result) {
            is MeetupResult.Failure -> result
            is MeetupResult.Success -> fetchOrganizerRequests(planId)
        }
    }

    override suspend fun fetchMeetups(): MeetupResult<List<MeetupSummary>> =
        executeJson("GET", "/slice/v1/meetups") { body ->
            val rawList = requireObjectList(body, "meetups")
            rawList.map(::parseMeetupSummary)
        }

    override suspend fun fetchMeetupDetail(planId: String): MeetupResult<MeetupSummary> =
        executeJson("GET", "/slice/v1/meetups/$planId") { body ->
            val meetup = requireObject(body, "meetup")
            parseMeetupSummary(meetup)
        }

    override suspend fun expressInterest(planId: String): MeetupResult<MeetupSummary> {
        val postRes = executeJson("POST", "/slice/v1/meetups/$planId/interest") { body ->
            validateMutationEnvelope(body)
        }
        return when (postRes) {
            is MeetupResult.Failure -> postRes
            is MeetupResult.Success -> fetchMeetupDetail(planId)
        }
    }

    override suspend fun checkLatestRequestStatus(planId: String): MeetupResult<MeetupSummary> {
        val statusRes = executeJson("GET", "/slice/v1/meetups/$planId/my-request") { body ->
            validateMyRequestEnvelope(body)
        }
        return when (statusRes) {
            is MeetupResult.Failure -> statusRes
            is MeetupResult.Success -> fetchMeetupDetail(planId)
        }
    }

    override suspend fun withdrawRequest(
        planId: String,
        requestId: String,
    ): MeetupResult<MeetupSummary> {
        val postRes = executeJson(
            "POST",
            "/slice/v1/meetups/$planId/requests/$requestId/withdraw",
        ) { body ->
            validateMutationEnvelope(body)
        }
        when (postRes) {
            is MeetupResult.Failure -> {
                val err = postRes.error
                // Malformed 2xx after dispatch must preserve uncertainty, never reset to safe.
                return if (err is MeetupFailure.Validation && wasPostResponseMalformed(err)) {
                    MeetupResult.Failure(
                        MeetupFailure.CommitUncertain(
                            "We could not confirm the withdrawal response. Check the latest status."
                        )
                    )
                } else {
                    postRes
                }
            }
            is MeetupResult.Success -> {
                val detailRes = fetchMeetupDetail(planId)
                return when (detailRes) {
                    is MeetupResult.Success -> detailRes
                    is MeetupResult.Failure -> when (detailRes.error) {
                        is MeetupFailure.AuthBlocked -> detailRes
                        else -> MeetupResult.Failure(
                            MeetupFailure.CommitUncertain(
                                "Withdrawal sent, but refreshed meetup details were invalid. Check the latest status."
                            )
                        )
                    }
                }
            }
        }
    }

    private fun wasPostResponseMalformed(error: MeetupFailure.Validation): Boolean =
        error.message.startsWith(MALFORMED_RESPONSE_PREFIX)

    private suspend fun <T> executeJson(
        method: String,
        path: String,
        mapper: (Map<String, Any?>) -> T,
    ): MeetupResult<T> = withContext(Dispatchers.IO) {
        val session = sessionProvider.currentSession()
        if (session == null || session.baseUrl.isBlank() || session.bearerToken.isBlank()) {
            return@withContext MeetupResult.Failure(
                MeetupFailure.AuthBlocked(
                    reason = AccessGateReason.UNCONFIGURED_AUTH,
                    message = "Sign in with mobile verification and 18+ confirmation to view meetups.",
                )
            )
        }

        val normalizedBase = session.baseUrl.trimEnd('/')
        var connection: HttpURLConnection? = null
        try {
            connection = (URL("$normalizedBase$path").openConnection() as HttpURLConnection).apply {
                requestMethod = method
                connectTimeout = connectTimeoutMs
                readTimeout = readTimeoutMs
                setRequestProperty("Accept", "application/json")
                setRequestProperty("Authorization", "Bearer ${session.bearerToken}")
                if (method == "POST" || method == "PATCH") {
                    doOutput = true
                    setRequestProperty("Content-Type", "application/json")
                    outputStream.use { it.write("{}".toByteArray(Charsets.UTF_8)) }
                }
            }
            val code = connection.responseCode
            val stream = if (code in 200..299) connection.inputStream else connection.errorStream
            val rawBody = stream?.bufferedReader(Charsets.UTF_8)?.use { it.readText() }.orEmpty()
            val parsed = if (rawBody.isNotBlank()) SimpleJsonParser.parseObject(rawBody) else emptyMap()

            if (code in 200..299) {
                MeetupResult.Success(mapper(parsed))
            } else {
                MeetupResult.Failure(mapHttpError(code, parsed))
            }
        } catch (_: IOException) {
            MeetupResult.Failure(
                MeetupFailure.Offline("Unable to reach the Day server. Check your connection.")
            )
        } catch (err: IllegalArgumentException) {
            val message = if (err is MalformedResponseException) {
                "$MALFORMED_RESPONSE_PREFIX ${err.message ?: "invalid payload."}"
            } else {
                "$MALFORMED_RESPONSE_PREFIX unreadable JSON payload."
            }
            MeetupResult.Failure(MeetupFailure.Validation(message))
        } finally {
            connection?.disconnect()
        }
    }

    private fun mapHttpError(statusCode: Int, body: Map<String, Any?>): MeetupFailure {
        val code = body["code"] as? String ?: "request_error"
        val message = body["message"] as? String ?: "Request failed."
        val retrySupported = body["retry_supported"] as? Boolean ?: false
        val appealSupported = body["appeal_supported"] as? Boolean ?: false

        return when (statusCode) {
            401 -> MeetupFailure.AuthBlocked(
                reason = AccessGateReason.UNAUTHENTICATED,
                message = message,
            )
            403 -> {
                val reason = when (code) {
                    "verification_uncertain" -> AccessGateReason.VERIFICATION_UNCERTAIN
                    "mobile_verification_required" -> AccessGateReason.MOBILE_VERIFICATION_REQUIRED
                    "adult_declaration_required" -> AccessGateReason.ADULT_DECLARATION_REQUIRED
                    "age_restricted" -> AccessGateReason.AGE_RESTRICTED
                    else -> return MeetupFailure.Conflict(code, message)
                }
                MeetupFailure.AuthBlocked(
                    reason = reason,
                    message = message,
                    retrySupported = retrySupported,
                    appealSupported = appealSupported,
                )
            }
            404 -> MeetupFailure.NotFound(message)
            409 -> MeetupFailure.Conflict(code, message)
            412 -> MeetupFailure.Stale(message)
            400, 422 -> MeetupFailure.Validation(message)
            503 -> when (code) {
                "authentication_unavailable" -> MeetupFailure.AuthBlocked(
                    reason = AccessGateReason.UNCONFIGURED_AUTH,
                    message = message,
                )
                "commit_uncertain" -> MeetupFailure.CommitUncertain(message)
                else -> MeetupFailure.Contention(message)
            }
            else -> MeetupFailure.Contention(message)
        }
    }

    private fun validateMutationEnvelope(body: Map<String, Any?>) {
        val outcome = requireString(body, "outcome")
        if (outcome != "applied" && outcome != "unchanged") {
            throw MalformedResponseException("invalid mutation outcome: $outcome")
        }
        parseRequestRecord(requireObject(body, "request"))
        requireVersion(body, "plan_version")
        requireInt(body, "approved_count")
        requireInt(body, "available_seats")
    }

    private fun validateMyRequestEnvelope(body: Map<String, Any?>) {
        requireString(body, "plan_id")
        requireInt(body, "capacity")
        requireInt(body, "approved_count")
        requireInt(body, "available_seats")
        parseDerivedLifecycle(body["derived_status"])
        requireVersion(body, "version")
        val reqObj = optionalObject(body, "request")
        if (reqObj != null) {
            parseRequestRecord(reqObj)
        }
    }

    private fun parseMeetupSummary(raw: Map<String, Any?>): MeetupSummary {
        val startsAtIso = requireString(raw, "starts_at")
        try {
            Instant.parse(startsAtIso)
        } catch (_: Exception) {
            throw MalformedResponseException("invalid starts_at timestamp")
        }
        val timezoneId = requireString(raw, "theatre_timezone")
        try {
            ZoneId.of(timezoneId)
        } catch (_: Exception) {
            throw MalformedResponseException("invalid theatre_timezone")
        }
        val derived = parseDerivedLifecycle(raw["derived_status"])
        val myReq = optionalObject(raw, "my_request")
        val parsedReq = myReq?.let(::parseRequestRecord)

        return MeetupSummary(
            planId = requireString(raw, "plan_id"),
            title = requireString(raw, "title"),
            venue = requireString(raw, "venue"),
            dateTimeLabel = formatTheatreLocalInstant(startsAtIso, timezoneId),
            capacity = requireInt(raw, "capacity"),
            approvedCount = requireInt(raw, "approved_count"),
            placesAvailable = requireInt(raw, "available_seats"),
            derivedLifecycle = derived,
            organizerName = requireString(raw, "organizer_name"),
            organizerAge = optionalInt(raw, "organizer_age"),
            version = requireVersion(raw, "version"),
            myRequestId = parsedReq?.first,
            status = parsedReq?.second ?: ParticipationStatus.NO_REQUEST,
            isOrganizer = when (val value = raw["is_organizer"]) {
                null -> false
                is Boolean -> value
                else -> throw MalformedResponseException("invalid is_organizer")
            },
        )
    }

    private fun parseRequestRecord(raw: Map<String, Any?>): Pair<String, ParticipationStatus> {
        val requestId = requireString(raw, "request_id")
        requireString(raw, "plan_id")
        val status = parseRequestStatus(raw["status"])
        optionalString(raw, "decided_at")
        optionalString(raw, "withdrawn_at")
        requireString(raw, "created_at")
        requireString(raw, "updated_at")
        return requestId to status
    }

    private fun parseDerivedLifecycle(value: Any?): DerivedPlanLifecycle = when (value) {
        "upcoming" -> DerivedPlanLifecycle.UPCOMING
        "past" -> DerivedPlanLifecycle.PAST
        "cancelled" -> DerivedPlanLifecycle.CANCELLED
        else -> throw MalformedResponseException("invalid derived_status")
    }

    private fun parseRequestStatus(value: Any?): ParticipationStatus = when (value) {
        "pending" -> ParticipationStatus.PENDING
        "approved" -> ParticipationStatus.APPROVED
        "declined" -> ParticipationStatus.DECLINED
        "withdrawn" -> ParticipationStatus.WITHDRAWN
        else -> throw MalformedResponseException("invalid request status")
    }

    private fun requireObject(map: Map<String, Any?>, key: String): Map<String, Any?> {
        val value = map[key]
        if (value !is Map<*, *>) {
            throw MalformedResponseException("missing or invalid object '$key'")
        }
        val out = linkedMapOf<String, Any?>()
        for ((k, v) in value) {
            if (k !is String) throw MalformedResponseException("non-string key in '$key'")
            out[k] = v
        }
        return out
    }

    private fun optionalObject(map: Map<String, Any?>, key: String): Map<String, Any?>? {
        if (!map.containsKey(key) || map[key] == null) return null
        return requireObject(map, key)
    }

    private fun requireObjectList(map: Map<String, Any?>, key: String): List<Map<String, Any?>> {
        val value = map[key]
        if (value !is List<*>) {
            throw MalformedResponseException("missing or invalid list '$key'")
        }
        return value.mapIndexed { idx, item ->
            if (item !is Map<*, *>) {
                throw MalformedResponseException("invalid object at '$key[$idx]'")
            }
            val out = linkedMapOf<String, Any?>()
            for ((k, v) in item) {
                if (k !is String) throw MalformedResponseException("non-string key in '$key[$idx]'")
                out[k] = v
            }
            out
        }
    }

    private fun requireString(map: Map<String, Any?>, key: String): String {
        val value = map[key] as? String
            ?: throw MalformedResponseException("missing or invalid string '$key'")
        if (value.isBlank()) {
            throw MalformedResponseException("blank string '$key'")
        }
        return value
    }

    private fun optionalString(map: Map<String, Any?>, key: String): String? {
        val value = map[key] ?: return null
        return value as? String
            ?: throw MalformedResponseException("invalid optional string '$key'")
    }

    private fun requireVersion(map: Map<String, Any?>, key: String): Long {
        val version = when (val value = map[key]) {
            is Long -> value
            is Int -> value.toLong()
            else -> throw MalformedResponseException("missing or invalid integer '$key'")
        }
        if (version < 1) throw MalformedResponseException("invalid version '$key'")
        return version
    }

    private fun optionalInt(map: Map<String, Any?>, key: String): Int? {
        val value = map[key] ?: return null
        val num = when (value) {
            is Int -> value.toLong()
            is Long -> value
            else -> throw MalformedResponseException("invalid optional integer '$key'")
        }
        if (num < Int.MIN_VALUE || num > Int.MAX_VALUE) {
            throw MalformedResponseException("out-of-range integer '$key'")
        }
        return num.toInt()
    }

    private fun requireInt(map: Map<String, Any?>, key: String): Int {
        val value = map[key]
        val num = when (value) {
            is Int -> value.toLong()
            is Long -> value
            else -> throw MalformedResponseException("missing or invalid integer '$key'")
        }
        if (num < Int.MIN_VALUE || num > Int.MAX_VALUE) {
            throw MalformedResponseException("out-of-range integer '$key'")
        }
        return num.toInt()
    }

    companion object {
        private const val MALFORMED_RESPONSE_PREFIX = "Received an unexpected server response:"

        private val DISPLAY_FMT: DateTimeFormatter = DateTimeFormatter.ofPattern(
            "EEE d MMM yyyy · h:mm a",
            Locale.ENGLISH,
        )

        internal fun formatTheatreLocalInstant(isoUtc: String, ianaZone: String): String =
            try {
                val zoned = Instant.parse(isoUtc).atZone(ZoneId.of(ianaZone))
                val zoneLabel = if (ianaZone == "Asia/Kolkata") "IST" else zoned.zone.id
                "${DISPLAY_FMT.format(zoned)} $zoneLabel"
            } catch (_: Exception) {
                isoUtc
            }
    }
}
