#!/usr/bin/env bash
# 에이전트 팀(실험 기능)을 켠 채로 Claude Code를 시작한다.
# 이 스크립트로 시작한 세션에서만 켜진다. 뒤에 붙인 인자는 claude에 그대로 넘어간다.
set -euo pipefail
cd "$(dirname "$0")/.."
export CLAUDE_CODE_EXPERIMENTAL_AGENT_TEAMS=1
exec claude "$@"
