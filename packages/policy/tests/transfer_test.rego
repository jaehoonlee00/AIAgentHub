# 정책의 시험. 진짜 자료(data/)로 docs/prd/prd-m3.md 4.3절의 표를 본다.
# 자료를 바꿔 보는 시험은 with로 사본을 준다. 시험용 자료를 data.aiagenthub.org에 파일로 두지 않는다.
package aiagenthub.transfer_test

import data.aiagenthub.transfer

org := data.aiagenthub.org

version := crypto.sha256(json.marshal(org))

allowed := {"allow": true, "data_version": version, "identity_source": "policy_data"}

denied(reason) := {"allow": false, "reason": reason, "data_version": version, "identity_source": "policy_data"}

everyone := {"fin-kim", "lead-choi", "lead-park", "lead-yoon", "lead-seo", "lead-moon", "staff-jung"}

requesters := {"fin-kim", "lead-choi"}

owner_of := {
	"영업1팀": "lead-choi",
	"영업2팀": "lead-park",
	"영업3팀": "lead-yoon",
	"개발1팀": "lead-seo",
	"개발2팀": "lead-moon",
}

request_input(id, amount) := {
	"rule": "request",
	"subject": {"id": id},
	"agent": "expense-agent",
	"tool": "request_budget_transfer",
	"arguments": {
		"from_department": "영업2팀",
		"to_department": "영업3팀",
		"expense_item": "국내출장비",
		"quarter": "2026-Q4",
		"amount": amount,
	},
}

decide_input(id, action, requested_by, from_department) := {
	"rule": "decide",
	"subject": {"id": id},
	"action": action,
	"request": {
		"request_id": "TRQ-7K2M9QXA",
		"requested_by": requested_by,
		"transfer": {
			"from_department": from_department,
			"to_department": "영업3팀",
			"expense_item": "국내출장비",
			"quarter": "2026-Q4",
			"amount": 500000,
		},
	},
}

list_input(id) := {"rule": "list", "subject": {"id": id}}

# 물음을 넣어 판정을 받는다. `규칙 with input as 물음 == 기대`로 쓰면 with가 `물음 == 기대`를
# 물음으로 삼아 언제나 참이 된다. 그래서 판정을 먼저 받고 그다음에 견준다.
ask_request(question) := answer if {
	answer := transfer.request with input as question
}

ask_decide(question) := answer if {
	answer := transfer.decide with input as question
}

ask_list(question) := answer if {
	answer := transfer.list with input as question
}

# --- 자료가 표와 같다

test_data_has_exactly_the_seven_users if {
	object.keys(org.users) == everyone
	org.identity_source == "policy_data"
	org.transfer.per_request_limit == 3000000
}

# --- 신청

test_request_allowed_for_finance_officers if {
	every id in requesters {
		ask_request(request_input(id, 500000)) == allowed
	}
}

test_request_denied_for_everyone_else if {
	every id in everyone - requesters {
		ask_request(request_input(id, 500000)) == denied("not_requester")
	}
}

test_request_at_the_limit_is_allowed if {
	ask_request(request_input("fin-kim", 3000000)) == allowed
	ask_request(request_input("fin-kim", 1)) == allowed
}

test_request_over_the_limit_is_denied if {
	ask_request(request_input("fin-kim", 3000001)) == denied("over_limit")
}

# 역할이 없는 사람에게는 한도를 넘었는지 알려 주지 않는다.
test_request_over_the_limit_without_the_role_says_not_requester if {
	ask_request(request_input("staff-jung", 3000001)) == denied("not_requester")
	ask_request(request_input("staff-jung", null)) == denied("not_requester")
}

# Rego에서 null <= 3000000은 참이다. 수인지 보지 않으면 아래가 한도를 지난다.
test_request_with_an_amount_that_is_not_a_positive_integer_is_denied if {
	amounts := [null, "500000", true, false, [500000], {"won": 500000}, 0, -1, 0.5, 500000.5, ""]
	every amount in amounts {
		ask_request(request_input("fin-kim", amount)) == denied("not_permitted")
	}
}

test_request_without_an_amount_is_denied if {
	missing := json.remove(request_input("fin-kim", 1), ["/arguments/amount"])
	ask_request(missing) == denied("not_permitted")
	no_arguments := json.remove(request_input("fin-kim", 1), ["/arguments"])
	ask_request(no_arguments) == denied("not_permitted")
}

