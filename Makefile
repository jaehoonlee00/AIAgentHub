.PHONY: check up down

# 저장소 루트의 .env가 있으면 읽는다.
COMPOSE = docker compose --project-directory . -f infra/compose.yaml

# 병합 전에 돌리는 검사. CI도 이것만 부른다.
check:
	@./scripts/check.sh

# 로컬 실행 구성을 띄우고 접속할 수 있을 때까지 기다린다.
up:
	$(COMPOSE) up --detach --wait

# 로컬 실행 구성을 내린다. 데이터 볼륨은 남는다.
down:
	$(COMPOSE) down
