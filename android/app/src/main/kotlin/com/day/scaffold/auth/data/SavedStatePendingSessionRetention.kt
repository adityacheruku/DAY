package com.day.scaffold.auth.data

import androidx.lifecycle.SavedStateHandle
import com.day.scaffold.auth.domain.PendingSessionRetention
import com.day.scaffold.auth.domain.StoredAuthSession

/**
 * Saves an unsaved newly issued session across Android OS process death (`SavedStateHandle` Bundle)
 * when Keystore / EncryptedSharedPreferences temporarily fails to persist it. Never claims durability
 * across user `force-stop` or permanent storage loss.
 */
class SavedStatePendingSessionRetention(
    private val savedStateHandle: SavedStateHandle,
) : PendingSessionRetention {

    override fun savePending(session: StoredAuthSession?, oneTimeCredentialConsumed: Boolean) {
        if (session == null || session.baseUrl.isBlank() || session.sessionToken.isBlank()) {
            clear()
            return
        }
        savedStateHandle[KEY_BASE_URL] = session.baseUrl
        savedStateHandle[KEY_TOKEN] = session.sessionToken
        savedStateHandle[KEY_ACCOUNT_ID] = session.accountId
        savedStateHandle[KEY_SESSION_ID] = session.sessionId
        savedStateHandle[KEY_ONE_TIME] = oneTimeCredentialConsumed
    }

    override fun readPending(): Pair<StoredAuthSession?, Boolean> {
        val baseUrl = savedStateHandle.get<String>(KEY_BASE_URL)
        val token = savedStateHandle.get<String>(KEY_TOKEN)
        if (baseUrl.isNullOrBlank() || token.isNullOrBlank()) {
            return null to false
        }
        val oneTime = savedStateHandle.get<Boolean>(KEY_ONE_TIME) ?: false
        return StoredAuthSession(
            baseUrl = baseUrl,
            sessionToken = token,
            accountId = savedStateHandle.get<String>(KEY_ACCOUNT_ID),
            sessionId = savedStateHandle.get<String>(KEY_SESSION_ID),
        ) to oneTime
    }

    override fun clear() {
        savedStateHandle.remove<String>(KEY_BASE_URL)
        savedStateHandle.remove<String>(KEY_TOKEN)
        savedStateHandle.remove<String>(KEY_ACCOUNT_ID)
        savedStateHandle.remove<String>(KEY_SESSION_ID)
        savedStateHandle.remove<Boolean>(KEY_ONE_TIME)
    }

    companion object {
        private const val KEY_BASE_URL = "day_pending_base_url"
        private const val KEY_TOKEN = "day_pending_session_token"
        private const val KEY_ACCOUNT_ID = "day_pending_account_id"
        private const val KEY_SESSION_ID = "day_pending_session_id"
        private const val KEY_ONE_TIME = "day_pending_one_time"
    }
}
