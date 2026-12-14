import asyncio
import logging

import httpx

from niriksh_edge.events.buffer import EventBuffer


class NirikshEventClient:
    """Commit locally before the capture thread returns. Retry oldest first."""

    def __init__(
        self, base_url="http://localhost:8000", buffer_path="edge_events.db", token=None
    ):
        from urllib.parse import urlparse

        parsed = urlparse(base_url)
        if parsed.scheme != "https" and not (
            parsed.scheme == "http"
            and parsed.hostname in {"localhost", "127.0.0.1", "::1"}
        ):
            raise ValueError("Use HTTPS for remote ingestion")
        self.url = base_url.rstrip("/") + "/api/v1/edge/events"
        self.buffer = EventBuffer(buffer_path)
        self.token = token
        self.stopped = False

    def emit_nowait(self, event):
        self.buffer.add(event)

    async def run(self):
        async with httpx.AsyncClient(timeout=4, trust_env=False) as client:
            while not self.stopped:
                await self.flush(client)
                await asyncio.sleep(0.4)
            await self.flush(client)

    async def flush(self, client):
        headers = {"Authorization": f"Bearer {self.token}"} if self.token else {}
        for event_id, body in self.buffer.pending():
            try:
                response = await client.post(
                    self.url,
                    json=body,
                    headers={
                        **headers,
                        "X-Niriksh-Store": body.get("store_id", "store-hyd"),
                    },
                )
            except httpx.HTTPError:
                break
            if response.is_success:
                self.buffer.remove(event_id)
            elif response.status_code == 422:
                logging.error(
                    "Rejected observation %s; check calibration and clock", event_id
                )
                self.buffer.reject(event_id)
            else:
                logging.warning("Delivery paused: HTTP %s", response.status_code)
                break

    def stop(self):
        self.stopped = True
