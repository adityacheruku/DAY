package com.day.scaffold.auth.ui

import androidx.activity.compose.BackHandler
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ColumnScope
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.defaultMinSize
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.statusBarsPadding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.Checkbox
import androidx.compose.material3.CheckboxDefaults
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.DatePicker
import androidx.compose.material3.DatePickerDialog
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.rememberDatePickerState
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalClipboardManager
import androidx.compose.ui.semantics.LiveRegionMode
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.liveRegion
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.AnnotatedString
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.unit.dp
import com.day.scaffold.auth.domain.AuthStage
import com.day.scaffold.auth.domain.BackupMethod
import com.day.scaffold.meetup.ui.DayPalette
import com.day.scaffold.meetup.ui.DayTypography
import java.time.Instant
import java.time.LocalDate
import java.time.ZoneOffset

@Composable
fun AuthScreenHost(
    state: AuthUiState,
    controller: AuthController,
    devOtpHelperButton: (@Composable () -> Unit)? = null,
    modifier: Modifier = Modifier,
) {
    Column(modifier = modifier.fillMaxSize()) {
        if (state.hasPendingSessionSave) {
            Column(
                modifier = Modifier
                    .fillMaxWidth()
                    .background(DayPalette.SurfaceWhite)
                    .statusBarsPadding()
                    .padding(horizontal = 24.dp, vertical = 12.dp),
            ) {
                AuthBanner(
                    text = state.errorMessage
                        ?: "Session updated on server, but local encrypted storage could not save it.",
                    isError = true,
                )
                Spacer(modifier = Modifier.height(8.dp))
                PrimaryAuthButton(
                    text = "Retry saving session",
                    onClick = controller::retrySavePendingSession,
                    isBusy = state.isBusy,
                )
                Spacer(modifier = Modifier.height(6.dp))
                SecondaryAuthButton(
                    text = "Discard unsaved session",
                    onClick = controller::discardPendingSession,
                    enabled = !state.isBusy,
                )
            }
        }
        Box(modifier = Modifier.weight(1f).fillMaxWidth()) {
            when (state.stage) {
                AuthStage.CHECKING_SESSION -> LoadingAuthScreen()
                AuthStage.UNCONFIGURED -> UnconfiguredAuthScreen(
                    message = state.errorMessage ?: "Authentication is not configured for this build.",
                )
                AuthStage.WELCOME -> WelcomeAuthScreen(
                    state = state,
                    onGoogleSignIn = controller::signInWithGoogle,
                    onCreateAccount = controller::startCreateAccount,
                    onSignIn = controller::startSignIn,
                    onRecoverAccount = controller::startAccountRecovery,
                )
                AuthStage.PROFILE -> {
                    BackHandler(onBack = controller::skipProfile)
                    DOBDeclarationScreen(
                        state = state,
                        onDisplayNameChange = controller::updateDisplayName,
                        onDobChange = controller::updateDobInput,
                        onDeclarationChange = controller::updateAdultDeclaration,
                        onContinue = controller::submitProfile,
                        onBack = controller::skipProfile,
                        backLabel = "Skip for now",
                    )
                }
                AuthStage.DOB_DECLARATION -> DOBDeclarationScreen(
                    state = state,
                    onDisplayNameChange = controller::updateDisplayName,
                    onDobChange = controller::updateDobInput,
                    onDeclarationChange = controller::updateAdultDeclaration,
                    onContinue = controller::submitDobAndDeclaration,
                    onBack = controller::goToWelcome,
                )
                AuthStage.PHONE_ENTRY -> PhoneEntryScreen(
                    title = "Verify mobile number",
                    subtitle = "Every Day account requires a verified mobile number. SMS alone cannot replace backup verification on new devices.",
                    state = state,
                    onCountryCodeChange = controller::updateCountryCode,
                    onPhoneChange = controller::updatePhoneNumber,
                    onSubmit = controller::submitOnboardingPhone,
                    onBack = controller::goToWelcome,
                )
                AuthStage.OTP_ENTRY -> OTPEntryScreen(
                    state = state,
                    onOtpChange = controller::updateOtpCode,
                    onVerify = controller::submitOtpVerification,
                    onResend = controller::resendOtp,
                    onBack = controller::goToWelcome,
                    devOtpHelperButton = devOtpHelperButton,
                )
                AuthStage.BACKUP_SETUP -> BackupSetupScreen(
                    state = state,
                    onChooseGoogle = controller::chooseGoogleBackup,
                    onChooseRecoveryCodes = controller::chooseRecoveryCodesBackup,
                )
                AuthStage.GOOGLE_LINK -> GoogleLinkScreen(
                    state = state,
                    onLinkGoogle = controller::linkGoogleBackupNow,
                    onBackToBackupChoice = controller::backToBackupSetup,
                )
                AuthStage.RECOVERY_CODE_SETUP -> RecoveryCodeSetupScreen(
                    state = state,
                    onAcknowledgeChanged = controller::updateRecoveryCodesAcknowledged,
                    onDone = controller::acknowledgeRecoveryCodesDone,
                )
                AuthStage.SIGN_IN -> SignInScreen(
                    state = state,
                    onCountryCodeChange = controller::updateCountryCode,
                    onPhoneChange = controller::updatePhoneNumber,
                    onSubmit = controller::submitSigninPhone,
                    onRecover = controller::startAccountRecovery,
                    onBack = controller::goToWelcome,
                )
                AuthStage.NEW_DEVICE_BACKUP -> NewDeviceVerificationScreen(
                    state = state,
                    onVerifyGoogle = controller::verifyNewDeviceWithGoogle,
                    onRecoveryCodeChange = controller::updateRecoveryCodeInput,
                    onVerifyRecoveryCode = controller::verifyNewDeviceWithRecoveryCode,
                    onSignOut = controller::logout,
                )
                AuthStage.RESTRICTED_RECOVERY -> RestrictedRecoveryScreen(
                    state = state,
                    onSelectMethod = controller::selectRecoveryMethod,
                    onOldPhoneChange = controller::updateRecoveryOldPhone,
                    onRecoveryCodeChange = controller::updateRecoveryCodeInput,
                    onStartRecovery = controller::startRestrictedRecoverySession,
                    onCountryCodeChange = controller::updateCountryCode,
                    onNewPhoneChange = controller::updatePhoneNumber,
                    onRequestReplaceOtp = controller::requestPhoneReplaceOtp,
                    onOtpChange = controller::updateOtpCode,
                    onSubmitReplace = controller::submitPhoneReplace,
                    onExit = controller::goToWelcome,
                    devOtpHelperButton = devOtpHelperButton,
                )
                AuthStage.DOB_CORRECTION -> DOBCorrectionRequestScreen(
                    state = state,
                    onDobChange = controller::updateDobCorrectionInput,
                    onReasonChange = controller::updateDobCorrectionReason,
                    onSubmit = controller::submitDobCorrection,
                    onRefreshStatus = controller::refreshAccountStatus,
                    onBack = controller::returnToMeetups,
                )
                AuthStage.AGE_RESTRICTED -> AgeRestrictedScreen(
                    state = state,
                    onOpenDobCorrection = controller::openDobCorrection,
                    onOpenSessions = controller::openSessionManagement,
                    onRefresh = controller::refreshAccountStatus,
                    onSignOut = controller::logout,
                )
                AuthStage.SESSION_MANAGEMENT -> SessionManagementScreen(
                    state = state,
                    onRevokeOthers = controller::revokeOtherSessions,
                    onSignOut = controller::logout,
                    onDeleteAccount = controller::deleteAccount,
                    onBack = controller::returnToMeetups,
                )
                AuthStage.SIGNING_OUT -> SigningOutScreen(
                    state = state,
                    onRetrySignOut = controller::logout,
                    onForceLocalSignOut = controller::forceLocalSignOut,
                    onCancel = controller::cancelFailedSignOut,
                )
                AuthStage.AUTHENTICATED_MEETUPS -> Unit
            }
        }
    }
}

