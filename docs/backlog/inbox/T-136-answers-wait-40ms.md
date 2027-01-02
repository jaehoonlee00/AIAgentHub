# 진입 API와 승인 창구의 답이 40ms쯤 늦게 나간다

- 제안한 작업: T-136
- 필요한 역할: backend-dev
- 고칠 경로: services/api/, services/approvals/

## 무엇이 왜 필요한가

두 서비스는 `socket.create_server`로 포트를 먼저 연 뒤 uvicorn에 넘긴다. 이렇게 연 소켓은 프로토콜 번호가 0이라 asyncio가 `TCP_NODELAY`를 켜지 않는다. uvicorn은 헤더와 본문을 따로 쓰므로, 받는 쪽이 늦게 확인(delayed ACK)하면 본문이 40ms쯤 기다린다. 콘솔의 서버가 같은 꼴이었고, 듣는 소켓에 `TCP_NODELAY`를 켜자 요청 176건이 6.4초에서 1초 아래로 줄었다(`apps/console/server/src/aiagenthub_console/server.py`의 `listen`). 승인 창구의 401을 루프백에서 마흔 번 재니 중앙값이 44ms였다. 진입 API는 코드가 같고 재지 않았다.

## 이것이 없으면

막히는 작업은 없다. 콘솔을 거친 요청마다 40ms쯤이 더 들고, 종단 시험의 요청마다 그만큼 늦다.
