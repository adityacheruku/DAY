package com.day.scaffold

import android.graphics.Color
import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.SystemBarStyle
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import com.day.scaffold.meetup.domain.AccessGateReason
import com.day.scaffold.meetup.domain.MeetupFailure
import com.day.scaffold.meetup.ui.AccessBlockedScreen
import com.day.scaffold.meetup.ui.DaySliceTheme

/**
 * Release/default launcher fails closed until live mobile verification and 18+
 * session onboarding are configured; never ships dev bypasses or test tokens.
 */
class MainActivity : ComponentActivity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        enableEdgeToEdge(
            statusBarStyle = SystemBarStyle.light(Color.TRANSPARENT, Color.TRANSPARENT),
            navigationBarStyle = SystemBarStyle.light(Color.TRANSPARENT, Color.TRANSPARENT),
        )

        setContent {
            DaySliceTheme {
                AccessBlockedScreen(
                    blocked = MeetupFailure.AuthBlocked(
                        reason = AccessGateReason.UNCONFIGURED_AUTH,
                        message = "Sign in with mobile verification and 18+ confirmation to continue. Live authentication is not yet configured.",
                        retrySupported = false,
                        appealSupported = false,
                    ),
                )
            }
        }
    }
}
