# OPA의 API를 여는 규칙의 시험. 진짜 서버로 보는 것은 integration/에 있다.
package system.authz_test

import data.system.authz

open := {
	["v1", "data", "aiagenthub", "transfer", "request"],
	["v1", "data", "aiagenthub", "transfer", "decide"],
	["v1", "data", "aiagenthub", "transfer", "list"],
	["v1", "data", "aiagenthub", "transfer", "view"],
}

test_the_four_rules_and_health_are_open if {
	every path in open {
		authz.allow with input as {"method": "POST", "path": path, "params": {}}
	}
	authz.allow with input as {"method": "GET", "path": ["health"], "params": {}}
	authz.allow with input as {"method": "GET", "path": ["health"]}
}

test_other_methods_are_closed if {
	every path in open {
		every method in {"GET", "PUT", "PATCH", "DELETE", "HEAD", "OPTIONS", "post"} {
			not authz.allow with input as {"method": method, "path": path, "params": {}}
		}
	}
	every method in {"POST", "PUT", "DELETE", "HEAD"} {
		not authz.allow with input as {"method": method, "path": ["health"], "params": {}}
	}
}

test_other_paths_are_closed if {
	paths := [
		[],
		["v1"],
		["v1", "data"],
		["v1", "data", "aiagenthub"],
		["v1", "data", "aiagenthub", "org"],
		["v1", "data", "aiagenthub", "transfer"],
		["v1", "data", "aiagenthub", "transfer", "org"],
		["v1", "data", "aiagenthub", "transfer", "data_version"],
		["v1", "data", "aiagenthub", "transfer", "roles"],
		["v1", "data", "aiagenthub", "transfer", "request", ""],
		["v1", "data", "aiagenthub", "transfer", "request", "allow"],
		["v1", "data", "aiagenthub", "transfer", "view", "allow"],
		["v1", "data", "aiagenthub", "transfer", "viewed"],
		["v1", "data", "aiagenthub", "transfer", "view_verdict"],
		["v1", "data", "system"],
		["v1", "data", "system", "authz", "allow"],
		["v0", "data", "aiagenthub", "transfer", "request"],
		["v1", "query"],
		["v1", "compile"],
		["v1", "policies"],
		["v1", "policies", "transfer.rego"],
		["v1", "config"],
		["v1", "status"],
		["health", "live"],
		["metrics"],
		[""],
	]
	every path in paths {
		every method in {"GET", "POST", "PUT", "PATCH", "DELETE"} {
			not authz.allow with input as {"method": method, "path": path, "params": {}}
		}
	}
}

# explain, metrics, instrument는 판정에 없는 것을 답에 싣는다. 질의 인자가 있으면 받지 않는다.
test_query_parameters_are_closed if {
	every name in {"explain", "metrics", "instrument", "pretty", "provenance", "strict-builtin-errors"} {
		every path in open {
			not authz.allow with input as {"method": "POST", "path": path, "params": {name: ["true"]}}
		}
		not authz.allow with input as {"method": "GET", "path": ["health"], "params": {name: ["true"]}}
	}
}
