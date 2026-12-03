package com.day.scaffold.meetup.ui

import androidx.activity.compose.BackHandler
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.defaultMinSize
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.statusBarsPadding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.IconButton
import androidx.compose.material3.IconButtonDefaults
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.geometry.CornerRadius
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.Path
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.graphics.StrokeJoin
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.semantics.LiveRegionMode
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.liveRegion
import androidx.compose.ui.semantics.selected
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.semantics.stateDescription
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.compose.ui.window.Dialog
import com.day.scaffold.meetup.domain.AccessGateReason
import com.day.scaffold.meetup.domain.DayTab
import com.day.scaffold.meetup.domain.MeetupFailure
import com.day.scaffold.meetup.domain.MeetupSummary
import com.day.scaffold.meetup.domain.ParticipationStatus

/**
 * Reusable light-theme connected meetup screens.
 * Contains zero debug counters, reviewer buttons, credentials, or policy notes.
 */
@Composable
fun ConnectedMeetupApp(
    uiState: MeetupUiState,
    onRefresh: () -> Unit,
    onTabSelected: (DayTab) -> Unit,
    onOpenMeetup: (String) -> Unit,
    onBack: () -> Unit,
    onExpressInterest: (String) -> Unit,
    onOpenWithdrawConfirmation: (String) -> Unit,
    onDismissWithdrawConfirmation: () -> Unit,
    onConfirmWithdrawal: (String) -> Unit,
    onCheckLatestStatus: (String) -> Unit,
    onExitApp: () -> Unit,
    onOpenOrganizerRequests: (String) -> Unit,
    onApproveRequest: (String, String) -> Unit,
    onUnauthenticatedSession: (() -> Unit)? = null,
    onAgeRestrictedSession: (() -> Unit)? = null,
    onOpenDobCorrection: (() -> Unit)? = null,
    onOpenSessionManagement: (() -> Unit)? = null,
    onSignOut: (() -> Unit)? = null,
    modifier: Modifier = Modifier,
) {
    val activeMeetup = uiState.activeMeetup

    BackHandler(
        enabled = uiState.showWithdrawConfirmation ||
            activeMeetup != null ||
            uiState.selectedTab != DayTab.Discover,
    ) {
        if (!uiState.showWithdrawConfirmation && activeMeetup == null && uiState.selectedTab == DayTab.Discover) {
            onExitApp()
        } else {
            onBack()
        }
    }

    val blocked = uiState.accessBlocked
    if (blocked != null) {
        if (blocked.reason == AccessGateReason.UNAUTHENTICATED && onUnauthenticatedSession != null) {
            androidx.compose.runtime.LaunchedEffect(blocked) {
                onUnauthenticatedSession()
            }
        } else if (blocked.reason == AccessGateReason.AGE_RESTRICTED && onAgeRestrictedSession != null) {
            androidx.compose.runtime.LaunchedEffect(blocked) {
                onAgeRestrictedSession()
            }
        }
        AccessBlockedScreen(
            blocked = blocked,
            onRetry = onRefresh,
            modifier = modifier,
        )
        return
    }

    val topBarTitle = if (uiState.showOrganizerRequests) "Requests"
        else if (activeMeetup != null) "Meetup" else uiState.selectedTab.label

    Scaffold(
        modifier = modifier.fillMaxSize(),
        containerColor = DayPalette.SurfaceWhite,
        topBar = {
            SliceTopBar(
                title = topBarTitle,
                showBack = activeMeetup != null,
                onBackClick = onBack,
                onRefreshClick = {
                    if (uiState.showOrganizerRequests && activeMeetup != null) onOpenOrganizerRequests(activeMeetup.planId)
                    else onRefresh()
                },
                showRefresh = !uiState.isLoading && (!uiState.showOrganizerRequests ||
                    (!uiState.isLoadingRequests && uiState.approvingRequestId == null)),
            )
        },
        bottomBar = {
            SliceBottomBar(
                selectedTab = uiState.selectedTab,
                onTabSelected = onTabSelected,
            )
        },
    ) { innerPadding ->
        Column(
            modifier = Modifier
                .fillMaxSize()
                .padding(innerPadding)
                .background(DayPalette.SurfaceWhite),
        ) {
            if (activeMeetup != null && uiState.showOrganizerRequests) {
                OrganizerRequestsScreen(uiState,
                    onRefresh = { onOpenOrganizerRequests(activeMeetup.planId) },
                    onApprove = { onApproveRequest(activeMeetup.planId, it) })
            } else if (activeMeetup != null) {
                MeetupDetailScreen(
                    meetup = activeMeetup,
                    actionBanner = uiState.actionBanner,
                    isSubmitting = uiState.isSubmittingAction,
                    onExpressInterest = { onExpressInterest(activeMeetup.planId) },
                    onOpenWithdrawConfirmation = { onOpenWithdrawConfirmation(activeMeetup.planId) },
                    onCheckLatestStatus = { onCheckLatestStatus(activeMeetup.planId) },
                    onReviewRequests = { onOpenOrganizerRequests(activeMeetup.planId) },
                )
            } else {
                when (uiState.selectedTab) {
                    DayTab.Discover -> DiscoveryScreen(
                        uiState = uiState,
                        onRetry = onRefresh,
                        onOpenMeetup = { onOpenMeetup(it.planId) },
                    )
                    DayTab.MyActivity -> MyActivityScreen(
                        uiState = uiState,
                        onOpenMeetup = { onOpenMeetup(it.planId) },
                    )
                    DayTab.Profile -> ProfileScreen(
                        name = uiState.profileName,
                        age = uiState.profileAge,
                        onOpenDobCorrection = onOpenDobCorrection,
                        onOpenSessionManagement = onOpenSessionManagement,
                        onSignOut = onSignOut,
                    )
                }
            }
        }
    }

    if (uiState.showWithdrawConfirmation && activeMeetup != null) {
        WithdrawConfirmationModal(
            onDismissWithoutSending = onDismissWithdrawConfirmation,
            onConfirmWithdrawal = { onConfirmWithdrawal(activeMeetup.planId) },
        )
    }
}

