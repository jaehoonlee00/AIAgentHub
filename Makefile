.PHONY: check check-integration up down

# 저장소 루트의 .env가 있으면 읽는다.
COMPOSE = docker compose --project-directory . -f infra/compose.yaml

# 병합 전에 돌리는 검사. 외부 구성요소와 Docker 없이 돈다. CI도 이것을 부른다.
check:
	@./scripts/check.sh

# 진짜 DB나 게이트웨이가 필요한 시험. Docker가 필요하다. CI의 다른 job이 부른다.
check-integration:
	@./scripts/check-integration.sh

# 로컬 실행 구성을 띄우고 접속할 수 있을 때까지 기다린다.
up:
	$(COMPOSE) up --detach --wait

# 로컬 실행 구성을 내린다. 데이터 볼륨은 남는다.
down:
	$(COMPOSE) down
