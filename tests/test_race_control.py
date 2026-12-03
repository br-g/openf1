from datetime import datetime

from openf1.services.ingestor_livetiming.core.objects import Message
from openf1.services.ingestor_livetiming.core.processing.main import process_messages


def test_race_control_keeps_distinct_messages_from_the_same_second():
    timepoint = datetime(2026, 7, 26, 13, 35, 58)
    common_fields = {
        "Utc": timepoint.isoformat(),
        "Lap": 19,
        "Category": "Other",
    }
    first = "CAR 5 (BOR) TIME 1:27.330 DELETED - TRACK LIMITS AT TURN 7 LAP 17"
    second = "CAR 12 (ANT) TIME 1:25.632 DELETED - TRACK LIMITS AT TURN 7 LAP 19"
    messages = [
        Message(
            topic="RaceControlMessages",
            content={"Messages": [{**common_fields, "Message": text}]},
            timepoint=timepoint,
        )
        for text in (first, second, first)
    ]

    result = process_messages(meeting_key=1296, session_key=11342, messages=messages)
    documents = [doc.to_mongo_doc_sync() for doc in result["race_control"]]

    assert len(documents) == 2
    assert {doc["message"] for doc in documents} == {first, second}
    assert len({doc["_key"] for doc in documents}) == 2