@Composable
private fun AuthScaffold(
    title: String,
    subtitle: String? = null,
    errorMessage: String? = null,
    infoBanner: String? = null,
    onBack: (() -> Unit)? = null,
    modifier: Modifier = Modifier,
    backLabel: String = "Back",
    content: @Composable ColumnScope.() -> Unit,
) {
    Scaffold(
        modifier = modifier.fillMaxSize(),
        containerColor = DayPalette.SurfaceWhite,
    ) { innerPadding ->
        Column(
            modifier = Modifier
                .fillMaxSize()
                .padding(innerPadding)
                .statusBarsPadding()
                .navigationBarsPadding()
                .verticalScroll(rememberScrollState())
                .padding(horizontal = 24.dp, vertical = 24.dp),
        ) {
            if (onBack != null) {
                TextButton(
                    onClick = onBack,
                    modifier = Modifier.defaultMinSize(minHeight = 48.dp),
                ) {
                    Text(
                        text = backLabel,
                        style = DayTypography.Secondary.copy(
                            color = DayPalette.NavSelectedBlue,
                            fontWeight = FontWeight.SemiBold,
                        ),
                    )
                }
                Spacer(modifier = Modifier.height(8.dp))
            }
            Text(
                text = title,
                modifier = Modifier.semantics { heading() },
                style = DayTypography.ScreenTitle,
            )
            if (!subtitle.isNullOrBlank()) {
                Spacer(modifier = Modifier.height(10.dp))
                Text(text = subtitle, style = DayTypography.Secondary)
            }
            if (!infoBanner.isNullOrBlank()) {
                Spacer(modifier = Modifier.height(16.dp))
                AuthBanner(text = infoBanner, isError = false)
            }
            if (!errorMessage.isNullOrBlank()) {
                Spacer(modifier = Modifier.height(16.dp))
                AuthBanner(text = errorMessage, isError = true)
            }
            Spacer(modifier = Modifier.height(20.dp))
            content()
        }
    }
}

@Composable
private fun AuthBanner(text: String, isError: Boolean) {
    val bg = if (isError) Color(0xFFFCECEC) else DayPalette.SurfaceWarning
    val border = if (isError) DayPalette.WithdrawRed else DayPalette.BorderSubtle
    val fg = if (isError) DayPalette.WithdrawRed else DayPalette.WarningAmberText
    Box(
        modifier = Modifier
            .fillMaxWidth()
            .background(bg, RoundedCornerShape(8.dp))
            .border(1.dp, border, RoundedCornerShape(8.dp))
            .padding(14.dp)
            .semantics { liveRegion = LiveRegionMode.Polite },
    ) {
        Text(text = text, style = DayTypography.BodyMedium.copy(color = fg))
    }
}

