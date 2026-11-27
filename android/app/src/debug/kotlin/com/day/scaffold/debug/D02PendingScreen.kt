package com.day.scaffold.debug

import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.background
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
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.statusBarsPadding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.IconButton
import androidx.compose.material3.IconButtonDefaults
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.geometry.CornerRadius
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.Path
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.graphics.StrokeJoin
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.selected
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp

// Accepted D02-pending master palette (preserved unchanged; reconciliation against earlier
// approved tokens—primary #1F4E79, background #F6F7F9, text #1B1F23, outline #6B7280—is unresolved).
internal val InkPrimary = Color(0xFF13171C)
internal val InkSecondary = Color(0xFF49454F)
internal val WithdrawRed = Color(0xFFB3261E)
internal val NavSelectedBlue = Color(0xFF1B4EB4)
internal val SurfaceWhite = Color(0xFFFFFFFF)
internal val SurfaceSubtle = Color(0xFFF6F7F9)
internal val SurfaceWarning = Color(0xFFFFF8E6)
internal val WarningAmberText = Color(0xFF7A4100)
internal val SubtleDivider = Color(0xFFE6E6E6)
internal val BorderSubtle = Color(0xFFD0D4DA)

/**
 * Debug-only D02-pending meetup detail screen following the finalized 360x800 layout.
 */