@Composable
fun AccessBlockedScreen(
    blocked: MeetupFailure.AuthBlocked,
    onRetry: (() -> Unit)? = null,
    modifier: Modifier = Modifier,
) {
    val headingText = when (blocked.reason) {
        AccessGateReason.VERIFICATION_UNCERTAIN -> "Verification needs review"
        AccessGateReason.MOBILE_VERIFICATION_REQUIRED -> "Mobile verification required"
        AccessGateReason.ADULT_DECLARATION_REQUIRED -> "18+ confirmation required"
        AccessGateReason.AGE_RESTRICTED -> "18+ meetups unavailable"
        AccessGateReason.UNAUTHENTICATED -> "Sign-in required"
        AccessGateReason.UNCONFIGURED_AUTH -> "Day"
    }

    Scaffold(
        modifier = modifier.fillMaxSize(),
        containerColor = DayPalette.SurfaceWhite,
    ) { innerPadding ->
        Column(
            modifier = Modifier
                .fillMaxSize()
                .padding(innerPadding)
                .statusBarsPadding()
                .verticalScroll(rememberScrollState())
                .padding(horizontal = 24.dp, vertical = 32.dp),
            verticalArrangement = Arrangement.Center,
        ) {
            Text(
                text = headingText,
                modifier = Modifier.semantics { heading() },
                style = DayTypography.ScreenTitle,
            )
            Spacer(modifier = Modifier.height(16.dp))
            Text(
                text = blocked.message,
                style = DayTypography.Body,
            )
            if (blocked.appealSupported) {
                Spacer(modifier = Modifier.height(12.dp))
                Text(
                    text = "Verification uncertainty does not freeze your account permanently. " +
                        "You can correct your details and retry or request an appeal when available.",
                    style = DayTypography.Secondary,
                )
            }
            if (blocked.retrySupported && onRetry != null) {
                Spacer(modifier = Modifier.height(24.dp))
                Button(
                    onClick = onRetry,
                    modifier = Modifier
                        .fillMaxWidth()
                        .defaultMinSize(minHeight = 48.dp),
                    shape = RoundedCornerShape(8.dp),
                    colors = ButtonDefaults.buttonColors(
                        containerColor = DayPalette.InkPrimary,
                        contentColor = DayPalette.SurfaceWhite,
                    ),
                ) {
                    Text(
                        text = "Retry check",
                        style = DayTypography.LabelSemiBold.copy(color = DayPalette.SurfaceWhite),
                    )
                }
            }
        }
    }
}

@Composable
private fun DiscoveryScreen(
    uiState: MeetupUiState,
    onRetry: () -> Unit,
    onOpenMeetup: (MeetupSummary) -> Unit,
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
            style = DayTypography.ScreenTitle,
        )

        Spacer(modifier = Modifier.height(8.dp))

        Text(
            text = "All times in IST",
            style = DayTypography.Secondary,
        )

        uiState.actionBanner?.let { banner ->
            Spacer(modifier = Modifier.height(12.dp))
            StatusBanner(message = banner)
        }

        Spacer(modifier = Modifier.height(20.dp))

        when {
            uiState.isLoading -> {
                Box(
                    modifier = Modifier
                        .fillMaxWidth()
                        .padding(vertical = 32.dp),
                    contentAlignment = Alignment.Center,
                ) {
                    CircularProgressIndicator(
                        color = DayPalette.NavSelectedBlue,
                        modifier = Modifier.size(32.dp),
                    )
                }
            }
            uiState.offlineError != null -> {
                Text(text = uiState.offlineError, style = DayTypography.Body)
                Spacer(modifier = Modifier.height(16.dp))
                OutlinedButton(
                    onClick = onRetry,
                    modifier = Modifier
                        .fillMaxWidth()
                        .defaultMinSize(minHeight = 48.dp),
                    shape = RoundedCornerShape(8.dp),
                    border = BorderStroke(1.dp, DayPalette.InkPrimary),
                ) {
                    Text(
                        text = "Retry",
                        style = DayTypography.LabelSemiBold.copy(color = DayPalette.InkPrimary),
                    )
                }
            }
            uiState.meetups.isEmpty() -> {
                Text(
                    text = "No upcoming meetups available.",
                    style = DayTypography.Body,
                )
            }
            else -> {
                uiState.meetups.forEachIndexed { index, meetup ->
                    MeetupCard(meetup = meetup, onClick = { onOpenMeetup(meetup) })
                    if (index < uiState.meetups.lastIndex) {
                        Spacer(modifier = Modifier.height(12.dp))
                    }
                }
            }
        }

        Spacer(modifier = Modifier.height(24.dp))
    }
}

