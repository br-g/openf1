from datetime import datetime, timezone

from openf1.services.ingestor_livetiming.core.objects import Message
from openf1.services.ingestor_livetiming.core.processing.collections.pit import (
    PitCollection,
)

TIMEPOINT = datetime(2026, 6, 7, 18, 0, 0, tzinfo=timezone.utc)


def _pitstop(driver_number: int, **fields) -> Message:
    return Message(
        topic="PitStop",
        content={"RacingNumber": str(driver_number), **fields},
        timepoint=TIMEPOINT,
    )


def _pitstopseries(entries_by_driver: dict) -> Message:
    return Message(
        topic="PitStopSeries",
        content={"PitTimes": entries_by_driver},
        timepoint=TIMEPOINT,
    )


def _driver_laps(documents) -> list[tuple[int, int]]:
    return [(doc.driver_number, doc.lap_number) for doc in documents]


def test_pitstop_without_lap_does_not_inherit_another_drivers_lap():
    """A PitStop message without "Lap" must not use the last lap seen for another
    driver (https://github.com/br-g/openf1/issues/484)."""
    collection = PitCollection(meeting_key=1285, session_key=11234)

    list(
        collection.process_message(
            _pitstop(44, Lap="17", PitLaneTime="24.0", PitStopTime="2.3")
        )
    )
    documents = list(
        collection.process_message(_pitstop(16, PitLaneTime="23.8", PitStopTime="2.4"))
    )

    # Car 16 has no known lap: the message is skipped instead of being stored on
    # car 44's lap 17.
    assert documents == []


def test_pitstop_without_lap_uses_the_same_drivers_last_lap():
    collection = PitCollection(meeting_key=1285, session_key=11234)

    list(
        collection.process_message(
            _pitstop(16, Lap="25", PitLaneTime="23.1", PitStopTime="2.2")
        )
    )
    list(
        collection.process_message(
            _pitstop(44, Lap="17", PitLaneTime="24.0", PitStopTime="2.3")
        )
    )
    documents = list(
        collection.process_message(_pitstop(16, PitLaneTime="23.8", PitStopTime="2.4"))
    )

    assert _driver_laps(documents) == [(16, 25)]


def test_pitstopseries_without_lap_does_not_inherit_another_drivers_lap():
    collection = PitCollection(meeting_key=1285, session_key=11234)

    documents = list(
        collection.process_message(
            _pitstopseries(
                {
                    "44": [
                        {
                            "Timestamp": "2026-06-07T18:00:00Z",
                            "PitStop": {
                                "Lap": "17",
                                "PitLaneTime": "24.0",
                                "PitStopTime": "2.3",
                            },
                        }
                    ],
                    "16": [
                        {
                            "Timestamp": "2026-06-07T18:00:01Z",
                            "PitStop": {
                                "PitLaneTime": "23.8",
                                "PitStopTime": "2.4",
                            },
                        }
                    ],
                }
            )
        )
    )

    assert _driver_laps(documents) == [(44, 17)]
