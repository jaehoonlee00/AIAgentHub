.PHONY: check

# 병합 전에 돌리는 검사. CI도 이것만 부른다.
check:
	@./scripts/check.sh
