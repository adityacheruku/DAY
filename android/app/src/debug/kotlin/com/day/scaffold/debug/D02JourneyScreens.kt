package com.day.scaffold.debug

import androidx.activity.compose.BackHandler
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.defaultMinSize
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.semantics.stateDescription
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.compose.ui.window.Dialog

/**
 * Complete debug-only D02 withdrawal journey using controlled synthetic states.
 */
@Composable
fun D02JourneyApp(
    onExitApp: () -> Unit,
    modifier: Modifier = Modifier,
) {
    var uiState by remember { mutableStateOf(JourneyUiState()) }

    val navigateBack: () -> Unit = {
        when {
            uiState.showWithdrawConfirmation -> {
                // Pre-confirmation dismissal: close dialog without modifying status or sending.
                uiState = uiState.copy(
                    showWithdrawConfirmation = false,
                    preConfirmDismissalCount = uiState.preConfirmDismissalCount + 1,
                )
            }
            uiState.activeMeetupId != null -> {
                // Closing detail after submission keeps Submitting/Unknown states active.
                uiState = uiState.copy(activeMeetupId = null)
            }
            uiState.selectedTab != DayTab.Discover -> {
                uiState = uiState.copy(selectedTab = DayTab.Discover)
            }
            else -> onExitApp()
        }
    }

    BackHandler(enabled = uiState.showWithdrawConfirmation || uiState.activeMeetupId != null || uiState.selectedTab != DayTab.Discover) {
        navigateBack()
    }

    val activeMeetup = uiState.activeMeetup
    val topBarTitle = when {
        activeMeetup != null -> "Meetup"
        else -> uiState.selectedTab.label
    }

    Scaffold(
        modifier = modifier.fillMaxSize(),
        containerColor = SurfaceWhite,
        topBar = {
            D02TopBar(
                title = topBarTitle,
                showBack = activeMeetup != null,
                onBackClick = navigateBack,
            )
        },
        bottomBar = {
            D02BottomBar(
                selectedTab = uiState.selectedTab,
                onTabSelected = { tab ->
                    // Tab switch preserves any in-flight or unknown withdrawal state on active meetup.
                    uiState = uiState.copy(
                        selectedTab = tab,
                        activeMeetupId = null,
                        showWithdrawConfirmation = false,
                    )
                },
            )
        },
    ) { innerPadding ->
        Column(
            modifier = Modifier
                .fillMaxSize()
                .padding(innerPadding)
                .background(SurfaceWhite),
        ) {
            if (activeMeetup != null) {
                MeetupDetailContent(
                    meetup = activeMeetup,
                    uiState = uiState,
                    onRequestJoin = {
                        uiState = uiState.updateMeetupStatus(
                            meetupId = activeMeetup.id,
                            newStatus = RequestParticipationState.Pending,
                        )
                    },
                    onOpenWithdrawConfirmation = {
                        uiState = uiState.copy(showWithdrawConfirmation = true)
                    },
                    onSimulateConfirmedWithdrawn = {
                        uiState = uiState.updateMeetupStatus(
                            meetupId = activeMeetup.id,
                            newStatus = RequestParticipationState.ConfirmedWithdrawn,
                        )
                    },
                    onSimulateUnknownResult = {
                        uiState = uiState.updateMeetupStatus(
                            meetupId = activeMeetup.id,
                            newStatus = RequestParticipationState.UnknownResult,
                        )
                    },
                    onCheckLatestStatus = {
                        uiState = uiState
                            .updateMeetupStatus(
                                meetupId = activeMeetup.id,
                                newStatus = RequestParticipationState.CheckingStatus,
                            )
                            .copy(statusCheckCount = uiState.statusCheckCount + 1)
                    },
                    onResolveCheckAsWithdrawn = {
                        uiState = uiState.updateMeetupStatus(
                            meetupId = activeMeetup.id,
                            newStatus = RequestParticipationState.ConfirmedWithdrawn,
                        )
                    },
                    onResolveCheckAsPending = {
                        uiState = uiState.updateMeetupStatus(
                            meetupId = activeMeetup.id,
                            newStatus = RequestParticipationState.Pending,
                        )
                    },
                    onResolveCheckAsUnknown = {
                        uiState = uiState.updateMeetupStatus(
                            meetupId = activeMeetup.id,
                            newStatus = RequestParticipationState.UnknownResult,
                        )
                    },
                )
            } else {
                when (uiState.selectedTab) {
                    DayTab.Discover -> DiscoveryContent(
                        uiState = uiState,
                        onOpenMeetup = { meetup ->
                            uiState = uiState.copy(activeMeetupId = meetup.id)
                        },
                    )
                    DayTab.MyActivity -> MyActivityContent(
                        uiState = uiState,
                        onOpenMeetup = { meetup ->
                            uiState = uiState.copy(activeMeetupId = meetup.id)
                        },
                    )
                    DayTab.Profile -> ProfileContent(uiState = uiState)
                }
            }
        }
    }

    if (uiState.showWithdrawConfirmation && activeMeetup != null) {
        WithdrawConfirmationDialog(
            meetupTitle = activeMeetup.title,
            onDismissWithoutSending = {
                uiState = uiState.copy(
                    showWithdrawConfirmation = false,
                    preConfirmDismissalCount = uiState.preConfirmDismissalCount + 1,
                )
            },
            onConfirmWithdrawal = {
                uiState = uiState
                    .updateMeetupStatus(
                        meetupId = activeMeetup.id,
                        newStatus = RequestParticipationState.SubmittingWithdrawal,
                    )
                    .copy(
                        showWithdrawConfirmation = false,
                        sentWithdrawalCount = uiState.sentWithdrawalCount + 1,
                    )
            },
        )
    }
}