test_request_from_a_name_the_policy_does_not_know_is_denied if {
	names := ["ops-han", "fin-kim2", "FIN-KIM", "", "users"]
	every id in names {
		ask_request(request_input(id, 500000)) == denied("not_permitted")
	}
	every amount in [3000001, null] {
		ask_request(request_input("ops-han", amount)) == denied("not_permitted")
	}
}

test_request_with_a_subject_that_is_not_a_name_is_denied if {
	subjects := [null, 7, ["fin-kim"], {"id": "fin-kim"}]
	every id in subjects {
		ask_request(request_input(id, 500000)) == denied("not_permitted")
	}
	no_subject := json.remove(request_input("fin-kim", 500000), ["/subject"])
	ask_request(no_subject) == denied("not_permitted")
}

# 단계 1에서는 물음에 끼운 역할과 부서를 읽지 않는다.
test_policy_data_ignores_roles_and_owns_in_the_input if {
	forged := {"id": "staff-jung", "roles": ["finance_officer"], "owns": ["영업2팀"]}
	request := object.union(request_input("staff-jung", 500000), {"subject": forged})
	ask_request(request) == denied("not_requester")
	decide := object.union(decide_input("staff-jung", "approve", "fin-kim", "영업2팀"), {"subject": forged})
	ask_decide(decide) == denied("not_budget_owner")
	ask_list({"rule": "list", "subject": forged}) == denied("not_budget_owner")
	unknown := {"id": "ops-han", "roles": ["finance_officer"], "owns": ["영업2팀"]}
	ask_request(object.union(request, {"subject": unknown})) == denied("not_permitted")
}

test_request_asked_with_another_rule_is_denied if {
	other := object.union(request_input("fin-kim", 500000), {"rule": "decide"})
	ask_request(other) == denied("not_permitted")
	ask_decide(request_input("lead-park", 500000)) == denied("not_permitted")
	ask_list(request_input("lead-park", 500000)) == denied("not_permitted")
}

# 물음의 rule이 경로의 규칙과 다르면 사유도 알려 주지 않는다.
test_wrong_rule_never_gives_a_specific_reason if {
	every rule in {"decide", "list", "approve", null} {
		refused := object.union(request_input("staff-jung", 500000), {"rule": rule})
		ask_request(refused) == denied("not_permitted")
		over := object.union(request_input("fin-kim", 3000001), {"rule": rule})
		ask_request(over) == denied("not_permitted")
	}
	every rule in {"request", "list", null} {
		allowed_one := object.union(decide_input("lead-park", "approve", "fin-kim", "영업2팀"), {"rule": rule})
		ask_decide(allowed_one) == denied("not_permitted")
		stranger := object.union(decide_input("lead-yoon", "approve", "fin-kim", "영업2팀"), {"rule": rule})
		ask_decide(stranger) == denied("not_permitted")
		own := object.union(decide_input("lead-choi", "approve", "lead-choi", "영업1팀"), {"rule": rule})
		ask_decide(own) == denied("not_permitted")
	}
	every rule in {"request", "decide", null} {
		ask_list({"rule": rule, "subject": {"id": "lead-park"}}) == denied("not_permitted")
		ask_list({"rule": rule, "subject": {"id": "fin-kim"}}) == denied("not_permitted")
	}
	ask_request(json.remove(request_input("staff-jung", 500000), ["/rule"])) == denied("not_permitted")
	ask_list({"subject": {"id": "fin-kim"}}) == denied("not_permitted")
}

# AC-M3-05. 자료의 한도만 바꾼 사본. 판정이 바뀌고 자료의 판도 바뀐다.
test_limit_comes_from_the_data if {
	lowered := json.patch(org, [{"op": "replace", "path": "/transfer/per_request_limit", "value": 2000000}])
	lowered_version := crypto.sha256(json.marshal(lowered))
	lowered_version != version
	at := transfer.request with input as request_input("fin-kim", 2000000) with data.aiagenthub.org as lowered
	at == {"allow": true, "data_version": lowered_version, "identity_source": "policy_data"}
	over := transfer.request with input as request_input("fin-kim", 2000001) with data.aiagenthub.org as lowered
	over == {"allow": false, "reason": "over_limit", "data_version": lowered_version, "identity_source": "policy_data"}
	ask_request(request_input("fin-kim", 2000001)) == allowed
}

