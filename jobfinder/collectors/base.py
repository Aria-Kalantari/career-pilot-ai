from __future__ import annotations

from abc import ABC, abstractmethod


class BaseCollector(ABC):
    @abstractmethod
    def collect(self) -> list[dict]:
        """Return raw job dictionaries."""
