"""Thread-safe versioned LRU cache with corpus/version invalidation."""

from collections import OrderedDict
from threading import RLock
from typing import Generic, Optional, TypeVar

K = TypeVar("K")
V = TypeVar("V")


class VersionedLRUCache(Generic[K, V]):
    """Concurrent LRU cache keyed by (corpus_version, key) to prevent stale reads."""

    def __init__(self, max_size: int = 256, corpus_version: str = "v1") -> None:
        self.max_size = max(1, max_size)
        self.corpus_version = corpus_version
        self._lock = RLock()
        self._data: OrderedDict[tuple[str, K], V] = OrderedDict()
        self.hits = 0
        self.misses = 0

    # [FDE-6: LRU Cache Debugging] Keyed by (corpus_version, key) under RLock so
    # concurrent readers cannot observe stale entries across re-indexing.
    def get(self, key: K) -> Optional[V]:
        with self._lock:
            composite = (self.corpus_version, key)
            if composite not in self._data:
                self.misses += 1
                return None
            self._data.move_to_end(composite)
            self.hits += 1
            return self._data[composite]

    def put(self, key: K, value: V) -> None:
        with self._lock:
            composite = (self.corpus_version, key)
            if composite in self._data:
                self._data.move_to_end(composite)
                self._data[composite] = value
                return
            if len(self._data) >= self.max_size:
                self._data.popitem(last=False)
            self._data[composite] = value

    # [FDE-6: LRU Cache Debugging] Atomic version bump + clear prevents partial
    # invalidation races when new LPA/Side Letter revisions land.
    def invalidate_all(self, new_version: str) -> None:
        """Bump corpus version and clear prior entries atomically."""
        with self._lock:
            self.corpus_version = new_version
            self._data.clear()