@Composable
private fun DiscoveryContent(
    uiState: JourneyUiState,
    onOpenMeetup: (MeetupFixture) -> Unit,
) {
    Column(
        modifier = Modifier
            .fillMaxSize()
            .verticalScroll(rememberScrollState())
            .padding(horizontal = 16.dp),
    ) {
        Spacer(modifier = Modifier.height(20.dp))

        Text(
            text = "Upcoming meetups",
            modifier = Modifier.semantics { heading() },
            style = TextStyle(
                fontFamily = FontFamily.SansSerif,
                fontWeight = FontWeight.SemiBold,
                fontSize = 32.sp,
                lineHeight = 38.sp,
                color = InkPrimary,
                shadow = null,
            ),
        )

        Spacer(modifier = Modifier.height(8.dp))

        Text(
            text = "All times shown in IST. Synthetic debug data only.",
            style = TextStyle(
                fontFamily = FontFamily.SansSerif,
                fontWeight = FontWeight.Normal,
                fontSize = 14.sp,
                lineHeight = 20.sp,
                color = InkSecondary,
            ),
        )

        Spacer(modifier = Modifier.height(20.dp))

        uiState.meetups.forEachIndexed { index, meetup ->
            MeetupDiscoveryCard(
                meetup = meetup,
                onClick = { onOpenMeetup(meetup) },
            )
            if (index < uiState.meetups.lastIndex) {
                Spacer(modifier = Modifier.height(12.dp))
            }
        }

        Spacer(modifier = Modifier.height(24.dp))
    }
}

