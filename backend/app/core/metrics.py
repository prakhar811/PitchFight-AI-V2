"""Counters and durations of this one server process, kept in memory.

Enough to see request errors, model latency, token use and how often the limits
apply. With several processes each has its own numbers, and a restart clears
them. The text format is Prometheus's, so a scraper can be added later without
changing this code.

Label values come from fixed sets: route templates, status codes, task, provider
and error class names. Never put an ID, a user or any text in a label.
"""

import threading
from collections.abc import Iterable

BUCKETS = (0.05, 0.1, 0.25, 0.5, 1, 2.5, 5, 10, 20, 30, 60)
# A safety net against a label that turns out not to be bounded.
MAX_SERIES = 1000

Labels = tuple[tuple[str, str], ...]


class Metrics:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._counters: dict[tuple[str, Labels], float] = {}
        self._durations: dict[tuple[str, Labels], list[float]] = {}

    def count(self, name: str, amount: float = 1, **labels: object) -> None:
        key = (name, self._labels(labels))
        with self._lock:
            if key in self._counters or len(self._counters) < MAX_SERIES:
                self._counters[key] = self._counters.get(key, 0) + amount

    def observe(self, name: str, seconds: float, **labels: object) -> None:
        key = (name, self._labels(labels))
        with self._lock:
            if key not in self._durations:
                if len(self._durations) >= MAX_SERIES:
                    return
                self._durations[key] = [0.0] * (len(BUCKETS) + 2)  # buckets, count, sum
            values = self._durations[key]
            for index, limit in enumerate(BUCKETS):
                values[index] += seconds <= limit
            values[-2] += 1
            values[-1] += seconds

    def value(self, name: str, **labels: object) -> float:
        """A counter's value, for tests."""
        return self._counters.get((name, self._labels(labels)), 0)

    def reset(self) -> None:
        with self._lock:
            self._counters.clear()
            self._durations.clear()

    def render(self) -> str:
        with self._lock:
            counters = sorted(self._counters.items())
            durations = sorted((key, list(values)) for key, values in self._durations.items())
        lines = [f"{name}{_text(labels)} {value:g}" for (name, labels), value in counters]
        for (name, labels), values in durations:
            for limit, value in zip(BUCKETS, values):
                lines.append(f"{name}_bucket{_text([*labels, ('le', f'{limit:g}')])} {value:g}")
            lines.append(f"{name}_bucket{_text([*labels, ('le', '+Inf')])} {values[-2]:g}")
            lines.append(f"{name}_count{_text(labels)} {values[-2]:g}")
            lines.append(f"{name}_sum{_text(labels)} {values[-1]:.6g}")
        return "\n".join(lines) + "\n"

    @staticmethod
    def _labels(labels: dict[str, object]) -> Labels:
        return tuple(sorted((key, str(value)) for key, value in labels.items()))


def _text(labels: Iterable[tuple[str, str]]) -> str:
    pairs = ",".join(
        f'{key}="{value.replace(chr(92), chr(92) * 2).replace(chr(34), chr(92) + chr(34))}"'
        for key, value in labels
    )
    return f"{{{pairs}}}" if pairs else ""


metrics = Metrics()