@Composable
private fun PrimaryAuthButton(
    text: String,
    onClick: () -> Unit,
    enabled: Boolean = true,
    isBusy: Boolean = false,
) {
    Button(
        onClick = onClick,
        enabled = enabled && !isBusy,
        modifier = Modifier
            .fillMaxWidth()
            .defaultMinSize(minHeight = 48.dp),
        shape = RoundedCornerShape(8.dp),
        colors = ButtonDefaults.buttonColors(
            containerColor = DayPalette.InkPrimary,
            contentColor = DayPalette.SurfaceWhite,
        ),
    ) {
        Text(
            text = if (isBusy) "Working..." else text,
            style = DayTypography.LabelSemiBold.copy(color = DayPalette.SurfaceWhite),
        )
    }
}

@Composable
private fun SecondaryAuthButton(
    text: String,
    onClick: () -> Unit,
    enabled: Boolean = true,
) {
    OutlinedButton(
        onClick = onClick,
        enabled = enabled,
        modifier = Modifier
            .fillMaxWidth()
            .defaultMinSize(minHeight = 48.dp),
        shape = RoundedCornerShape(8.dp),
        border = BorderStroke(1.dp, DayPalette.InkPrimary),
    ) {
        Text(
            text = text,
            style = DayTypography.LabelSemiBold.copy(color = DayPalette.InkPrimary),
        )
    }
}

@Composable
private fun LoadingAuthScreen(modifier: Modifier = Modifier) {
    Box(
        modifier = modifier
            .fillMaxSize()
            .background(DayPalette.SurfaceWhite),
        contentAlignment = Alignment.Center,
    ) {
        CircularProgressIndicator(color = DayPalette.NavSelectedBlue)
    }
}

@Composable
private fun UnconfiguredAuthScreen(message: String, modifier: Modifier = Modifier) {
    AuthScaffold(
        title = "Day",
        subtitle = message,
        modifier = modifier,
    ) {}
}

@Composable
private fun WelcomeAuthScreen(
    state: AuthUiState,
    onGoogleSignIn: () -> Unit,
    onCreateAccount: () -> Unit,
    onSignIn: () -> Unit,
    onRecoverAccount: () -> Unit,
    modifier: Modifier = Modifier,
) {
    AuthScaffold(
        title = "Day",
        subtitle = "Small-group cinema meetups for adults 18+.",
        errorMessage = state.errorMessage,
        infoBanner = state.infoBanner,
        modifier = modifier,
    ) {
        if (!state.googleSigninDisabled) {
            PrimaryAuthButton(text = "Continue with Google", onClick = onGoogleSignIn, isBusy = state.isBusy)
            return@AuthScaffold
        }
        PrimaryAuthButton(text = "Create account", onClick = onCreateAccount, isBusy = state.isBusy)
        Spacer(modifier = Modifier.height(12.dp))
        SecondaryAuthButton(text = "Sign in", onClick = onSignIn, enabled = !state.isBusy)
        Spacer(modifier = Modifier.height(12.dp))
        TextButton(
            onClick = onRecoverAccount,
            modifier = Modifier
                .fillMaxWidth()
                .defaultMinSize(minHeight = 48.dp),
        ) {
            Text(
                text = "Lost your mobile number? Recover account",
                style = DayTypography.Secondary.copy(
                    color = DayPalette.NavSelectedBlue,
                    fontWeight = FontWeight.SemiBold,
                ),
            )
        }
    }
}

/** Calendar picker; the value stays an ISO YYYY-MM-DD string. The server still decides age. */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
private fun DateOfBirthField(value: String, onChange: (String) -> Unit) {
    var open by rememberSaveable { mutableStateOf(false) }
    SecondaryAuthButton(
        text = if (value.isBlank()) "Choose date of birth" else "Date of birth: $value",
        onClick = { open = true },
    )
    if (!open) return

    fun utcMillis(date: LocalDate) = date.atStartOfDay(ZoneOffset.UTC).toInstant().toEpochMilli()
    val selected = runCatching { utcMillis(LocalDate.parse(value)) }.getOrNull()
    val picker = rememberDatePickerState(
        initialSelectedDateMillis = selected,
        initialDisplayedMonthMillis = selected ?: utcMillis(LocalDate.of(2000, 1, 1)),
        yearRange = 1900..LocalDate.now().year,
    )
    DatePickerDialog(
        onDismissRequest = { open = false },
        confirmButton = {
            TextButton(
                onClick = {
                    picker.selectedDateMillis?.let {
                        onChange(Instant.ofEpochMilli(it).atZone(ZoneOffset.UTC).toLocalDate().toString())
                    }
                    open = false
                },
            ) { Text("OK") }
        },
        dismissButton = { TextButton(onClick = { open = false }) { Text("Cancel") } },
    ) {
        DatePicker(state = picker)
    }
}

