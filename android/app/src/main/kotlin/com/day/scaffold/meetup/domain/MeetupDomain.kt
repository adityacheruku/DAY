package com.day.scaffold.meetup.domain

/**
 * Framework-free domain models and repository port for the connected B01 slice.
 * Holds no Android, Compose, or HTTP transport dependencies.
 */
enum class DayTab(val label: String) {
    Discover("Discover"),
    MyActivity("My activity"),
    Profile("Profile"),
}

enum class ParticipationStatus {
    NO_REQUEST,
    PENDING,
    APPROVED,
    DECLINED,
    WITHDRAWN,
    SUBMITTING_WITHDRAWAL,
    CHECKING_STATUS,
    UNKNOWN_RESULT,
}

enum class DerivedPlanLifecycle {
    UPCOMING,
    PAST,
    CANCELLED,
}

enum class AccessGateReason {
    UNCONFIGURED_AUTH,
    UNAUTHENTICATED,
    MOBILE_VERIFICATION_REQUIRED,
    ADULT_DECLARATION_REQUIRED,
    AGE_RESTRICTED,
    VERIFICATION_UNCERTAIN,
}

data class MeetupSummary(
    val planId: String,
    val title: String,
    val venue: String,
    val dateTimeLabel: String,
    val capacity: Int,
    val approvedCount: Int,
    val placesAvailable: Int,
    val derivedLifecycle: DerivedPlanLifecycle,
    val organizerName: String,
    val organizerAge: Int?,
    val version: Long,
    val myRequestId: String?,
    val status: ParticipationStatus,
    val hasUnresolvedWithdrawal: Boolean = false,
    val isOrganizer: Boolean = false,
) {
    val availabilitySummary: String
        get() {
            val noun = if (placesAvailable == 1) "guest place" else "guest places"
            return "$placesAvailable $noun available · Capacity $capacity"
        }

    val organizerSummary: String
        get() = if (organizerAge != null) "$organizerName, $organizerAge" else organizerName

    val isClosed: Boolean
        get() = derivedLifecycle != DerivedPlanLifecycle.UPCOMING

    fun listStatusLabel(): String = when {
        isOrganizer -> "Organizer"
        status == ParticipationStatus.PENDING && hasUnresolvedWithdrawal ->
            "Withdrawal unresolved · Check status"
        status == ParticipationStatus.NO_REQUEST && isClosed ->
            if (derivedLifecycle == DerivedPlanLifecycle.CANCELLED) "Cancelled" else "Closed"
        status == ParticipationStatus.NO_REQUEST -> "Open"
        status == ParticipationStatus.PENDING -> "Pending"
        status == ParticipationStatus.APPROVED -> "Approved"
        status == ParticipationStatus.DECLINED -> "Declined"
        status == ParticipationStatus.SUBMITTING_WITHDRAWAL -> "Withdrawing..."
        status == ParticipationStatus.CHECKING_STATUS -> "Checking status..."
        status == ParticipationStatus.UNKNOWN_RESULT -> "Status unknown"
        status == ParticipationStatus.WITHDRAWN -> "Withdrawn"
        else -> "Pending"
    }
}

sealed interface MeetupFailure {
    data class Offline(val message: String) : MeetupFailure
    data class AuthBlocked(
        val reason: AccessGateReason,
        val message: String,
        val retrySupported: Boolean = false,
        val appealSupported: Boolean = false,
    ) : MeetupFailure

    data class Conflict(val code: String, val message: String) : MeetupFailure
    data class Stale(val message: String) : MeetupFailure
    data class CommitUncertain(val message: String) : MeetupFailure
    data class Contention(val message: String) : MeetupFailure
    data class NotFound(val message: String) : MeetupFailure
    data class Validation(val message: String) : MeetupFailure
}

sealed interface MeetupResult<out T> {
    data class Success<T>(val value: T) : MeetupResult<T>
    data class Failure(val error: MeetupFailure) : MeetupResult<Nothing>
}

data class OrganizerRequest(
    val requestId: String,
    val requesterName: String,
    val requesterAge: Int?,
    val status: ParticipationStatus,
)

data class OrganizerRequests(
    val planId: String,
    val capacity: Int,
    val approvedCount: Int,
    val placesAvailable: Int,
    val derivedLifecycle: DerivedPlanLifecycle,
    val version: Long,
    val requests: List<OrganizerRequest>,
)

interface MeetupRepository {
    suspend fun fetchMeetups(): MeetupResult<List<MeetupSummary>>
    suspend fun fetchMeetupDetail(planId: String): MeetupResult<MeetupSummary>
    suspend fun expressInterest(planId: String): MeetupResult<MeetupSummary>
    suspend fun checkLatestRequestStatus(planId: String): MeetupResult<MeetupSummary>
    suspend fun withdrawRequest(planId: String, requestId: String): MeetupResult<MeetupSummary>
    suspend fun fetchOrganizerRequests(planId: String): MeetupResult<OrganizerRequests>
    suspend fun approveRequest(planId: String, requestId: String): MeetupResult<OrganizerRequests>
}

interface UnresolvedWithdrawalStore {
    fun unresolvedKeys(): Set<String>
    /** Throws if the configured store cannot confirm saving the guard. */
    fun markUnresolved(key: String)
    fun clear(key: String)
}

class InMemoryUnresolvedWithdrawalStore : UnresolvedWithdrawalStore {
    private val keys = linkedSetOf<String>()

    @Synchronized
    override fun unresolvedKeys(): Set<String> = keys.toSet()

    @Synchronized
    override fun markUnresolved(key: String) {
        keys.add(key)
    }

    @Synchronized
    override fun clear(key: String) {
        keys.remove(key)
    }
}

fun unresolvedWithdrawalKey(
    planId: String,
    requestId: String?,
    accountId: String? = null,
): String {
    val base = if (requestId.isNullOrBlank()) planId else "$planId::$requestId"
    return if (accountId.isNullOrBlank()) base else "$accountId::$base"
}
