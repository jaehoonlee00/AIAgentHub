"""종단 시험을 여럿으로 나눠 함께 돌릴 때 한 몫을 고른다. CI가 쓴다(E2E_PART=2/3 make e2e)."""

import re


def part_of[T](items: list[T], part: str) -> tuple[list[T], list[T]]:
    """모은 차례대로 하나씩 돌아가며 나눈다. 고른 것과 나머지를 준다.

    새 시험도 따로 등록하지 않고 어느 한 몫에 든다. 파일 하나의 시험이 여러 몫에 흩어진다.
    """
    match = re.fullmatch(r"([1-9]\d*)/([1-9]\d*)", part, re.ASCII)
    if not match or int(match[1]) > int(match[2]):
        raise ValueError(f"E2E_PART는 '몫/전체'다(예: 2/3). 받은 값: {part!r}")
    number, total = int(match[1]), int(match[2])
    chosen, rest = [], []
    for index, item in enumerate(items):
        (chosen if index % total == number - 1 else rest).append(item)
    return chosen, rest
