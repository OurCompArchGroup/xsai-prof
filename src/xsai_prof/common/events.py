"""Shared event identities and half-open intervals in the source clock."""
from dataclasses import dataclass


@dataclass(frozen=True)
class Event:
    capture_id: str | None
    run_id: str | None
    clock_domain: str
    hart: int | None
    thread: int | str | None
    event_id: str
    parent_id: str | None
    kind: str
    name: str
    begin: int
    end_exclusive: int | None
    source: str

    def __post_init__(self):
        if type(self.begin) is not int or (self.end_exclusive is not None and
                (type(self.end_exclusive) is not int or self.end_exclusive < self.begin)):
            raise ValueError('Invalid event interval')

    @property
    def duration(self):
        return None if self.end_exclusive is None else self.end_exclusive - self.begin
