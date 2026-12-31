# 감사 기록. OpenBao 2.7.4는 API로 켜는 것을 받지 않아 여기서 선언한다. 토큰과 비밀번호는 HMAC으로 남는다.
audit "file" "main" {
  options {
    file_path = "/openbao/logs/audit.log"
  }
}
