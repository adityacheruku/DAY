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

internal fun JourneyUiState.updateMeetupStatus(
    meetupId: String,
    newStatus: RequestParticipationState,
): JourneyUiState = copy(
    meetups = meetups.map { meetup ->
        if (meetup.id == meetupId) meetup.copy(status = newStatus) else meetup
    },
)

internal fun RequestParticipationState.listStatusLabel(): String = when (this) {
    RequestParticipationState.NoRequest -> "No request"
    RequestParticipationState.Pending -> "Pending"
    RequestParticipationState.SubmittingWithdrawal -> "Submitting withdrawal (sent)"
    RequestParticipationState.ConfirmedWithdrawn -> "Withdrawn"
    RequestParticipationState.UnknownResult -> "Status unknown"
    RequestParticipationState.CheckingStatus -> "Checking latest status"
}