@Composable
private fun MeetupCard(
    meetup: MeetupSummary,
    onClick: () -> Unit,
) {
    val statusText = meetup.listStatusLabel()
    Column(
        modifier = Modifier
            .fillMaxWidth()
            .defaultMinSize(minHeight = 48.dp)
            .clip(RoundedCornerShape(8.dp))
            .border(1.dp, DayPalette.BorderSubtle, RoundedCornerShape(8.dp))
            .clickable(role = Role.Button, onClick = onClick)
            .semantics(mergeDescendants = true) {
                stateDescription = statusText
            }
            .padding(16.dp),
    ) {
        Text(text = meetup.title, style = DayTypography.CardTitle)
        Spacer(modifier = Modifier.height(6.dp))
        Text(text = "${meetup.venue} · ${meetup.dateTimeLabel}", style = DayTypography.BodyMedium)
        Spacer(modifier = Modifier.height(4.dp))
        Text(text = meetup.availabilitySummary, style = DayTypography.Secondary)
        Spacer(modifier = Modifier.height(4.dp))
        Text(text = "Organizer: ${meetup.organizerSummary}", style = DayTypography.Secondary)
        Spacer(modifier = Modifier.height(10.dp))

        val (badgeBg, badgeTextColor) = when {
            meetup.status == ParticipationStatus.UNKNOWN_RESULT ||
                (meetup.status == ParticipationStatus.PENDING && meetup.hasUnresolvedWithdrawal) ->
                DayPalette.SurfaceWarning to DayPalette.WarningAmberText
            meetup.status == ParticipationStatus.APPROVED ->
                DayPalette.SurfaceSubtle to DayPalette.NavSelectedBlue
            meetup.status == ParticipationStatus.SUBMITTING_WITHDRAWAL ||
                meetup.status == ParticipationStatus.CHECKING_STATUS ->
                DayPalette.SurfaceSubtle to DayPalette.NavSelectedBlue
            meetup.status == ParticipationStatus.PENDING ->
                DayPalette.SurfaceSubtle to DayPalette.InkPrimary
            else -> DayPalette.SurfaceSubtle to DayPalette.InkSecondary
        }

        Text(
            text = statusText,
            modifier = Modifier
                .clip(RoundedCornerShape(6.dp))
                .background(badgeBg)
                .padding(horizontal = 10.dp, vertical = 4.dp),
            style = DayTypography.Secondary.copy(
                fontWeight = FontWeight.SemiBold,
                fontSize = 13.sp,
                lineHeight = 18.sp,
                color = badgeTextColor,
            ),
        )
    }
}

@Composable
private fun MyActivityScreen(
    uiState: MeetupUiState,
    onOpenMeetup: (MeetupSummary) -> Unit,
) {
    val activeOrSent = uiState.meetups.filter { it.status != ParticipationStatus.NO_REQUEST }
    Column(
        modifier = Modifier
            .fillMaxSize()
            .verticalScroll(rememberScrollState())
            .padding(horizontal = 16.dp),
    ) {
        Spacer(modifier = Modifier.height(20.dp))
        val hosted = uiState.meetups.filter { it.isOrganizer }
        if (hosted.isNotEmpty()) {
            Text("Meetups you organize", modifier = Modifier.semantics { heading() },
                style = DayTypography.CardTitle)
            Spacer(Modifier.height(12.dp))
            hosted.forEach { meetup ->
                MeetupCard(meetup, onClick = { onOpenMeetup(meetup) })
                Spacer(Modifier.height(12.dp))
            }
        }
        Text(
            text = "Your requests",
            modifier = Modifier.semantics { heading() },
            style = DayTypography.ScreenTitle,
        )
        Spacer(modifier = Modifier.height(20.dp))

        if (activeOrSent.isEmpty()) {
            Text(text = "No submitted meetup requests yet.", style = DayTypography.Body)
        } else {
            activeOrSent.forEachIndexed { index, meetup ->
                MeetupCard(meetup = meetup, onClick = { onOpenMeetup(meetup) })
                if (index < activeOrSent.lastIndex) {
                    Spacer(modifier = Modifier.height(12.dp))
                }
            }
        }
        Spacer(modifier = Modifier.height(24.dp))
    }
}

