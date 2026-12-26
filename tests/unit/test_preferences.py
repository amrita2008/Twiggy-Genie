"""Unit tests for the preferences service."""

from __future__ import annotations

from typing import Any


class _FakeRow:
    def __init__(self, data: tuple[Any, ...]) -> None:
        self._data = data

    @property
    def dish_id(self) -> Any:
        return self._data[0]

    @property
    def dish_name(self) -> Any:
        return self._data[1]

    @property
    def restaurant_id(self) -> Any:
        return self._data[2]

    @property
    def restaurant_name(self) -> Any:
        return self._data[3]

    @property
    def order_count(self) -> Any:
        return self._data[4]

    @property
    def last_ordered_at(self) -> None:
        return None


class _FakeResult:
    def __init__(self, rows: list[tuple[Any, ...]]) -> None:
        self.rows_data = [_FakeRow(r) for r in rows]

    def all(self) -> list[_FakeRow]:
        return self.rows_data


class _FakeSession:
    def __init__(self, rows: list[tuple[Any, ...]]) -> None:
        self._rows = rows

    async def execute(self, stmt: Any) -> _FakeResult:
        return _FakeResult(self._rows)

    async def commit(self) -> None:
        pass

    async def rollback(self) -> None:
        pass

    async def scalar(self, stmt: Any) -> None:
        return None


def _make_fake_session(rows: list[tuple[Any, ...]]) -> _FakeSession:
    """Create a fake session that returns rows from execute()."""
    return _FakeSession(rows)


class TestPreferences:
    async def test_no_order_history(self) -> None:
        from app.services.preferences import get_preferences

        session = _make_fake_session([])
        result = await get_preferences(session, user_id="user_123", top_n=5)  # type: ignore[arg-type]
        assert result["top_dishes"] == []
        assert result["top_restaurants"] == []
        assert result["total_orders"] == 0

    async def test_with_order_history(self) -> None:
        from app.services.preferences import get_preferences

        rows: list[tuple[Any, ...]] = [
            ("dish_1", "Paneer Tikka", "rest_1", "Restaurant A", 3),
            ("dish_2", "Butter Naan", "rest_1", "Restaurant A", 2),
            ("dish_3", "Masala Dosa", "rest_2", "Restaurant B", 1),
        ]
        session = _make_fake_session(rows)
        result = await get_preferences(session, user_id="user_123", top_n=5)  # type: ignore[arg-type]

        assert len(result["top_dishes"]) == 3
        dish_names = [d["name"] for d in result["top_dishes"]]
        assert "Paneer Tikka" in dish_names
        assert "Butter Naan" in dish_names
        assert "Masala Dosa" in dish_names

        assert len(result["top_restaurants"]) == 2
        rest_names = [r["name"] for r in result["top_restaurants"]]
        assert "Restaurant A" in rest_names
        assert "Restaurant B" in rest_names

        assert result["total_orders"] == 3

    async def test_empty_user_id(self) -> None:
        from app.services.preferences import get_preferences

        session = _make_fake_session([])
        result = await get_preferences(session, user_id="", top_n=5)  # type: ignore[arg-type]
        assert result["top_dishes"] == []
        assert result["top_restaurants"] == []
        assert result["total_orders"] == 0

    async def test_summary_no_history(self) -> None:
        from app.services.preferences import get_user_preference_summary

        session = _make_fake_session([])
        summary = await get_user_preference_summary(session, user_id="user_123")  # type: ignore[arg-type]
        assert summary["dish_summary"] == "no order history"
        assert summary["restaurant_summary"] == "no restaurant history"
        assert summary["total_orders"] == 0

    async def test_summary_with_history(self) -> None:
        from app.services.preferences import get_user_preference_summary

        rows: list[tuple[Any, ...]] = [
            ("dish_1", "Paneer Tikka", "rest_1", "Restaurant A", 3),
            ("dish_2", "Butter Naan", "rest_1", "Restaurant A", 2),
        ]
        session = _make_fake_session(rows)
        summary = await get_user_preference_summary(session, user_id="user_123")  # type: ignore[arg-type]
        assert "Paneer Tikka" in summary["dish_summary"]
        assert "Butter Naan" in summary["dish_summary"]
        assert "from Restaurant A" in summary["restaurant_summary"]
        assert summary["total_orders"] == 2