@Composable
private fun MeetupDiscoveryCard(
    meetup: MeetupFixture,
    onClick: () -> Unit,
) {
    val statusText = meetup.status.listStatusLabel()
    Column(
        modifier = Modifier
            .fillMaxWidth()
            .defaultMinSize(minHeight = 48.dp)
            .clip(RoundedCornerShape(8.dp))
            .border(1.dp, BorderSubtle, RoundedCornerShape(8.dp))
            .clickable(role = Role.Button, onClick = onClick)
            .semantics(mergeDescendants = true) {
                stateDescription = statusText
            }
            .padding(16.dp),
    ) {
        Text(
            text = meetup.title,
            style = TextStyle(
                fontFamily = FontFamily.SansSerif,
                fontWeight = FontWeight.SemiBold,
                fontSize = 20.sp,
                lineHeight = 26.sp,
                color = InkPrimary,
            ),
        )

        Spacer(modifier = Modifier.height(6.dp))

        Text(
            text = "${meetup.venue} · ${meetup.dateTimeLabel}",
            style = TextStyle(
                fontFamily = FontFamily.SansSerif,
                fontWeight = FontWeight.Normal,
                fontSize = 15.sp,
                lineHeight = 20.sp,
                color = InkPrimary,
            ),
        )

        Spacer(modifier = Modifier.height(4.dp))

        Text(
            text = meetup.availabilitySummary,
            style = TextStyle(
                fontFamily = FontFamily.SansSerif,
                fontWeight = FontWeight.Normal,
                fontSize = 14.sp,
                lineHeight = 20.sp,
                color = InkSecondary,
            ),
        )

        Spacer(modifier = Modifier.height(4.dp))

        Text(
            text = "Organizer: ${meetup.organizerSummary}",
            style = TextStyle(
                fontFamily = FontFamily.SansSerif,
                fontWeight = FontWeight.Normal,
                fontSize = 14.sp,
                lineHeight = 20.sp,
                color = InkSecondary,
            ),
        )

        Spacer(modifier = Modifier.height(10.dp))

        val (badgeBg, badgeTextColor) = when (meetup.status) {
            RequestParticipationState.UnknownResult -> SurfaceWarning to WarningAmberText
            RequestParticipationState.ConfirmedWithdrawn -> SurfaceSubtle to InkSecondary
            RequestParticipationState.SubmittingWithdrawal,
            RequestParticipationState.CheckingStatus,
            -> SurfaceSubtle to NavSelectedBlue
            RequestParticipationState.Pending -> SurfaceSubtle to InkPrimary
            RequestParticipationState.NoRequest -> SurfaceSubtle to InkSecondary
        }

        Text(
            text = statusText,
            modifier = Modifier
                .clip(RoundedCornerShape(6.dp))
                .background(badgeBg)
                .padding(horizontal = 10.dp, vertical = 4.dp),
            style = TextStyle(
                fontFamily = FontFamily.SansSerif,
                fontWeight = FontWeight.SemiBold,
                fontSize = 13.sp,
                lineHeight = 18.sp,
                color = badgeTextColor,
            ),
        )
    }
}

@Composable
private fun MyActivityContent(
    uiState: JourneyUiState,
    onOpenMeetup: (MeetupFixture) -> Unit,
) {
    val activeOrSent = uiState.meetups.filter {
        it.status != RequestParticipationState.NoRequest
    }
    Column(
        modifier = Modifier
            .fillMaxSize()
            .verticalScroll(rememberScrollState())
            .padding(horizontal = 16.dp),
    ) {
        Spacer(modifier = Modifier.height(20.dp))

        Text(
            text = "Your requests",
            modifier = Modifier.semantics { heading() },
            style = TextStyle(
                fontFamily = FontFamily.SansSerif,
                fontWeight = FontWeight.SemiBold,
                fontSize = 32.sp,
                lineHeight = 38.sp,
                color = InkPrimary,
            ),
        )

        Spacer(modifier = Modifier.height(8.dp))

        Text(
            text = "Withdrawals stay sent in the background even if you leave a screen.",
            style = TextStyle(
                fontFamily = FontFamily.SansSerif,
                fontWeight = FontWeight.Normal,
                fontSize = 14.sp,
                lineHeight = 20.sp,
                color = InkSecondary,
            ),
        )

        Spacer(modifier = Modifier.height(20.dp))

        if (activeOrSent.isEmpty()) {
            Text(
                text = "No submitted meetup requests yet.",
                style = TextStyle(
                    fontFamily = FontFamily.SansSerif,
                    fontWeight = FontWeight.Normal,
                    fontSize = 16.sp,
                    lineHeight = 22.sp,
                    color = InkPrimary,
                ),
            )
        } else {
            activeOrSent.forEachIndexed { index, meetup ->
                MeetupDiscoveryCard(
                    meetup = meetup,
                    onClick = { onOpenMeetup(meetup) },
                )
                if (index < activeOrSent.lastIndex) {
                    Spacer(modifier = Modifier.height(12.dp))
                }
            }
        }

        Spacer(modifier = Modifier.height(24.dp))
    }
}

