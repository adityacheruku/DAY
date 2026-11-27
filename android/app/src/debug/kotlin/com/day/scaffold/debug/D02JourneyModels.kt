package com.day.scaffold.debug

import androidx.compose.runtime.Immutable

internal enum class DayTab(val label: String) {
    Discover("Discover"),
    MyActivity("My activity"),
    Profile("Profile"),
}

internal sealed interface RequestParticipationState {
    data object NoRequest : RequestParticipationState
    data object Pending : RequestParticipationState
    data object SubmittingWithdrawal : RequestParticipationState
    data object ConfirmedWithdrawn : RequestParticipationState
    data object UnknownResult : RequestParticipationState
    data object CheckingStatus : RequestParticipationState
}

@Immutable
internal data class MeetupFixture(
    val id: String,
    val title: String,
    val venue: String,
    val dateTimeLabel: String,
    val placesAvailable: Int,
    val capacity: Int,
    val organizerName: String,
    val organizerAge: Int,
    val status: RequestParticipationState,
    // Guards against duplicate withdrawal once a simulated submission is sent and unresolved.
    val hasUnresolvedWithdrawal: Boolean = false,
) {
    val availabilitySummary: String
        get() {
            val noun = if (placesAvailable == 1) "guest place" else "guest places"
            return "$placesAvailable $noun available · Capacity $capacity"
        }

    val organizerSummary: String
        get() = "$organizerName, $organizerAge"
}

@Immutable
internal data class JourneyUiState(
    val selectedTab: DayTab = DayTab.Discover,
    val activeMeetupId: String? = null,
    val showWithdrawConfirmation: Boolean = false,
    val showReviewerPanel: Boolean = false,
    val cleanPreview: Boolean = false,
    val meetups: List<MeetupFixture> = defaultD02JourneyFixtures(),
    val sentWithdrawalCount: Int = 0,
    val preConfirmDismissalCount: Int = 0,
    val statusCheckCount: Int = 0,
) {
    val activeMeetup: MeetupFixture?
        get() = activeMeetupId?.let { id -> meetups.firstOrNull { it.id == id } }
}

internal fun defaultD02JourneyFixtures(): List<MeetupFixture> = listOf(
    MeetupFixture(
        id = "the-glass-comet",
        title = "The Glass Comet",
        venue = "Lantern Hall",
        dateTimeLabel = "Sun 6 Dec 2026 · 7:30 PM IST",
        placesAvailable = 2,
        capacity = 8,
        organizerName = "Mira Sol",
        organizerAge = 31,
        status = RequestParticipationState.Pending,
    ),
    MeetupFixture(
        id = "silent-atlas",
        title = "Silent Atlas",
        venue = "Meridian Courtyard",
        dateTimeLabel = "Wed 9 Dec 2026 · 6:45 PM IST",
        placesAvailable = 3,
        capacity = 6,
        organizerName = "Arjun Sen",
        organizerAge = 29,
        status = RequestParticipationState.NoRequest,
    ),
    MeetupFixture(
        id = "paper-harbour",
        title = "Paper Harbour",
        venue = "Old Cinema Terrace",
        dateTimeLabel = "Sat 12 Dec 2026 · 8:15 PM IST",
        placesAvailable = 1,
        capacity = 5,
        organizerName = "Kavya Rao",
        organizerAge = 27,
        status = RequestParticipationState.NoRequest,
    ),
)

internal fun JourneyUiState.expressInterest(meetupId: String): JourneyUiState {
    val target = meetups.firstOrNull { it.id == meetupId } ?: return this
    if (target.status != RequestParticipationState.NoRequest) return this
    return updateMeetup(meetupId) { it.copy(status = RequestParticipationState.Pending) }
}

internal fun JourneyUiState.openWithdrawConfirmation(meetupId: String): JourneyUiState {
    val target = meetups.firstOrNull { it.id == meetupId } ?: return this
    if (target.status != RequestParticipationState.Pending || target.hasUnresolvedWithdrawal) {
        return this
    }
    return copy(showWithdrawConfirmation = true)
}

