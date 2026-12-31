"""A tiny durable event queue on disk (append-only JSON lines plus a committed offset).

Same ideas as Kafka at small scale: ordered log, consumers track an offset, at-least-once delivery.
Replace with Redpanda by writing a class with the same three methods (see docs/adr/0003).
"""

from __future__ import annotations

import json
import os
from pathlib import Path


class FileQueue:
    def __init__(self, directory: Path, name: str):
        self.dir = Path(directory)
        self.dir.mkdir(parents=True, exist_ok=True)
        self.log = self.dir / f"{name}.jsonl"
        self.offset_file = self.dir / f"{name}.offset"

    def publish(self, events: list[dict]) -> int:
        with self.log.open("a", encoding="utf-8") as f:
            for e in events:
                f.write(json.dumps(e, sort_keys=True) + "\n")
            f.flush()
            os.fsync(f.fileno())
        return len(events)

    def _offset(self) -> int:
        try:
            return int(self.offset_file.read_text())
        except (FileNotFoundError, ValueError):
            return 0

    def poll(self, max_events: int = 1000) -> tuple[list[dict], int]:
        """Returns (events, new_offset). Offset moves only when you call commit()."""
        start = self._offset()
        out: list[dict] = []
        if not self.log.exists():
            return out, start
        with self.log.open("r", encoding="utf-8") as f:
            for i, line in enumerate(f):
                if i < start:
                    continue
                if len(out) >= max_events:
                    break
                try:
                    out.append(json.loads(line))
                except json.JSONDecodeError:
                    out.append({"_corrupt_line": line.strip()[:200]})
        return out, start + len(out)

    def commit(self, offset: int) -> None:
        tmp = self.offset_file.with_suffix(".tmp")
        tmp.write_text(str(offset))
        os.replace(tmp, self.offset_file)
