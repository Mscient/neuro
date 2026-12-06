"""Retrieval boundary for supplying context to tier B."""

from typing import Protocol

from .schemas import Query


class Retriever(Protocol):
    def retrieve(self, query: Query) -> tuple[str, ...]:
        """Return relevant text excerpts in priority order, or an empty tuple."""
        ...
