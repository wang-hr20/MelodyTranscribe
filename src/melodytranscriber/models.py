"""Time-domain estimates and their separate symbolic representation."""
from dataclasses import dataclass

TICKS_PER_QUARTER = 4
BAR_TICKS = {"2/4": 8, "3/4": 12, "4/4": 16, "6/8": 12}


@dataclass
class NoteEvent:
    pitch: int
    start_time: float
    end_time: float
    confidence: float
    velocity: int


@dataclass
class ScoreNote:
    pitch: int | None
    start_tick: int
    duration_ticks: int
    velocity: int = 80


@dataclass
class Score:
    notes: list[ScoreNote]
    bpm: float
    meter: str
    key: str
    pickup_ticks: int = 0
