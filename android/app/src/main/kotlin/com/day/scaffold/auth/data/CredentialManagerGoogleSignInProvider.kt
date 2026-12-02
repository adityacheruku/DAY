package com.day.scaffold.auth.data

import android.app.Activity
import androidx.credentials.CredentialManager
import androidx.credentials.GetCredentialRequest
import androidx.credentials.exceptions.GetCredentialCancellationException
import androidx.credentials.exceptions.GetCredentialException
import androidx.credentials.exceptions.NoCredentialException
import com.day.scaffold.auth.domain.GoogleSignInProvider
import com.day.scaffold.auth.domain.GoogleSignInResult
import com.google.android.libraries.identity.googleid.GetSignInWithGoogleOption
import com.google.android.libraries.identity.googleid.GoogleIdTokenCredential
import com.google.android.libraries.identity.googleid.GoogleIdTokenParsingException

/**
 * Maintained Android Credential Manager integration for Sign in with Google.
 * Fails closed (`Unavailable`) unless an explicit OAuth server Web Client ID is configured.
 * Binds requests to the server-issued single-use `nonce`; handles cancellation and provider
 * errors without logging ID tokens or PII.
 */
class CredentialManagerGoogleSignInProvider(
    private val activityProvider: () -> Activity?,
    private val serverClientId: String?,
) : GoogleSignInProvider {

    override suspend fun acquireIdToken(nonce: String): GoogleSignInResult {
        val clientId = serverClientId?.trim().orEmpty()
        if (clientId.isEmpty()) {
            return GoogleSignInResult.Unavailable(
                "Google Sign-In is not configured for this build. Use recovery codes instead.",
            )
        }
        if (nonce.isBlank()) {
            return GoogleSignInResult.Failed("Missing server authentication nonce.")
        }
        val activity = activityProvider()
            ?: return GoogleSignInResult.Failed("Unable to launch Google Sign-In without an active screen.")

        val option = GetSignInWithGoogleOption.Builder(clientId)
            .setNonce(nonce)
            .build()
        val request = GetCredentialRequest.Builder()
            .addCredentialOption(option)
            .build()

        return try {
            val manager = CredentialManager.create(activity)
            val result = manager.getCredential(activity, request)
            val data = result.credential.data
            val googleCred = GoogleIdTokenCredential.createFrom(data)
            val idToken = googleCred.idToken.trim()
            if (idToken.isEmpty()) {
                GoogleSignInResult.Failed("Google Sign-In did not return a valid token.")
            } else {
                GoogleSignInResult.Token(idToken)
            }
        } catch (_: GetCredentialCancellationException) {
            GoogleSignInResult.Cancelled
        } catch (_: NoCredentialException) {
            GoogleSignInResult.Failed("No eligible Google account is available on this device.")
        } catch (_: GoogleIdTokenParsingException) {
            GoogleSignInResult.Failed("Received an invalid Google identity credential.")
        } catch (_: GetCredentialException) {
            GoogleSignInResult.Failed("Google Sign-In could not be completed. Try again.")
        }
    }
}
