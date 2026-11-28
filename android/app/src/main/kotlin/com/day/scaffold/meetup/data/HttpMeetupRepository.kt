package com.day.scaffold.meetup.data

import com.day.scaffold.meetup.domain.AccessGateReason
import com.day.scaffold.meetup.domain.DerivedPlanLifecycle
import com.day.scaffold.meetup.domain.MeetupFailure
import com.day.scaffold.meetup.domain.MeetupRepository
import com.day.scaffold.meetup.domain.MeetupResult
import com.day.scaffold.meetup.domain.MeetupSummary
import com.day.scaffold.meetup.domain.ParticipationStatus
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

    override suspend fun fetchMeetups(): MeetupResult<List<MeetupSummary>> =
        executeJson("GET", "/slice/v1/meetups") { body ->
            @Suppress("UNCHECKED_CAST")
            val rawList = body["meetups"] as? List<Map<String, Any?>> ?: emptyList()
            rawList.map(::parseMeetupSummary)
        }

    override suspend fun fetchMeetupDetail(planId: String): MeetupResult<MeetupSummary> =
        executeJson("GET", "/slice/v1/meetups/$planId") { body ->
            @Suppress("UNCHECKED_CAST")
            val meetup = body["meetup"] as Map<String, Any?>
            parseMeetupSummary(meetup)
        }

    override suspend fun expressInterest(planId: String): MeetupResult<MeetupSummary> {
        val postRes = executeJson("POST", "/slice/v1/meetups/$planId/interest") { body -> body }
        return when (postRes) {
            is MeetupResult.Failure -> postRes
            is MeetupResult.Success -> fetchMeetupDetail(planId)
        }
    }

    override suspend fun checkLatestRequestStatus(planId: String): MeetupResult<MeetupSummary> {
        val statusRes = executeJson("GET", "/slice/v1/meetups/$planId/my-request") { body -> body }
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
        ) { body -> body }
        return when (postRes) {
            is MeetupResult.Failure -> postRes
            is MeetupResult.Success -> fetchMeetupDetail(planId)
        }
    }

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
        } catch (_: IllegalArgumentException) {
            MeetupResult.Failure(
                MeetupFailure.Contention("Received an unreadable server response.")
            )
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

    @Suppress("UNCHECKED_CAST")
    private fun parseMeetupSummary(raw: Map<String, Any?>): MeetupSummary {
        val startsAtIso = raw["starts_at"] as String
        val timezoneId = raw["theatre_timezone"] as? String ?: "Asia/Kolkata"
        val derived = when (raw["derived_status"] as? String) {
            "cancelled" -> DerivedPlanLifecycle.CANCELLED
            "past" -> DerivedPlanLifecycle.PAST
            else -> DerivedPlanLifecycle.UPCOMING
        }
        val myReq = raw["my_request"] as? Map<String, Any?>
        val reqId = myReq?.get("request_id") as? String
        val reqStatus = when (myReq?.get("status") as? String) {
            "pending" -> ParticipationStatus.PENDING
            "approved" -> ParticipationStatus.APPROVED
            "declined" -> ParticipationStatus.DECLINED
            "withdrawn" -> ParticipationStatus.WITHDRAWN
            else -> ParticipationStatus.NO_REQUEST
        }

        return MeetupSummary(
            planId = raw["plan_id"] as String,
            title = raw["title"] as String,
            venue = raw["venue"] as String,
            dateTimeLabel = formatTheatreLocalInstant(startsAtIso, timezoneId),
            capacity = (raw["capacity"] as Number).toInt(),
            approvedCount = (raw["approved_count"] as Number).toInt(),
            placesAvailable = (raw["available_seats"] as Number).toInt(),
            derivedLifecycle = derived,
            organizerName = raw["organizer_name"] as String,
            organizerAge = (raw["organizer_age"] as Number).toInt(),
            version = (raw["version"] as Number).toInt(),
            myRequestId = reqId,
            status = reqStatus,
        )
    }

    companion object {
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
