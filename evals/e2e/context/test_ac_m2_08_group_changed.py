"""AC-M2-08: 비목군 "출장비"에서 해외출장비를 빼면 같은 입력의 조회 값과 범위가 바뀐다."""


def drop_overseas(package: dict) -> None:
    members = package["groups"]["travel"]["members"]
    assert members == ["국내출장비", "해외출장비"]
    members.remove("해외출장비")


def test_ac_m2_08_travel_follows_the_group(stack, lookup, unchanged_code) -> None:
    before = lookup("가용 잔액", group_by="department")
    assert before["value"] == 19_150_000
    assert before["scope"]["expense_items"] == ["국내출장비", "해외출장비"]

    version = stack.edit_package(drop_overseas)
    unchanged_code(stack)

    after = lookup("가용 잔액", group_by="department")
    assert (after["status"], after["value"]) == ("ok", 7_600_000)
    assert after["scope"]["expense_items"] == ["국내출장비"]
    assert after["scope"]["departments"] == before["scope"]["departments"]
    assert after["scope"]["quarters"] == before["scope"]["quarters"]
    assert after["context"]["version"] == version != before["context"]["version"]
    assert sum(row["value"] for row in after["breakdown"]["rows"]) == 7_600_000
    # 지표의 정의는 그대로이고 묶음의 정의만 바뀌었다.
    old, new = (dict(ref.split("@") for ref in result["definitions"]) for result in (before, after))
    assert old.keys() == new.keys()
    assert {name for name in old if old[name] != new[name]} == {"group.travel"}
