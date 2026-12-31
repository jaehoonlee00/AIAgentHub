"""종단 시험을 고른 것이 빠뜨리는 시험 없이 맞는 구성에서 도는지 확인한다."""

import pytest
from aiagenthub_evals.parts import part_of, runs_in


@pytest.mark.parametrize("total", [1, 2, 3, 4])
@pytest.mark.parametrize("count", [0, 1, 7, 109])
def test_parts_cover_every_item_exactly_once(total: int, count: int) -> None:
    items = list(range(count))
    chosen = []
    for number in range(1, total + 1):
        mine, rest = part_of(items, f"{number}/{total}")
        assert sorted([*mine, *rest]) == items
        assert abs(len(mine) - count / total) < 1
        chosen += mine
    assert sorted(chosen) == items


@pytest.mark.parametrize("part", ["", "2", "0/3", "4/3", "1/0", "-1/3", "1/3 ", "a/b", "1/3/3"])
def test_wrong_part_is_an_error(part: str) -> None:
    """잘못 준 값이 시험을 조용히 빼지 않는다."""
    with pytest.raises(ValueError, match="E2E_PART"):
        part_of([1, 2, 3], part)


def test_every_test_runs_in_its_stage() -> None:
    """make e2e는 1과 2-own을 잇달아 돌린다. 어느 표시의 시험도 빠지지 않는다."""
    marks = [(), ("stage1_only",), ("stage2_only",), ("both_stages",)]
    chosen = {choice: [runs_in(mark, choice) for mark in marks] for choice in ("1", "2", "2-own")}
    assert chosen == {
        "1": [True, True, False, True],
        "2": [True, False, True, True],
        "2-own": [False, False, True, True],
    }
    with pytest.raises(ValueError, match="E2E_STAGE"):
        runs_in((), "3")
