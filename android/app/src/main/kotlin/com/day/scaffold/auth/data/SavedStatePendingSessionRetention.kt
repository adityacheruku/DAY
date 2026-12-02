package com.day.scaffold.auth.data

import androidx.lifecycle.SavedStateHandle
import com.day.scaffold.auth.domain.PendingSessionRetention
import com.day.scaffold.auth.domain.StoredAuthSession

/** Keep an unsaved token in memory only; process death requires recovery again. */
class SavedStatePendingSessionRetention(
    private val savedStateHandle: SavedStateHandle,
) : PendingSessionRetention {
    private var session: StoredAuthSession? = null
    private var oneTime = false

    init {
        // Remove credentials saved by older versions; never put secrets in instance state.
        listOf("day_pending_base_url", "day_pending_session_token", "day_pending_account_id", "day_pending_session_id", "day_pending_one_time")
            .forEach { savedStateHandle.remove<Any>(it) }
    }

    override fun savePending(session: StoredAuthSession?, oneTimeCredentialConsumed: Boolean) {
        this.session = session?.takeIf { it.baseUrl.isNotBlank() && it.sessionToken.isNotBlank() }
        oneTime = this.session != null && oneTimeCredentialConsumed
    }

    override fun readPending(): Pair<StoredAuthSession?, Boolean> = session to oneTime

    override fun clear() {
        session = null
        oneTime = false
    }
}
