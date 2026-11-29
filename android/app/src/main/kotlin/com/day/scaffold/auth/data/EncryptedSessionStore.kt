package com.day.scaffold.auth.data

import android.content.Context
import android.content.SharedPreferences
import androidx.security.crypto.EncryptedSharedPreferences
import androidx.security.crypto.MasterKey
import com.day.scaffold.auth.domain.SessionStore
import com.day.scaffold.auth.domain.StoredAuthSession

/**
 * Jetpack EncryptedSharedPreferences-backed session store.
 * Persists only server baseUrl, opaque bearer token, accountId, and sessionId;
 * never stores DOB, phone numbers, OTPs, or recovery codes, and never clears
 * another account's unresolved-withdrawal guards.
 */
class EncryptedSessionStore internal constructor(
    private val prefs: SharedPreferences,
    private val fallbackBaseUrl: String? = null,
) : SessionStore {

    constructor(
        context: Context,
        prefsName: String = DEFAULT_PREFS_NAME,
        fallbackBaseUrl: String? = null,
    ) : this(createEncryptedPrefs(context.applicationContext, prefsName), fallbackBaseUrl)

    @Synchronized
    override fun currentSession(): StoredAuthSession? {
        val baseUrl = prefs.getString(KEY_BASE_URL, null) ?: fallbackBaseUrl ?: return null
        val token = prefs.getString(KEY_SESSION_TOKEN, null).orEmpty()
        if (baseUrl.isBlank()) return null
        return StoredAuthSession(
            baseUrl = baseUrl,
            sessionToken = token,
            accountId = prefs.getString(KEY_ACCOUNT_ID, null),
            sessionId = prefs.getString(KEY_SESSION_ID, null),
        )
    }

    @Synchronized
    override fun saveSession(session: StoredAuthSession): Boolean =
        try {
            prefs.edit()
                .putString(KEY_BASE_URL, session.baseUrl)
                .putString(KEY_SESSION_TOKEN, session.sessionToken)
                .putString(KEY_ACCOUNT_ID, session.accountId)
                .putString(KEY_SESSION_ID, session.sessionId)
                .commit()
        } catch (_: Exception) {
            false
        }

    @Synchronized
    override fun clearAuthCredentials(): Boolean =
        try {
            val baseUrl = prefs.getString(KEY_BASE_URL, null) ?: fallbackBaseUrl
            val editor = prefs.edit()
                .remove(KEY_SESSION_TOKEN)
                .remove(KEY_ACCOUNT_ID)
                .remove(KEY_SESSION_ID)
            if (!baseUrl.isNullOrBlank()) {
                editor.putString(KEY_BASE_URL, baseUrl)
            }
            editor.commit()
        } catch (_: Exception) {
            false
        }

    @Synchronized
    fun clearAll() {
        prefs.edit().clear().commit()
    }

    companion object {
        const val DEFAULT_PREFS_NAME = "day_encrypted_auth_session"
        private const val KEY_BASE_URL = "base_url"
        private const val KEY_SESSION_TOKEN = "session_token"
        private const val KEY_ACCOUNT_ID = "account_id"
        private const val KEY_SESSION_ID = "session_id"

        private fun createEncryptedPrefs(context: Context, prefsName: String): SharedPreferences {
            val masterKey = MasterKey.Builder(context)
                .setKeyScheme(MasterKey.KeyScheme.AES256_GCM)
                .build()
            return EncryptedSharedPreferences.create(
                context,
                prefsName,
                masterKey,
                EncryptedSharedPreferences.PrefKeyEncryptionScheme.AES256_SIV,
                EncryptedSharedPreferences.PrefValueEncryptionScheme.AES256_GCM,
            )
        }
    }
}

class InMemorySessionStore(initialSession: StoredAuthSession? = null) : SessionStore {
    @Volatile
    private var session: StoredAuthSession? = initialSession

    override fun currentSession(): StoredAuthSession? = session

    override fun saveSession(session: StoredAuthSession): Boolean {
        this.session = session
        return true
    }

    override fun clearAuthCredentials(): Boolean {
        val current = session ?: return true
        session = current.copy(sessionToken = "", accountId = null, sessionId = null)
        return true
    }
}
