"""종단 시험에서 이번에 돌릴 것을 고른다.

구성(E2E_STAGE)마다 도는 시험을 고르고, 여럿으로 나눠 함께 돌릴 때는 그 가운데 한 몫(E2E_PART)을
고른다. CI가 E2E_PART=2/4 make e2e로 부른다.
"""

import re
from collections.abc import Collection

# 시험에 붙이는 표시. 없으면 단계 1에서 돌고, 단계 2의 구성에서 모두 돌릴 때(E2E_STAGE=2)도 돈다.
STAGE1_ONLY, STAGE2_ONLY, BOTH_STAGES = "stage1_only", "stage2_only", "both_stages"
# E2E_STAGE의 값과 그때의 구성. 2-own은 단계 2의 구성에서만 볼 수 있는 것을 고른다.
STAGES = {"1": 1, "2": 2, "2-own": 2}


def runs_in(marks: Collection[str], choice: str) -> bool:
    """이 표시의 시험이 E2E_STAGE가 choice일 때 도는가."""
    if choice not in STAGES:
        raise ValueError(f"E2E_STAGE는 {', '.join(STAGES)} 가운데 하나다. 받은 값: {choice!r}")
    if choice == "1":
        return STAGE2_ONLY not in marks
    if choice == "2":
        return STAGE1_ONLY not in marks
    return STAGE2_ONLY in marks or BOTH_STAGES in marks


def part_of[T](items: list[T], part: str) -> tuple[list[T], list[T]]:
    """모은 차례대로 하나씩 돌아가며 나눈다. 고른 것과 나머지를 준다.

    새 시험도 따로 등록하지 않고 어느 한 몫에 든다. 파일 하나의 시험이 여러 몫에 흩어진다.
    """
    match = re.fullmatch(r"([1-9]\d*)/([1-9]\d*)", part, re.ASCII)
    if not match or int(match[1]) > int(match[2]):
        raise ValueError(f"E2E_PART는 '몫/전체'다(예: 2/4). 받은 값: {part!r}")
    number, total = int(match[1]), int(match[2])
    chosen, rest = [], []
    for index, item in enumerate(items):
        (chosen if index % total == number - 1 else rest).append(item)
    return chosen, rest
