package com.day.scaffold.meetup.ui

import androidx.compose.runtime.Immutable
import com.day.scaffold.meetup.domain.DayTab
import com.day.scaffold.meetup.domain.MeetupFailure
import com.day.scaffold.meetup.domain.MeetupRepository
import com.day.scaffold.meetup.domain.MeetupResult
import com.day.scaffold.meetup.domain.MeetupSummary
import com.day.scaffold.meetup.domain.ParticipationStatus
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch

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
    val profileName: String = "Aarav Mehta",
    val profileAge: Int = 28,
) {
    val activeMeetup: MeetupSummary?
        get() = activeMeetupId?.let { id -> meetups.firstOrNull { it.planId == id } }
}

/**
 * MVVM presentation state holder mediating intents to [MeetupRepository].
 * Keeps credentials and raw HTTP logic out of Compose UI.
 */
class MeetupController(
    private val repository: MeetupRepository,
    private val scope: CoroutineScope,
    profileName: String = "Aarav Mehta",
    profileAge: Int = 28,
) {
    private val _uiState = MutableStateFlow(
        MeetupUiState(profileName = profileName, profileAge = profileAge)
    )
    val uiState: StateFlow<MeetupUiState> = _uiState.asStateFlow()

    fun loadMeetups() {
        _uiState.update { it.copy(isLoading = true, offlineError = null, actionBanner = null) }
        scope.launch {
            when (val res = repository.fetchMeetups()) {
                is MeetupResult.Success -> applyFetchedList(res.value)
                is MeetupResult.Failure -> applyFailure(res.error)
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
        _uiState.update {
            it.copy(
                activeMeetupId = planId,
                showWithdrawConfirmation = false,
                actionBanner = null,
            )
        }
        scope.launch {
            when (val res = repository.fetchMeetupDetail(planId)) {
                is MeetupResult.Success -> mergeUpdatedMeetup(res.value)
                is MeetupResult.Failure -> applyDetailOrMutationFailure(planId, res.error)
            }
        }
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

        _uiState.update { it.copy(isSubmittingAction = true, actionBanner = null) }
        scope.launch {
            when (val res = repository.expressInterest(planId)) {
                is MeetupResult.Success -> {
                    mergeUpdatedMeetup(res.value)
                    _uiState.update { it.copy(isSubmittingAction = false) }
                }
                is MeetupResult.Failure -> {
                    _uiState.update { it.copy(isSubmittingAction = false) }
                    applyDetailOrMutationFailure(planId, res.error)
                    if (res.error is MeetupFailure.Conflict || res.error is MeetupFailure.Stale) {
                        refreshSilently(planId)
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
        if (state.isSubmittingAction ||
            target.hasUnresolvedWithdrawal ||
            requestId == null ||
            (target.status != ParticipationStatus.PENDING &&
                target.status != ParticipationStatus.APPROVED)
        ) {
            _uiState.update { it.copy(showWithdrawConfirmation = false) }
            return
        }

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
                is MeetupResult.Success -> {
                    val resolvedTerminal =
                        res.value.status == ParticipationStatus.WITHDRAWN ||
                            res.value.status == ParticipationStatus.DECLINED
                    _uiState.update { prev ->
                        val nextUnresolved = if (resolvedTerminal) {
                            prev.unresolvedPlanIds - planId
                        } else {
                            prev.unresolvedPlanIds
                        }
                        prev.copy(
                            isSubmittingAction = false,
                            unresolvedPlanIds = nextUnresolved,
                            meetups = prev.meetups.map { item ->
                                if (item.planId == planId) {
                                    res.value.copy(hasUnresolvedWithdrawal = !resolvedTerminal)
                                } else {
                                    item
                                }
                            },
                        )
                    }
                }
                is MeetupResult.Failure -> {
                    when (val err = res.error) {
                        is MeetupFailure.CommitUncertain,
                        is MeetupFailure.Offline,
                        is MeetupFailure.Contention -> {
                            // Never blindly retry after uncertain/dropped withdrawal submit.
                            _uiState.update { prev ->
                                prev.copy(
                                    isSubmittingAction = false,
                                    unresolvedPlanIds = prev.unresolvedPlanIds + planId,
                                    meetups = prev.meetups.map { item ->
                                        if (item.planId == planId) {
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
                        is MeetupFailure.Conflict, is MeetupFailure.Stale, is MeetupFailure.NotFound -> {
                            val clearGuard = err is MeetupFailure.NotFound ||
                                (err is MeetupFailure.Conflict &&
                                    (err.code == "closed" || err.code == "invalid_transition"))
                            _uiState.update { prev ->
                                prev.copy(
                                    isSubmittingAction = false,
                                    unresolvedPlanIds = if (clearGuard) {
                                        prev.unresolvedPlanIds - planId
                                    } else {
                                        prev.unresolvedPlanIds
                                    },
                                    actionBanner = when (err) {
                                        is MeetupFailure.Conflict -> err.message
                                        is MeetupFailure.Stale -> err.message
                                        is MeetupFailure.NotFound -> err.message
                                    },
                                )
                            }
                            refreshSilently(planId)
                        }
                        is MeetupFailure.AuthBlocked -> {
                            _uiState.update {
                                it.copy(isSubmittingAction = false, accessBlocked = err)
                            }
                        }
                        is MeetupFailure.Validation -> {
                            _uiState.update {
                                it.copy(isSubmittingAction = false, actionBanner = err.message)
                            }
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
                    val serverItem = res.value
                    val resolvedTerminal =
                        serverItem.status == ParticipationStatus.WITHDRAWN ||
                            serverItem.status == ParticipationStatus.DECLINED
                    _uiState.update { prev ->
                        val nextUnresolved = if (resolvedTerminal) {
                            prev.unresolvedPlanIds - planId
                        } else {
                            // Pending/approved after uncertain submission preserves the unresolved guard.
                            prev.unresolvedPlanIds + planId
                        }
                        prev.copy(
                            isSubmittingAction = false,
                            unresolvedPlanIds = nextUnresolved,
                            meetups = prev.meetups.map { item ->
                                if (item.planId == planId) {
                                    serverItem.copy(hasUnresolvedWithdrawal = !resolvedTerminal)
                                } else {
                                    item
                                }
                            },
                        )
                    }
                }
                is MeetupResult.Failure -> {
                    when (val err = res.error) {
                        is MeetupFailure.AuthBlocked -> _uiState.update {
                            it.copy(isSubmittingAction = false, accessBlocked = err)
                        }
                        else -> _uiState.update { prev ->
                            prev.copy(
                                isSubmittingAction = false,
                                actionBanner = when (err) {
                                    is MeetupFailure.Offline -> err.message
                                    is MeetupFailure.CommitUncertain -> err.message
                                    is MeetupFailure.Contention -> err.message
                                    else -> "Could not confirm status yet."
                                },
                                meetups = prev.meetups.map { item ->
                                    if (item.planId == planId) {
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
            }
        }
    }

    private suspend fun refreshSilently(planId: String) {
        when (val res = repository.fetchMeetupDetail(planId)) {
            is MeetupResult.Success -> mergeUpdatedMeetup(res.value)
            is MeetupResult.Failure -> Unit
        }
    }

    private fun applyFetchedList(fetched: List<MeetupSummary>) {
        _uiState.update { prev ->
            val nextUnresolved = prev.unresolvedPlanIds.toMutableSet()
            val merged = fetched.map { item ->
                val isTerminal = item.status == ParticipationStatus.WITHDRAWN ||
                    item.status == ParticipationStatus.DECLINED
                if (isTerminal) {
                    nextUnresolved.remove(item.planId)
                    item.copy(hasUnresolvedWithdrawal = false)
                } else {
                    item.copy(hasUnresolvedWithdrawal = item.planId in nextUnresolved)
                }
            }
            prev.copy(
                isLoading = false,
                isSubmittingAction = false,
                accessBlocked = null,
                offlineError = null,
                unresolvedPlanIds = nextUnresolved,
                meetups = merged,
            )
        }
    }

    private fun mergeUpdatedMeetup(item: MeetupSummary) {
        _uiState.update { prev ->
            val nextUnresolved = prev.unresolvedPlanIds.toMutableSet()
            val isTerminal = item.status == ParticipationStatus.WITHDRAWN ||
                item.status == ParticipationStatus.DECLINED
            if (isTerminal) {
                nextUnresolved.remove(item.planId)
            }
            val mergedItem = item.copy(
                hasUnresolvedWithdrawal = !isTerminal && (item.planId in nextUnresolved),
            )
            val exists = prev.meetups.any { it.planId == item.planId }
            val nextList = if (exists) {
                prev.meetups.map { if (it.planId == item.planId) mergedItem else it }
            } else {
                prev.meetups + mergedItem
            }
            prev.copy(
                isLoading = false,
                accessBlocked = null,
                offlineError = null,
                unresolvedPlanIds = nextUnresolved,
                meetups = nextList,
            )
        }
    }

    private fun applyFailure(failure: MeetupFailure) {
        when (failure) {
            is MeetupFailure.AuthBlocked -> _uiState.update {
                it.copy(isLoading = false, accessBlocked = failure, offlineError = null)
            }
            is MeetupFailure.Offline -> _uiState.update {
                it.copy(isLoading = false, offlineError = failure.message)
            }
            is MeetupFailure.Contention -> _uiState.update {
                it.copy(isLoading = false, actionBanner = failure.message)
            }
            is MeetupFailure.CommitUncertain -> _uiState.update {
                it.copy(isLoading = false, actionBanner = failure.message)
            }
            is MeetupFailure.Conflict -> _uiState.update {
                it.copy(isLoading = false, actionBanner = failure.message)
            }
            is MeetupFailure.Stale -> _uiState.update {
                it.copy(isLoading = false, actionBanner = failure.message)
            }
            is MeetupFailure.NotFound -> _uiState.update {
                it.copy(isLoading = false, actionBanner = failure.message)
            }
            is MeetupFailure.Validation -> _uiState.update {
                it.copy(isLoading = false, actionBanner = failure.message)
            }
        }
    }

    private fun applyDetailOrMutationFailure(planId: String, failure: MeetupFailure) {
        when (failure) {
            is MeetupFailure.AuthBlocked -> _uiState.update {
                it.copy(accessBlocked = failure)
            }
            is MeetupFailure.Offline -> _uiState.update {
                it.copy(actionBanner = failure.message)
            }
            is MeetupFailure.Conflict -> _uiState.update {
                it.copy(
                    actionBanner = when (failure.code) {
                        "full" -> "This meetup is currently full."
                        "closed" -> "This meetup is closed and no longer accepting changes."
                        "already_exists" -> "You have already submitted a request for this meetup."
                        else -> failure.message
                    },
                )
            }
            is MeetupFailure.Stale -> _uiState.update {
                it.copy(actionBanner = failure.message)
            }
            is MeetupFailure.NotFound -> _uiState.update { prev ->
                prev.copy(
                    actionBanner = failure.message,
                    meetups = prev.meetups.filterNot { it.planId == planId },
                    activeMeetupId = if (prev.activeMeetupId == planId) null else prev.activeMeetupId,
                )
            }
            is MeetupFailure.CommitUncertain -> _uiState.update {
                it.copy(actionBanner = failure.message)
            }
            is MeetupFailure.Contention -> _uiState.update {
                it.copy(actionBanner = failure.message)
            }
            is MeetupFailure.Validation -> _uiState.update {
                it.copy(actionBanner = failure.message)
            }
        }
    }
}
