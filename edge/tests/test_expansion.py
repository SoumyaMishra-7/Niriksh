import numpy as np
import pytest
from niriksh_edge.events.metadata import sanitize
from niriksh_edge.models import ObservationEvent, Track
from niriksh_edge.queue import QueueAnalyzer
from niriksh_edge.runtime.runtimes import QualcommQNNRuntime
from niriksh_edge.shelf.stability import Stability
from niriksh_edge.shopper import ZoneAnalytics


def test_stability():
    s = Stability()
    a = np.random.default_rng(1).integers(0, 255, (90, 160, 3), dtype=np.uint8)
    x = dict(confidence=0.9, visible_items=8, misplaced=0, availability_percent=80)
    assert [s.check(a, x, False) for _ in range(3)] == ["pending", "pending", "stable"]
    assert s.check(a, x, True) == "obstructed"
    assert s.check(np.roll(a, 28, axis=1), x, False) == "camera_shift"


def test_outbox():
    e = ObservationEvent(
        "camera.health",
        "A",
        "east",
        {"status": "online", "track_id": 4, "image": "raw"},
    )
    assert sanitize(e)["payload"] == {"status": "online"}


def test_behavior():
    left = [(0, 0), (10, 0), (10, 10), (0, 10)]
    zones = ZoneAnalytics({"L": left, "R": [(x + 10, y) for x, y in left]})

    def at(x):
        return Track(7, (x - 1, 2, x + 1, 5), 0.8)

    zones.update([at(4)], 0)
    assert zones.update([at(4)], 18)["L"]["engaged"] == 1
    assert zones.update([at(15)], 19)["L"]["transitions"] == {"R": 1}
    q = QueueAnalyzer(left, ((0, 1), (10, 1)))
    q.update([at(2)], 0)
    assert q.update([at(2)], 22)["longest_wait_seconds"] == 22
    assert q.update([], 23)["unconfirmed_exits"] == 1


def test_no_cpu_fallback(monkeypatch):
    ort = pytest.importorskip("onnxruntime")
    monkeypatch.setattr(
        ort, "get_available_providers", lambda: ["CPUExecutionProvider"]
    )
    with pytest.raises(RuntimeError, match="QNN provider unavailable"):
        QualcommQNNRuntime().load("no-file")