test_limit_that_is_not_a_positive_integer_denies_every_request if {
	limits := [null, "3000000", true, 0, -1, 3000000.5, [3000000]]
	every limit in limits {
		broken := json.patch(org, [{"op": "replace", "path": "/transfer/per_request_limit", "value": limit}])
		result := transfer.request with input as request_input("fin-kim", 1) with data.aiagenthub.org as broken
		result.allow == false
		result.reason == "not_permitted"
	}
	missing := json.remove(org, ["/transfer"])
	result := transfer.request with input as request_input("fin-kim", 1) with data.aiagenthub.org as missing
	result.allow == false
}

# --- 승인과 거절

test_decide_allowed_only_for_the_owner_of_the_sending_department if {
	every department, owner in owner_of {
		every id in everyone {
			every action in {"approve", "reject"} {
				result := transfer.decide with input as decide_input(id, action, "fin-kim", department)
				result == expected_decision(id, owner)
			}
		}
	}
}

expected_decision(id, owner) := allowed if id == owner

expected_decision(id, owner) := denied("not_budget_owner") if id != owner

# 받는 부서의 책임자는 하지 못한다. decide_input의 받는 부서는 영업3팀이다.
test_decide_denied_for_the_owner_of_the_receiving_department if {
	ask_decide(decide_input("lead-yoon", "approve", "fin-kim", "영업2팀")) == denied("not_budget_owner")
}

test_decide_denied_for_own_request if {
	every action in {"approve", "reject"} {
		ask_decide(decide_input("lead-choi", action, "lead-choi", "영업1팀")) == denied("self_approval")
	}
}

# 책임자가 아닌 부서에서 보내는 자기 신청은 책임자가 아니라는 사유가 먼저다.
test_decide_own_request_from_another_department_says_not_budget_owner if {
	ask_decide(decide_input("lead-choi", "approve", "lead-choi", "영업2팀")) == denied("not_budget_owner")
	ask_decide(decide_input("fin-kim", "approve", "fin-kim", "영업2팀")) == denied("not_budget_owner")
}

test_decide_by_others_on_a_request_from_an_owner_is_allowed if {
	ask_decide(decide_input("lead-park", "approve", "lead-choi", "영업2팀")) == allowed
}

test_decide_from_a_name_the_policy_does_not_know_is_denied if {
	ask_decide(decide_input("ops-han", "approve", "ops-han", "영업2팀")) == denied("not_permitted")
	ask_decide(decide_input("ops-han", "approve", "fin-kim", "영업2팀")) == denied("not_permitted")
}

test_decide_on_a_department_nobody_owns_is_denied if {
	every id in everyone {
		ask_decide(decide_input(id, "approve", "fin-kim", "영업9팀")) == denied("not_budget_owner")
	}
}

test_decide_with_missing_or_malformed_parts_is_denied if {
	good := decide_input("lead-park", "approve", "fin-kim", "영업2팀")
	ask_decide(good) == allowed
	removed := ["/action", "/request", "/request/requested_by", "/request/transfer", "/request/transfer/from_department", "/request/transfer/amount", "/subject"]
	every path in removed {
		result := transfer.decide with input as json.remove(good, [path])
		result == denied("not_permitted")
	}
	replaced := [
		["/action", "execute"],
		["/action", null],
		["/request/requested_by", null],
		["/request/requested_by", ["fin-kim"]],
		["/request/transfer/from_department", null],
		["/request/transfer/from_department", ["영업2팀"]],
		["/request/transfer/amount", null],
		["/request/transfer/amount", "500000"],
		["/request/transfer/amount", 0],
		["/request/transfer/amount", 0.5],
		["/subject/id", null],
	]
	every pair in replaced {
		patched := json.patch(good, [{"op": "replace", "path": pair[0], "value": pair[1]}])
		result := transfer.decide with input as patched
		result == denied("not_permitted")
	}
}

# 승인에서는 한도를 다시 보지 않는다. 한도는 접수할 때의 규칙이다.
test_decide_does_not_recheck_the_limit if {
	large := json.patch(
		decide_input("lead-park", "approve", "fin-kim", "영업2팀"),
		[{"op": "replace", "path": "/request/transfer/amount", "value": 3000001}],
	)
	ask_decide(large) == allowed
}

# --- 목록

test_list_returns_the_departments_of_an_owner if {
	every department, owner in owner_of {
		ask_list(list_input(owner)) == {"allow": true, "departments": [department], "data_version": version, "identity_source": "policy_data"}
	}
}

test_list_denied_for_those_who_own_nothing if {
	every id in {"fin-kim", "staff-jung"} {
		ask_list(list_input(id)) == denied("not_budget_owner")
	}
}

