# 새로 뜬 금고를 채운다. infra/tools/vault.sh prepare가 openbao 컨테이너 안에서 돌린다.
# 첫 인자는 DB의 이름이다. ledger_rotator의 처음 비밀번호를 표준 입력으로 받는다. 인자로 받으면 프로세스
# 목록에 보인다. 표준 출력에는 두 서비스의 토큰만 "이름 토큰" 한 줄씩 적는다. 나머지는 표준 오류로 보낸다.
# 지킬 것은 contracts/vault/README.md의 "금고를 준비하는 쪽이 지킬 것"에 있다.
set -eu
database=$1
read -r password
export BAO_ADDR=http://127.0.0.1:8200
BAO_TOKEN=$(cat /run/secrets/vault-root-token)
export BAO_TOKEN

bao secrets enable database >&2

# scram-sha-256이 없으면 금고가 바꾼 비밀번호가 평문으로 SQL 문장에 실린다.
printf '{
  "plugin_name": "postgresql-database-plugin",
  "connection_url": "postgresql://{{username}}:{{password}}@postgres:5432/%s",
  "allowed_roles": "ledger-reader,ledger-intake,ledger-writer",
  "username": "ledger_rotator",
  "password": "%s",
  "password_authentication": "scram-sha-256"
}' "$database" "$password" | bao write database/config/ledger - >&2

# 이 뒤로 ledger_rotator의 비밀번호는 금고만 안다. 역할을 만들면 그 DB 역할의 비밀번호도 바로 바뀐다.
bao write -force database/rotate-root/ledger >&2
for name in reader intake writer; do
  bao write "database/static-roles/ledger-$name" \
    db_name=ledger "username=ledger_$name" rotation_period=24h >&2
done

bao policy write expense-ledger - >&2 <<'POLICY'
path "database/static-creds/ledger-reader" { capabilities = ["read"] }
path "database/static-creds/ledger-intake" { capabilities = ["read"] }
POLICY
bao policy write expense-ledger-writer - >&2 <<'POLICY'
path "database/static-creds/ledger-writer" { capabilities = ["read"] }
POLICY

for service in expense-ledger expense-ledger-writer; do
  token=$(bao token create -orphan -no-default-policy -policy="$service" \
    -display-name="$service" -period=768h -field=token)
  printf '%s %s\n' "$service" "$token"
done
