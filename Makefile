.PHONY: check check-integration up down

# 저장소 루트의 .env와 infra/.local/의 비밀을 읽어 docker compose를 부른다.
COMPOSE = ./infra/tools/compose.sh

# 병합 전에 돌리는 검사. 외부 구성요소와 Docker 없이 돈다. CI도 이것을 부른다.
check:
	@./scripts/check.sh

# 진짜 DB나 게이트웨이가 필요한 시험. Docker가 필요하다. CI의 다른 job이 부른다.
check-integration:
	@./scripts/check-integration.sh

# 비밀이 없으면 만들고, 이미지를 모두 만들고, 로컬 실행 구성을 띄워 DB까지 준비한다.
up:
	@uv run --locked --quiet python infra/tools/make_secrets.py $(LOCAL_DIR)
	$(COMPOSE) --profile '*' build
	$(COMPOSE) up --detach --wait
	$(COMPOSE) run --rm migrate

# 로컬 실행 구성을 내린다. 데이터 볼륨은 남는다.
down:
	$(COMPOSE) --profile '*' down