@Composable
private fun ProfileContent(uiState: JourneyUiState) {
    Column(
        modifier = Modifier
            .fillMaxSize()
            .verticalScroll(rememberScrollState())
            .padding(horizontal = 16.dp),
    ) {
        Spacer(modifier = Modifier.height(20.dp))

        Text(
            text = "Profile preview",
            modifier = Modifier.semantics { heading() },
            style = TextStyle(
                fontFamily = FontFamily.SansSerif,
                fontWeight = FontWeight.SemiBold,
                fontSize = 32.sp,
                lineHeight = 38.sp,
                color = InkPrimary,
            ),
        )

        Spacer(modifier = Modifier.height(24.dp))

        Text(
            text = "Public profile (synthetic debug fixture)",
            style = TextStyle(
                fontFamily = FontFamily.SansSerif,
                fontWeight = FontWeight.Normal,
                fontSize = 14.sp,
                lineHeight = 18.sp,
                color = InkSecondary,
            ),
        )

        Spacer(modifier = Modifier.height(4.dp))

        Text(
            text = "Aarav Mehta, 28",
            style = TextStyle(
                fontFamily = FontFamily.SansSerif,
                fontWeight = FontWeight.SemiBold,
                fontSize = 18.sp,
                lineHeight = 24.sp,
                color = InkPrimary,
            ),
        )

        Spacer(modifier = Modifier.height(20.dp))

        Column(
            modifier = Modifier
                .fillMaxWidth()
                .clip(RoundedCornerShape(8.dp))
                .background(SurfaceSubtle)
                .padding(14.dp),
        ) {
            Text(
                text = "Debug journey counters (in-memory only)",
                style = TextStyle(
                    fontFamily = FontFamily.SansSerif,
                    fontWeight = FontWeight.SemiBold,
                    fontSize = 14.sp,
                    lineHeight = 20.sp,
                    color = InkPrimary,
                ),
            )
            Spacer(modifier = Modifier.height(6.dp))
            Text(
                text = "Sent withdrawals: ${uiState.sentWithdrawalCount}\n" +
                    "Cancelled before sending: ${uiState.preConfirmDismissalCount}\n" +
                    "Status checks performed: ${uiState.statusCheckCount}",
                style = TextStyle(
                    fontFamily = FontFamily.SansSerif,
                    fontWeight = FontWeight.Normal,
                    fontSize = 14.sp,
                    lineHeight = 20.sp,
                    color = InkSecondary,
                ),
            )
        }

        Spacer(modifier = Modifier.height(24.dp))
    }
}