test_list_from_a_name_the_policy_does_not_know_is_denied if {
	ask_list(list_input("ops-han")) == denied("not_permitted")
	ask_list({"rule": "list"}) == denied("not_permitted")
}

test_list_returns_every_department_in_order if {
	two := json.patch(org, [{"op": "replace", "path": "/users/lead-park/owns", "value": ["영업3팀", "영업2팀"]}])
	result := transfer.list with input as list_input("lead-park") with data.aiagenthub.org as two
	result.departments == ["영업2팀", "영업3팀"]
}

# --- 처리 기록의 조회. 신청한 사람, 보내는 부서의 책임자, 운영자(ADR-0019)

view_input(id, requested_by, from_department) := {
	"rule": "view",
	"subject": {"id": id},
	"request": {
		"request_id": "TRQ-7K2M9QXA",
		"requested_by": requested_by,
		"from_department": from_department,
	},
}

missing_view(id) := {"rule": "view", "subject": {"id": id}, "request": null}

ask_view(question) := answer if {
	answer := transfer.view with input as question
}

# 모든 사람과 모든 부서. 신청한 사람과 보내는 부서의 책임자 말고는 아무도 보지 못한다.
test_view_allowed_only_for_the_requester_and_the_owner if {
	every department, owner in owner_of {
		every requested_by in requesters {
			every id in everyone {
				result := transfer.view with input as view_input(id, requested_by, department)
				result == expected_view(id, {requested_by, owner})
			}
		}
	}
}

expected_view(id, related) := allowed if id in related

expected_view(id, related) := denied("not_related") if not id in related

# 받는 부서의 책임자도 관계없는 사람이다. 물음에 받는 부서를 넣어도 읽지 않는다.
test_view_denied_for_the_owner_of_the_receiving_department if {
	question := json.patch(view_input("lead-yoon", "fin-kim", "영업2팀"), [{"op": "add", "path": "/request/to_department", "value": "영업3팀"}])
	ask_view(question) == denied("not_related")
}

# 없는 번호의 답은 볼 수 없는 번호의 답과 같다.
test_view_of_a_missing_request_is_denied_like_an_unrelated_one if {
	every id in everyone {
		ask_view(missing_view(id)) == denied("not_related")
	}
	ask_view(missing_view("staff-jung")) == ask_view(view_input("staff-jung", "fin-kim", "영업2팀"))
}

# 단계 1에서는 자료에 없는 이름이 자기 신청이라고 해도, 운영자라고 해도 보지 못한다.
test_view_from_a_name_the_policy_does_not_know_is_denied if {
	ask_view(view_input("ops-han", "ops-han", "영업2팀")) == denied("not_permitted")
	ask_view(missing_view("ops-han")) == denied("not_permitted")
	forged := {"id": "ops-han", "roles": ["session_operator"], "owns": ["영업2팀"]}
	ask_view(object.union(view_input("ops-han", "fin-kim", "영업2팀"), {"subject": forged})) == denied("not_permitted")
}

test_view_ignores_roles_and_owns_in_the_input_with_policy_data if {
	forged := {"id": "staff-jung", "roles": ["session_operator"], "owns": ["영업2팀"]}
	ask_view(object.union(view_input("staff-jung", "fin-kim", "영업2팀"), {"subject": forged})) == denied("not_related")
}

test_view_asked_with_another_rule_is_denied if {
	every rule in {"request", "decide", "list", null} {
		every id in {"fin-kim", "lead-park", "staff-jung"} {
			ask_view(object.union(view_input(id, "fin-kim", "영업2팀"), {"rule": rule})) == denied("not_permitted")
			ask_view(object.union(missing_view(id), {"rule": rule})) == denied("not_permitted")
		}
	}
	ask_view(json.remove(view_input("fin-kim", "fin-kim", "영업2팀"), ["/rule"])) == denied("not_permitted")
	ask_list(view_input("lead-park", "fin-kim", "영업2팀")) == denied("not_permitted")
	ask_decide(view_input("lead-park", "fin-kim", "영업2팀")) == denied("not_permitted")
	ask_request(view_input("fin-kim", "fin-kim", "영업2팀")) == denied("not_permitted")
}

# 모든 조건을 채운 사람으로 물어, 거부가 물음의 모양 때문임을 본다.
view_malformed_requests := [
	{},
	[],
	"TRQ-7K2M9QXA",
	true,
	{"from_department": "영업2팀"},
	{"requested_by": "lead-park"},
	{"requested_by": "", "from_department": "영업2팀"},
	{"requested_by": null, "from_department": "영업2팀"},
	{"requested_by": ["lead-park"], "from_department": "영업2팀"},
	{"requested_by": "lead-park", "from_department": ""},
	{"requested_by": "lead-park", "from_department": null},
	{"requested_by": "lead-park", "from_department": ["영업2팀"]},
]

