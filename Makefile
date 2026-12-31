.PHONY: check check-integration e2e up up-langfuse up-stage2 down down-stage2 reset-ledger

# 저장소 루트의 .env와 infra/.local/의 비밀을 읽어 docker compose를 부른다.
COMPOSE = ./infra/tools/compose.sh
# Langfuse를 합치는 옵션. otlp.env의 두 값은 runtime에만 간다(infra/compose.yaml).
LANGFUSE = --env-file infra/langfuse/.local/otlp.env -f infra/langfuse/compose.yaml

# 병합 전에 돌리는 검사. 외부 구성요소와 Docker 없이 돈다. CI도 이것을 부른다.
check:
	@./scripts/check.sh

# 진짜 DB나 게이트웨이가 필요한 시험. Docker가 필요하다. CI의 다른 job이 부른다.
check-integration:
	@./scripts/check-integration.sh

# 가짜 모델로 전체를 새로 띄워 evals/e2e/를 돌리고 내린다. Docker가 필요하다. 띄워 둔 개발용 구성은 건드리지 않는다.
e2e:
	@./scripts/e2e.sh

# 비밀이 없으면 만들고, 이미지를 만들고, 모든 서비스를 띄운다. MODEL_*가 있어야 한다(.env.example).
up:
	@uv run --locked --quiet python infra/tools/make_secrets.py $(LOCAL_DIR)
	@./infra/tools/up.sh

# 위에 더해 Langfuse도 띄우고 트레이스를 그리로 보낸다. 셸의 값이 otlp.env보다 앞서므로 지우고 부른다.
# 주소만 셸의 것이 되면 Langfuse의 키가 엉뚱한 곳으로 간다.
up-langfuse:
	@uv run --locked --quiet python infra/tools/make_secrets.py $(LOCAL_DIR)
	@python3 infra/langfuse/make_secrets.py
	@env -u OTEL_EXPORTER_OTLP_TRACES_ENDPOINT -u OTEL_EXPORTER_OTLP_TRACES_HEADERS ./infra/tools/up.sh $(LANGFUSE)

# 로컬 실행 구성을 내린다. Langfuse를 쓴 적이 있으면 함께 내린다. 데이터 볼륨은 남는다.
down:
	$(COMPOSE) $(if $(wildcard infra/langfuse/.local/otlp.env),$(LANGFUSE)) down

# 단계 2의 구성(Keycloak의 로그인과 OpenBao의 금고)을 띄운다. 프로젝트, 볼륨, 비밀이 단계 1과 다르다.
# 포트는 같으므로 make up으로 띄운 것을 먼저 내린다. 합성 사용자로 로그인하는 법은 infra/README.md에 있다.
up-stage2:
	@uv run --locked --quiet python infra/tools/make_secrets.py --stage2 $(LOCAL_DIR)
	@./infra/tools/up.sh --stage2

# 단계 2의 구성을 내린다. 데이터 볼륨은 남는다.
down-stage2:
	./infra/tools/stage2.sh down

# 전용 신청과 전용을 모두 지워 띄워 둔 원장을 처음으로 되돌린다. 시험과 시연에만 쓴다. postgres가 떠 있어야 한다.
# 감사 기록, 판정 기록, 승인 창구의 기록은 지우지 않는다. 단계 2의 구성이면 COMPOSE=./infra/tools/stage2.sh를, 다른 프로젝트 이름이면 COMPOSE='./infra/tools/compose.sh -p 이름'을 준다.
reset-ledger:
	@$(COMPOSE) run --rm --no-deps -T migrate python -m aiagenthub_db.reset_transfers
