"""
Pure split engine — no I/O, no database, no provider calls, no side effects.

This module contains only plain Python dataclasses and one pure function.
It can be tested exhaustively without any infrastructure.

Percentage storage convention:
  allocation_value for PERCENTAGE rules is stored in basis points.
  100 basis points = 1%,  10000 basis points = 100%.
  Formula: floor(salary_amount_kobo * basis_points / 10000)
  Floor division ensures we never over-allocate due to rounding.
"""
from dataclasses import dataclass, field
from datetime import datetime

from app.core.enums import (
    AllocationMethod,
    DestinationType,
    SplitExecutionStatus,
    SplitRuleExecutionStatus,
)


@dataclass
class SplitRuleInput:
    """Read-only snapshot of a SplitRule passed into the engine."""
    id: str
    name: str
    destination_type: DestinationType
    destination_id: str
    destination_name: str
    allocation_method: AllocationMethod
    allocation_value: int          # kobo for FIXED, basis points for PERCENTAGE
    priority: int
    created_at: datetime           # used as tie-breaker for equal priorities


@dataclass
class RuleAllocation:
    """Result of evaluating one SplitRule against available funds."""
    rule_id: str
    rule_name: str
    destination_type: DestinationType
    destination_id: str
    destination_name: str
    priority: int
    allocation_method: AllocationMethod
    allocation_value: int
    requested_amount_kobo: int
    actual_amount_kobo: int
    available_at_execution_kobo: int
    status: SplitRuleExecutionStatus
    failure_reason: str | None = None


@dataclass
class SplitPlan:
    salary_amount_kobo: int
    available_kobo: int
    allocations: list[RuleAllocation] = field(default_factory=list)
    total_allocated_kobo: int = 0
    remaining_kobo: int = 0
    overall_status: SplitExecutionStatus = SplitExecutionStatus.PENDING


def compute_split_plan(
    salary_amount_kobo: int,
    available_kobo: int,
    rules: list[SplitRuleInput],
) -> SplitPlan:
    """
    Compute how a salary should be split across the given rules.

    Args:
        salary_amount_kobo: The original confirmed salary amount.
                            Used as the base for all percentage calculations.
        available_kobo:     Funds currently available for distribution.
                            May be less than salary_amount_kobo if some have
                            already been allocated (e.g. Run Now on partially
                            allocated funds).
        rules:              Active split rules. Will be sorted by priority
                            (asc) then created_at (asc) inside this function.

    Returns:
        A SplitPlan with one RuleAllocation per rule and overall totals.
    """
    # Sort: priority ascending, then creation time ascending as tie-breaker
    sorted_rules = sorted(rules, key=lambda r: (r.priority, r.created_at))

    remaining = available_kobo
    allocations: list[RuleAllocation] = []
    total_allocated = 0

    for rule in sorted_rules:
        # Calculate the requested amount for this rule
        if rule.allocation_method == AllocationMethod.FIXED:
            requested = rule.allocation_value  # already in kobo
        else:
            # PERCENTAGE: basis points → floor division never over-allocates
            requested = (salary_amount_kobo * rule.allocation_value) // 10000

        available_now = remaining

        if requested > remaining:
            # Insufficient funds — skip this rule entirely (never partial)
            allocations.append(RuleAllocation(
                rule_id=rule.id,
                rule_name=rule.name,
                destination_type=rule.destination_type,
                destination_id=rule.destination_id,
                destination_name=rule.destination_name,
                priority=rule.priority,
                allocation_method=rule.allocation_method,
                allocation_value=rule.allocation_value,
                requested_amount_kobo=requested,
                actual_amount_kobo=0,
                available_at_execution_kobo=available_now,
                status=SplitRuleExecutionStatus.SKIPPED_INSUFFICIENT_FUNDS,
                failure_reason=(
                    f"Requested {requested} kobo but only {available_now} kobo available."
                ),
            ))
        else:
            remaining -= requested
            total_allocated += requested
            allocations.append(RuleAllocation(
                rule_id=rule.id,
                rule_name=rule.name,
                destination_type=rule.destination_type,
                destination_id=rule.destination_id,
                destination_name=rule.destination_name,
                priority=rule.priority,
                allocation_method=rule.allocation_method,
                allocation_value=rule.allocation_value,
                requested_amount_kobo=requested,
                actual_amount_kobo=requested,
                available_at_execution_kobo=available_now,
                status=SplitRuleExecutionStatus.SUCCESSFUL,
            ))

    overall_status = _derive_overall_status(allocations)

    return SplitPlan(
        salary_amount_kobo=salary_amount_kobo,
        available_kobo=available_kobo,
        allocations=allocations,
        total_allocated_kobo=total_allocated,
        remaining_kobo=remaining,
        overall_status=overall_status,
    )


def _derive_overall_status(
    allocations: list[RuleAllocation],
) -> SplitExecutionStatus:
    if not allocations:
        return SplitExecutionStatus.FAILED

    statuses = {a.status for a in allocations}

    # Any pending means the overall result is not yet final
    if SplitRuleExecutionStatus.PENDING in statuses:
        return SplitExecutionStatus.PENDING

    successful = sum(
        1 for a in allocations if a.status == SplitRuleExecutionStatus.SUCCESSFUL
    )
    skipped_or_failed = sum(
        1 for a in allocations
        if a.status in (
            SplitRuleExecutionStatus.SKIPPED_INSUFFICIENT_FUNDS,
            SplitRuleExecutionStatus.FAILED,
        )
    )

    if successful == 0:
        return SplitExecutionStatus.FAILED
    if skipped_or_failed == 0:
        return SplitExecutionStatus.SUCCESSFUL
    return SplitExecutionStatus.PARTIALLY_COMPLETED