@Composable
private fun DOBDeclarationScreen(
    state: AuthUiState,
    onDisplayNameChange: (String) -> Unit,
    onDobChange: (String) -> Unit,
    onDeclarationChange: (Boolean) -> Unit,
    onContinue: () -> Unit,
    onBack: () -> Unit,
    modifier: Modifier = Modifier,
    backLabel: String = "Back",
) {
    AuthScaffold(
        title = "About you",
        subtitle = "Enter your name and date of birth to confirm you are 18 or older.",
        errorMessage = state.errorMessage,
        onBack = onBack,
        modifier = modifier,
        backLabel = backLabel,
    ) {
        OutlinedTextField(
            value = state.displayNameInput,
            onValueChange = onDisplayNameChange,
            label = { Text("Display name") },
            singleLine = true,
            modifier = Modifier.fillMaxWidth(),
        )
        Spacer(modifier = Modifier.height(14.dp))
        DateOfBirthField(value = state.dobInput, onChange = onDobChange)
        Spacer(modifier = Modifier.height(14.dp))
        Box(
            modifier = Modifier
                .fillMaxWidth()
                .background(DayPalette.SurfaceSubtle, RoundedCornerShape(8.dp))
                .padding(12.dp),
        ) {
            Text(
                text = "Privacy notice: Your date of birth is kept private and used only to calculate your displayed age. Only your name and age appear on your profile.",
                style = DayTypography.Secondary,
            )
        }
        Spacer(modifier = Modifier.height(14.dp))
        Row(
            modifier = Modifier
                .fillMaxWidth()
                .defaultMinSize(minHeight = 48.dp)
                .clickable(role = Role.Checkbox) {
                    onDeclarationChange(!state.adultDeclarationAccepted)
                },
            verticalAlignment = Alignment.CenterVertically,
        ) {
            Checkbox(
                checked = state.adultDeclarationAccepted,
                onCheckedChange = onDeclarationChange,
                colors = CheckboxDefaults.colors(checkedColor = DayPalette.InkPrimary),
            )
            Spacer(modifier = Modifier.width(8.dp))
            Text(
                text = "I confirm that I am 18 years or older.",
                style = DayTypography.BodyMedium,
            )
        }
        Spacer(modifier = Modifier.height(20.dp))
        PrimaryAuthButton(text = "Continue", onClick = onContinue, isBusy = state.isBusy)
    }
}

@Composable
private fun PhoneEntryScreen(
    title: String,
    subtitle: String,
    state: AuthUiState,
    onCountryCodeChange: (String) -> Unit,
    onPhoneChange: (String) -> Unit,
    onSubmit: () -> Unit,
    onBack: () -> Unit,
    modifier: Modifier = Modifier,
) {
    AuthScaffold(
        title = title,
        subtitle = subtitle,
        errorMessage = state.errorMessage,
        onBack = onBack,
        modifier = modifier,
    ) {
        Row(modifier = Modifier.fillMaxWidth()) {
            OutlinedTextField(
                value = state.countryCodeInput,
                onValueChange = onCountryCodeChange,
                label = { Text("Code") },
                singleLine = true,
                keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Phone),
                modifier = Modifier.width(100.dp),
            )
            Spacer(modifier = Modifier.width(10.dp))
            OutlinedTextField(
                value = state.phoneNumberInput,
                onValueChange = onPhoneChange,
                label = { Text("Mobile number") },
                singleLine = true,
                keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Phone),
                modifier = Modifier.weight(1f),
            )
        }
        Spacer(modifier = Modifier.height(20.dp))
        PrimaryAuthButton(text = "Send verification code", onClick = onSubmit, isBusy = state.isBusy)
    }
}

@Composable
private fun OTPEntryScreen(
    state: AuthUiState,
    onOtpChange: (String) -> Unit,
    onVerify: () -> Unit,
    onResend: () -> Unit,
    onBack: () -> Unit,
    devOtpHelperButton: (@Composable () -> Unit)? = null,
    modifier: Modifier = Modifier,
) {
    val channelText = if (state.otpChannel == "sms") "SMS" else "WhatsApp"
    AuthScaffold(
        title = "Enter verification code",
        subtitle = "We sent a ${state.otpLength}-digit $channelText code to ${state.activeE164Phone}. Resends repeat this same active code.",
        errorMessage = state.errorMessage,
        infoBanner = state.infoBanner,
        onBack = onBack,
        modifier = modifier,
    ) {
        OutlinedTextField(
            value = state.otpCodeInput,
            onValueChange = onOtpChange,
            label = { Text("${state.otpLength}-digit code") },
            singleLine = true,
            keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Number),
            modifier = Modifier.fillMaxWidth(),
        )
        Spacer(modifier = Modifier.height(16.dp))
        PrimaryAuthButton(text = "Verify code", onClick = onVerify, isBusy = state.isBusy)
        Spacer(modifier = Modifier.height(12.dp))
        val resendLabel = if (state.resendCooldownSeconds > 0) {
            "Resend code (${state.resendCooldownSeconds}s)"
        } else {
            "Resend code"
        }
        SecondaryAuthButton(
            text = resendLabel,
            onClick = onResend,
            enabled = state.resendCooldownSeconds == 0 && !state.isBusy,
        )
        if (devOtpHelperButton != null) {
            Spacer(modifier = Modifier.height(12.dp))
            devOtpHelperButton()
        }
    }
}

@Composable
private fun BackupSetupScreen(
    state: AuthUiState,
    onChooseGoogle: () -> Unit,
    onChooseRecoveryCodes: () -> Unit,
    modifier: Modifier = Modifier,
) {
    AuthScaffold(
        title = "Protect your account",
        subtitle = "Before accessing meetups, set up a backup sign-in method. SMS alone is not enough on a new device or if you lose your SIM.",
        errorMessage = state.errorMessage,
        modifier = modifier,
    ) {
        PrimaryAuthButton(
            text = "Link Google account",
            onClick = onChooseGoogle,
            isBusy = state.isBusy,
        )
        Spacer(modifier = Modifier.height(12.dp))
        SecondaryAuthButton(
            text = "Generate one-time recovery codes",
            onClick = onChooseRecoveryCodes,
            enabled = !state.isBusy,
        )
    }
}

