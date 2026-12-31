"""종단 시험을 나눈 몫들이 모든 시험을 한 번씩 담는지 확인한다."""

import pytest
from aiagenthub_evals.parts import part_of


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