@Composable
fun D02PendingScreen(
    onBackClick: () -> Unit,
    onWithdrawClick: () -> Unit,
    modifier: Modifier = Modifier,
) {
    Scaffold(
        modifier = modifier.fillMaxSize(),
        containerColor = SurfaceWhite,
        topBar = {
            D02TopBar(
                title = "Meetup",
                showBack = true,
                onBackClick = onBackClick,
            )
        },
        bottomBar = {
            D02BottomBar(
                selectedTab = DayTab.Discover,
                onTabSelected = {},
            )
        },
    ) { innerPadding ->
        Column(
            modifier = Modifier
                .fillMaxSize()
                .padding(innerPadding)
                .background(SurfaceWhite),
        ) {
            Column(
                modifier = Modifier
                    .weight(1f)
                    .fillMaxWidth()
                    .verticalScroll(rememberScrollState())
                    .padding(horizontal = 16.dp),
            ) {
                MeetupHeaderDetails(
                    meetup = defaultD02JourneyFixtures().first(),
                )

                Row(
                    verticalAlignment = Alignment.CenterVertically,
                    modifier = Modifier.fillMaxWidth(),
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

                Spacer(modifier = Modifier.height(24.dp))
            }

            OutlinedButton(
                onClick = onWithdrawClick,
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
    }
}

@Composable
internal fun MeetupHeaderDetails(meetup: MeetupFixture) {
    Spacer(modifier = Modifier.height(20.dp))

    Text(
        text = meetup.title,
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

    Spacer(modifier = Modifier.height(24.dp))

    Text(
        text = meetup.venue,
        style = TextStyle(
            fontFamily = FontFamily.SansSerif,
            fontWeight = FontWeight.Normal,
            fontSize = 16.sp,
            lineHeight = 22.sp,
            color = InkPrimary,
        ),
    )

    Spacer(modifier = Modifier.height(4.dp))

    Text(
        text = meetup.dateTimeLabel,
        style = TextStyle(
            fontFamily = FontFamily.SansSerif,
            fontWeight = FontWeight.Normal,
            fontSize = 15.sp,
            lineHeight = 20.sp,
            color = InkPrimary,
        ),
    )

    Spacer(modifier = Modifier.height(12.dp))

    Text(
        text = meetup.availabilitySummary,
        style = TextStyle(
            fontFamily = FontFamily.SansSerif,
            fontWeight = FontWeight.Normal,
            fontSize = 16.sp,
            lineHeight = 22.sp,
            color = InkPrimary,
        ),
    )

    Spacer(modifier = Modifier.height(12.dp))

    Text(
        text = "Capacity excludes the organizer.",
        style = TextStyle(
            fontFamily = FontFamily.SansSerif,
            fontWeight = FontWeight.Normal,
            fontSize = 14.sp,
            lineHeight = 20.sp,
            color = InkSecondary,
        ),
    )

    Spacer(modifier = Modifier.height(24.dp))

    Text(
        text = "Organizer",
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
        text = meetup.organizerSummary,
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

@Composable
internal fun D02TopBar(
    title: String,
    showBack: Boolean,
    onBackClick: () -> Unit,
    showReviewerAction: Boolean = false,
    onReviewerClick: (() -> Unit)? = null,
) {
    Row(
        modifier = Modifier
            .fillMaxWidth()
            .background(SurfaceWhite)
            .statusBarsPadding()
            .defaultMinSize(minHeight = 56.dp)
            .padding(
                start = if (showBack) 4.dp else 16.dp,
                end = 16.dp,
                top = 4.dp,
                bottom = 4.dp,
            ),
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
                    contentColor = InkPrimary,
                ),
            ) {
                BackArrowIcon(
                    color = InkPrimary,
                    modifier = Modifier.size(24.dp),
                )
            }

            Spacer(modifier = Modifier.width(8.dp))
        }

        Text(
            text = title,
            modifier = Modifier
                .weight(1f)
                .semantics { if (!showBack) heading() },
            style = TextStyle(
                fontFamily = FontFamily.SansSerif,
                fontWeight = FontWeight.Normal,
                fontSize = 18.sp,
                lineHeight = 24.sp,
                color = InkPrimary,
                shadow = null,
            ),
        )

        if (showReviewerAction && onReviewerClick != null) {
            TextButton(
                onClick = onReviewerClick,
                modifier = Modifier
                    .defaultMinSize(minHeight = 48.dp)
                    .semantics { contentDescription = "Open reviewer panel" },
            ) {
                Text(
                    text = "Reviewer",
                    style = TextStyle(
                        fontFamily = FontFamily.SansSerif,
                        fontWeight = FontWeight.SemiBold,
                        fontSize = 14.sp,
                        lineHeight = 18.sp,
                        color = NavSelectedBlue,
                    ),
                )
            }
        }
    }
}

@Composable
internal fun D02BottomBar(
    selectedTab: DayTab,
    onTabSelected: (DayTab) -> Unit,
) {
    Column(
        modifier = Modifier
            .fillMaxWidth()
            .background(SurfaceWhite)
            .navigationBarsPadding(),
    ) {
        HorizontalDivider(thickness = 1.dp, color = SubtleDivider)
        Row(
            modifier = Modifier
                .fillMaxWidth()
                .padding(horizontal = 8.dp, vertical = 8.dp),
            horizontalArrangement = Arrangement.SpaceEvenly,
            verticalAlignment = Alignment.CenterVertically,
        ) {
            BottomNavItem(
                label = DayTab.Discover.label,
                selected = selectedTab == DayTab.Discover,
                modifier = Modifier.weight(1f),
                onClick = { onTabSelected(DayTab.Discover) },
                icon = { color -> DiscoverIcon(color = color, modifier = Modifier.size(24.dp)) },
            )
            BottomNavItem(
                label = DayTab.MyActivity.label,
                selected = selectedTab == DayTab.MyActivity,
                modifier = Modifier.weight(1f),
                onClick = { onTabSelected(DayTab.MyActivity) },
                icon = { color -> ActivityIcon(color = color, modifier = Modifier.size(24.dp)) },
            )
            BottomNavItem(
                label = DayTab.Profile.label,
                selected = selectedTab == DayTab.Profile,
                modifier = Modifier.weight(1f),
                onClick = { onTabSelected(DayTab.Profile) },
                icon = { color -> ProfileIcon(color = color, modifier = Modifier.size(24.dp)) },
            )
        }
    }
}

@Composable
private fun BottomNavItem(
    label: String,
    selected: Boolean,
    onClick: () -> Unit,
    modifier: Modifier = Modifier,
    icon: @Composable (Color) -> Unit,
) {
    val itemColor = if (selected) NavSelectedBlue else InkPrimary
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
            style = TextStyle(
                fontFamily = FontFamily.SansSerif,
                fontWeight = if (selected) FontWeight.SemiBold else FontWeight.Normal,
                fontSize = 12.sp,
                lineHeight = 16.sp,
                color = itemColor,
                textAlign = TextAlign.Center,
            ),
        )
    }
}

@Composable
internal fun BackArrowIcon(color: Color, modifier: Modifier = Modifier) {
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
        drawPath(
            path = path,
            color = color,
            style = Stroke(width = stroke, cap = StrokeCap.Round, join = StrokeJoin.Round),
        )
    }
}

@Composable
internal fun ClockIcon(color: Color, modifier: Modifier = Modifier) {
    Canvas(modifier = modifier) {
        val stroke = 1.8.dp.toPx()
        val radius = size.minDimension * 0.42f
        val center = Offset(size.width / 2f, size.height / 2f)
        drawCircle(
            color = color,
            radius = radius,
            center = center,
            style = Stroke(width = stroke),
        )
        drawLine(
            color = color,
            start = center,
            end = Offset(center.x, center.y - radius * 0.55f),
            strokeWidth = stroke,
            cap = StrokeCap.Round,
        )
        drawLine(
            color = color,
            start = center,
            end = Offset(center.x + radius * 0.42f, center.y + radius * 0.25f),
            strokeWidth = stroke,
            cap = StrokeCap.Round,
        )
    }
}

