package com.day.scaffold.meetup.data

import android.content.Context
import android.content.SharedPreferences
import com.day.scaffold.meetup.domain.UnresolvedWithdrawalStore

/**
 * SharedPreferences-backed durable store preserving unresolved withdrawal
 * operation keys across Activity recreation and process restart.
 */
class SharedPrefsUnresolvedWithdrawalStore internal constructor(
    private val prefs: SharedPreferences,
) : UnresolvedWithdrawalStore {

    constructor(context: Context, prefsName: String = DEFAULT_PREFS_NAME) : this(
        context.applicationContext.getSharedPreferences(prefsName, Context.MODE_PRIVATE)
    )

    @Synchronized
    override fun unresolvedKeys(): Set<String> =
        prefs.getStringSet(KEY_UNRESOLVED, emptySet())?.toSet() ?: emptySet()

    @Synchronized
    override fun markUnresolved(key: String) {
        val updated = unresolvedKeys().toMutableSet().apply { add(key) }
        check(prefs.edit().putStringSet(KEY_UNRESOLVED, updated).commit()) {
            "Could not save withdrawal safety state."
        }
    }

    @Synchronized
    override fun clear(key: String) {
        val current = unresolvedKeys()
        if (key !in current) return
        val updated = current.toMutableSet().apply { remove(key) }
        prefs.edit().putStringSet(KEY_UNRESOLVED, updated).commit()
    }

    @Synchronized
    fun clearAll() {
        prefs.edit().clear().commit()
    }

    companion object {
        const val DEFAULT_PREFS_NAME = "day_connected_slice_unresolved"
        private const val KEY_UNRESOLVED = "unresolved_withdrawals"
    }
}