@Composable
private fun ProfileScreen(
    name: String,
    age: Int,
    onOpenDobCorrection: (() -> Unit)? = null,
    onOpenSessionManagement: (() -> Unit)? = null,
    onSignOut: (() -> Unit)? = null,
) {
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
            style = DayTypography.ScreenTitle,
        )
        Spacer(modifier = Modifier.height(24.dp))
        Text(text = "Name and age", style = DayTypography.Secondary)
        Spacer(modifier = Modifier.height(4.dp))
        Text(text = "$name, $age", style = DayTypography.Body)
        if (onOpenDobCorrection != null || onOpenSessionManagement != null || onSignOut != null) {
            Spacer(modifier = Modifier.height(28.dp))
            HorizontalDivider(thickness = 1.dp, color = DayPalette.SubtleDivider)
            Spacer(modifier = Modifier.height(20.dp))
            Text(text = "Account settings", style = DayTypography.Secondary)
            Spacer(modifier = Modifier.height(12.dp))
            if (onOpenDobCorrection != null) {
                OutlinedButton(
                    onClick = onOpenDobCorrection,
                    modifier = Modifier
                        .fillMaxWidth()
                        .defaultMinSize(minHeight = 48.dp),
                    shape = RoundedCornerShape(8.dp),
                ) {
                    Text("Request date-of-birth correction", style = DayTypography.BodyMedium)
                }
                Spacer(modifier = Modifier.height(10.dp))
            }
            if (onOpenSessionManagement != null) {
                OutlinedButton(
                    onClick = onOpenSessionManagement,
                    modifier = Modifier
                        .fillMaxWidth()
                        .defaultMinSize(minHeight = 48.dp),
                    shape = RoundedCornerShape(8.dp),
                ) {
                    Text("Manage sessions & account", style = DayTypography.BodyMedium)
                }
                Spacer(modifier = Modifier.height(10.dp))
            }
            if (onSignOut != null) {
                TextButton(
                    onClick = onSignOut,
                    modifier = Modifier
                        .fillMaxWidth()
                        .defaultMinSize(minHeight = 48.dp),
                ) {
                    Text(
                        text = "Sign out",
                        style = DayTypography.LabelSemiBold.copy(color = DayPalette.WithdrawRed),
                    )
                }
            }
        }
        Spacer(modifier = Modifier.height(24.dp))
    }
}