@Composable
internal fun OpenCircleIcon(color: Color, modifier: Modifier = Modifier) {
    Canvas(modifier = modifier) {
        val stroke = 1.8.dp.toPx()
        val radius = size.minDimension * 0.42f
        val center = Offset(size.width / 2f, size.height / 2f)
        drawCircle(
            color = color,
            radius = radius,
            center = center,
            style = Stroke(width = stroke),
        )
        drawLine(
            color = color,
            start = Offset(center.x - radius * 0.45f, center.y),
            end = Offset(center.x + radius * 0.45f, center.y),
            strokeWidth = stroke,
            cap = StrokeCap.Round,
        )
        drawLine(
            color = color,
            start = Offset(center.x, center.y - radius * 0.45f),
            end = Offset(center.x, center.y + radius * 0.45f),
            strokeWidth = stroke,
            cap = StrokeCap.Round,
        )
    }
}

@Composable
internal fun CheckCircleIcon(color: Color, modifier: Modifier = Modifier) {
    Canvas(modifier = modifier) {
        val stroke = 1.8.dp.toPx()
        val radius = size.minDimension * 0.42f
        val center = Offset(size.width / 2f, size.height / 2f)
        drawCircle(
            color = color,
            radius = radius,
            center = center,
            style = Stroke(width = stroke),
        )
        val path = Path().apply {
            moveTo(center.x - radius * 0.45f, center.y + radius * 0.05f)
            lineTo(center.x - radius * 0.12f, center.y + radius * 0.38f)
            lineTo(center.x + radius * 0.48f, center.y - radius * 0.30f)
        }
        drawPath(
            path = path,
            color = color,
            style = Stroke(width = stroke, cap = StrokeCap.Round, join = StrokeJoin.Round),
        )
    }
}

@Composable
internal fun AlertCircleIcon(color: Color, modifier: Modifier = Modifier) {
    Canvas(modifier = modifier) {
        val stroke = 1.8.dp.toPx()
        val radius = size.minDimension * 0.42f
        val center = Offset(size.width / 2f, size.height / 2f)
        drawCircle(
            color = color,
            radius = radius,
            center = center,
            style = Stroke(width = stroke),
        )
        drawLine(
            color = color,
            start = Offset(center.x, center.y - radius * 0.42f),
            end = Offset(center.x, center.y + radius * 0.12f),
            strokeWidth = stroke,
            cap = StrokeCap.Round,
        )
        drawCircle(
            color = color,
            radius = stroke * 0.7f,
            center = Offset(center.x, center.y + radius * 0.45f),
        )
    }
}

@Composable
internal fun DiscoverIcon(color: Color, modifier: Modifier = Modifier) {
    Canvas(modifier = modifier) {
        val stroke = 2.dp.toPx()
        val radius = size.minDimension * 0.28f
        val circleCenter = Offset(size.width * 0.43f, size.height * 0.43f)
        drawCircle(
            color = color,
            radius = radius,
            center = circleCenter,
            style = Stroke(width = stroke),
        )
        drawLine(
            color = color,
            start = Offset(circleCenter.x + radius * 0.70f, circleCenter.y + radius * 0.70f),
            end = Offset(size.width * 0.84f, size.height * 0.84f),
            strokeWidth = stroke,
            cap = StrokeCap.Round,
        )
    }
}

@Composable
internal fun ActivityIcon(color: Color, modifier: Modifier = Modifier) {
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
        drawLine(
            color = color,
            start = Offset(left + rectW * 0.28f, top - size.height * 0.08f),
            end = Offset(left + rectW * 0.28f, top + size.height * 0.06f),
            strokeWidth = stroke,
            cap = StrokeCap.Round,
        )
        drawLine(
            color = color,
            start = Offset(left + rectW * 0.72f, top - size.height * 0.08f),
            end = Offset(left + rectW * 0.72f, top + size.height * 0.06f),
            strokeWidth = stroke,
            cap = StrokeCap.Round,
        )
    }
}

@Composable
internal fun ProfileIcon(color: Color, modifier: Modifier = Modifier) {
    Canvas(modifier = modifier) {
        val stroke = 1.8.dp.toPx()
        val headRadius = size.minDimension * 0.17f
        val headCenter = Offset(size.width * 0.5f, size.height * 0.33f)
        drawCircle(
            color = color,
            radius = headRadius,
            center = headCenter,
            style = Stroke(width = stroke),
        )
        val arcPath = Path().apply {
            moveTo(size.width * 0.20f, size.height * 0.82f)
            cubicTo(
                size.width * 0.20f,
                size.height * 0.58f,
                size.width * 0.80f,
                size.height * 0.58f,
                size.width * 0.80f,
                size.height * 0.82f,
            )
        }
        drawPath(
            path = arcPath,
            color = color,
            style = Stroke(width = stroke, cap = StrokeCap.Round),
        )
    }
}
