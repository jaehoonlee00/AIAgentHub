# 전용의 신청(request), 승인과 거절(decide), 목록(list), 처리 기록의 조회(view)를 판정한다.
# 약속은 contracts/policy/README.md에 있다. 사용자와 부서의 이름, 한도는 자료(data.aiagenthub.org)에만 있다.
# 정의되지 않은 것은 거부다. 허용은 조건을 모두 채운 가지에서만 나오고, 나머지는 거부로 끝난다.
package aiagenthub.transfer

org := data.aiagenthub.org

# 판정에 쓴 자료의 판. 자료가 없으면 정의되지 않고, 그때는 아래의 기본값이 답이 된다.
# 기본값에는 판이 없어 묻는 쪽이 판정을 받지 못한 것으로 읽는다(result.schema.json).
data_version := crypto.sha256(json.marshal(org))

# 판정마다 함께 돌려주는 것. 자료의 판과, 역할과 부서를 어디서 읽는 자료였는지다. 로그인 토큰의
# 신원으로 물은 쪽은 identity_source가 token이 아니면 이 판정을 쓰지 않는다(ADR-T120-01).
# 자료에 identity_source가 없으면 정의되지 않아 아래의 기본값이 답이 된다.
stamp := {"data_version": data_version, "identity_source": org.identity_source}

default request := {"allow": false, "reason": "not_permitted"}

default decide := {"allow": false, "reason": "not_permitted"}

default list := {"allow": false, "reason": "not_permitted"}

default view := {"allow": false, "reason": "not_permitted"}

request := object.union(request_verdict, stamp)

decide := object.union(decide_verdict, stamp)

list := object.union(list_verdict, stamp)

view := object.union(view_verdict, stamp)

# --- 신원. 역할과 책임지는 부서를 어디서 읽는지는 자료의 identity_source가 정한다. 둘을 섞지 않는다.

# 빈 글은 이름이 아니다.
subject_id := input.subject.id if {
	is_string(input.subject.id)
	input.subject.id != ""
}

# 단계 1. 자료의 users에서만 읽는다. 물음의 subject.roles와 subject.owns는 읽지 않는다.
raw_roles := org.users[subject_id].roles if org.identity_source == "policy_data"

raw_owns := org.users[subject_id].owns if org.identity_source == "policy_data"

# 단계 2. 물음에 실린, 로그인 토큰에서 온 값을 읽는다. users가 비어 있지 않은 자료로는 읽지 않는다.
token_source if {
	org.identity_source == "token"
	count(org.users) == 0
}

# 실리지 않은 값은 빈 목록으로 읽는다. 토큰이 사용자를 이미 증명했으므로 역할이 없는 사람이다.
# 운영자가 재개한 실행은 역할 없이 나가고 그 신청은 not_requester다(ADR-T104-01, ADR-0017).
raw_roles := object.get(input.subject, "roles", []) if token_source

raw_owns := object.get(input.subject, "owns", []) if token_source

# 아는 사용자만 정의된다. 자료에 없는 이름, 목록이 아닌 값은 여기서 빠져 기본값으로 간다.
roles := {role | some role in raw_roles} if {
	is_string(subject_id)
	is_array(raw_roles)
}

owns := {department | some department in raw_owns} if {
	is_string(subject_id)
	is_array(raw_owns)
}

# --- 금액. 수인지부터 본다. Rego에서 null <= 3000000은 참이고, 수 <= "글"도 참이다.

positive_integer(value) if {
	is_number(value)
	value >= 1
	floor(value) == value
}

limit := org.transfer.per_request_limit if positive_integer(org.transfer.per_request_limit)

# --- 신청. 사유의 차례: 역할이 없다, 한도를 넘었다, 그 밖.
# 역할이 없는 사람에게는 한도를 넘었는지 알려 주지 않는다.

requester if "finance_officer" in roles

request_verdict := {"allow": true} if {
	input.rule == "request"
	requester
	positive_integer(input.arguments.amount)
	input.arguments.amount <= limit
} else := {"allow": false, "reason": "not_requester"} if {
	input.rule == "request"
	is_set(roles)
	not requester
} else := {"allow": false, "reason": "over_limit"} if {
	input.rule == "request"
	requester
	positive_integer(input.arguments.amount)
	input.arguments.amount > limit
} else := {"allow": false, "reason": "not_permitted"}

# --- 승인과 거절. 같은 규칙으로 본다. 사유의 차례: 책임지는 부서가 아니다, 자기 신청이다, 그 밖.

from_department := input.request.transfer.from_department if {
	is_string(input.request.transfer.from_department)
}

requested_by := input.request.requested_by if is_string(input.request.requested_by)

sending_owner if from_department in owns

decide_verdict := {"allow": true} if {
	input.rule == "decide"
	input.action in {"approve", "reject"}
	sending_owner
	subject_id != requested_by
	positive_integer(input.request.transfer.amount)
} else := {"allow": false, "reason": "not_budget_owner"} if {
	input.rule == "decide"
	is_set(owns)
	is_string(from_department)
	not sending_owner
} else := {"allow": false, "reason": "self_approval"} if {
	input.rule == "decide"
	sending_owner
	subject_id == requested_by
} else := {"allow": false, "reason": "not_permitted"}

# --- 목록. 책임지는 부서가 하나라도 있으면 그 부서들을 돌려준다.

list_verdict := {"allow": true, "departments": sort(owns)} if {
	input.rule == "list"
	count(owns) > 0
	every department in owns {
		is_string(department)
	}
} else := {"allow": false, "reason": "not_budget_owner"} if {
	input.rule == "list"
	count(owns) == 0
} else := {"allow": false, "reason": "not_permitted"}

# --- 처리 기록의 조회. 신청한 사람, 보내는 부서의 책임자, 운영자가 본다(ADR-0019).
# 없는 번호는 request가 null로 온다. 아는 사용자에게는 볼 수 없는 번호와 같은 사유를 준다.

# 역할과 부서를 모두 읽을 수 있는 사용자. 하나라도 틀린 값이 실렸으면 아무 가지로도 허용하지 않는다.
known_subject if {
	is_set(roles)
	is_set(owns)
}

# 견줄 두 값이 모두 비어 있지 않은 글일 때만 정의된다. 빠지거나 틀린 물음은 운영자에게도 거부다.
viewed := {"requested_by": input.request.requested_by, "from_department": input.request.from_department} if {
	every value in [input.request.requested_by, input.request.from_department] {
		is_string(value)
		value != ""
	}
}

related if viewed.requested_by == subject_id

related if viewed.from_department in owns

related if "session_operator" in roles

view_verdict := {"allow": true} if {
	input.rule == "view"
	known_subject
	is_object(viewed)
	related
} else := {"allow": false, "reason": "not_related"} if {
	input.rule == "view"
	known_subject
	input.request == null
} else := {"allow": false, "reason": "not_related"} if {
	input.rule == "view"
	known_subject
	is_object(viewed)
	not related
} else := {"allow": false, "reason": "not_permitted"}