@Composable
private fun MeetupDetailContent(
    meetup: MeetupFixture,
    uiState: JourneyUiState,
    onRequestJoin: () -> Unit,
    onOpenWithdrawConfirmation: () -> Unit,
    onSimulateConfirmedWithdrawn: () -> Unit,
    onSimulateUnknownResult: () -> Unit,
    onCheckLatestStatus: () -> Unit,
    onResolveCheckAsWithdrawn: () -> Unit,
    onResolveCheckAsPending: () -> Unit,
    onResolveCheckAsUnknown: () -> Unit,
) {
    Column(modifier = Modifier.fillMaxSize()) {
        Column(
            modifier = Modifier
                .weight(1f)
                .fillMaxWidth()
                .verticalScroll(rememberScrollState())
                .padding(horizontal = 16.dp),
        ) {
            MeetupHeaderDetails(meetup = meetup)

            when (meetup.status) {
                RequestParticipationState.NoRequest -> {
                    Row(
                        verticalAlignment = Alignment.CenterVertically,
                        modifier = Modifier
                            .fillMaxWidth()
                            .semantics(mergeDescendants = true) {},
                    ) {
                        OpenCircleIcon(
                            color = InkPrimary,
                            modifier = Modifier.size(24.dp),
                        )
                        Spacer(modifier = Modifier.width(10.dp))
                        Text(
                            text = "No request",
                            style = TextStyle(
                                fontFamily = FontFamily.SansSerif,
                                fontWeight = FontWeight.SemiBold,
                                fontSize = 16.sp,
                                lineHeight = 22.sp,
                                color = InkPrimary,
                            ),
                        )
                    }

                    Spacer(modifier = Modifier.height(8.dp))

                    Text(
                        text = "You have not requested to join this meetup. Requests require organizer approval before any place is reserved.",
                        modifier = Modifier.fillMaxWidth(),
                        style = TextStyle(
                            fontFamily = FontFamily.SansSerif,
                            fontWeight = FontWeight.Normal,
                            fontSize = 16.sp,
                            lineHeight = 22.sp,
                            color = InkPrimary,
                        ),
                    )
                }

                RequestParticipationState.Pending -> {
                    Row(
                        verticalAlignment = Alignment.CenterVertically,
                        modifier = Modifier
                            .fillMaxWidth()
                            .semantics(mergeDescendants = true) {},
                    ) {
                        ClockIcon(
                            color = InkPrimary,
                            modifier = Modifier.size(24.dp),
                        )
                        Spacer(modifier = Modifier.width(10.dp))
                        Text(
                            text = "Pending",
                            style = TextStyle(
                                fontFamily = FontFamily.SansSerif,
                                fontWeight = FontWeight.SemiBold,
                                fontSize = 16.sp,
                                lineHeight = 22.sp,
                                color = InkPrimary,
                            ),
                        )
                    }

                    Spacer(modifier = Modifier.height(8.dp))

                    Text(
                        text = "Awaiting organizer approval. No place is reserved.",
                        modifier = Modifier.fillMaxWidth(),
                        style = TextStyle(
                            fontFamily = FontFamily.SansSerif,
                            fontWeight = FontWeight.Normal,
                            fontSize = 16.sp,
                            lineHeight = 22.sp,
                            color = InkPrimary,
                        ),
                    )
                }

                RequestParticipationState.SubmittingWithdrawal -> {
                    Row(
                        verticalAlignment = Alignment.CenterVertically,
                        modifier = Modifier
                            .fillMaxWidth()
                            .semantics(mergeDescendants = true) {},
                    ) {
                        CircularProgressIndicator(
                            modifier = Modifier.size(22.dp),
                            strokeWidth = 2.4.dp,
                            color = NavSelectedBlue,
                        )
                        Spacer(modifier = Modifier.width(10.dp))
                        Text(
                            text = "Submitting withdrawal",
                            style = TextStyle(
                                fontFamily = FontFamily.SansSerif,
                                fontWeight = FontWeight.SemiBold,
                                fontSize = 16.sp,
                                lineHeight = 22.sp,
                                color = InkPrimary,
                            ),
                        )
                    }

                    Spacer(modifier = Modifier.height(8.dp))

                    Text(
                        text = "Your withdrawal request has been sent (sent count: ${uiState.sentWithdrawalCount}). Closing or navigating away from this screen will not cancel an already-sent operation.",
                        modifier = Modifier.fillMaxWidth(),
                        style = TextStyle(
                            fontFamily = FontFamily.SansSerif,
                            fontWeight = FontWeight.Normal,
                            fontSize = 16.sp,
                            lineHeight = 22.sp,
                            color = InkPrimary,
                        ),
                    )

                    Spacer(modifier = Modifier.height(12.dp))

                    PolicyDisclosureBox(
                        text = "Unresolved dismissal policy (B04/D-019): leaving this screen preserves the in-flight withdrawal rather than rolling back or sending a duplicate request.",
                    )

                    Spacer(modifier = Modifier.height(16.dp))

                    DebugSimulatorSection(
                        title = "Debug: resolve submitting state",
                        primaryLabel = "Simulate confirmed withdrawn",
                        onPrimaryClick = onSimulateConfirmedWithdrawn,
                        secondaryLabel = "Simulate unknown result",
                        onSecondaryClick = onSimulateUnknownResult,
                    )
                }

                RequestParticipationState.ConfirmedWithdrawn -> {
                    Row(
                        verticalAlignment = Alignment.CenterVertically,
                        modifier = Modifier
                            .fillMaxWidth()
                            .semantics(mergeDescendants = true) {},
                    ) {
                        CheckCircleIcon(
                            color = InkPrimary,
                            modifier = Modifier.size(24.dp),
                        )
                        Spacer(modifier = Modifier.width(10.dp))
                        Text(
                            text = "Withdrawn",
                            style = TextStyle(
                                fontFamily = FontFamily.SansSerif,
                                fontWeight = FontWeight.SemiBold,
                                fontSize = 16.sp,
                                lineHeight = 22.sp,
                                color = InkPrimary,
                            ),
                        )
                    }

                    Spacer(modifier = Modifier.height(8.dp))

                    Text(
                        text = "Your request has been withdrawn. You cannot resubmit a request for this meetup.",
                        modifier = Modifier.fillMaxWidth(),
                        style = TextStyle(
                            fontFamily = FontFamily.SansSerif,
                            fontWeight = FontWeight.Normal,
                            fontSize = 16.sp,
                            lineHeight = 22.sp,
                            color = InkPrimary,
                        ),
                    )
                }

                RequestParticipationState.UnknownResult -> {
                    Row(
                        verticalAlignment = Alignment.CenterVertically,
                        modifier = Modifier
                            .fillMaxWidth()
                            .semantics(mergeDescendants = true) {},
                    ) {
                        AlertCircleIcon(
                            color = WarningAmberText,
                            modifier = Modifier.size(24.dp),
                        )
                        Spacer(modifier = Modifier.width(10.dp))
                        Text(
                            text = "Withdrawal status unknown",
                            style = TextStyle(
                                fontFamily = FontFamily.SansSerif,
                                fontWeight = FontWeight.SemiBold,
                                fontSize = 16.sp,
                                lineHeight = 22.sp,
                                color = WarningAmberText,
                            ),
                        )
                    }

                    Spacer(modifier = Modifier.height(8.dp))

                    Text(
                        text = "Your withdrawal was sent, so we cannot confirm yet whether it succeeded. Leaving this screen does not cancel an already-sent withdrawal.",
                        modifier = Modifier.fillMaxWidth(),
                        style = TextStyle(
                            fontFamily = FontFamily.SansSerif,
                            fontWeight = FontWeight.Normal,
                            fontSize = 16.sp,
                            lineHeight = 22.sp,
                            color = InkPrimary,
                        ),
                    )

                    Spacer(modifier = Modifier.height(12.dp))

                    PolicyDisclosureBox(
                        text = "Unresolved dismissal policy (B04/D-019): check latest status before taking further action. Blind withdrawal retries are disabled.",
                    )
                }

                RequestParticipationState.CheckingStatus -> {
                    Row(
                        verticalAlignment = Alignment.CenterVertically,
                        modifier = Modifier
                            .fillMaxWidth()
                            .semantics(mergeDescendants = true) {},
                    ) {
                        CircularProgressIndicator(
                            modifier = Modifier.size(22.dp),
                            strokeWidth = 2.4.dp,
                            color = NavSelectedBlue,
                        )
                        Spacer(modifier = Modifier.width(10.dp))
                        Text(
                            text = "Checking latest status",
                            style = TextStyle(
                                fontFamily = FontFamily.SansSerif,
                                fontWeight = FontWeight.SemiBold,
                                fontSize = 16.sp,
                                lineHeight = 22.sp,
                                color = InkPrimary,
                            ),
                        )
                    }

                    Spacer(modifier = Modifier.height(8.dp))

                    Text(
                        text = "Refreshing request status without resending withdrawal (sent count unchanged: ${uiState.sentWithdrawalCount}; status checks: ${uiState.statusCheckCount}).",
                        modifier = Modifier.fillMaxWidth(),
                        style = TextStyle(
                            fontFamily = FontFamily.SansSerif,
                            fontWeight = FontWeight.Normal,
                            fontSize = 16.sp,
                            lineHeight = 22.sp,
                            color = InkPrimary,
                        ),
                    )

                    Spacer(modifier = Modifier.height(16.dp))

                    DebugSimulatorSection(
                        title = "Debug: resolve status check",
                        primaryLabel = "Resolve: Confirmed withdrawn",
                        onPrimaryClick = onResolveCheckAsWithdrawn,
                        secondaryLabel = "Resolve: Still pending",
                        onSecondaryClick = onResolveCheckAsPending,
                        tertiaryLabel = "Resolve: Still unknown",
                        onTertiaryClick = onResolveCheckAsUnknown,
                    )
                }
            }

            Spacer(modifier = Modifier.height(24.dp))
        }

        when (meetup.status) {
            RequestParticipationState.NoRequest -> {
                Button(
                    onClick = onRequestJoin,
                    modifier = Modifier
                        .fillMaxWidth()
                        .padding(horizontal = 16.dp, vertical = 16.dp)
                        .defaultMinSize(minHeight = 48.dp),
                    shape = RoundedCornerShape(8.dp),
                    colors = ButtonDefaults.buttonColors(
                        containerColor = NavSelectedBlue,
                        contentColor = SurfaceWhite,
                    ),
                    contentPadding = PaddingValues(horizontal = 16.dp, vertical = 12.dp),
                ) {
                    Text(
                        text = "Request to join",
                        style = TextStyle(
                            fontFamily = FontFamily.SansSerif,
                            fontWeight = FontWeight.SemiBold,
                            fontSize = 16.sp,
                            lineHeight = 22.sp,
                            color = SurfaceWhite,
                            textAlign = TextAlign.Center,
                        ),
                    )
                }
            }

            RequestParticipationState.Pending -> {
                OutlinedButton(
                    onClick = onOpenWithdrawConfirmation,
                    modifier = Modifier
                        .fillMaxWidth()
                        .padding(horizontal = 16.dp, vertical = 16.dp)
                        .defaultMinSize(minHeight = 48.dp),
                    shape = RoundedCornerShape(8.dp),
                    border = BorderStroke(1.5.dp, WithdrawRed),
                    colors = ButtonDefaults.outlinedButtonColors(
                        containerColor = Color.Transparent,
                        contentColor = WithdrawRed,
                    ),
                    contentPadding = PaddingValues(horizontal = 16.dp, vertical = 12.dp),
                ) {
                    Text(
                        text = "Withdraw request",
                        style = TextStyle(
                            fontFamily = FontFamily.SansSerif,
                            fontWeight = FontWeight.SemiBold,
                            fontSize = 16.sp,
                            lineHeight = 22.sp,
                            color = WithdrawRed,
                            textAlign = TextAlign.Center,
                        ),
                    )
                }
            }

            RequestParticipationState.UnknownResult -> {
                Button(
                    onClick = onCheckLatestStatus,
                    modifier = Modifier
                        .fillMaxWidth()
                        .padding(horizontal = 16.dp, vertical = 16.dp)
                        .defaultMinSize(minHeight = 48.dp),
                    shape = RoundedCornerShape(8.dp),
                    colors = ButtonDefaults.buttonColors(
                        containerColor = NavSelectedBlue,
                        contentColor = SurfaceWhite,
                    ),
                    contentPadding = PaddingValues(horizontal = 16.dp, vertical = 12.dp),
                ) {
                    Text(
                        text = "Check latest status",
                        style = TextStyle(
                            fontFamily = FontFamily.SansSerif,
                            fontWeight = FontWeight.SemiBold,
                            fontSize = 16.sp,
                            lineHeight = 22.sp,
                            color = SurfaceWhite,
                            textAlign = TextAlign.Center,
                        ),
                    )
                }
            }

            RequestParticipationState.SubmittingWithdrawal,
            RequestParticipationState.ConfirmedWithdrawn,
            RequestParticipationState.CheckingStatus,
            -> Unit
        }
    }
}