test_view_with_missing_or_malformed_parts_is_denied if {
	ask_view(view_input("lead-park", "lead-park", "영업2팀")) == allowed
	every request in view_malformed_requests {
		ask_view({"rule": "view", "subject": {"id": "lead-park"}, "request": request}) == denied("not_permitted")
	}
	ask_view({"rule": "view", "subject": {"id": "lead-park"}}) == denied("not_permitted")
	ask_view({"rule": "view", "request": null}) == denied("not_permitted")
}

# --- 단계 2. 역할과 부서를 물음에서 읽는다. 단계 2의 자료(data-token/)와 같은 값이다(integration/이 견준다).

token_org := {"identity_source": "token", "transfer": {"per_request_limit": 3000000}, "users": {}}

token_version := crypto.sha256(json.marshal(token_org))

subject(id, roles, owns) := {"id": id, "roles": roles, "owns": owns}

test_token_reads_roles_from_the_input if {
	officer := object.union(request_input("fin-kim", 500000), {"subject": subject("fin-kim", ["finance_officer"], [])})
	result := transfer.request with input as officer with data.aiagenthub.org as token_org
	result == {"allow": true, "data_version": token_version, "identity_source": "token"}
	staff := object.union(request_input("fin-kim", 500000), {"subject": subject("fin-kim", [], [])})
	refused := transfer.request with input as staff with data.aiagenthub.org as token_org
	refused == {"allow": false, "reason": "not_requester", "data_version": token_version, "identity_source": "token"}
	over := object.union(request_input("fin-kim", 3000001), {"subject": subject("fin-kim", ["finance_officer"], [])})
	limited := transfer.request with input as over with data.aiagenthub.org as token_org
	limited.reason == "over_limit"
}

test_token_reads_owns_from_the_input if {
	owner := subject("lead-park", [], ["영업2팀"])
	decide := object.union(decide_input("lead-park", "approve", "fin-kim", "영업2팀"), {"subject": owner})
	result := transfer.decide with input as decide with data.aiagenthub.org as token_org
	result == {"allow": true, "data_version": token_version, "identity_source": "token"}
	own := object.union(decide_input("lead-park", "approve", "lead-park", "영업2팀"), {"subject": owner})
	refused := transfer.decide with input as own with data.aiagenthub.org as token_org
	refused.reason == "self_approval"
	other := object.union(decide_input("lead-park", "approve", "fin-kim", "영업1팀"), {"subject": owner})
	elsewhere := transfer.decide with input as other with data.aiagenthub.org as token_org
	elsewhere.reason == "not_budget_owner"
	listed := transfer.list with input as {"rule": "list", "subject": owner} with data.aiagenthub.org as token_org
	listed == {"allow": true, "departments": ["영업2팀"], "data_version": token_version, "identity_source": "token"}
}

# 토큰에 역할이나 부서가 실리지 않았으면 역할도 부서도 없는 사람이다(ADR-T104-01, ADR-0017).
test_token_without_roles_or_owns_has_none if {
	bare := request_input("fin-kim", 500000)
	result := transfer.request with input as bare with data.aiagenthub.org as token_org
	result == {"allow": false, "reason": "not_requester", "data_version": token_version, "identity_source": "token"}
	over := transfer.request with input as request_input("fin-kim", 3000001) with data.aiagenthub.org as token_org
	over.reason == "not_requester"
	decide := decide_input("lead-park", "approve", "fin-kim", "영업2팀")
	refused := transfer.decide with input as decide with data.aiagenthub.org as token_org
	refused == {"allow": false, "reason": "not_budget_owner", "data_version": token_version, "identity_source": "token"}
	listed := transfer.list with input as list_input("lead-park") with data.aiagenthub.org as token_org
	listed == {"allow": false, "reason": "not_budget_owner", "data_version": token_version, "identity_source": "token"}
}

