# 확인용으로 지어낸 정책이다. M3의 정책이 아니다.
# 같은 규칙을 두 자리에서 묻는다. tools.decision은 REST로, envoy.allow는 Envoy의 ext_authz로.
package aiagenthub

import rego.v1

transfer := "request_budget_transfer"

# 누가 얼마까지 신청할 수 있는가. 지어낸 값이다.
limits := {"finance-01": 5000000, "finance-02": 1000000}

# ---- REST: input은 {user, agent, tool, arguments}
default tools.decision := {"allow": false, "reason": "no_rule"}

tools.decision := {"allow": true, "reason": "not_controlled"} if input.tool != transfer

tools.decision := {"allow": false, "reason": "not_a_requester"} if {
	input.tool == transfer
	not limits[input.user]
}

tools.decision := {"allow": false, "reason": "over_limit"} if {
	input.tool == transfer
	not is_number(input.arguments.amount)
	limits[input.user]
}

tools.decision := {"allow": false, "reason": "over_limit"} if {
	input.tool == transfer
	input.arguments.amount > limits[input.user]
}

tools.decision := {"allow": true, "reason": "within_limit"} if {
	input.tool == transfer
	is_number(input.arguments.amount)
	input.arguments.amount <= limits[input.user]
}

# ---- Envoy ext_authz: input은 HTTP 요청이다. 본문은 JSON-RPC 그대로다.
default envoy.allow := false

body := input.parsed_body

# 게이트웨이의 jwtAuth가 확인한 클레임이 metadata로 온다(extAuthz가 jwtAuth 뒤에 돈다).
# Authorization 헤더는 오지 않는다.
claims := input.attributes.metadataContext.filterMetadata["envoy.filters.http.jwt_authn"].jwt_payload

# 본문이 없는 요청(GET, DELETE)과 도구 호출이 아닌 요청.
envoy.allow if not body

envoy.allow if body.method != "tools/call"

envoy.allow if {
	body.method == "tools/call"
	tools.decision.allow with input as {
		"user": claims.sub,
		"agent": claims.act.sub,
		"tool": body.params.name,
		"arguments": body.params.arguments,
	}
}

# ---- 승인: 보내는 부서의 예산 책임자만 승인한다. input은 {approver, requester, from_department}
# 사용자와 부서의 관계는 정책이 아니라 자료다(org.json). data.org로 읽는다.
default approve.decision := {"allow": false, "reason": "not_budget_owner"}

approve.decision := {"allow": false, "reason": "self_approval"} if {
	input.approver == input.requester
}

approve.decision := {"allow": true, "reason": "budget_owner"} if {
	input.approver != input.requester
	input.approver in data.org.budget_owners[input.from_department]
}
