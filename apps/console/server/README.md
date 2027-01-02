# 콘솔의 서버 (console)

사람을 로그인시키고, 토큰을 쥐고, 정해진 요청만 진입 API와 승인 창구로 넘기는 서버다. 약속은 `contracts/console/`, 까닭은 ADR-T128-01과 ADR-T128-02에 있다.

지금은 뼈대다. `/healthz`만 답한다. 나머지와 `api-hop`은 T-136이 만든다.

```
python -m aiagenthub_console [--host 127.0.0.1] [--port 8020]
```
