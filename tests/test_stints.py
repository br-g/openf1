"""Stint lap ranges around pit stops, on message sequences modelled on #511 and #512."""

from datetime import datetime, timedelta, timezone

from openf1.services.ingestor_livetiming.core.objects import Message
from openf1.services.ingestor_livetiming.core.processing.collections.stints import (
    StintsCollection,
)

DRIVER = 12
T0 = datetime(2026, 5, 24, 20, 0, tzinfo=timezone.utc)


class Session:
    def __init__(self, session_type: str = "Race"):
        self.collection = StintsCollection(meeting_key=1, session_key=2)
        self.time = T0
        self.send("SessionInfo", {"Type": session_type})

    def send(self, topic: str, content: dict, after: float = 1.0):
        self.time += timedelta(seconds=after)
        message = Message(topic=topic, content=content, timepoint=self.time)
        list(self.collection.process_message(message))

    def laps(self, first: int, last: int):
        """Completes laps `first` to `last`, about 90 s apart"""
        for lap in range(first, last + 1):
            self.send(
                "TimingData",
                {"Lines": {str(DRIVER): {"NumberOfLaps": lap}}},
                after=90,
            )

    def stint(self, index: int, compound: str, after: float = 1.0):
        self.send(
            "TimingAppData",
            {"Lines": {str(DRIVER): {"Stints": {str(index): {"Compound": compound}}}}},
            after=after,
        )

    def pit_stop(self, lap: int):
        self.send("PitStop", {"RacingNumber": str(DRIVER), "Lap": str(lap)})

    def pit_lane_time(self, lap: int):
        self.send(
            "PitLaneTimeCollection",
            {"PitTimes": {str(DRIVER): {"Lap": str(lap), "Duration": "24.1"}}},
        )

    def ranges(self) -> list[tuple]:
        stints = sorted(self.collection.stints[DRIVER].items())
        return [(s.compound, s.lap_start, s.lap_end) for _, s in stints]


def test_stint_arriving_just_after_the_lap_count_starts_after_the_stop_lap():
    # #512, Montreal 2026: the new stint arrives < 10 s after the lap count
    # of the stop lap, which used to move the boundary one lap early.
    s = Session()
    s.stint(0, "SOFT")
    s.laps(1, 31)
    s.stint(1, "MEDIUM", after=0.8)
    s.pit_stop(31)
    s.laps(32, 68)
    assert s.ranges() == [("SOFT", 1, 31), ("MEDIUM", 32, 68)]


def test_stint_arriving_before_the_lap_count_starts_after_the_stop_lap():
    s = Session()
    s.stint(0, "SOFT")
    s.laps(1, 30)
    s.stint(1, "MEDIUM", after=60)
    s.laps(31, 31)
    s.pit_stop(31)
    s.laps(32, 68)
    assert s.ranges() == [("SOFT", 1, 31), ("MEDIUM", 32, 68)]


def test_stint_opened_early_after_a_pit_lane_start():
    # #511, 11388 driver 14: index 1 appears at pit exit after the start and is
    # rewritten with the real tyre at the only stop, on lap 35.
    s = Session()
    s.stint(0, "SOFT")
    s.stint(1, "SOFT", after=30)
    s.laps(1, 35)
    s.pit_stop(35)
    s.stint(1, "MEDIUM")
    s.laps(36, 61)
    assert s.ranges() == [("SOFT", 1, 35), ("MEDIUM", 36, 61)]


def test_every_stint_shifted_by_an_early_index():
    # #511, 11731 driver 23: one early index shifts every later stint until
    # the stop count catches up with it.
    s = Session()
    s.stint(0, "INTERMEDIATE")
    s.stint(1, "SOFT", after=30)
    s.laps(1, 9)
    s.stint(2, "HARD", after=5)
    s.pit_stop(9)
    s.laps(10, 16)
    s.stint(3, "SOFT", after=5)
    s.pit_stop(16)
    s.laps(17, 29)
    s.pit_stop(29)
    s.laps(30, 41)
    assert s.ranges() == [
        ("INTERMEDIATE", 1, 9),
        ("SOFT", 10, 16),
        ("HARD", 17, 29),
        ("SOFT", 30, 41),
    ]


def test_pit_stop_on_the_first_lap():
    # #511 and #512, 11291 driver 81: stint 1 used to be laps 1-0.
    s = Session()
    s.stint(0, "INTERMEDIATE")
    s.laps(1, 1)
    s.stint(1, "MEDIUM", after=0.5)
    s.pit_stop(1)
    s.laps(2, 12)
    s.stint(2, "MEDIUM", after=20)
    s.pit_stop(12)
    s.laps(13, 20)
    assert s.ranges() == [
        ("INTERMEDIATE", 1, 1),
        ("MEDIUM", 2, 12),
        ("MEDIUM", 13, 20),
    ]


def test_drive_through_in_pit_lane_times_is_not_a_stint_boundary():
    # A drive-through has a pit lane time but no stop and no new stint.
    s = Session()
    s.stint(0, "MEDIUM")
    s.laps(1, 10)
    s.stint(1, "HARD", after=20)
    s.pit_stop(10)
    s.pit_lane_time(10)
    s.laps(11, 20)
    s.pit_lane_time(20)
    s.laps(21, 30)
    s.stint(2, "MEDIUM", after=20)
    s.pit_stop(30)
    s.pit_lane_time(30)
    s.laps(31, 50)
    assert s.ranges() == [("MEDIUM", 1, 10), ("HARD", 11, 30), ("MEDIUM", 31, 50)]


def test_lap_count_is_kept_when_stops_and_stints_do_not_match():
    # E.g. tyres changed under a red flag: a new stint without a pit stop.
    s = Session()
    s.stint(0, "MEDIUM")
    s.laps(1, 10)
    s.stint(1, "HARD", after=20)
    s.pit_stop(10)
    s.laps(11, 20)
    s.stint(2, "SOFT", after=600)
    s.laps(21, 30)
    assert s.ranges() == [("MEDIUM", 1, 10), ("HARD", 11, 20), ("SOFT", 21, 30)]


def test_pit_stops_are_not_used_outside_races():
    s = Session(session_type="Practice")
    s.stint(0, "SOFT")
    s.laps(1, 5)
    s.stint(1, "SOFT", after=0.8)
    s.pit_stop(5)
    s.laps(6, 8)
    # Unchanged behaviour: the lap count gives the boundary.
    assert s.ranges() == [("SOFT", 1, 4), ("SOFT", 5, 8)]