@Composable
private fun GoogleLinkScreen(
    state: AuthUiState,
    onLinkGoogle: () -> Unit,
    onBackToBackupChoice: () -> Unit,
    modifier: Modifier = Modifier,
) {
    AuthScaffold(
        title = "Link Google backup",
        subtitle = "Link your Google account as a backup verification method. Day stores only an internal Google identifier, never your email or contacts.",
        errorMessage = state.errorMessage,
        onBack = onBackToBackupChoice,
        modifier = modifier,
    ) {
        PrimaryAuthButton(
            text = "Continue with Google",
            onClick = onLinkGoogle,
            isBusy = state.isBusy,
        )
    }
}

@Composable
private fun RecoveryCodeSetupScreen(
    state: AuthUiState,
    onAcknowledgeChanged: (Boolean) -> Unit,
    onDone: () -> Unit,
    modifier: Modifier = Modifier,
) {
    val clipboard = LocalClipboardManager.current
    AuthScaffold(
        title = "Save your recovery codes",
        subtitle = "These codes are shown only once. Store them safely offline—each code can be used once to sign in on a new device or recover your account.",
        errorMessage = state.errorMessage,
        modifier = modifier,
    ) {
        Column(
            modifier = Modifier
                .fillMaxWidth()
                .background(DayPalette.SurfaceSubtle, RoundedCornerShape(8.dp))
                .border(1.dp, DayPalette.BorderSubtle, RoundedCornerShape(8.dp))
                .padding(16.dp),
            verticalArrangement = Arrangement.spacedBy(8.dp),
        ) {
            state.generatedRecoveryCodes.forEach { code ->
                Text(
                    text = code,
                    style = DayTypography.Body.copy(
                        fontFamily = FontFamily.Monospace,
                        fontWeight = FontWeight.SemiBold,
                    ),
                )
            }
        }
        Spacer(modifier = Modifier.height(12.dp))
        SecondaryAuthButton(
            text = "Copy all codes",
            onClick = {
                clipboard.setText(AnnotatedString(state.generatedRecoveryCodes.joinToString("\n")))
            },
        )
        Spacer(modifier = Modifier.height(14.dp))
        Row(
            modifier = Modifier
                .fillMaxWidth()
                .defaultMinSize(minHeight = 48.dp)
                .clickable(role = Role.Checkbox) {
                    onAcknowledgeChanged(!state.recoveryCodesAcknowledged)
                },
            verticalAlignment = Alignment.CenterVertically,
        ) {
            Checkbox(
                checked = state.recoveryCodesAcknowledged,
                onCheckedChange = onAcknowledgeChanged,
                colors = CheckboxDefaults.colors(checkedColor = DayPalette.InkPrimary),
            )
            Spacer(modifier = Modifier.width(8.dp))
            Text(
                text = "I have saved these recovery codes in a safe place.",
                style = DayTypography.BodyMedium,
            )
        }
        Spacer(modifier = Modifier.height(16.dp))
        PrimaryAuthButton(
            text = "Done",
            onClick = onDone,
            enabled = state.recoveryCodesAcknowledged,
            isBusy = state.isBusy,
        )
    }
}

@Composable
private fun SignInScreen(
    state: AuthUiState,
    onCountryCodeChange: (String) -> Unit,
    onPhoneChange: (String) -> Unit,
    onSubmit: () -> Unit,
    onRecover: () -> Unit,
    onBack: () -> Unit,
    modifier: Modifier = Modifier,
) {
    AuthScaffold(
        title = "Sign in",
        subtitle = "Enter your mobile number. You will also verify with your Google account or a recovery code.",
        errorMessage = state.errorMessage,
        onBack = onBack,
        modifier = modifier,
    ) {
        Row(modifier = Modifier.fillMaxWidth()) {
            OutlinedTextField(
                value = state.countryCodeInput,
                onValueChange = onCountryCodeChange,
                label = { Text("Code") },
                singleLine = true,
                keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Phone),
                modifier = Modifier.width(100.dp),
            )
            Spacer(modifier = Modifier.width(10.dp))
            OutlinedTextField(
                value = state.phoneNumberInput,
                onValueChange = onPhoneChange,
                label = { Text("Mobile number") },
                singleLine = true,
                keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Phone),
                modifier = Modifier.weight(1f),
            )
        }
        Spacer(modifier = Modifier.height(20.dp))
        PrimaryAuthButton(text = "Continue", onClick = onSubmit, isBusy = state.isBusy)
        Spacer(modifier = Modifier.height(12.dp))
        TextButton(
            onClick = onRecover,
            modifier = Modifier
                .fillMaxWidth()
                .defaultMinSize(minHeight = 48.dp),
        ) {
            Text(
                text = "Lost phone? Recover account",
                style = DayTypography.Secondary.copy(color = DayPalette.NavSelectedBlue),
            )
        }
    }
}

