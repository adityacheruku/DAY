package com.day.scaffold.meetup.ui

import androidx.compose.runtime.Immutable
import com.day.scaffold.meetup.domain.DayTab
import com.day.scaffold.meetup.domain.InMemoryUnresolvedWithdrawalStore
import com.day.scaffold.meetup.domain.MeetupFailure
import com.day.scaffold.meetup.domain.MeetupRepository
import com.day.scaffold.meetup.domain.MeetupResult
import com.day.scaffold.meetup.domain.MeetupSummary
import com.day.scaffold.meetup.domain.ParticipationStatus
import com.day.scaffold.meetup.domain.UnresolvedWithdrawalStore
import com.day.scaffold.meetup.domain.unresolvedWithdrawalKey
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch
import java.util.concurrent.atomic.AtomicLong

@Immutable
data class MeetupUiState(
    val selectedTab: DayTab = DayTab.Discover,
    val activeMeetupId: String? = null,
    val isLoading: Boolean = true,
    val isSubmittingAction: Boolean = false,
    val showWithdrawConfirmation: Boolean = false,
    val meetups: List<MeetupSummary> = emptyList(),
    val unresolvedPlanIds: Set<String> = emptySet(),
    val accessBlocked: MeetupFailure.AuthBlocked? = null,
    val offlineError: String? = null,
    val actionBanner: String? = null,
    val profileName: String = "",
    val profileAge: Int? = null,
    val profileAccountId: String? = null,
    // The server refused an action until name, date of birth and 18+ are saved.
    val profileRequired: Boolean = false,
) {
    val activeMeetup: MeetupSummary?
        get() = activeMeetupId?.let { id -> meetups.firstOrNull { it.planId == id } }
}

/**
 * MVVM presentation state holder mediating intents to [MeetupRepository].
 * Preserves unresolved-withdrawal safety across restart via [UnresolvedWithdrawalStore]
 * and enforces monotonic response/access ordering.
 */