# 한쪽만 실린 물음. 실린 쪽은 그대로 읽고 빠진 쪽은 없는 것으로 읽는다.
test_token_with_only_roles_or_only_owns if {
	officer := json.patch(request_input("fin-kim", 500000), [{"op": "add", "path": "/subject/roles", "value": ["finance_officer"]}])
	requested := transfer.request with input as officer with data.aiagenthub.org as token_org
	requested.allow == true
	listed := transfer.list with input as {"rule": "list", "subject": officer.subject} with data.aiagenthub.org as token_org
	listed.reason == "not_budget_owner"
	owner := {"id": "lead-park", "owns": ["영업2팀"]}
	owned := transfer.list with input as {"rule": "list", "subject": owner} with data.aiagenthub.org as token_org
	owned.departments == ["영업2팀"]
	request := json.patch(request_input("lead-park", 500000), [{"op": "replace", "path": "/subject", "value": owner}])
	refused := transfer.request with input as request with data.aiagenthub.org as token_org
	refused.reason == "not_requester"
}

# 목록이 아닌 값이 실렸으면 읽지 않는다.
test_token_with_malformed_roles_or_owns_is_denied if {
	bare := request_input("fin-kim", 500000)
	every roles in ["finance_officer", null, {"finance_officer": true}, 7] {
		malformed := json.patch(bare, [{"op": "add", "path": "/subject/roles", "value": roles}])
		odd := transfer.request with input as malformed with data.aiagenthub.org as token_org
		odd.reason == "not_permitted"
	}
	every owns in ["영업2팀", null, {"영업2팀": true}] {
		who := {"id": "lead-park", "owns": owns}
		decide := json.patch(decide_input("lead-park", "approve", "fin-kim", "영업2팀"), [{"op": "replace", "path": "/subject", "value": who}])
		decided := transfer.decide with input as decide with data.aiagenthub.org as token_org
		decided.reason == "not_permitted"
		listed := transfer.list with input as {"rule": "list", "subject": who} with data.aiagenthub.org as token_org
		listed.reason == "not_permitted"
	}
	numbers := {"rule": "list", "subject": subject("lead-park", [], [7])}
	strange := transfer.list with input as numbers with data.aiagenthub.org as token_org
	strange.reason == "not_permitted"
}

# 빈 글은 이름이 아니다. 부서가 실려 있어도 허용하지 않는다.
test_token_with_an_empty_name_is_denied if {
	nameless := subject("", ["finance_officer"], ["영업2팀"])
	request := json.patch(request_input("x", 500000), [{"op": "replace", "path": "/subject", "value": nameless}])
	requested := transfer.request with input as request with data.aiagenthub.org as token_org
	requested.reason == "not_permitted"
	decide := json.patch(decide_input("x", "approve", "fin-kim", "영업2팀"), [{"op": "replace", "path": "/subject", "value": nameless}])
	decided := transfer.decide with input as decide with data.aiagenthub.org as token_org
	decided.reason == "not_permitted"
	listed := transfer.list with input as {"rule": "list", "subject": nameless} with data.aiagenthub.org as token_org
	listed.reason == "not_permitted"
}

# 둘을 섞어 읽지 않는다. token인데 users가 남아 있는 자료로는 아무도 허용하지 않는다.
test_token_with_users_left_in_the_data_denies_everyone if {
	mixed := object.union(org, {"identity_source": "token"})
	from_data := transfer.request with input as request_input("fin-kim", 500000) with data.aiagenthub.org as mixed
	from_data.allow == false
	officer := object.union(request_input("fin-kim", 500000), {"subject": subject("fin-kim", ["finance_officer"], [])})
	from_input := transfer.request with input as officer with data.aiagenthub.org as mixed
	from_input.allow == false
}

# policy_data인데 users가 빈 자료에서도 물음의 역할을 읽지 않는다.
test_policy_data_with_no_users_does_not_fall_back_to_the_input if {
	empty := json.patch(org, [{"op": "replace", "path": "/users", "value": {}}])
	officer := object.union(request_input("fin-kim", 500000), {"subject": subject("fin-kim", ["finance_officer"], ["영업2팀"])})
	request := transfer.request with input as officer with data.aiagenthub.org as empty
	request.allow == false
	request.reason == "not_permitted"
	listed := transfer.list with input as {"rule": "list", "subject": officer.subject} with data.aiagenthub.org as empty
	listed.allow == false
	listed.reason == "not_permitted"
}

