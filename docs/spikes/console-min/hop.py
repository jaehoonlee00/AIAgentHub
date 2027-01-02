"""버릴 코드. 정해 둔 한 곳으로만 잇는 TCP 중계. 콘솔과 runtime이 네트워크를 함께 쓰지 않게 한다.

python hop.py 8000 runtime 8000
"""

import asyncio
import sys


async def pump(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
    try:
        while data := await reader.read(65536):
            writer.write(data)
            await writer.drain()
    except ConnectionError:
        pass
    finally:
        writer.close()


async def main(port: str, host: str, target: str) -> None:
    async def serve(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        try:
            up_reader, up_writer = await asyncio.open_connection(host, int(target))
        except OSError:
            writer.close()
            return
        await asyncio.gather(pump(reader, up_writer), pump(up_reader, writer))

    async with await asyncio.start_server(serve, "0.0.0.0", int(port)) as server:
        await server.serve_forever()


asyncio.run(main(*sys.argv[1:]))
