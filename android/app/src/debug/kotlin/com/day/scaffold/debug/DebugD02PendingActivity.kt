package com.day.scaffold.debug

import android.graphics.Color
import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.SystemBarStyle
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.lightColorScheme

/**
 * Debug-only entrypoint rendering the D02-pending meetup details screen.
 * Excluded from release builds via the `debug` source set.
 */
class DebugD02PendingActivity : ComponentActivity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        enableEdgeToEdge(
            statusBarStyle = SystemBarStyle.light(Color.TRANSPARENT, Color.TRANSPARENT),
            navigationBarStyle = SystemBarStyle.light(Color.TRANSPARENT, Color.TRANSPARENT),
        )

        setContent {
            MaterialTheme(colorScheme = lightColorScheme()) {
                D02PendingScreen(
                    onBackClick = { finish() },
                    onWithdrawClick = {},
                )
            }
        }
    }
}