@Composable
private fun NewDeviceVerificationScreen(
    state: AuthUiState,
    onVerifyGoogle: () -> Unit,
    onRecoveryCodeChange: (String) -> Unit,
    onVerifyRecoveryCode: () -> Unit,
    onSignOut: () -> Unit,
    modifier: Modifier = Modifier,
) {
    val showGoogle = state.expectedBackupMethod == null || state.expectedBackupMethod == BackupMethod.GOOGLE
    val showRecoveryCode = state.expectedBackupMethod != BackupMethod.GOOGLE
    AuthScaffold(
        title = "Confirm backup method",
        subtitle = "For your security, SMS alone cannot unlock a new sign-in. Complete your backup check to continue.",
        errorMessage = state.errorMessage,
        modifier = modifier,
    ) {
        if (showGoogle) {
            PrimaryAuthButton(
                text = "Verify with Google",
                onClick = onVerifyGoogle,
                isBusy = state.isBusy,
            )
            Spacer(modifier = Modifier.height(12.dp))
        }
        if (showRecoveryCode) {
            OutlinedTextField(
                value = state.recoveryCodeInput,
                onValueChange = onRecoveryCodeChange,
                label = { Text("One-time recovery code") },
                placeholder = { Text("XXXX-XXXX-XXXX") },
                singleLine = true,
                modifier = Modifier.fillMaxWidth(),
            )
            Spacer(modifier = Modifier.height(12.dp))
            PrimaryAuthButton(
                text = "Verify recovery code",
                onClick = onVerifyRecoveryCode,
                isBusy = state.isBusy,
            )
        }
        Spacer(modifier = Modifier.height(16.dp))
        TextButton(
            onClick = onSignOut,
            modifier = Modifier
                .fillMaxWidth()
                .defaultMinSize(minHeight = 48.dp),
        ) {
            Text("Cancel and sign out", style = DayTypography.Secondary)
        }
    }
}

@Composable
private fun RestrictedRecoveryScreen(
    state: AuthUiState,
    onSelectMethod: (BackupMethod) -> Unit,
    onOldPhoneChange: (String) -> Unit,
    onRecoveryCodeChange: (String) -> Unit,
    onStartRecovery: () -> Unit,
    onCountryCodeChange: (String) -> Unit,
    onNewPhoneChange: (String) -> Unit,
    onRequestReplaceOtp: () -> Unit,
    onOtpChange: (String) -> Unit,
    onSubmitReplace: () -> Unit,
    onExit: () -> Unit,
    devOtpHelperButton: (@Composable () -> Unit)? = null,
    modifier: Modifier = Modifier,
) {
    val inRestrictedSession = state.accountStatus?.sessionScope == "recovery_restricted"
    AuthScaffold(
        title = "Account recovery",
        subtitle = if (inRestrictedSession) {
            "Restricted session: meetup discovery and participation stay blocked until you verify a new mobile number."
        } else {
            "Use your linked Google account or a saved recovery code to replace a lost mobile number. There is no manual bypass."
        },
        errorMessage = state.errorMessage,
        infoBanner = state.infoBanner,
        onBack = if (!inRestrictedSession) onExit else null,
        modifier = modifier,
    ) {
        if (!inRestrictedSession) {
            Row(
                modifier = Modifier.fillMaxWidth(),
                horizontalArrangement = Arrangement.spacedBy(8.dp),
            ) {
                OutlinedButton(
                    onClick = { onSelectMethod(BackupMethod.GOOGLE) },
                    modifier = Modifier
                        .weight(1f)
                        .defaultMinSize(minHeight = 48.dp),
                    border = BorderStroke(
                        width = if (state.recoveryMethodChoice == BackupMethod.GOOGLE) 2.dp else 1.dp,
                        color = if (state.recoveryMethodChoice == BackupMethod.GOOGLE) DayPalette.NavSelectedBlue else DayPalette.BorderSubtle,
                    ),
                ) {
                    Text("Google", style = DayTypography.BodyMedium)
                }
                OutlinedButton(
                    onClick = { onSelectMethod(BackupMethod.RECOVERY_CODES) },
                    modifier = Modifier
                        .weight(1f)
                        .defaultMinSize(minHeight = 48.dp),
                    border = BorderStroke(
                        width = if (state.recoveryMethodChoice == BackupMethod.RECOVERY_CODES) 2.dp else 1.dp,
                        color = if (state.recoveryMethodChoice == BackupMethod.RECOVERY_CODES) DayPalette.NavSelectedBlue else DayPalette.BorderSubtle,
                    ),
                ) {
                    Text("Recovery code", style = DayTypography.BodyMedium)
                }
            }
            Spacer(modifier = Modifier.height(16.dp))
            if (state.recoveryMethodChoice == BackupMethod.RECOVERY_CODES) {
                OutlinedTextField(
                    value = state.recoveryOldPhoneInput,
                    onValueChange = onOldPhoneChange,
                    label = { Text("Previous mobile number (without +91)") },
                    singleLine = true,
                    keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Phone),
                    modifier = Modifier.fillMaxWidth(),
                )
                Spacer(modifier = Modifier.height(12.dp))
                OutlinedTextField(
                    value = state.recoveryCodeInput,
                    onValueChange = onRecoveryCodeChange,
                    label = { Text("Recovery code") },
                    singleLine = true,
                    modifier = Modifier.fillMaxWidth(),
                )
                Spacer(modifier = Modifier.height(16.dp))
                PrimaryAuthButton(text = "Continue recovery", onClick = onStartRecovery, isBusy = state.isBusy)
            } else {
                PrimaryAuthButton(text = "Verify with Google", onClick = onStartRecovery, isBusy = state.isBusy)
            }
        } else {
            AuthBanner(
                text = "Restricted recovery mode: you can only replace your mobile number or sign out.",
                isError = false,
            )
            Spacer(modifier = Modifier.height(16.dp))
            Row(modifier = Modifier.fillMaxWidth()) {
                OutlinedTextField(
                    value = state.countryCodeInput,
                    onValueChange = onCountryCodeChange,
                    label = { Text("Code") },
                    singleLine = true,
                    modifier = Modifier.width(100.dp),
                )
                Spacer(modifier = Modifier.width(10.dp))
                OutlinedTextField(
                    value = state.phoneNumberInput,
                    onValueChange = onNewPhoneChange,
                    label = { Text("New mobile number") },
                    singleLine = true,
                    keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Phone),
                    modifier = Modifier.weight(1f),
                )
            }
            Spacer(modifier = Modifier.height(12.dp))
            SecondaryAuthButton(
                text = "Send code to new number",
                onClick = onRequestReplaceOtp,
                enabled = !state.isBusy,
            )
            if (state.recoveryOtpRequested) {
                Spacer(modifier = Modifier.height(14.dp))
                OutlinedTextField(
                    value = state.otpCodeInput,
                    onValueChange = onOtpChange,
                    label = { Text("${state.otpLength}-digit verification code") },
                    singleLine = true,
                    keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Number),
                    modifier = Modifier.fillMaxWidth(),
                )
                Spacer(modifier = Modifier.height(12.dp))
                PrimaryAuthButton(
                    text = "Confirm new mobile number",
                    onClick = onSubmitReplace,
                    isBusy = state.isBusy,
                )
                if (devOtpHelperButton != null) {
                    Spacer(modifier = Modifier.height(10.dp))
                    devOtpHelperButton()
                }
            }
            Spacer(modifier = Modifier.height(16.dp))
            TextButton(
                onClick = onExit,
                modifier = Modifier
                    .fillMaxWidth()
                    .defaultMinSize(minHeight = 48.dp),
            ) {
                Text("Cancel recovery", style = DayTypography.Secondary)
            }
        }
    }
}

