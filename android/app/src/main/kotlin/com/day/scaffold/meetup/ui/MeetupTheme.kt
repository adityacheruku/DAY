package com.day.scaffold.meetup.ui

import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.lightColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.sp

/**
 * Accepted minimalist light-theme master palette & Roboto (FontFamily.SansSerif) typography.
 */
internal object DayPalette {
    val InkPrimary = Color(0xFF13171C)
    val InkSecondary = Color(0xFF49454F)
    val WithdrawRed = Color(0xFFB3261E)
    val NavSelectedBlue = Color(0xFF1B4EB4)
    val SurfaceWhite = Color(0xFFFFFFFF)
    val SurfaceSubtle = Color(0xFFF6F7F9)
    val SurfaceWarning = Color(0xFFFFF8E6)
    val WarningAmberText = Color(0xFF7A4100)
    val SubtleDivider = Color(0xFFE6E6E6)
    val BorderSubtle = Color(0xFFD0D4DA)
}

internal object DayTypography {
    val ScreenTitle = TextStyle(
        fontFamily = FontFamily.SansSerif,
        fontWeight = FontWeight.SemiBold,
        fontSize = 32.sp,
        lineHeight = 38.sp,
        color = DayPalette.InkPrimary,
    )
    val TopBarTitle = TextStyle(
        fontFamily = FontFamily.SansSerif,
        fontWeight = FontWeight.Normal,
        fontSize = 18.sp,
        lineHeight = 24.sp,
        color = DayPalette.InkPrimary,
    )
    val CardTitle = TextStyle(
        fontFamily = FontFamily.SansSerif,
        fontWeight = FontWeight.SemiBold,
        fontSize = 20.sp,
        lineHeight = 26.sp,
        color = DayPalette.InkPrimary,
    )
    val Body = TextStyle(
        fontFamily = FontFamily.SansSerif,
        fontWeight = FontWeight.Normal,
        fontSize = 16.sp,
        lineHeight = 22.sp,
        color = DayPalette.InkPrimary,
    )
    val BodyMedium = TextStyle(
        fontFamily = FontFamily.SansSerif,
        fontWeight = FontWeight.Normal,
        fontSize = 15.sp,
        lineHeight = 20.sp,
        color = DayPalette.InkPrimary,
    )
    val Secondary = TextStyle(
        fontFamily = FontFamily.SansSerif,
        fontWeight = FontWeight.Normal,
        fontSize = 14.sp,
        lineHeight = 20.sp,
        color = DayPalette.InkSecondary,
    )
    val LabelSemiBold = TextStyle(
        fontFamily = FontFamily.SansSerif,
        fontWeight = FontWeight.SemiBold,
        fontSize = 16.sp,
        lineHeight = 22.sp,
    )
}

private val DayLightColorScheme = lightColorScheme(
    primary = DayPalette.InkPrimary,
    onPrimary = DayPalette.SurfaceWhite,
    background = DayPalette.SurfaceWhite,
    onBackground = DayPalette.InkPrimary,
    surface = DayPalette.SurfaceWhite,
    onSurface = DayPalette.InkPrimary,
    error = DayPalette.WithdrawRed,
    onError = DayPalette.SurfaceWhite,
)

@Composable
fun DaySliceTheme(content: @Composable () -> Unit) {
    MaterialTheme(
        colorScheme = DayLightColorScheme,
        content = content,
    )
}
