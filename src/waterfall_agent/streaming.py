"""Simulated streaming LLM response recovery with cursor deduplication."""

from dataclasses import dataclass, field


@dataclass
class StreamRecoveryBuffer:
    """Reassembles interrupted SSE/token streams without duplicating committed chunks."""

    stream_id: str
    seen_seqs: set[int] = field(default_factory=set)
    parts: list[str] = field(default_factory=list)
    completed: bool = False

    @property
    def last_seq(self) -> int:
        return max(self.seen_seqs) if self.seen_seqs else 0

    # [FDE-7: Streaming Recovery] Monotonic sequence cursor deduplicates replayed
    # SSE/token frames after transport drops or client reconnects.
    def ingest_frame(self, seq: int, text: str, is_final: bool = False) -> bool:
        """Accept frame if seq is unseen; returns True if newly appended."""
        if seq in self.seen_seqs:
            return False
        self.seen_seqs.add(seq)
        self.parts.append(text)
        if is_final:
            self.completed = True
        return True

    def assemble(self) -> str:
        return "".join(self.parts)

