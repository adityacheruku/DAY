package com.day.scaffold.auth.data

import android.content.Context
import android.content.SharedPreferences
import androidx.security.crypto.EncryptedSharedPreferences
import androidx.security.crypto.MasterKey
import com.day.scaffold.auth.domain.SessionReadResult
import com.day.scaffold.auth.domain.SessionStore
import com.day.scaffold.auth.domain.StoredAuthSession

/**
 * Jetpack EncryptedSharedPreferences-backed session store.
 * Persists only server baseUrl, opaque bearer token, accountId, and sessionId;
 * never stores DOB, phone numbers, OTPs, or recovery codes, and never clears
 * another account's unresolved-withdrawal guards. Fails closed cleanly without throwing
 * if encrypted preferences fail to initialize, read, or write.
 */
class EncryptedSessionStore internal constructor(
    private val prefsProvider: () -> SharedPreferences?,
    private val initErrorProvider: () -> String? = { null },
    private val fallbackBaseUrl: String? = null,
) : SessionStore {

    internal constructor(
        prefs: SharedPreferences,
        fallbackBaseUrl: String? = null,
    ) : this(prefsProvider = { prefs }, fallbackBaseUrl = fallbackBaseUrl)

    private constructor(
        holder: LazyPrefsHolder,
        fallbackBaseUrl: String?,
    ) : this(
        prefsProvider = holder::prefs,
        initErrorProvider = holder::error,
        fallbackBaseUrl = fallbackBaseUrl,
    )

    constructor(
        context: Context,
        prefsName: String = DEFAULT_PREFS_NAME,
        fallbackBaseUrl: String? = null,
    ) : this(
        holder = LazyPrefsHolder(context.applicationContext, prefsName),
        fallbackBaseUrl = fallbackBaseUrl,
    )

    @Synchronized
    override fun readSession(): SessionReadResult {
        val prefs = prefsProvider()
        if (prefs == null) {
            return SessionReadResult.Failed(
                initErrorProvider() ?: "Encrypted session storage is unavailable on this device."
            )
        }
        return try {
            val baseUrl = prefs.getString(KEY_BASE_URL, null) ?: fallbackBaseUrl ?: return SessionReadResult.Loaded(null)
            if (baseUrl.isBlank()) return SessionReadResult.Loaded(null)
            val token = prefs.getString(KEY_SESSION_TOKEN, null).orEmpty()
            SessionReadResult.Loaded(
                StoredAuthSession(
                    baseUrl = baseUrl,
                    sessionToken = token,
                    accountId = prefs.getString(KEY_ACCOUNT_ID, null),
                    sessionId = prefs.getString(KEY_SESSION_ID, null),
                )
            )
        } catch (_: Exception) {
            SessionReadResult.Failed("Could not read encrypted session storage.")
        }
    }

    @Synchronized
    override fun currentSession(): StoredAuthSession? =
        (readSession() as? SessionReadResult.Loaded)?.session

    @Synchronized
    override fun saveSession(session: StoredAuthSession): Boolean =
        try {
            if (session.baseUrl.isBlank()) {
                false
            } else {
                val prefs = prefsProvider() ?: return false
                val existingAccount = prefs.getString(KEY_ACCOUNT_ID, null)
                val targetAccount = session.accountId ?: if (existingAccount != null && session.sessionToken.isBlank()) existingAccount else session.accountId
                prefs.edit()
                    .putString(KEY_BASE_URL, session.baseUrl)
                    .putString(KEY_SESSION_TOKEN, session.sessionToken)
                    .putString(KEY_ACCOUNT_ID, targetAccount)
                    .putString(KEY_SESSION_ID, session.sessionId)
                    .commit()
            }
        } catch (_: Exception) {
            false
        }

    @Synchronized
    override fun clearAuthCredentials(): Boolean =
        try {
            val prefs = prefsProvider() ?: return false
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
    fun clearAll(): Boolean =
        try {
            prefsProvider()?.edit()?.clear()?.commit() ?: false
        } catch (_: Exception) {
            false
        }

    private class LazyPrefsHolder(context: Context, prefsName: String) {
        private var resolved = false
        private var cached: SharedPreferences? = null
        private var initError: String? = null
        private val appContext = context.applicationContext
        private val name = prefsName

        @Synchronized
        private fun ensureInit() {
            if (resolved) return
            resolved = true
            try {
                cached = createEncryptedPrefs(appContext, name)
            } catch (_: Throwable) {
                cached = null
                initError = "Encrypted session storage could not be initialized on this device."
            }
        }

        fun prefs(): SharedPreferences? {
            ensureInit()
            return cached
        }

        fun error(): String? {
            ensureInit()
            return initError
        }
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

    override fun readSession(): SessionReadResult = SessionReadResult.Loaded(session)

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