@Composable
private fun PolicyDisclosureBox(text: String) {
    Column(
        modifier = Modifier
            .fillMaxWidth()
            .clip(RoundedCornerShape(8.dp))
            .background(SurfaceSubtle)
            .padding(12.dp),
    ) {
        Text(
            text = text,
            style = TextStyle(
                fontFamily = FontFamily.SansSerif,
                fontWeight = FontWeight.Normal,
                fontSize = 14.sp,
                lineHeight = 20.sp,
                color = InkSecondary,
            ),
        )
    }
}

@Composable
private fun DebugSimulatorSection(
    title: String,
    primaryLabel: String,
    onPrimaryClick: () -> Unit,
    secondaryLabel: String,
    onSecondaryClick: () -> Unit,
    tertiaryLabel: String? = null,
    onTertiaryClick: (() -> Unit)? = null,
) {
    Column(
        modifier = Modifier
            .fillMaxWidth()
            .clip(RoundedCornerShape(8.dp))
            .border(1.dp, BorderSubtle, RoundedCornerShape(8.dp))
            .padding(12.dp),
        verticalArrangement = Arrangement.spacedBy(8.dp),
    ) {
        Text(
            text = title,
            style = TextStyle(
                fontFamily = FontFamily.SansSerif,
                fontWeight = FontWeight.SemiBold,
                fontSize = 13.sp,
                lineHeight = 18.sp,
                color = InkSecondary,
            ),
        )
        HorizontalDivider(thickness = 1.dp, color = SubtleDivider)
        OutlinedButton(
            onClick = onPrimaryClick,
            modifier = Modifier
                .fillMaxWidth()
                .defaultMinSize(minHeight = 48.dp),
            shape = RoundedCornerShape(8.dp),
            border = BorderStroke(1.dp, BorderSubtle),
        ) {
            Text(
                text = primaryLabel,
                style = TextStyle(
                    fontFamily = FontFamily.SansSerif,
                    fontWeight = FontWeight.SemiBold,
                    fontSize = 14.sp,
                    lineHeight = 20.sp,
                    color = InkPrimary,
                ),
            )
        }
        OutlinedButton(
            onClick = onSecondaryClick,
            modifier = Modifier
                .fillMaxWidth()
                .defaultMinSize(minHeight = 48.dp),
            shape = RoundedCornerShape(8.dp),
            border = BorderStroke(1.dp, BorderSubtle),
        ) {
            Text(
                text = secondaryLabel,
                style = TextStyle(
                    fontFamily = FontFamily.SansSerif,
                    fontWeight = FontWeight.SemiBold,
                    fontSize = 14.sp,
                    lineHeight = 20.sp,
                    color = InkPrimary,
                ),
            )
        }
        if (tertiaryLabel != null && onTertiaryClick != null) {
            OutlinedButton(
                onClick = onTertiaryClick,
                modifier = Modifier
                    .fillMaxWidth()
                    .defaultMinSize(minHeight = 48.dp),
                shape = RoundedCornerShape(8.dp),
                border = BorderStroke(1.dp, BorderSubtle),
            ) {
                Text(
                    text = tertiaryLabel,
                    style = TextStyle(
                        fontFamily = FontFamily.SansSerif,
                        fontWeight = FontWeight.SemiBold,
                        fontSize = 14.sp,
                        lineHeight = 20.sp,
                        color = InkPrimary,
                    ),
                )
            }
        }
    }
}

