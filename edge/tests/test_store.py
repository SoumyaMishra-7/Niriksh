import asyncio
import httpx
from niriksh_edge.events.client import NirikshEventClient
from niriksh_edge.models import ObservationEvent, Track
from niriksh_edge.queue import QueueAnalyzer


def test_rates():
    q = QueueAnalyzer([(0, 0), (10, 0), (10, 10), (0, 10)], ((0, 2), (10, 2)))
    q.update([], 0)

    def point(y):
        return Track(1, (4, 0, 6, y), 0.9)

    assert q.update([point(6)], 1)["arrival_rate"] == 1
    assert q.update([point(1)], 8)["service_rate"] == 1
    assert q.update([], 70)["service_rate"] == 0


def test_retry(tmp_path):
    path = tmp_path / "outbox.db"
    client = NirikshEventClient(buffer_path=path)
    client.emit_nowait(
        ObservationEvent("camera.health", "CAM-1", "store-hyd", {"status": "online"})
    )

    async def flush(code):
        async with httpx.AsyncClient(
            transport=httpx.MockTransport(lambda req: httpx.Response(code))
        ) as http:
            await NirikshEventClient(buffer_path=path).flush(http)

    asyncio.run(flush(503))
    assert client.buffer.count() == 1
    asyncio.run(flush(200))
    assert client.buffer.count() == 0