@Composable
private fun DOBCorrectionRequestScreen(
    state: AuthUiState,
    onDobChange: (String) -> Unit,
    onReasonChange: (String) -> Unit,
    onSubmit: () -> Unit,
    onRefreshStatus: () -> Unit,
    onBack: () -> Unit,
    modifier: Modifier = Modifier,
) {
    val latest = state.accountStatus?.latestDobCorrection
    val hasPending = latest?.status == "pending" || state.dobCorrectionSubmittedId != null
    AuthScaffold(
        title = "Date of birth correction",
        subtitle = "Submit a correction request for manual review (one request per 30 days). Your displayed age stays unchanged until reviewed.",
        errorMessage = state.errorMessage,
        infoBanner = state.infoBanner,
        onBack = onBack,
        modifier = modifier,
    ) {
        if (latest != null) {
            DobCorrectionStatusCard(latest = latest)
            Spacer(modifier = Modifier.height(14.dp))
            SecondaryAuthButton(
                text = "Refresh review status",
                onClick = onRefreshStatus,
                enabled = !state.isBusy,
            )
            Spacer(modifier = Modifier.height(18.dp))
        }
        OutlinedTextField(
            value = state.dobCorrectionInput,
            onValueChange = onDobChange,
            label = { Text("Requested date of birth (YYYY-MM-DD)") },
            singleLine = true,
            enabled = !hasPending && !state.isBusy,
            modifier = Modifier.fillMaxWidth(),
        )
        Spacer(modifier = Modifier.height(12.dp))
        OutlinedTextField(
            value = state.dobCorrectionReasonInput,
            onValueChange = onReasonChange,
            label = { Text("Reason for correction") },
            enabled = !hasPending && !state.isBusy,
            modifier = Modifier.fillMaxWidth(),
            minLines = 3,
        )
        Spacer(modifier = Modifier.height(20.dp))
        PrimaryAuthButton(
            text = if (hasPending) "Request pending review" else "Submit request",
            onClick = onSubmit,
            enabled = !hasPending,
            isBusy = state.isBusy,
        )
    }
}

@Composable
private fun DobCorrectionStatusCard(latest: com.day.scaffold.auth.domain.DobCorrectionStatusSummary) {
    val label = when (latest.status) {
        "approved" -> "Correction status: Approved"
        "rejected" -> "Correction status: Declined"
        else -> "Correction status: Pending manual review"
    }
    Column(
        modifier = Modifier
            .fillMaxWidth()
            .background(DayPalette.SurfaceSubtle, RoundedCornerShape(8.dp))
            .border(1.dp, DayPalette.BorderSubtle, RoundedCornerShape(8.dp))
            .padding(14.dp)
            .semantics { liveRegion = LiveRegionMode.Polite },
    ) {
        Text(text = label, style = DayTypography.LabelSemiBold)
        Spacer(modifier = Modifier.height(6.dp))
        Text(text = latest.outcomeMessage, style = DayTypography.Secondary)
    }
}

