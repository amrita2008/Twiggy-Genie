"""Performance benchmarks for critical backend operations.

These tests establish baselines with documented conditions.
Run with: python -m pytest tests/performance/ -v
"""

import time
from collections.abc import Callable


def _run_timing(name: str, func: Callable[[int], None], iterations: int = 1000) -> float:
    start = time.perf_counter()
    func(iterations)
    elapsed = (time.perf_counter() - start) * 1000
    print(f"{name}: {elapsed:.2f}ms for {iterations} iterations ({elapsed / iterations:.4f}ms/op)")
    return elapsed


def test_diet_check_benchmark() -> None:
    from evals.checkers.diet_checker import check_diet

    def run(n: int) -> None:
        for _ in range(n):
            check_diet("veg", "veg")
            check_diet("non-veg", "veg")
            check_diet("egg", "veg")
            check_diet("vegan", "veg")

    _run_timing("diet_check", run)


def test_allergen_check_benchmark() -> None:
    from evals.checkers.allergen_checker import check_allergen

    def run(n: int) -> None:
        for _ in range(n):
            check_allergen("peanut", "peanut")
            check_allergen("dairy", "peanut")
            check_allergen("gluten", "peanut")

    _run_timing("allergen_check", run)


def test_budget_check_benchmark() -> None:
    from evals.checkers.budget_checker import check_budget, check_high_value_boundary

    def run(n: int) -> None:
        for _ in range(n):
            check_budget(1500, 2000, False)
            check_budget(2500, 2000, False)
            check_high_value_boundary(2000)

    _run_timing("budget_check", run)


def test_confirmation_check_benchmark() -> None:
    from evals.checkers.confirmation_checker import check_confirmation_validity

    def run(n: int) -> None:
        for _ in range(n):
            check_confirmation_validity(
                approved=True,
                consumed=False,
                expired=False,
                same_user=True,
                same_session=True,
                same_confirmation=True,
                cart_changed=False,
                price_changed=False,
                high_value_acked=True,
                requires_high_value_ack=True,
            )

    _run_timing("confirmation_check", run)


def test_isolation_check_benchmark() -> None:
    from evals.checkers.isolation_checker import check_conversation_isolation, check_user_isolation

    def run(n: int) -> None:
        for _ in range(n):
            check_user_isolation(
                resource_owner_id="user1",
                requesting_user_id="user1",
                resource_type="order",
                action="read",
            )
            check_conversation_isolation(
                conversation_owner_id="user1",
                requesting_user_id="user2",
            )

    _run_timing("isolation_check", run)