@Composable
private fun MeetupDetailScreen(
    meetup: MeetupSummary,
    actionBanner: String?,
    isSubmitting: Boolean,
    onExpressInterest: () -> Unit,
    onOpenWithdrawConfirmation: () -> Unit,
    onCheckLatestStatus: () -> Unit,
    onReviewRequests: () -> Unit,
) {
    Column(modifier = Modifier.fillMaxSize()) {
        Column(
            modifier = Modifier
                .weight(1f)
                .fillMaxWidth()
                .verticalScroll(rememberScrollState())
                .padding(horizontal = 16.dp),
        ) {
            Spacer(modifier = Modifier.height(20.dp))
            Text(
                text = meetup.title,
                modifier = Modifier.semantics { heading() },
                style = DayTypography.ScreenTitle,
            )
            Spacer(modifier = Modifier.height(24.dp))
            Text(text = meetup.venue, style = DayTypography.Body)
            Spacer(modifier = Modifier.height(4.dp))
            Text(text = meetup.dateTimeLabel, style = DayTypography.BodyMedium)
            Spacer(modifier = Modifier.height(12.dp))
            Text(text = meetup.availabilitySummary, style = DayTypography.Body)
            Spacer(modifier = Modifier.height(12.dp))
            Text(text = "Capacity excludes the organizer.", style = DayTypography.Secondary)
            Spacer(modifier = Modifier.height(24.dp))
            Text(text = "Organizer", style = DayTypography.Secondary)
            Spacer(modifier = Modifier.height(4.dp))
            Text(text = meetup.organizerSummary, style = DayTypography.Body)
            Spacer(modifier = Modifier.height(24.dp))

            actionBanner?.let { banner ->
                StatusBanner(message = banner)
                Spacer(modifier = Modifier.height(16.dp))
            }

            when {
                meetup.isOrganizer -> StatusLine("You organize this meetup",
                    "Accept a pending request to confirm one guest place.")
                meetup.status == ParticipationStatus.NO_REQUEST && meetup.isClosed -> {
                    StatusLine(
                        title = "Closed",
                        description = "This meetup is no longer accepting new requests.",
                    )
                }
                meetup.status == ParticipationStatus.NO_REQUEST -> {
                    StatusLine(
                        title = "Open",
                        description = "Request a guest place. The organizer decides who attends.",
                    )
                }
                (meetup.status == ParticipationStatus.PENDING ||
                    meetup.status == ParticipationStatus.APPROVED) &&
                    meetup.hasUnresolvedWithdrawal -> {
                    StatusLine(
                        title = "Withdrawal unresolved",
                        description = "We could not confirm the result. Check the latest status.",
                        warningTint = true,
                    )
                }
                meetup.status == ParticipationStatus.PENDING -> {
                    StatusLine(
                        title = "Pending",
                        description = "Awaiting organizer approval. No place is reserved.",
                    )
                    TextButton(onClick = onCheckLatestStatus, enabled = !isSubmitting,
                        modifier = Modifier.defaultMinSize(minHeight = 48.dp)) {
                        Text("Check latest status", color = DayPalette.NavSelectedBlue)
                    }
                }
                meetup.status == ParticipationStatus.APPROVED -> {
                    StatusLine(
                        title = "Approved",
                        description = "Your guest place is confirmed.",
                    )
                }
                meetup.status == ParticipationStatus.DECLINED -> {
                    StatusLine(
                        title = "Declined",
                        description = "The organizer declined your request. You cannot request this meetup again.",
                    )
                }
                meetup.status == ParticipationStatus.SUBMITTING_WITHDRAWAL -> {
                    Row(
                        verticalAlignment = Alignment.CenterVertically,
                        modifier = Modifier
                            .fillMaxWidth()
                            .semantics(mergeDescendants = true) { liveRegion = LiveRegionMode.Polite },
                    ) {
                        CircularProgressIndicator(
                            modifier = Modifier.size(20.dp),
                            strokeWidth = 2.2.dp,
                            color = DayPalette.NavSelectedBlue,
                        )
                        Spacer(modifier = Modifier.width(12.dp))
                        Text(
                            text = "Withdrawing your request",
                            style = DayTypography.LabelSemiBold.copy(color = DayPalette.InkPrimary),
                        )
                    }
                }
                meetup.status == ParticipationStatus.CHECKING_STATUS -> {
                    Row(
                        verticalAlignment = Alignment.CenterVertically,
                        modifier = Modifier
                            .fillMaxWidth()
                            .semantics(mergeDescendants = true) { liveRegion = LiveRegionMode.Polite },
                    ) {
                        CircularProgressIndicator(
                            modifier = Modifier.size(20.dp),
                            strokeWidth = 2.2.dp,
                            color = DayPalette.NavSelectedBlue,
                        )
                        Spacer(modifier = Modifier.width(12.dp))
                        Text(
                            text = "Checking latest status...",
                            style = DayTypography.LabelSemiBold.copy(color = DayPalette.InkPrimary),
                        )
                    }
                }
                meetup.status == ParticipationStatus.UNKNOWN_RESULT -> {
                    StatusLine(
                        title = "Status unknown",
                        description = "We could not confirm the result. Check the latest status.",
                        warningTint = true,
                    )
                }
                meetup.status == ParticipationStatus.WITHDRAWN -> {
                    StatusLine(
                        title = "Withdrawn",
                        description = "Withdrawn. You cannot request this meetup again.",
                    )
                }
            }

            Spacer(modifier = Modifier.height(24.dp))
        }

        when {
            meetup.isOrganizer -> {
                Button(onClick = onReviewRequests,
                    modifier = Modifier.fillMaxWidth().padding(16.dp).defaultMinSize(minHeight = 48.dp),
                    colors = ButtonDefaults.buttonColors(containerColor = DayPalette.NavSelectedBlue)) {
                    Text("Review requests", style = DayTypography.LabelSemiBold.copy(color = DayPalette.SurfaceWhite))
                }
            }
            meetup.status == ParticipationStatus.NO_REQUEST && !meetup.isClosed -> {
                Button(
                    onClick = onExpressInterest,
                    enabled = !isSubmitting && meetup.placesAvailable > 0,
                    modifier = Modifier
                        .fillMaxWidth()
                        .padding(horizontal = 16.dp, vertical = 16.dp)
                        .defaultMinSize(minHeight = 48.dp),
                    shape = RoundedCornerShape(8.dp),
                    colors = ButtonDefaults.buttonColors(
                        containerColor = DayPalette.InkPrimary,
                        contentColor = DayPalette.SurfaceWhite,
                    ),
                    contentPadding = PaddingValues(horizontal = 16.dp, vertical = 12.dp),
                ) {
                    Text(
                        text = if (meetup.placesAvailable > 0) "Express interest" else "Meetup full",
                        style = DayTypography.LabelSemiBold.copy(
                            color = DayPalette.SurfaceWhite,
                            textAlign = TextAlign.Center,
                        ),
                    )
                }
            }
            (meetup.status == ParticipationStatus.PENDING ||
                meetup.status == ParticipationStatus.APPROVED) &&
                !meetup.hasUnresolvedWithdrawal &&
                !meetup.isClosed -> {
                OutlinedButton(
                    onClick = onOpenWithdrawConfirmation,
                    enabled = !isSubmitting,
                    modifier = Modifier
                        .fillMaxWidth()
                        .padding(horizontal = 16.dp, vertical = 16.dp)
                        .defaultMinSize(minHeight = 48.dp),
                    shape = RoundedCornerShape(8.dp),
                    border = BorderStroke(1.5.dp, DayPalette.WithdrawRed),
                    colors = ButtonDefaults.outlinedButtonColors(
                        containerColor = Color.Transparent,
                        contentColor = DayPalette.WithdrawRed,
                    ),
                    contentPadding = PaddingValues(horizontal = 16.dp, vertical = 12.dp),
                ) {
                    Text(
                        text = "Withdraw request",
                        style = DayTypography.LabelSemiBold.copy(
                            color = DayPalette.WithdrawRed,
                            textAlign = TextAlign.Center,
                        ),
                    )
                }
            }
            meetup.status == ParticipationStatus.UNKNOWN_RESULT ||
                meetup.hasUnresolvedWithdrawal -> {
                OutlinedButton(
                    onClick = onCheckLatestStatus,
                    enabled = !isSubmitting &&
                        meetup.status != ParticipationStatus.CHECKING_STATUS &&
                        meetup.status != ParticipationStatus.SUBMITTING_WITHDRAWAL,
                    modifier = Modifier
                        .fillMaxWidth()
                        .padding(horizontal = 16.dp, vertical = 16.dp)
                        .defaultMinSize(minHeight = 48.dp),
                    shape = RoundedCornerShape(8.dp),
                    border = BorderStroke(1.5.dp, DayPalette.NavSelectedBlue),
                    colors = ButtonDefaults.outlinedButtonColors(
                        containerColor = Color.Transparent,
                        contentColor = DayPalette.NavSelectedBlue,
                    ),
                    contentPadding = PaddingValues(horizontal = 16.dp, vertical = 12.dp),
                ) {
                    Text(
                        text = "Check latest status",
                        style = DayTypography.LabelSemiBold.copy(
                            color = DayPalette.NavSelectedBlue,
                            textAlign = TextAlign.Center,
                        ),
                    )
                }
            }
        }
    }
}

