"""
Unit tests for the pure split engine.
No database, no providers, no I/O of any kind.
"""
from datetime import datetime, timezone

import pytest

from app.core.enums import (
    AllocationMethod,
    DestinationType,
    SplitExecutionStatus,
    SplitRuleExecutionStatus,
)
from app.modules.split_engine.engine import SplitRuleInput, compute_split_plan

NOW = datetime(2024, 1, 1, tzinfo=timezone.utc)


def make_rule(
    id: str = "rule-1",
    name: str = "Test Rule",
    destination_id: str = "dest-1",
    allocation_method: AllocationMethod = AllocationMethod.FIXED,
    allocation_value: int = 100_000_00,  # ₦100,000 in kobo
    priority: int = 1,
    created_at: datetime = NOW,
) -> SplitRuleInput:
    return SplitRuleInput(
        id=id,
        name=name,
        destination_type=DestinationType.WALLET,
        destination_id=destination_id,
        destination_name=name,
        allocation_method=allocation_method,
        allocation_value=allocation_value,
        priority=priority,
        created_at=created_at,
    )


class TestComputeSplitPlan:

    def test_single_fixed_rule_fully_funded(self):
        salary = 600_000_00  # ₦600,000
        rules = [make_rule(allocation_value=100_000_00)]
        plan = compute_split_plan(salary, salary, rules)

        assert plan.total_allocated_kobo == 100_000_00
        assert plan.remaining_kobo == 500_000_00
        assert plan.overall_status == SplitExecutionStatus.SUCCESSFUL
        assert plan.allocations[0].status == SplitRuleExecutionStatus.SUCCESSFUL

    def test_single_fixed_rule_insufficient_funds(self):
        salary = 50_000_00  # ₦50,000 — less than the rule needs
        rules = [make_rule(allocation_value=100_000_00)]
        plan = compute_split_plan(salary, salary, rules)

        assert plan.total_allocated_kobo == 0
        assert plan.remaining_kobo == 50_000_00
        assert plan.overall_status == SplitExecutionStatus.FAILED
        assert plan.allocations[0].status == SplitRuleExecutionStatus.SKIPPED_INSUFFICIENT_FUNDS

    def test_percentage_rule_uses_original_salary_as_base(self):
        salary = 600_000_00  # ₦600,000
        # 10% = 1000 basis points
        rules = [make_rule(
            allocation_method=AllocationMethod.PERCENTAGE,
            allocation_value=1000,
        )]
        plan = compute_split_plan(salary, salary, rules)

        # 10% of 600,000 = 60,000
        assert plan.allocations[0].requested_amount_kobo == 60_000_00
        assert plan.allocations[0].actual_amount_kobo == 60_000_00
        assert plan.total_allocated_kobo == 60_000_00

    def test_percentage_calculation_uses_floor_division(self):
        """Floor division must never cause over-allocation."""
        salary = 100_000_01  # Odd amount
        # 33.33% = 3333 basis points
        rules = [make_rule(
            allocation_method=AllocationMethod.PERCENTAGE,
            allocation_value=3333,
        )]
        plan = compute_split_plan(salary, salary, rules)
        allocated = plan.allocations[0].actual_amount_kobo
        # Must never exceed salary
        assert allocated <= salary
        # Must be floor of exact calculation
        expected = (salary * 3333) // 10000
        assert allocated == expected

    def test_percentage_base_does_not_reduce_after_first_rule(self):
        """
        Percentage rules must calculate from the original salary,
        not from whatever is left after prior rules.
        """
        salary = 600_000_00
        rules = [
            make_rule(
                id="r1", priority=1,
                allocation_value=200_000_00,  # Fixed ₦200,000
            ),
            make_rule(
                id="r2", priority=2,
                allocation_method=AllocationMethod.PERCENTAGE,
                allocation_value=1000,  # 10% of original salary
            ),
        ]
        plan = compute_split_plan(salary, salary, rules)

        # Second rule: 10% of 600,000 = 60,000 (not 10% of 400,000)
        assert plan.allocations[1].requested_amount_kobo == 60_000_00
        assert plan.allocations[1].actual_amount_kobo == 60_000_00

    def test_rules_sorted_by_priority_ascending(self):
        salary = 600_000_00
        rules = [
            make_rule(id="r3", name="Rule 3", priority=3, allocation_value=30_000_00),
            make_rule(id="r1", name="Rule 1", priority=1, allocation_value=10_000_00),
            make_rule(id="r2", name="Rule 2", priority=2, allocation_value=20_000_00),
        ]
        plan = compute_split_plan(salary, salary, rules)
        priorities = [a.priority for a in plan.allocations]
        assert priorities == [1, 2, 3]

    def test_equal_priority_tie_broken_by_created_at(self):
        salary = 600_000_00
        earlier = datetime(2024, 1, 1, tzinfo=timezone.utc)
        later = datetime(2024, 1, 2, tzinfo=timezone.utc)
        rules = [
            make_rule(id="r2", name="Later Rule", priority=1, created_at=later),
            make_rule(id="r1", name="Earlier Rule", priority=1, created_at=earlier),
        ]
        plan = compute_split_plan(salary, salary, rules)
        # Earlier created rule should execute first
        assert plan.allocations[0].rule_id == "r1"
        assert plan.allocations[1].rule_id == "r2"

    def test_partially_completed_when_some_rules_skipped(self):
        salary = 600_000_00
        rules = [
            make_rule(id="r1", priority=1, allocation_value=100_000_00),
            make_rule(id="r2", priority=2, allocation_value=600_000_00),  # too much
        ]
        plan = compute_split_plan(salary, salary, rules)

        assert plan.overall_status == SplitExecutionStatus.PARTIALLY_COMPLETED
        assert plan.allocations[0].status == SplitRuleExecutionStatus.SUCCESSFUL
        assert plan.allocations[1].status == SplitRuleExecutionStatus.SKIPPED_INSUFFICIENT_FUNDS

    def test_skipped_rule_records_requested_and_available(self):
        salary = 50_000_00
        rules = [make_rule(allocation_value=100_000_00)]
        plan = compute_split_plan(salary, salary, rules)

        alloc = plan.allocations[0]
        assert alloc.requested_amount_kobo == 100_000_00
        assert alloc.actual_amount_kobo == 0
        assert alloc.available_at_execution_kobo == 50_000_00

    def test_zero_active_rules_returns_failed(self):
        plan = compute_split_plan(600_000_00, 600_000_00, [])
        assert plan.overall_status == SplitExecutionStatus.FAILED
        assert plan.total_allocated_kobo == 0

    def test_total_allocations_never_exceed_available(self):
        salary = 600_000_00
        rules = [
            make_rule(id="r1", priority=1, allocation_value=250_000_00),
            make_rule(id="r2", priority=2, allocation_value=250_000_00),
            make_rule(id="r3", priority=3, allocation_value=250_000_00),
        ]
        plan = compute_split_plan(salary, salary, rules)
        assert plan.total_allocated_kobo <= salary

    def test_mixed_fixed_and_percentage_rules(self):
        salary = 600_000_00
        rules = [
            make_rule(
                id="r1", priority=1,
                allocation_value=100_000_00,  # Fixed ₦100,000
            ),
            make_rule(
                id="r2", priority=2,
                allocation_method=AllocationMethod.PERCENTAGE,
                allocation_value=500,  # 5% of original = ₦30,000
            ),
        ]
        plan = compute_split_plan(salary, salary, rules)

        assert plan.allocations[0].actual_amount_kobo == 100_000_00
        assert plan.allocations[1].actual_amount_kobo == 30_000_00
        assert plan.total_allocated_kobo == 130_000_00
        assert plan.remaining_kobo == 470_000_00

    def test_available_kobo_less_than_salary_amount(self):
        """Run Now scenario: some funds already allocated."""
        salary = 600_000_00
        available = 300_000_00  # Half already allocated
        rules = [
            make_rule(id="r1", priority=1,
                      allocation_method=AllocationMethod.PERCENTAGE,
                      allocation_value=1000),  # 10% of salary = 60,000
        ]
        plan = compute_split_plan(salary, available, rules)
        # Percentage still uses original salary as base
        assert plan.allocations[0].requested_amount_kobo == 60_000_00
        assert plan.allocations[0].actual_amount_kobo == 60_000_00
