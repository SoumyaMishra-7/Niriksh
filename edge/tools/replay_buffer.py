"""Run as python -m tools.replay_buffer from edge/ with the same device credentials."""

import asyncio, os
from pathlib import Path
import httpx
from niriksh_edge.events.client import NirikshEventClient


async def main():
    async with httpx.AsyncClient(timeout=5, trust_env=False) as http:
        for path in Path(".").glob("outbox-*.db"):
            client = NirikshEventClient(
                os.getenv("NIRIKSH_BACKEND_URL", "http://localhost:8000"),
                path,
                os.getenv("NIRIKSH_EDGE_TOKEN"),
            )
            while client.buffer.count():
                before = client.buffer.count()
                await client.flush(http)
                if client.buffer.count() >= before:
                    break
            print(path, client.buffer.count(), "pending")


if __name__ == "__main__":
    asyncio.run(main())
