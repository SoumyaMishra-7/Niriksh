from collections import deque
from dataclasses import dataclass, field

from niriksh_edge.spatial.geometry import crossed_line, point_in_polygon


@dataclass
class QueueAnalyzer:
    polygon: list
    service_line: tuple | None = None
    served: set = field(default_factory=set)
    entered: dict = field(default_factory=dict)
    previous: dict = field(default_factory=dict)
    waits: deque = field(default_factory=lambda: deque(maxlen=200))
    arrivals: deque = field(default_factory=deque)
    departures: deque = field(default_factory=deque)
    lost: int = 0
    started_at: float | None = None

    def update(self, tracks, timestamp):
        first = self.started_at is None
        if first:
            self.started_at = timestamp
        current = {}
        self.served.intersection_update(t.track_id for t in tracks)
        for track in tracks:
            if track.track_id in self.served:
                continue
            tid, point = track.track_id, track.foot_point
            if tid in self.entered and self.service_line and tid in self.previous:
                if crossed_line(self.previous[tid], point, *self.service_line):
                    self.served.add(tid)
                    self.departures.append(timestamp)
                    self.waits.append(timestamp - self.entered.pop(tid))
                    continue
            if point_in_polygon(point, self.polygon):
                current[tid] = point
                if tid not in self.entered:
                    self.entered[tid] = timestamp
                    if not first:
                        self.arrivals.append(timestamp)
        for tid in self.entered.keys() - current.keys():
            duration = timestamp - self.entered.pop(tid)
            if self.service_line:
                self.lost += 1
            if not self.service_line:
                self.waits.append(duration)
        self.previous = current
        for samples in (self.arrivals, self.departures):
            while samples and samples[0] <= timestamp - 60:
                samples.popleft()
        waits = sorted(self.waits)
        return dict(
            current_length=len(current),
            longest_wait_seconds=round(
                max([timestamp - v for v in self.entered.values()], default=0), 1
            ),
            unconfirmed_exits=self.lost,
            window_seconds=min(60, max(0, timestamp - self.started_at)),
            arrival_rate=len(self.arrivals),
            service_rate=len(self.departures),
            average_wait_seconds=round(sum(waits) / max(1, len(waits)), 1),
            p50_wait_seconds=waits[len(waits) // 2] if waits else 0,
            p90_wait_seconds=waits[int(len(waits) * 0.9)] if waits else 0,
        )