@Composable
private fun AgeRestrictedScreen(
    state: AuthUiState,
    onOpenDobCorrection: () -> Unit,
    onOpenSessions: () -> Unit,
    onRefresh: () -> Unit,
    onSignOut: () -> Unit,
    modifier: Modifier = Modifier,
) {
    val latest = state.accountStatus?.latestDobCorrection
    AuthScaffold(
        title = "18+ meetups unavailable",
        subtitle = "Accounts under 18 cannot access meetups. Any upcoming meetup plans or participant requests were cancelled or withdrawn, while your account remains active for support or deletion.",
        errorMessage = state.errorMessage,
        infoBanner = state.infoBanner,
        modifier = modifier,
    ) {
        if (latest != null) {
            DobCorrectionStatusCard(latest = latest)
            Spacer(modifier = Modifier.height(16.dp))
        }
        PrimaryAuthButton(
            text = "Date-of-birth correction request",
            onClick = onOpenDobCorrection,
            isBusy = state.isBusy,
        )
        Spacer(modifier = Modifier.height(12.dp))
        SecondaryAuthButton(
            text = "Sessions & delete account",
            onClick = onOpenSessions,
            enabled = !state.isBusy,
        )
        Spacer(modifier = Modifier.height(12.dp))
        SecondaryAuthButton(
            text = "Refresh status",
            onClick = onRefresh,
            enabled = !state.isBusy,
        )
        Spacer(modifier = Modifier.height(12.dp))
        TextButton(
            onClick = onSignOut,
            modifier = Modifier
                .fillMaxWidth()
                .defaultMinSize(minHeight = 48.dp),
        ) {
            Text("Sign out", style = DayTypography.Secondary)
        }
    }
}

@Composable
private fun SessionManagementScreen(
    state: AuthUiState,
    onRevokeOthers: () -> Unit,
    onSignOut: () -> Unit,
    onDeleteAccount: () -> Unit,
    onBack: () -> Unit,
    modifier: Modifier = Modifier,
) {
    AuthScaffold(
        title = "Sessions & account",
        subtitle = "Manage active sessions or delete your Day account and stored personal data.",
        errorMessage = state.errorMessage,
        infoBanner = state.infoBanner,
        onBack = onBack,
        modifier = modifier,
    ) {
        state.sessions.forEach { sess ->
            Column(
                modifier = Modifier
                    .fillMaxWidth()
                    .padding(vertical = 6.dp)
                    .background(DayPalette.SurfaceSubtle, RoundedCornerShape(8.dp))
                    .padding(12.dp),
            ) {
                Text(
                    text = if (sess.isCurrent) "Current device session" else "Other active session",
                    style = DayTypography.LabelSemiBold,
                )
                Spacer(modifier = Modifier.height(4.dp))
                Text(
                    text = "Scope: ${sess.sessionScope}",
                    style = DayTypography.Secondary,
                )
            }
        }
        Spacer(modifier = Modifier.height(14.dp))
        SecondaryAuthButton(
            text = "Sign out other devices",
            onClick = onRevokeOthers,
            enabled = !state.isBusy,
        )
        Spacer(modifier = Modifier.height(12.dp))
        PrimaryAuthButton(
            text = "Sign out",
            onClick = onSignOut,
            isBusy = state.isBusy,
        )
        Spacer(modifier = Modifier.height(18.dp))
        HorizontalDivider(color = DayPalette.SubtleDivider)
        Spacer(modifier = Modifier.height(18.dp))
        OutlinedButton(
            onClick = onDeleteAccount,
            enabled = !state.isBusy,
            modifier = Modifier
                .fillMaxWidth()
                .defaultMinSize(minHeight = 48.dp),
            shape = RoundedCornerShape(8.dp),
            border = BorderStroke(1.5.dp, DayPalette.WithdrawRed),
        ) {
            Text(
                text = "Delete account permanently",
                style = DayTypography.LabelSemiBold.copy(color = DayPalette.WithdrawRed),
            )
        }
    }
}

@Composable
private fun SigningOutScreen(
    state: AuthUiState,
    onRetrySignOut: () -> Unit,
    onForceLocalSignOut: () -> Unit,
    onCancel: () -> Unit,
    modifier: Modifier = Modifier,
) {
    AuthScaffold(
        title = if (state.isBusy) "Signing out..." else "Sign out incomplete",
        subtitle = if (state.isBusy) {
            "Confirming session revocation with the Day server."
        } else {
            "We could not confirm whether the server ended your session."
        },
        errorMessage = state.errorMessage,
        onBack = if (!state.isBusy) onCancel else null,
        modifier = modifier,
    ) {
        if (state.isBusy) {
            Box(
                modifier = Modifier.fillMaxWidth().padding(vertical = 24.dp),
                contentAlignment = Alignment.Center,
            ) {
                CircularProgressIndicator(color = DayPalette.InkPrimary)
            }
        } else {
            PrimaryAuthButton(
                text = "Retry sign out",
                onClick = onRetrySignOut,
                isBusy = state.isBusy,
            )
            Spacer(modifier = Modifier.height(12.dp))
            SecondaryAuthButton(
                text = "Sign out this device anyway",
                onClick = onForceLocalSignOut,
            )
            Spacer(modifier = Modifier.height(12.dp))
            TextButton(
                onClick = onCancel,
                modifier = Modifier
                    .fillMaxWidth()
                    .defaultMinSize(minHeight = 48.dp),
            ) {
                Text("Return", style = DayTypography.Secondary)
            }
        }
    }
}