# 토큰에서 온 이름이 글이 아니면 역할이 실려 있어도 아는 사용자가 아니다.
test_token_with_a_subject_that_is_not_a_name_is_denied if {
	every id in [null, 7, ["fin-kim"]] {
		officer := object.union(request_input("fin-kim", 500000), {"subject": subject(id, ["finance_officer"], ["영업2팀"])})
		request := transfer.request with input as officer with data.aiagenthub.org as token_org
		request.reason == "not_permitted"
		decide := object.union(decide_input("x", "approve", "fin-kim", "영업2팀"), {"subject": officer.subject})
		decided := transfer.decide with input as decide with data.aiagenthub.org as token_org
		decided.reason == "not_permitted"
		listed := transfer.list with input as {"rule": "list", "subject": officer.subject} with data.aiagenthub.org as token_org
		listed.reason == "not_permitted"
	}
	nameless := json.patch(
		request_input("fin-kim", 500000),
		[{"op": "replace", "path": "/subject", "value": {"roles": ["finance_officer"], "owns": ["영업2팀"]}}],
	)
	request := transfer.request with input as nameless with data.aiagenthub.org as token_org
	request.reason == "not_permitted"
}

test_unknown_identity_source_denies_everyone if {
	odd := object.union(org, {"identity_source": "header"})
	officer := object.union(request_input("fin-kim", 500000), {"subject": subject("fin-kim", ["finance_officer"], [])})
	result := transfer.request with input as officer with data.aiagenthub.org as odd
	result.allow == false
	result.reason == "not_permitted"
}

# 자료의 users에 재무 담당자로 있는 이름도, token에서는 물음의 역할로만 본다.
# 운영자가 재개한 실행은 두 값이 빈 목록으로 온다.
test_token_does_not_read_the_users_of_the_data if {
	resumed := object.union(request_input("fin-kim", 500000), {"subject": subject("fin-kim", [], [])})
	refused := transfer.request with input as resumed with data.aiagenthub.org as token_org
	refused == {"allow": false, "reason": "not_requester", "data_version": token_version, "identity_source": "token"}
	from_data := transfer.request with input as resumed
	from_data == allowed
	newcomer := object.union(request_input("new-han", 500000), {"subject": subject("new-han", ["finance_officer"], [])})
	accepted := transfer.request with input as newcomer with data.aiagenthub.org as token_org
	accepted == {"allow": true, "data_version": token_version, "identity_source": "token"}
}

# 어느 자료로 낸 판정인지는 거부에도, 세 규칙 모두에 실린다. 물음에서 읽지 않는다.
test_every_verdict_says_where_the_identity_came_from if {
	every source, document in {"policy_data": org, "token": token_org} {
		forged := {"identity_source": "token", "subject": {"id": "ops-han", "roles": [], "owns": []}}
		request := transfer.request with input as object.union(request_input("ops-han", 1), forged) with data.aiagenthub.org as document
		request.allow == false
		request.identity_source == source
		decide := transfer.decide with input as object.union(decide_input("ops-han", "approve", "fin-kim", "영업2팀"), forged) with data.aiagenthub.org as document
		decide.allow == false
		decide.identity_source == source
		list := transfer.list with input as object.union(list_input("ops-han"), forged) with data.aiagenthub.org as document
		list.allow == false
		list.identity_source == source
	}
}

# identity_source가 없는 자료의 답은 판도 없는 기본값이다. 묻는 쪽이 판정으로 읽지 않는다.
test_data_without_an_identity_source_gives_the_bare_default if {
	unknown := json.remove(org, ["/identity_source"])
	bare := {"allow": false, "reason": "not_permitted"}
	request := transfer.request with input as request_input("fin-kim", 500000) with data.aiagenthub.org as unknown
	request == bare
	decide := transfer.decide with input as decide_input("lead-park", "approve", "fin-kim", "영업2팀") with data.aiagenthub.org as unknown
	decide == bare
	list := transfer.list with input as list_input("lead-park") with data.aiagenthub.org as unknown
	list == bare
}

# --- 단계 2의 처리 기록 조회. 신원은 모두 물음에서 온다.

token_view(who, request) := answer if {
	question := {"rule": "view", "subject": who, "request": request}
	answer := transfer.view with input as question with data.aiagenthub.org as token_org
}

token_allowed := {"allow": true, "data_version": token_version, "identity_source": "token"}

token_denied(reason) := {"allow": false, "reason": reason, "data_version": token_version, "identity_source": "token"}

viewed_request := {"request_id": "TRQ-7K2M9QXA", "requested_by": "fin-kim", "from_department": "영업2팀"}