@Composable
private fun WithdrawConfirmationDialog(
    meetupTitle: String,
    onDismissWithoutSending: () -> Unit,
    onConfirmWithdrawal: () -> Unit,
) {
    Dialog(onDismissRequest = onDismissWithoutSending) {
        Surface(
            modifier = Modifier.fillMaxWidth(),
            shape = RoundedCornerShape(16.dp),
            color = SurfaceWhite,
            tonalElevation = 0.dp,
            shadowElevation = 6.dp,
        ) {
            Column(
                modifier = Modifier
                    .fillMaxWidth()
                    .verticalScroll(rememberScrollState())
                    .padding(24.dp),
            ) {
                Text(
                    text = "Withdraw request?",
                    modifier = Modifier.semantics { heading() },
                    style = TextStyle(
                        fontFamily = FontFamily.SansSerif,
                        fontWeight = FontWeight.SemiBold,
                        fontSize = 20.sp,
                        lineHeight = 26.sp,
                        color = InkPrimary,
                    ),
                )
                Spacer(modifier = Modifier.height(14.dp))
                Text(
                    text = "If you withdraw your request for $meetupTitle, you cannot resubmit a request for this meetup.",
                    style = TextStyle(
                        fontFamily = FontFamily.SansSerif,
                        fontWeight = FontWeight.Normal,
                        fontSize = 15.sp,
                        lineHeight = 22.sp,
                        color = InkPrimary,
                    ),
                )
                Spacer(modifier = Modifier.height(10.dp))
                Text(
                    text = "This action is permanent for this plan's lifetime. Cancelling or pressing Back leaves your pending request unchanged and sends nothing.",
                    style = TextStyle(
                        fontFamily = FontFamily.SansSerif,
                        fontWeight = FontWeight.Normal,
                        fontSize = 14.sp,
                        lineHeight = 20.sp,
                        color = InkSecondary,
                    ),
                )
                Spacer(modifier = Modifier.height(20.dp))
                OutlinedButton(
                    onClick = onConfirmWithdrawal,
                    modifier = Modifier
                        .fillMaxWidth()
                        .defaultMinSize(minHeight = 48.dp),
                    shape = RoundedCornerShape(8.dp),
                    border = BorderStroke(1.5.dp, WithdrawRed),
                    colors = ButtonDefaults.outlinedButtonColors(
                        containerColor = Color.Transparent,
                        contentColor = WithdrawRed,
                    ),
                    contentPadding = PaddingValues(horizontal = 16.dp, vertical = 12.dp),
                ) {
                    Text(
                        text = "Confirm withdrawal",
                        style = TextStyle(
                            fontFamily = FontFamily.SansSerif,
                            fontWeight = FontWeight.SemiBold,
                            fontSize = 15.sp,
                            lineHeight = 20.sp,
                            color = WithdrawRed,
                            textAlign = TextAlign.Center,
                        ),
                    )
                }
                Spacer(modifier = Modifier.height(10.dp))
                TextButton(
                    onClick = onDismissWithoutSending,
                    modifier = Modifier
                        .fillMaxWidth()
                        .defaultMinSize(minHeight = 48.dp),
                    contentPadding = PaddingValues(horizontal = 16.dp, vertical = 12.dp),
                ) {
                    Text(
                        text = "Keep request",
                        style = TextStyle(
                            fontFamily = FontFamily.SansSerif,
                            fontWeight = FontWeight.SemiBold,
                            fontSize = 15.sp,
                            lineHeight = 20.sp,
                            color = InkPrimary,
                            textAlign = TextAlign.Center,
                        ),
                    )
                }
            }
        }
    }
}
