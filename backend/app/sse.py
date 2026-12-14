import asyncio
import json
from collections import defaultdict
from typing import Any


class EventBroker:
    def __init__(self) -> None:
        self._subscribers: dict[str, set[asyncio.Queue[str]]] = defaultdict(set)

    def subscribe(self, student_id: str) -> asyncio.Queue[str]:
        queue: asyncio.Queue[str] = asyncio.Queue(maxsize=100)
        self._subscribers[student_id].add(queue)
        return queue

    def unsubscribe(self, student_id: str, queue: asyncio.Queue[str]) -> None:
        self._subscribers[student_id].discard(queue)

    def publish(self, student_id: str, event_name: str, payload: dict[str, Any]) -> None:
        message = f"event: {event_name}\ndata: {json.dumps(payload)}\n\n"
        for queue in list(self._subscribers.get(student_id, set())):
            if queue.full():
                try:
                    queue.get_nowait()
                except asyncio.QueueEmpty:
                    pass
            try:
                queue.put_nowait(message)
            except asyncio.QueueFull:
                pass


broker = EventBroker()