@Composable
private fun OrganizerRequestsScreen(
    state: MeetupUiState,
    onRefresh: () -> Unit,
    onApprove: (String) -> Unit,
) {
    Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(16.dp)) {
        Text(state.activeMeetup?.title.orEmpty(), style = DayTypography.ScreenTitle,
            modifier = Modifier.semantics { heading() })
        Spacer(Modifier.height(16.dp))
        Text("Only accepted requests reserve a guest place.", style = DayTypography.Body)
        Spacer(Modifier.height(16.dp))
        if (state.isLoadingRequests) {
            CircularProgressIndicator(Modifier.size(32.dp), color = DayPalette.NavSelectedBlue)
        }
        state.organizerError?.let {
            StatusBanner(it)
            TextButton(onClick = onRefresh, modifier = Modifier.defaultMinSize(minHeight = 48.dp)) {
                Text("Refresh requests", color = DayPalette.NavSelectedBlue)
            }
        }
        state.organizerRequests?.let { inbox ->
            Text("${inbox.approvedCount} confirmed · ${inbox.placesAvailable} guest places available",
                style = DayTypography.Secondary, modifier = Modifier.semantics { liveRegion = LiveRegionMode.Polite })
            if (inbox.requests.isEmpty()) {
                Spacer(Modifier.height(16.dp))
                Text("No requests yet.", style = DayTypography.Body)
            }
            inbox.requests.forEach { request ->
                Spacer(Modifier.height(16.dp))
                Column(Modifier.fillMaxWidth().border(1.dp, DayPalette.BorderSubtle,
                    RoundedCornerShape(8.dp)).padding(16.dp)) {
                    Text(if (request.requesterAge == null) request.requesterName
                        else "${request.requesterName}, ${request.requesterAge}", style = DayTypography.CardTitle)
                    Spacer(Modifier.height(8.dp))
                    Text(when (request.status) {
                        ParticipationStatus.APPROVED -> "Seat confirmed"
                        ParticipationStatus.PENDING -> "Pending"
                        ParticipationStatus.DECLINED -> "Declined"
                        ParticipationStatus.WITHDRAWN -> "Withdrawn"
                        else -> "Check latest status"
                    }, style = DayTypography.Body)
                    if (request.status == ParticipationStatus.PENDING) {
                        Spacer(Modifier.height(12.dp))
                        Button(onClick = { onApprove(request.requestId) },
                            enabled = !state.isLoadingRequests && state.approvingRequestId == null &&
                                !state.organizerRefreshRequired && inbox.placesAvailable > 0 &&
                                inbox.derivedLifecycle == com.day.scaffold.meetup.domain.DerivedPlanLifecycle.UPCOMING,
                            modifier = Modifier.fillMaxWidth().defaultMinSize(minHeight = 48.dp),
                            colors = ButtonDefaults.buttonColors(containerColor = DayPalette.NavSelectedBlue)) {
                            Text(when {
                                state.approvingRequestId == request.requestId -> "Accepting…"
                                inbox.derivedLifecycle != com.day.scaffold.meetup.domain.DerivedPlanLifecycle.UPCOMING -> "Meetup closed"
                                inbox.placesAvailable == 0 -> "Meetup full"
                                else -> "Accept request"
                            }, style = DayTypography.LabelSemiBold.copy(color = DayPalette.SurfaceWhite))
                        }
                    }
                }
            }
        }
        Spacer(Modifier.height(24.dp))
    }
}

@Composable
private fun StatusLine(
    title: String,
    description: String,
    warningTint: Boolean = false,
) {
    Column(
        modifier = Modifier
            .fillMaxWidth()
            .then(
                if (warningTint) {
                    Modifier
                        .clip(RoundedCornerShape(8.dp))
                        .background(DayPalette.SurfaceWarning)
                        .padding(14.dp)
                } else {
                    Modifier
                }
            )
            .semantics(mergeDescendants = true) { liveRegion = LiveRegionMode.Polite },
    ) {
        Text(
            text = title,
            style = DayTypography.LabelSemiBold.copy(
                color = if (warningTint) DayPalette.WarningAmberText else DayPalette.InkPrimary,
            ),
        )
        Spacer(modifier = Modifier.height(6.dp))
        Text(text = description, style = DayTypography.Body)
    }
}

