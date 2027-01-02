# OPA의 API 가운데 열어 둘 것. opa run --authorization=basic일 때 요청마다 묻는다.
# 판정을 묻는 네 경로와 GET /health만 받는다. 약속은 contracts/policy/README.md의 "OPA를 띄우는 방법"에 있다.
package system.authz

default allow := false

# 경로는 글자까지 맞춘다. aiagenthub 아래를 접두사로 열면 자료 전체가 읽힌다.
# 질의 인자는 받지 않는다. explain과 metrics, instrument는 판정에 없는 것을 답에 싣는다.
allow if {
	input.method == "POST"
	input.path in {
		["v1", "data", "aiagenthub", "transfer", "request"],
		["v1", "data", "aiagenthub", "transfer", "decide"],
		["v1", "data", "aiagenthub", "transfer", "list"],
		["v1", "data", "aiagenthub", "transfer", "view"],
	}
	no_params
}

allow if {
	input.method == "GET"
	input.path == ["health"]
	no_params
}

no_params if count(object.get(input, "params", {})) == 0