internal fun JourneyUiState.dismissBeforeConfirmation(): JourneyUiState {
    if (!showWithdrawConfirmation) return this
    return copy(
        showWithdrawConfirmation = false,
        preConfirmDismissalCount = preConfirmDismissalCount + 1,
    )
}

internal fun JourneyUiState.confirmWithdrawal(meetupId: String): JourneyUiState {
    val target = meetups.firstOrNull { it.id == meetupId } ?: return copy(showWithdrawConfirmation = false)
    // Idempotent guard: never increment or re-submit once already sent/unresolved or non-pending.
    if (target.status != RequestParticipationState.Pending || target.hasUnresolvedWithdrawal) {
        return copy(showWithdrawConfirmation = false)
    }
    return updateMeetup(meetupId) {
        it.copy(
            status = RequestParticipationState.SubmittingWithdrawal,
            hasUnresolvedWithdrawal = true,
        )
    }.copy(
        showWithdrawConfirmation = false,
        sentWithdrawalCount = sentWithdrawalCount + 1,
    )
}

internal fun JourneyUiState.checkLatestStatus(meetupId: String): JourneyUiState {
    val target = meetups.firstOrNull { it.id == meetupId } ?: return this
    if (!target.hasUnresolvedWithdrawal) return this
    return updateMeetup(meetupId) {
        it.copy(status = RequestParticipationState.CheckingStatus)
    }.copy(statusCheckCount = statusCheckCount + 1)
}

internal fun JourneyUiState.resolveAsConfirmedWithdrawn(meetupId: String): JourneyUiState {
    val target = meetups.firstOrNull { it.id == meetupId } ?: return this
    if (target.status != RequestParticipationState.SubmittingWithdrawal &&
        target.status != RequestParticipationState.CheckingStatus
    ) {
        return this
    }
    return updateMeetup(meetupId) {
        it.copy(
            status = RequestParticipationState.ConfirmedWithdrawn,
            hasUnresolvedWithdrawal = false,
        )
    }
}

internal fun JourneyUiState.resolveAsUnknownResult(meetupId: String): JourneyUiState {
    val target = meetups.firstOrNull { it.id == meetupId } ?: return this
    if (target.status != RequestParticipationState.SubmittingWithdrawal &&
        target.status != RequestParticipationState.CheckingStatus
    ) {
        return this
    }
    return updateMeetup(meetupId) {
        it.copy(
            status = RequestParticipationState.UnknownResult,
            hasUnresolvedWithdrawal = true,
        )
    }
}

internal fun JourneyUiState.resolveCheckAsStillPending(meetupId: String): JourneyUiState {
    val target = meetups.firstOrNull { it.id == meetupId } ?: return this
    if (target.status != RequestParticipationState.CheckingStatus) return this
    // Reading Pending after an uncertain submission does NOT clear the unresolved guard.
    return updateMeetup(meetupId) {
        it.copy(
            status = RequestParticipationState.Pending,
            hasUnresolvedWithdrawal = true,
        )
    }
}

internal fun JourneyUiState.updateMeetup(
    meetupId: String,
    transform: (MeetupFixture) -> MeetupFixture,
): JourneyUiState = copy(
    meetups = meetups.map { meetup ->
        if (meetup.id == meetupId) transform(meetup) else meetup
    },
)

internal fun MeetupFixture.listStatusLabel(): String = when {
    status == RequestParticipationState.Pending && hasUnresolvedWithdrawal ->
        "Withdrawal unresolved · Check status"
    status == RequestParticipationState.NoRequest -> "No request"
    status == RequestParticipationState.Pending -> "Pending"
    status == RequestParticipationState.SubmittingWithdrawal -> "Withdrawing..."
    status == RequestParticipationState.ConfirmedWithdrawn -> "Withdrawn"
    status == RequestParticipationState.UnknownResult -> "Status unknown"
    status == RequestParticipationState.CheckingStatus -> "Checking status..."
    else -> "Pending"
}