class MeetupController(
    private val repository: MeetupRepository,
    private val scope: CoroutineScope,
    profileName: String = "",
    profileAge: Int? = null,
    private val unresolvedStore: UnresolvedWithdrawalStore = InMemoryUnresolvedWithdrawalStore(),
    accountId: String? = null,
) {
    @Volatile
    private var currentAccountId: String? = accountId
    private val seqGenerator = AtomicLong(0L)
    private val orderLock = Any()
    private var accountEpoch = 0L
    private var latestListSeq = 0L
    private var latestAccessSeq = 0L
    private val latestPlanSeq = hashMapOf<String, Long>()

    private val _uiState = MutableStateFlow(
        MeetupUiState(profileName = profileName, profileAge = profileAge)
    )
    val uiState: StateFlow<MeetupUiState> = _uiState.asStateFlow()

    fun setAuthenticatedAccount(accountId: String?, profileName: String, profileAge: Int?) {
        synchronized(orderLock) {
            val accountChanged = accountId != currentAccountId
            if (accountChanged) {
                // Invalidate responses and clear the previous account's visible state.
                accountEpoch += 1L
                latestListSeq = 0L
                latestAccessSeq = 0L
                latestPlanSeq.clear()
                currentAccountId = accountId
            }
            _uiState.update { previous ->
                val state = if (accountChanged) MeetupUiState() else previous
                state.copy(
                    profileAccountId = accountId,
                    profileName = profileName,
                    profileAge = profileAge,
                    accessBlocked = null,
                )
            }
        }
    }

    fun resetForSignedOutAccount() {
        synchronized(orderLock) {
            currentAccountId = null
            accountEpoch += 1L
            latestListSeq = 0L
            latestAccessSeq = 0L
            latestPlanSeq.clear()
        }
        // Never calls unresolvedStore.clearAll() — preserves per-account durable guards!
        _uiState.update {
            MeetupUiState(isLoading = false)
        }
    }

    fun loadMeetups() {
        val (epoch, accountSnapshot, seq) = nextListOperation()
        _uiState.update { it.copy(isLoading = true, offlineError = null, actionBanner = null) }
        scope.launch {
            when (val res = repository.fetchMeetups()) {
                is MeetupResult.Success -> applyFetchedList(epoch, accountSnapshot, seq, res.value)
                is MeetupResult.Failure -> applyListFailure(epoch, seq, res.error)
            }
        }
    }

    fun selectTab(tab: DayTab) {
        _uiState.update {
            it.copy(
                selectedTab = tab,
                activeMeetupId = null,
                showWithdrawConfirmation = false,
                actionBanner = null,
            )
        }
    }

    fun openMeetup(planId: String) {
        val (epoch, accountSnapshot, seq) = nextPlanOperation(planId)
        _uiState.update {
            it.copy(
                activeMeetupId = planId,
                showWithdrawConfirmation = false,
                actionBanner = null,
            )
        }
        scope.launch {
            when (val res = repository.fetchMeetupDetail(planId)) {
                is MeetupResult.Success -> mergeUpdatedMeetup(
                    epoch,
                    accountSnapshot,
                    seq,
                    res.value,
                    clearSubmitting = false,
                )
                is MeetupResult.Failure -> applyDetailOrMutationFailure(
                    epoch,
                    seq,
                    planId,
                    res.error,
                    clearSubmitting = false,
                )
            }
        }
    }

    fun profileRequestHandled() {
        _uiState.update { it.copy(profileRequired = false) }
    }

    fun navigateBack(): Boolean {
        val current = _uiState.value
        return when {
            current.showWithdrawConfirmation -> {
                dismissWithdrawConfirmation()
                true
            }
            current.activeMeetupId != null -> {
                _uiState.update { it.copy(activeMeetupId = null, actionBanner = null) }
                true
            }
            current.selectedTab != DayTab.Discover -> {
                _uiState.update { it.copy(selectedTab = DayTab.Discover, actionBanner = null) }
                true
            }
            else -> false
        }
    }

    fun expressInterest(planId: String) {
        val current = _uiState.value
        if (current.isSubmittingAction) return
        val target = current.meetups.firstOrNull { it.planId == planId } ?: return
        if (target.status != ParticipationStatus.NO_REQUEST || target.isClosed) return

        val (epoch, accountSnapshot, seq) = nextPlanOperation(planId)
        _uiState.update { it.copy(isSubmittingAction = true, actionBanner = null) }
        scope.launch {
            when (val res = repository.expressInterest(planId)) {
                is MeetupResult.Success -> mergeUpdatedMeetup(
                    epoch,
                    accountSnapshot,
                    seq,
                    res.value,
                    clearSubmitting = true,
                )
                is MeetupResult.Failure -> {
                    applyDetailOrMutationFailure(epoch, seq, planId, res.error, clearSubmitting = true)
                    if (!isProfileIncomplete(res.error) &&
                        (res.error is MeetupFailure.Conflict || res.error is MeetupFailure.Stale)
                    ) {
                        refreshSilentlyIfCurrent(planId, epoch, seq)
                    }
                }
            }
        }
    }

    fun openWithdrawConfirmation(planId: String) {
        val target = _uiState.value.meetups.firstOrNull { it.planId == planId } ?: return
        if (_uiState.value.isSubmittingAction) return
        if (target.hasUnresolvedWithdrawal || target.isClosed) return
        if (target.status != ParticipationStatus.PENDING &&
            target.status != ParticipationStatus.APPROVED
        ) {
            return
        }
        _uiState.update { it.copy(showWithdrawConfirmation = true, actionBanner = null) }
    }

    fun dismissWithdrawConfirmation() {
        _uiState.update { it.copy(showWithdrawConfirmation = false) }
    }

    fun confirmWithdrawal(planId: String) {
        val state = _uiState.value
        val target = state.meetups.firstOrNull { it.planId == planId } ?: run {
            _uiState.update { it.copy(showWithdrawConfirmation = false) }
            return
        }
        val requestId = target.myRequestId
        val accountSnapshot = synchronized(orderLock) { currentAccountId }
        val scopedKey = unresolvedWithdrawalKey(planId, requestId, accountSnapshot)
        val legacyKey = requestId?.let { unresolvedWithdrawalKey(planId, it, null) }
        val persistedKeys = unresolvedStore.unresolvedKeys()
        val alreadyPersistedUnresolved = scopedKey in persistedKeys ||
            (legacyKey != null && legacyKey in persistedKeys)
        if (state.isSubmittingAction ||
            target.hasUnresolvedWithdrawal ||
            alreadyPersistedUnresolved ||
            requestId == null ||
            (target.status != ParticipationStatus.PENDING &&
                target.status != ParticipationStatus.APPROVED)
        ) {
            _uiState.update { it.copy(showWithdrawConfirmation = false) }
            return
        }

        // Persist unresolved safety before dispatching so process loss cannot authorize retry.
        try {
            unresolvedStore.markUnresolved(scopedKey)
        } catch (_: Exception) {
            _uiState.update {
                it.copy(
                    showWithdrawConfirmation = false,
                    isSubmittingAction = false,
                    actionBanner = "We could not start this withdrawal. Nothing was sent.",
                )
            }
            return
        }
        val (epoch, opAccount, seq) = nextPlanOperation(planId)
        _uiState.update { prev ->
            prev.copy(
                showWithdrawConfirmation = false,
                isSubmittingAction = true,
                actionBanner = null,
                unresolvedPlanIds = prev.unresolvedPlanIds + planId,
                meetups = prev.meetups.map { item ->
                    if (item.planId == planId) {
                        item.copy(
                            status = ParticipationStatus.SUBMITTING_WITHDRAWAL,
                            hasUnresolvedWithdrawal = true,
                        )
                    } else {
                        item
                    }
                },
            )
        }

        scope.launch {
            when (val res = repository.withdrawRequest(planId, requestId)) {
                is MeetupResult.Success -> mergeUpdatedMeetup(
                    epoch,
                    opAccount,
                    seq,
                    res.value,
                    clearSubmitting = true,
                )
                is MeetupResult.Failure -> {
                    when (val err = res.error) {
                        is MeetupFailure.CommitUncertain,
                        is MeetupFailure.Offline,
                        is MeetupFailure.Contention,
                        is MeetupFailure.Validation -> {
                            updateOnUnresolvedWithdrawalFailure(epoch, seq, planId)
                        }
                        is MeetupFailure.Conflict, is MeetupFailure.Stale, is MeetupFailure.NotFound -> {
                            val clearGuard = err is MeetupFailure.NotFound ||
                                (err is MeetupFailure.Conflict &&
                                    (err.code == "closed" || err.code == "invalid_transition"))
                            if (clearGuard) {
                                unresolvedStore.clear(scopedKey)
                                if (legacyKey != null) {
                                    unresolvedStore.clear(legacyKey)
                                }
                            }
                            applyDetailOrMutationFailure(epoch, seq, planId, err, clearSubmitting = true)
                            refreshSilentlyIfCurrent(planId, epoch, seq)
                        }
                        is MeetupFailure.AuthBlocked -> {
                            applyAuthFailure(epoch, seq, err, clearLoading = false, clearSubmitting = true)
                        }
                    }
                }
            }
        }
    }

    fun checkLatestStatus(planId: String) {
        val state = _uiState.value
        val target = state.meetups.firstOrNull { it.planId == planId } ?: return
        if (state.isSubmittingAction || !target.hasUnresolvedWithdrawal) return

        val (epoch, accountSnapshot, seq) = nextPlanOperation(planId)
        _uiState.update { prev ->
            prev.copy(
                isSubmittingAction = true,
                actionBanner = null,
                meetups = prev.meetups.map { item ->
                    if (item.planId == planId) {
                        item.copy(status = ParticipationStatus.CHECKING_STATUS)
                    } else {
                        item
                    }
                },
            )
        }

        scope.launch {
            when (val res = repository.checkLatestRequestStatus(planId)) {
                is MeetupResult.Success -> {
                    mergeUpdatedMeetup(epoch, accountSnapshot, seq, res.value, clearSubmitting = true)
                }
                is MeetupResult.Failure -> {
                    when (val err = res.error) {
                        is MeetupFailure.AuthBlocked -> {
                            applyAuthFailure(epoch, seq, err, clearLoading = false, clearSubmitting = true)
                        }
                        else -> {
                            if (isProfileIncomplete(err)) requireProfile(epoch)
                            updateOnUnresolvedWithdrawalFailure(
                                epoch = epoch,
                                seq = seq,
                                planId = planId,
                                banner = when (err) {
                                    is MeetupFailure.Offline -> err.message
                                    is MeetupFailure.CommitUncertain -> err.message
                                    is MeetupFailure.Contention -> err.message
                                    else -> if (isProfileIncomplete(err)) null else "Could not confirm status yet."
                                },
                            )
                        }
                    }
                }
            }
        }
    }

    private fun updateOnUnresolvedWithdrawalFailure(
        epoch: Long,
        seq: Long,
        planId: String,
        banner: String? = null,
    ) {
        synchronized(orderLock) {
            if (epoch != accountEpoch) return
            if (!isPlanSeqCurrentLocked(planId, seq)) {
                _uiState.update { it.copy(isSubmittingAction = false) }
                return
            }
            _uiState.update { prev ->
                prev.copy(
                    isSubmittingAction = false,
                    actionBanner = banner ?: prev.actionBanner,
                    unresolvedPlanIds = prev.unresolvedPlanIds + planId,
                    meetups = prev.meetups.map { item ->
                        if (item.planId == planId && !isTerminalStatus(item.status)) {
                            item.copy(
                                status = ParticipationStatus.UNKNOWN_RESULT,
                                hasUnresolvedWithdrawal = true,
                            )
                        } else {
                            item
                        }
                    },
                )
            }
        }
    }

    private suspend fun refreshSilentlyIfCurrent(
        planId: String,
        expectedEpoch: Long,
        expectedPriorSeq: Long,
    ) {
        val snapshot = synchronized(orderLock) {
            if (expectedEpoch != accountEpoch || (latestPlanSeq[planId] ?: 0L) > expectedPriorSeq) {
                null
            } else {
                val refreshSeq = seqGenerator.incrementAndGet()
                latestPlanSeq[planId] = refreshSeq
                Triple(expectedEpoch, currentAccountId, refreshSeq)
            }
        } ?: return
        val (epoch, accountSnapshot, refreshSeq) = snapshot
        when (val res = repository.fetchMeetupDetail(planId)) {
            is MeetupResult.Success -> mergeUpdatedMeetup(
                epoch,
                accountSnapshot,
                refreshSeq,
                res.value,
                clearSubmitting = false,
            )
            is MeetupResult.Failure -> Unit
        }
    }

    private fun applyFetchedList(
        epoch: Long,
        accountSnapshot: String?,
        seq: Long,
        fetched: List<MeetupSummary>,
    ) {
        val persistedKeys = unresolvedStore.unresolvedKeys()
        synchronized(orderLock) {
            if (epoch != accountEpoch || seq < latestListSeq) {
                return
            }
            val allowClearAuth = if (seq >= latestAccessSeq) {
                latestAccessSeq = seq
                true
            } else {
                false
            }
            _uiState.update { prev ->
                val existingById = prev.meetups.associateBy { it.planId }
                val nextUnresolved = mutableSetOf<String>()
                val merged = fetched.map { incoming ->
                    val existing = existingById[incoming.planId]
                    val planNewerThanList = (latestPlanSeq[incoming.planId] ?: 0L) > seq
                    if (existing != null && (planNewerThanList || shouldRejectIncoming(existing, incoming))) {
                        if (existing.hasUnresolvedWithdrawal) nextUnresolved.add(existing.planId)
                        existing
                    } else {
                        val resolved = reconcileWithStore(incoming, accountSnapshot, persistedKeys)
                        if (resolved.hasUnresolvedWithdrawal) nextUnresolved.add(resolved.planId)
                        resolved
                    }
                }
                prev.copy(
                    isLoading = false,
                    isSubmittingAction = false,
                    accessBlocked = if (allowClearAuth) null else prev.accessBlocked,
                    offlineError = null,
                    unresolvedPlanIds = nextUnresolved,
                    meetups = merged,
                )
            }
        }
    }

    private fun mergeUpdatedMeetup(
        epoch: Long,
        accountSnapshot: String?,
        seq: Long,
        item: MeetupSummary,
        clearSubmitting: Boolean,
    ) {
        val persistedKeys = unresolvedStore.unresolvedKeys()
        synchronized(orderLock) {
            if (epoch != accountEpoch) {
                return
            }
            val allowClearAuth = if (seq >= latestAccessSeq) {
                latestAccessSeq = seq
                true
            } else {
                false
            }
            val planStale = seq < (latestPlanSeq[item.planId] ?: 0L)
            _uiState.update { prev ->
                val existing = prev.meetups.firstOrNull { it.planId == item.planId }
                if (planStale || (existing != null && shouldRejectIncoming(existing, item))) {
                    return@update prev.copy(
                        isLoading = false,
                        isSubmittingAction = if (clearSubmitting) false else prev.isSubmittingAction,
                        accessBlocked = if (allowClearAuth) null else prev.accessBlocked,
                    )
                }
                val mergedItem = reconcileWithStore(item, accountSnapshot, persistedKeys)
                val nextUnresolved = prev.unresolvedPlanIds.toMutableSet()
                if (mergedItem.hasUnresolvedWithdrawal) {
                    nextUnresolved.add(mergedItem.planId)
                } else {
                    nextUnresolved.remove(mergedItem.planId)
                }
                val exists = prev.meetups.any { it.planId == item.planId }
                val nextList = if (exists) {
                    prev.meetups.map { if (it.planId == item.planId) mergedItem else it }
                } else {
                    prev.meetups + mergedItem
                }
                prev.copy(
                    isLoading = false,
                    isSubmittingAction = if (clearSubmitting) false else prev.isSubmittingAction,
                    accessBlocked = if (allowClearAuth) null else prev.accessBlocked,
                    offlineError = null,
                    unresolvedPlanIds = nextUnresolved,
                    meetups = nextList,
                )
            }
        }
    }

    private fun applyListFailure(epoch: Long, seq: Long, failure: MeetupFailure) {
        if (failure is MeetupFailure.AuthBlocked) {
            val clearLoading = synchronized(orderLock) { epoch == accountEpoch && seq >= latestListSeq }
            applyAuthFailure(epoch, seq, failure, clearLoading = clearLoading, clearSubmitting = false)
            return
        }
        synchronized(orderLock) {
            if (epoch != accountEpoch || seq < latestListSeq) return
            _uiState.update { prev ->
                when (failure) {
                    is MeetupFailure.Offline -> prev.copy(isLoading = false, offlineError = failure.message)
                    is MeetupFailure.Contention -> prev.copy(isLoading = false, actionBanner = failure.message)
                    is MeetupFailure.CommitUncertain -> prev.copy(isLoading = false, actionBanner = failure.message)
                    is MeetupFailure.Conflict -> prev.copy(isLoading = false, actionBanner = failure.message)
                    is MeetupFailure.Stale -> prev.copy(isLoading = false, actionBanner = failure.message)
                    is MeetupFailure.NotFound -> prev.copy(isLoading = false, actionBanner = failure.message)
                    is MeetupFailure.Validation -> prev.copy(isLoading = false, actionBanner = failure.message)
                    is MeetupFailure.AuthBlocked -> prev
                }
            }
        }
    }

    private fun applyDetailOrMutationFailure(
        epoch: Long,
        seq: Long,
        planId: String,
        failure: MeetupFailure,
        clearSubmitting: Boolean,
    ) {
        if (failure is MeetupFailure.AuthBlocked) {
            applyAuthFailure(epoch, seq, failure, clearLoading = false, clearSubmitting = clearSubmitting)
            return
        }
        synchronized(orderLock) {
            if (epoch != accountEpoch) return
            if (!isPlanSeqCurrentLocked(planId, seq)) {
                if (clearSubmitting) {
                    _uiState.update { it.copy(isSubmittingAction = false) }
                }
                return
            }
            _uiState.update { prev ->
                val base = if (clearSubmitting) prev.copy(isSubmittingAction = false) else prev
                if (isProfileIncomplete(failure)) return@update base.copy(profileRequired = true)
                when (failure) {
                    is MeetupFailure.Offline -> base.copy(actionBanner = failure.message)
                    is MeetupFailure.Conflict -> base.copy(
                        actionBanner = when (failure.code) {
                            "full" -> "This meetup is currently full."
                            "closed" -> "This meetup is closed and no longer accepting changes."
                            "already_exists" -> "You have already submitted a request for this meetup."
                            else -> failure.message
                        },
                    )
                    is MeetupFailure.Stale -> base.copy(actionBanner = failure.message)
                    is MeetupFailure.NotFound -> base.copy(
                        actionBanner = failure.message,
                        meetups = base.meetups.filterNot { it.planId == planId },
                        activeMeetupId = if (base.activeMeetupId == planId) null else base.activeMeetupId,
                    )
                    is MeetupFailure.CommitUncertain -> base.copy(actionBanner = failure.message)
                    is MeetupFailure.Contention -> base.copy(actionBanner = failure.message)
                    is MeetupFailure.Validation -> base.copy(actionBanner = failure.message)
                    is MeetupFailure.AuthBlocked -> base
                }
            }
        }
    }

    private fun isProfileIncomplete(failure: MeetupFailure): Boolean =
        failure is MeetupFailure.Conflict && failure.code == "profile_incomplete"

    private fun requireProfile(epoch: Long) {
        synchronized(orderLock) {
            if (epoch == accountEpoch) _uiState.update { it.copy(profileRequired = true) }
        }
    }

    private fun applyAuthFailure(
        epoch: Long,
        seq: Long,
        failure: MeetupFailure.AuthBlocked,
        clearLoading: Boolean,
        clearSubmitting: Boolean,
    ) {
        synchronized(orderLock) {
            if (epoch != accountEpoch) return
            val allowUpdateAuth = if (seq >= latestAccessSeq) {
                latestAccessSeq = seq
                true
            } else {
                false
            }
            _uiState.update { prev ->
                prev.copy(
                    isLoading = if (clearLoading) false else prev.isLoading,
                    isSubmittingAction = if (clearSubmitting) false else prev.isSubmittingAction,
                    accessBlocked = if (allowUpdateAuth) failure else prev.accessBlocked,
                )
            }
        }
    }

    private fun reconcileWithStore(
        item: MeetupSummary,
        accountSnapshot: String?,
        persistedKeys: Set<String>,
    ): MeetupSummary {
        val scopedKey = unresolvedWithdrawalKey(item.planId, item.myRequestId, accountSnapshot)
        val legacyKey = item.myRequestId?.let { unresolvedWithdrawalKey(item.planId, it, null) }
        val isTerminal = isTerminalStatus(item.status)
        if (isTerminal) {
            unresolvedStore.clear(scopedKey)
            if (legacyKey != null) {
                unresolvedStore.clear(legacyKey)
            }
            return item.copy(hasUnresolvedWithdrawal = false)
        }
        val unresolved = item.myRequestId != null &&
            (scopedKey in persistedKeys || (legacyKey != null && legacyKey in persistedKeys))
        return item.copy(hasUnresolvedWithdrawal = unresolved)
    }

    private fun shouldRejectIncoming(existing: MeetupSummary, incoming: MeetupSummary): Boolean {
        if (incoming.version < existing.version) return true
        if (isTerminalStatus(existing.status) && !isTerminalStatus(incoming.status)) return true
        return false
    }

    private fun isTerminalStatus(status: ParticipationStatus): Boolean =
        status == ParticipationStatus.WITHDRAWN || status == ParticipationStatus.DECLINED

    private fun nextListOperation(): Triple<Long, String?, Long> = synchronized(orderLock) {
        val seq = seqGenerator.incrementAndGet()
        latestListSeq = seq
        Triple(accountEpoch, currentAccountId, seq)
    }

    private fun nextPlanOperation(planId: String): Triple<Long, String?, Long> = synchronized(orderLock) {
        val seq = seqGenerator.incrementAndGet()
        latestPlanSeq[planId] = seq
        Triple(accountEpoch, currentAccountId, seq)
    }

    private fun isPlanSeqCurrentLocked(planId: String, seq: Long): Boolean =
        seq >= (latestPlanSeq[planId] ?: 0L)
}