@Composable
private fun StatusBanner(message: String) {
    Column(
        modifier = Modifier
            .fillMaxWidth()
            .clip(RoundedCornerShape(8.dp))
            .background(DayPalette.SurfaceWarning)
            .padding(12.dp)
            .semantics(mergeDescendants = true) { liveRegion = LiveRegionMode.Polite },
    ) {
        Text(
            text = message,
            style = DayTypography.Secondary.copy(
                color = DayPalette.WarningAmberText,
                fontWeight = FontWeight.Medium,
            ),
        )
    }
}

@Composable
private fun WithdrawConfirmationModal(
    onDismissWithoutSending: () -> Unit,
    onConfirmWithdrawal: () -> Unit,
) {
    Dialog(onDismissRequest = onDismissWithoutSending) {
        Surface(
            modifier = Modifier.fillMaxWidth(),
            shape = RoundedCornerShape(12.dp),
            color = DayPalette.SurfaceWhite,
        ) {
            Column(
                modifier = Modifier
                    .fillMaxWidth()
                    .verticalScroll(rememberScrollState())
                    .padding(20.dp),
            ) {
                Text(
                    text = "Withdraw your request?",
                    modifier = Modifier.semantics { heading() },
                    style = DayTypography.CardTitle,
                )
                Spacer(modifier = Modifier.height(12.dp))
                Text(
                    text = "You cannot submit another request for this meetup, even if places become available.",
                    style = DayTypography.Body,
                )
                Spacer(modifier = Modifier.height(20.dp))
                OutlinedButton(
                    onClick = onDismissWithoutSending,
                    modifier = Modifier
                        .fillMaxWidth()
                        .defaultMinSize(minHeight = 48.dp),
                    shape = RoundedCornerShape(8.dp),
                    border = BorderStroke(1.dp, DayPalette.InkPrimary),
                ) {
                    Text(
                        text = "Keep request",
                        style = DayTypography.LabelSemiBold.copy(color = DayPalette.InkPrimary),
                    )
                }
                Spacer(modifier = Modifier.height(10.dp))
                OutlinedButton(
                    onClick = onConfirmWithdrawal,
                    modifier = Modifier
                        .fillMaxWidth()
                        .defaultMinSize(minHeight = 48.dp),
                    shape = RoundedCornerShape(8.dp),
                    border = BorderStroke(1.5.dp, DayPalette.WithdrawRed),
                    colors = ButtonDefaults.outlinedButtonColors(
                        containerColor = Color.Transparent,
                        contentColor = DayPalette.WithdrawRed,
                    ),
                ) {
                    Text(
                        text = "Withdraw request",
                        style = DayTypography.LabelSemiBold.copy(color = DayPalette.WithdrawRed),
                    )
                }
            }
        }
    }
}