# AC-M4-09의 여섯 사람.
test_token_view_for_the_three_who_may_and_the_three_who_may_not if {
	every who in [
		subject("fin-kim", ["finance_officer"], []),
		subject("lead-park", [], ["영업2팀"]),
		subject("ops-han", ["session_operator"], []),
	] {
		token_view(who, viewed_request) == token_allowed
	}
	every who in [
		subject("lead-yoon", [], ["영업3팀"]),
		subject("lead-choi", ["finance_officer"], ["영업1팀"]),
		subject("staff-jung", [], []),
		{"id": "staff-jung"},
	] {
		token_view(who, viewed_request) == token_denied("not_related")
	}
}

# 역할이 실리지 않아도 자기 신청은 본다.
test_token_view_of_ones_own_request_needs_no_role if {
	token_view({"id": "fin-kim"}, viewed_request) == token_allowed
}

# 없는 번호는 운영자에게도 거부다.
test_token_view_of_a_missing_request_is_denied_for_everyone if {
	every who in [
		subject("fin-kim", ["finance_officer"], []),
		subject("lead-park", [], ["영업2팀"]),
		subject("ops-han", ["session_operator"], []),
		subject("staff-jung", [], []),
	] {
		token_view(who, null) == token_denied("not_related")
	}
}

test_token_view_compares_names_and_roles_exactly if {
	every who in [
		subject("FIN-KIM", [], []),
		subject("fin-kim ", [], []),
		subject("fin", [], []),
		subject("x", ["operator"], []),
		subject("x", ["SESSION_OPERATOR"], []),
		subject("x", ["영업2팀"], ["session_operator"]),
		subject("x", [], ["영업2"]),
	] {
		token_view(who, viewed_request) == token_denied("not_related")
	}
}

test_token_view_with_malformed_parts_is_denied_even_for_an_operator if {
	all := subject("lead-park", ["session_operator"], ["영업2팀", "", null])
	every request in view_malformed_requests {
		token_view(all, request) == token_denied("not_permitted")
	}
}

# 이름이 없으면 없는 값끼리 견주지 않고, 운영자여도 거부다.
test_token_view_without_a_name_is_denied if {
	every id in ["", null, 7, ["fin-kim"]] {
		who := subject(id, ["session_operator"], ["영업2팀"])
		every request in [viewed_request, object.union(viewed_request, {"requested_by": id}), null] {
			token_view(who, request) == token_denied("not_permitted")
		}
	}
	token_view({"roles": ["session_operator"], "owns": ["영업2팀"]}, viewed_request) == token_denied("not_permitted")
}

# 역할과 부서 가운데 하나라도 목록이 아니면 다른 조건이 맞아도 거부다.
test_token_view_with_malformed_roles_or_owns_is_denied if {
	every bad in ["session_operator", null, {"session_operator": true}, 7] {
		token_view(subject("fin-kim", bad, ["영업2팀"]), viewed_request) == token_denied("not_permitted")
		token_view(subject("fin-kim", ["session_operator"], bad), viewed_request) == token_denied("not_permitted")
	}
}

# 다른 방식의 자료, 섞인 자료, 깨진 자료로는 아무도 보지 못한다.
test_view_with_mixed_or_broken_data_is_denied if {
	who := subject("fin-kim", ["session_operator"], ["영업2팀"])
	question := {"rule": "view", "subject": who, "request": viewed_request}
	every document in [
		object.union(org, {"identity_source": "token"}),
		object.union(org, {"identity_source": "header"}),
		json.patch(org, [{"op": "replace", "path": "/users", "value": {}}]),
		{"identity_source": "policy_data"},
		null, {}, [], "org",
	] {
		result := transfer.view with input as question with data.aiagenthub.org as document
		result.allow == false
		result.reason == "not_permitted"
	}
	unknown := json.remove(org, ["/identity_source"])
	bare := transfer.view with input as question with data.aiagenthub.org as unknown
	bare == {"allow": false, "reason": "not_permitted"}
}

# --- 자료가 깨졌을 때. 자료가 아예 없을 때(판이 없는 기본값)는 integration/의 시험이 진짜 OPA로 본다.

test_with_broken_data_everything_is_denied if {
	every broken in [null, {}, [], "org", {"identity_source": "policy_data"}] {
		request := transfer.request with input as request_input("fin-kim", 500000) with data.aiagenthub.org as broken
		request.allow == false
		request.reason == "not_permitted"
		decide := transfer.decide with input as decide_input("lead-park", "approve", "fin-kim", "영업2팀") with data.aiagenthub.org as broken
		decide.allow == false
		decide.reason == "not_permitted"
		list := transfer.list with input as list_input("lead-park") with data.aiagenthub.org as broken
		list.allow == false
		list.reason == "not_permitted"
	}
}
