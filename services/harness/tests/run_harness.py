"""하네스를 별도 프로세스에서 돌린다. 강제 종료 시험이 띄운다.

요청(RunRequest의 필드와 도구 토큰)을 JSON으로 표준 입력에 받고, 이벤트를 한 줄에 하나씩 내보낸다.
"""

import asyncio
import json
import sys

from aiagenthub_harness import RunRequest, open_harness


async def main() -> None:
    fields = json.load(sys.stdin)
    token = fields.pop("token")
    request = RunRequest(**fields, tool_token=lambda: token)
    async with open_harness() as harness:
        async for event in harness.run(request):
            print(json.dumps({"type": event.type, "data": event.data}), flush=True)


asyncio.run(main())