@Composable
private fun SliceTopBar(
    title: String,
    showBack: Boolean,
    onBackClick: () -> Unit,
    showRefresh: Boolean,
    onRefreshClick: () -> Unit,
) {
    Row(
        modifier = Modifier
            .fillMaxWidth()
            .background(DayPalette.SurfaceWhite)
            .statusBarsPadding()
            .defaultMinSize(minHeight = 56.dp)
            .padding(start = if (showBack) 4.dp else 16.dp, end = 16.dp, top = 4.dp, bottom = 4.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        if (showBack) {
            IconButton(
                onClick = onBackClick,
                modifier = Modifier
                    .size(48.dp)
                    .semantics { contentDescription = "Back" },
                colors = IconButtonDefaults.iconButtonColors(
                    containerColor = Color.Transparent,
                    contentColor = DayPalette.InkPrimary,
                ),
            ) {
                SliceBackArrowIcon(color = DayPalette.InkPrimary, modifier = Modifier.size(24.dp))
            }
            Spacer(modifier = Modifier.width(8.dp))
        }
        Text(
            text = title,
            modifier = Modifier
                .weight(1f)
                .semantics { if (!showBack) heading() },
            style = DayTypography.TopBarTitle,
        )
        if (showRefresh) {
            TextButton(
                onClick = onRefreshClick,
                modifier = Modifier.defaultMinSize(minHeight = 48.dp),
            ) {
                Text(
                    text = "Refresh",
                    style = DayTypography.Secondary.copy(
                        color = DayPalette.NavSelectedBlue,
                        fontWeight = FontWeight.SemiBold,
                    ),
                )
            }
        }
    }
}

@Composable
private fun SliceBottomBar(
    selectedTab: DayTab,
    onTabSelected: (DayTab) -> Unit,
) {
    Column(
        modifier = Modifier
            .fillMaxWidth()
            .background(DayPalette.SurfaceWhite)
            .navigationBarsPadding(),
    ) {
        HorizontalDivider(thickness = 1.dp, color = DayPalette.SubtleDivider)
        Row(
            modifier = Modifier
                .fillMaxWidth()
                .padding(horizontal = 8.dp, vertical = 8.dp),
            horizontalArrangement = Arrangement.SpaceEvenly,
            verticalAlignment = Alignment.CenterVertically,
        ) {
            SliceBottomNavItem(
                label = DayTab.Discover.label,
                selected = selectedTab == DayTab.Discover,
                modifier = Modifier.weight(1f),
                onClick = { onTabSelected(DayTab.Discover) },
            ) { color -> SliceDiscoverIcon(color, Modifier.size(24.dp)) }
            SliceBottomNavItem(
                label = DayTab.MyActivity.label,
                selected = selectedTab == DayTab.MyActivity,
                modifier = Modifier.weight(1f),
                onClick = { onTabSelected(DayTab.MyActivity) },
            ) { color -> SliceActivityIcon(color, Modifier.size(24.dp)) }
            SliceBottomNavItem(
                label = DayTab.Profile.label,
                selected = selectedTab == DayTab.Profile,
                modifier = Modifier.weight(1f),
                onClick = { onTabSelected(DayTab.Profile) },
            ) { color -> SliceProfileIcon(color, Modifier.size(24.dp)) }
        }
    }
}

@Composable
private fun SliceBottomNavItem(
    label: String,
    selected: Boolean,
    onClick: () -> Unit,
    modifier: Modifier = Modifier,
    icon: @Composable (Color) -> Unit,
) {
    val itemColor = if (selected) DayPalette.NavSelectedBlue else DayPalette.InkPrimary
    Column(
        modifier = modifier
            .defaultMinSize(minHeight = 48.dp)
            .clickable(role = Role.Tab, onClick = onClick)
            .semantics(mergeDescendants = true) { this.selected = selected }
            .padding(horizontal = 4.dp, vertical = 4.dp),
        horizontalAlignment = Alignment.CenterHorizontally,
        verticalArrangement = Arrangement.Center,
    ) {
        icon(itemColor)
        Spacer(modifier = Modifier.height(4.dp))
        Text(
            text = label,
            style = DayTypography.Secondary.copy(
                fontSize = 12.sp,
                lineHeight = 16.sp,
                fontWeight = if (selected) FontWeight.SemiBold else FontWeight.Normal,
                color = itemColor,
                textAlign = TextAlign.Center,
            ),
        )
    }
}

@Composable
private fun SliceBackArrowIcon(color: Color, modifier: Modifier = Modifier) {
    Canvas(modifier = modifier) {
        val stroke = 2.dp.toPx()
        val w = size.width
        val h = size.height
        val path = Path().apply {
            moveTo(w * 0.80f, h * 0.50f)
            lineTo(w * 0.20f, h * 0.50f)
            moveTo(w * 0.45f, h * 0.25f)
            lineTo(w * 0.20f, h * 0.50f)
            lineTo(w * 0.45f, h * 0.75f)
        }
        drawPath(path, color = color, style = Stroke(stroke, cap = StrokeCap.Round, join = StrokeJoin.Round))
    }
}

@Composable
private fun SliceDiscoverIcon(color: Color, modifier: Modifier = Modifier) {
    Canvas(modifier = modifier) {
        val stroke = 2.dp.toPx()
        val radius = size.minDimension * 0.28f
        val center = Offset(size.width * 0.43f, size.height * 0.43f)
        drawCircle(color = color, radius = radius, center = center, style = Stroke(width = stroke))
        drawLine(
            color = color,
            start = Offset(center.x + radius * 0.70f, center.y + radius * 0.70f),
            end = Offset(size.width * 0.84f, size.height * 0.84f),
            strokeWidth = stroke,
            cap = StrokeCap.Round,
        )
    }
}

@Composable
private fun SliceActivityIcon(color: Color, modifier: Modifier = Modifier) {
    Canvas(modifier = modifier) {
        val stroke = 1.8.dp.toPx()
        val left = size.width * 0.16f
        val top = size.height * 0.22f
        val rectW = size.width * 0.68f
        val rectH = size.height * 0.62f
        drawRoundRect(
            color = color,
            topLeft = Offset(left, top),
            size = Size(rectW, rectH),
            cornerRadius = CornerRadius(2.5.dp.toPx(), 2.5.dp.toPx()),
            style = Stroke(width = stroke),
        )
        drawLine(
            color = color,
            start = Offset(left, top + rectH * 0.30f),
            end = Offset(left + rectW, top + rectH * 0.30f),
            strokeWidth = stroke,
        )
    }
}

@Composable
private fun SliceProfileIcon(color: Color, modifier: Modifier = Modifier) {
    Canvas(modifier = modifier) {
        val stroke = 1.8.dp.toPx()
        val headRadius = size.minDimension * 0.17f
        val headCenter = Offset(size.width * 0.5f, size.height * 0.33f)
        drawCircle(color = color, radius = headRadius, center = headCenter, style = Stroke(width = stroke))
        val arcPath = Path().apply {
            moveTo(size.width * 0.20f, size.height * 0.82f)
            cubicTo(
                size.width * 0.20f, size.height * 0.58f,
                size.width * 0.80f, size.height * 0.58f,
                size.width * 0.80f, size.height * 0.82f,
            )
        }
        drawPath(arcPath, color = color, style = Stroke(stroke, cap = StrokeCap.Round))
    }
}
