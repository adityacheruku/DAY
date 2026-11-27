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
import androidx.compose.ui.semantics.LiveRegionMode
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.liveRegion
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
 * Debug-only D02 withdrawal journey using controlled in-memory synthetic states.
 */
@Composable
internal fun D02JourneyApp(
    onExitApp: () -> Unit,
    initialCleanPreview: Boolean = false,
    initialActiveMeetupId: String? = null,
    initialMeetupStatus: RequestParticipationState? = null,
    initialUnresolvedGuard: Boolean = false,
    modifier: Modifier = Modifier,
) {
    var uiState by remember {
        val base = JourneyUiState(
            cleanPreview = initialCleanPreview,
            activeMeetupId = initialActiveMeetupId,
        )
        val seeded = if (initialActiveMeetupId != null && initialMeetupStatus != null) {
            base.updateMeetup(initialActiveMeetupId) {
                it.copy(
                    status = initialMeetupStatus,
                    hasUnresolvedWithdrawal = initialUnresolvedGuard,
                )
            }
        } else {
            base
        }
        mutableStateOf(seeded)
    }

    val navigateBack: () -> Unit = {
        when {
            uiState.showReviewerPanel -> {
                uiState = uiState.copy(showReviewerPanel = false)
            }
            uiState.showWithdrawConfirmation -> {
                uiState = uiState.dismissBeforeConfirmation()
            }
            uiState.activeMeetupId != null -> {
                uiState = uiState.copy(activeMeetupId = null)
            }
            uiState.selectedTab != DayTab.Discover -> {
                uiState = uiState.copy(selectedTab = DayTab.Discover)
            }
            else -> onExitApp()
        }
    }

    BackHandler(
        enabled = uiState.showReviewerPanel ||
            uiState.showWithdrawConfirmation ||
            uiState.activeMeetupId != null ||
            uiState.selectedTab != DayTab.Discover,
    ) {
        navigateBack()
    }

    val activeMeetup = uiState.activeMeetup
    val topBarTitle = if (activeMeetup != null) "Meetup" else uiState.selectedTab.label

    Scaffold(
        modifier = modifier.fillMaxSize(),
        containerColor = SurfaceWhite,
        topBar = {
            D02TopBar(
                title = topBarTitle,
                showBack = activeMeetup != null,
                onBackClick = navigateBack,
                showReviewerAction = !uiState.cleanPreview,
                onReviewerClick = {
                    uiState = uiState.copy(showReviewerPanel = true)
                },
            )
        },
        bottomBar = {
            D02BottomBar(
                selectedTab = uiState.selectedTab,
                onTabSelected = { tab ->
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
                    onExpressInterest = {
                        uiState = uiState.expressInterest(activeMeetup.id)
                    },
                    onOpenWithdrawConfirmation = {
                        uiState = uiState.openWithdrawConfirmation(activeMeetup.id)
                    },
                    onCheckLatestStatus = {
                        uiState = uiState.checkLatestStatus(activeMeetup.id)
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
                    DayTab.Profile -> ProfileContent()
                }
            }
        }
    }

    if (uiState.showWithdrawConfirmation && activeMeetup != null) {
        WithdrawConfirmationDialog(
            onDismissWithoutSending = {
                uiState = uiState.dismissBeforeConfirmation()
            },
            onConfirmWithdrawal = {
                uiState = uiState.confirmWithdrawal(activeMeetup.id)
            },
        )
    }

    if (uiState.showReviewerPanel) {
        ReviewerPanelDialog(
            uiState = uiState,
            onClose = { uiState = uiState.copy(showReviewerPanel = false) },
            onEnterCleanPreview = {
                uiState = uiState.copy(cleanPreview = true, showReviewerPanel = false)
            },
            onSimulateConfirmedWithdrawn = { id ->
                uiState = uiState.resolveAsConfirmedWithdrawn(id)
            },
            onSimulateUnknownResult = { id ->
                uiState = uiState.resolveAsUnknownResult(id)
            },
            onResolveCheckAsStillPending = { id ->
                uiState = uiState.resolveCheckAsStillPending(id)
            },
            onResetFixtures = {
                uiState = JourneyUiState(cleanPreview = false, showReviewerPanel = true)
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
            text = "Simulated local preview · All times in IST",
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
    val statusText = meetup.listStatusLabel()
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

        val (badgeBg, badgeTextColor) = when {
            meetup.status == RequestParticipationState.UnknownResult ||
                (meetup.status == RequestParticipationState.Pending && meetup.hasUnresolvedWithdrawal) ->
                SurfaceWarning to WarningAmberText
            meetup.status == RequestParticipationState.ConfirmedWithdrawn -> SurfaceSubtle to InkSecondary
            meetup.status == RequestParticipationState.SubmittingWithdrawal ||
                meetup.status == RequestParticipationState.CheckingStatus ->
                SurfaceSubtle to NavSelectedBlue
            meetup.status == RequestParticipationState.Pending -> SurfaceSubtle to InkPrimary
            else -> SurfaceSubtle to InkSecondary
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
            text = "Requests shown here reflect your current simulated session.",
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
private fun ProfileContent() {
    Column(
        modifier = Modifier
            .fillMaxSize()
            .verticalScroll(rememberScrollState())
            .padding(horizontal = 16.dp),
    ) {
        Spacer(modifier = Modifier.height(20.dp))

        Text(
            text = "Profile",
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
            text = "Name and age",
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
                fontWeight = FontWeight.Normal,
                fontSize = 16.sp,
                lineHeight = 22.sp,
                color = InkPrimary,
            ),
        )

        Spacer(modifier = Modifier.height(24.dp))
    }
}

@Composable
private fun MeetupDetailContent(
    meetup: MeetupFixture,
    onExpressInterest: () -> Unit,
    onOpenWithdrawConfirmation: () -> Unit,
    onCheckLatestStatus: () -> Unit,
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

            when {
                meetup.status == RequestParticipationState.NoRequest -> {
                    Row(
                        verticalAlignment = Alignment.CenterVertically,
                        modifier = Modifier
                            .fillMaxWidth()
                            .semantics(mergeDescendants = true) {
                                liveRegion = LiveRegionMode.Polite
                            },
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
                        text = "Requests require organizer approval. No place is reserved.",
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

                meetup.status == RequestParticipationState.Pending && !meetup.hasUnresolvedWithdrawal -> {
                    Row(
                        verticalAlignment = Alignment.CenterVertically,
                        modifier = Modifier
                            .fillMaxWidth()
                            .semantics(mergeDescendants = true) {
                                liveRegion = LiveRegionMode.Polite
                            },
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

                meetup.status == RequestParticipationState.Pending && meetup.hasUnresolvedWithdrawal -> {
                    Row(
                        verticalAlignment = Alignment.CenterVertically,
                        modifier = Modifier
                            .fillMaxWidth()
                            .semantics(mergeDescendants = true) {
                                liveRegion = LiveRegionMode.Polite
                            },
                    ) {
                        AlertCircleIcon(
                            color = WarningAmberText,
                            modifier = Modifier.size(24.dp),
                        )
                        Spacer(modifier = Modifier.width(10.dp))
                        Text(
                            text = "Pending (withdrawal unresolved)",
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
                        text = "Latest status still reads pending. Your earlier simulated withdrawal may still complete, so another withdrawal is disabled.",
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

                meetup.status == RequestParticipationState.SubmittingWithdrawal -> {
                    Row(
                        verticalAlignment = Alignment.CenterVertically,
                        modifier = Modifier
                            .fillMaxWidth()
                            .semantics(mergeDescendants = true) {
                                liveRegion = LiveRegionMode.Polite
                            },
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
                        text = "Leaving this screen does not cancel this simulated withdrawal.",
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

                meetup.status == RequestParticipationState.ConfirmedWithdrawn -> {
                    Row(
                        verticalAlignment = Alignment.CenterVertically,
                        modifier = Modifier
                            .fillMaxWidth()
                            .semantics(mergeDescendants = true) {
                                liveRegion = LiveRegionMode.Polite
                            },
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
                        text = "You cannot submit another request for this meetup, even if places become available.",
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

                meetup.status == RequestParticipationState.UnknownResult -> {
                    Row(
                        verticalAlignment = Alignment.CenterVertically,
                        modifier = Modifier
                            .fillMaxWidth()
                            .semantics(mergeDescendants = true) {
                                liveRegion = LiveRegionMode.Polite
                            },
                    ) {
                        AlertCircleIcon(
                            color = WarningAmberText,
                            modifier = Modifier.size(24.dp),
                        )
                        Spacer(modifier = Modifier.width(10.dp))
                        Text(
                            text = "Status unknown",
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
                        text = "We could not confirm the result. Check the latest status.",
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

                meetup.status == RequestParticipationState.CheckingStatus -> {
                    Row(
                        verticalAlignment = Alignment.CenterVertically,
                        modifier = Modifier
                            .fillMaxWidth()
                            .semantics(mergeDescendants = true) {
                                liveRegion = LiveRegionMode.Polite
                            },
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
                        text = "Checking simulated request state without repeating withdrawal.",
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
            }

            Spacer(modifier = Modifier.height(24.dp))
        }

        when {
            meetup.status == RequestParticipationState.NoRequest -> {
                Button(
                    onClick = onExpressInterest,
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
                        text = "Express interest",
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

            meetup.status == RequestParticipationState.Pending && !meetup.hasUnresolvedWithdrawal -> {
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

            meetup.status == RequestParticipationState.UnknownResult ||
                (meetup.status == RequestParticipationState.Pending && meetup.hasUnresolvedWithdrawal) -> {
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
        }
    }
}

@Composable
private fun ReviewerPanelDialog(
    uiState: JourneyUiState,
    onClose: () -> Unit,
    onEnterCleanPreview: () -> Unit,
    onSimulateConfirmedWithdrawn: (String) -> Unit,
    onSimulateUnknownResult: (String) -> Unit,
    onResolveCheckAsStillPending: (String) -> Unit,
    onResetFixtures: () -> Unit,
) {
    val active = uiState.activeMeetup
    Dialog(onDismissRequest = onClose) {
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
                    .padding(20.dp),
                verticalArrangement = Arrangement.spacedBy(10.dp),
            ) {
                Text(
                    text = "Reviewer simulation controls",
                    modifier = Modifier.semantics { heading() },
                    style = TextStyle(
                        fontFamily = FontFamily.SansSerif,
                        fontWeight = FontWeight.SemiBold,
                        fontSize = 18.sp,
                        lineHeight = 24.sp,
                        color = InkPrimary,
                    ),
                )

                Text(
                    text = "Simulated in-memory fixtures only. No network, auth, persistence, or background workers; recreation or process loss resets state. Terminal withdrawn state is retained only during the active session.",
                    style = TextStyle(
                        fontFamily = FontFamily.SansSerif,
                        fontWeight = FontWeight.Normal,
                        fontSize = 13.sp,
                        lineHeight = 18.sp,
                        color = InkSecondary,
                    ),
                )

                Column(
                    modifier = Modifier
                        .fillMaxWidth()
                        .clip(RoundedCornerShape(8.dp))
                        .background(SurfaceSubtle)
                        .padding(12.dp),
                    verticalArrangement = Arrangement.spacedBy(4.dp),
                ) {
                    Text(
                        text = "Session counters (reviewer-only)",
                        style = TextStyle(
                            fontFamily = FontFamily.SansSerif,
                            fontWeight = FontWeight.SemiBold,
                            fontSize = 13.sp,
                            lineHeight = 18.sp,
                            color = InkPrimary,
                        ),
                    )
                    Text(
                        text = "Sent withdrawals: ${uiState.sentWithdrawalCount}\n" +
                            "Pre-confirm dismissals: ${uiState.preConfirmDismissalCount}\n" +
                            "Status checks: ${uiState.statusCheckCount}" +
                            if (active != null) "\nUnresolved guard (${active.title}): ${active.hasUnresolvedWithdrawal}" else "",
                        style = TextStyle(
                            fontFamily = FontFamily.SansSerif,
                            fontWeight = FontWeight.Normal,
                            fontSize = 13.sp,
                            lineHeight = 18.sp,
                            color = InkSecondary,
                        ),
                    )
                }

                if (active != null && (
                        active.status == RequestParticipationState.SubmittingWithdrawal ||
                            active.status == RequestParticipationState.CheckingStatus
                        )
                ) {
                    HorizontalDivider(thickness = 1.dp, color = SubtleDivider)
                    Text(
                        text = "Transition ${active.title}",
                        style = TextStyle(
                            fontFamily = FontFamily.SansSerif,
                            fontWeight = FontWeight.SemiBold,
                            fontSize = 14.sp,
                            lineHeight = 20.sp,
                            color = InkPrimary,
                        ),
                    )
                    OutlinedButton(
                        onClick = { onSimulateConfirmedWithdrawn(active.id) },
                        modifier = Modifier
                            .fillMaxWidth()
                            .defaultMinSize(minHeight = 48.dp),
                        shape = RoundedCornerShape(8.dp),
                        border = BorderStroke(1.dp, BorderSubtle),
                    ) {
                        Text(
                            text = "Resolve: Confirmed withdrawn",
                            style = TextStyle(
                                fontFamily = FontFamily.SansSerif,
                                fontWeight = FontWeight.SemiBold,
                                fontSize = 14.sp,
                                lineHeight = 20.sp,
                                color = InkPrimary,
                            ),
                        )
                    }
                    if (active.status == RequestParticipationState.CheckingStatus) {
                        OutlinedButton(
                            onClick = { onResolveCheckAsStillPending(active.id) },
                            modifier = Modifier
                                .fillMaxWidth()
                                .defaultMinSize(minHeight = 48.dp),
                            shape = RoundedCornerShape(8.dp),
                            border = BorderStroke(1.dp, BorderSubtle),
                        ) {
                            Text(
                                text = "Resolve: Still pending (keep guard)",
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
                    OutlinedButton(
                        onClick = { onSimulateUnknownResult(active.id) },
                        modifier = Modifier
                            .fillMaxWidth()
                            .defaultMinSize(minHeight = 48.dp),
                        shape = RoundedCornerShape(8.dp),
                        border = BorderStroke(1.dp, BorderSubtle),
                    ) {
                        Text(
                            text = "Resolve: Unknown result",
                            style = TextStyle(
                                fontFamily = FontFamily.SansSerif,
                                fontWeight = FontWeight.SemiBold,
                                fontSize = 14.sp,
                                lineHeight = 20.sp,
                                color = InkPrimary,
                            ),
                        )
                    }
                } else {
                    Text(
                        text = if (active == null) {
                            "Open a meetup to adjust submitting or status-check outcomes."
                        } else {
                            "Active state is ${active.listStatusLabel()}. Enter Submitting or Checking status to simulate server outcomes."
                        },
                        style = TextStyle(
                            fontFamily = FontFamily.SansSerif,
                            fontWeight = FontWeight.Normal,
                            fontSize = 13.sp,
                            lineHeight = 18.sp,
                            color = InkSecondary,
                        ),
                    )
                }

                HorizontalDivider(thickness = 1.dp, color = SubtleDivider)

                Text(
                    text = "Unresolved visual spec & policy notes: accepted-master colors (#FFFFFF, #13171C, #49454F, #B3261E, #1B4EB4, #E6E6E6) differ from earlier approved tokens (primary #1F4E79, background #F6F7F9, text #1B1F23, outline #6B7280) and remain unchanged here. Post-submit dismissal behavior (B04/D-019) remains unresolved.",
                    style = TextStyle(
                        fontFamily = FontFamily.SansSerif,
                        fontWeight = FontWeight.Normal,
                        fontSize = 12.sp,
                        lineHeight = 17.sp,
                        color = InkSecondary,
                    ),
                )

                OutlinedButton(
                    onClick = onEnterCleanPreview,
                    modifier = Modifier
                        .fillMaxWidth()
                        .defaultMinSize(minHeight = 48.dp),
                    shape = RoundedCornerShape(8.dp),
                    border = BorderStroke(1.dp, NavSelectedBlue),
                ) {
                    Text(
                        text = "Enter clean preview mode",
                        style = TextStyle(
                            fontFamily = FontFamily.SansSerif,
                            fontWeight = FontWeight.SemiBold,
                            fontSize = 14.sp,
                            lineHeight = 20.sp,
                            color = NavSelectedBlue,
                        ),
                    )
                }

                OutlinedButton(
                    onClick = onResetFixtures,
                    modifier = Modifier
                        .fillMaxWidth()
                        .defaultMinSize(minHeight = 48.dp),
                    shape = RoundedCornerShape(8.dp),
                    border = BorderStroke(1.dp, BorderSubtle),
                ) {
                    Text(
                        text = "Reset simulated fixtures",
                        style = TextStyle(
                            fontFamily = FontFamily.SansSerif,
                            fontWeight = FontWeight.SemiBold,
                            fontSize = 14.sp,
                            lineHeight = 20.sp,
                            color = InkPrimary,
                        ),
                    )
                }

                TextButton(
                    onClick = onClose,
                    modifier = Modifier
                        .fillMaxWidth()
                        .defaultMinSize(minHeight = 48.dp),
                ) {
                    Text(
                        text = "Close reviewer panel",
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
}

@Composable
private fun WithdrawConfirmationDialog(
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
                    text = "Withdraw your request?",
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
                    text = "You cannot submit another request for this meetup, even if places become available.",
                    style = TextStyle(
                        fontFamily = FontFamily.SansSerif,
                        fontWeight = FontWeight.Normal,
                        fontSize = 15.sp,
                        lineHeight = 22.sp,
                        color = InkPrimary,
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
                        text = "Withdraw request",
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
