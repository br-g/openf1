import asyncio
from unittest.mock import MagicMock, patch

from openf1.util import db


class _FakeCursor:
    def __init__(self, docs=None):
        self._docs = docs or []

    async def to_list(self, length=None):
        return self._docs


def test_mutable_collection_applies_non_key_filters_after_dedup():
    captured = {}

    def fake_aggregate(pipeline, maxTimeMS=None):
        captured["pipeline"] = pipeline
        return _FakeCursor(
            [{"_id": 1, "_key": "11431_1_16", "session_key": 11431, "lap_end": 2}]
        )

    fake_collection = MagicMock()
    fake_collection.aggregate.side_effect = fake_aggregate
    fake_db = {"stints": fake_collection}

    filters = {
        "session_key": [{"$eq": 11431}],
        "driver_number": [{"$eq": 16}],
        "lap_end": [{"$lt": 3}],
    }

    with patch.object(db, "_get_mongo_db_async", return_value=fake_db):
        results = asyncio.run(db.get_documents("stints", filters))

    assert results == [{"session_key": 11431, "lap_end": 2}]
    pipeline = captured["pipeline"]
    stage_names = [list(stage.keys())[0] for stage in pipeline]
    assert stage_names == [
        "$match",
        "$sort",
        "$group",
        "$replaceRoot",
        "$match",
        "$sort",
    ]

    pre_match_text = str(pipeline[0]["$match"])
    post_match_text = str(pipeline[4]["$match"])
    assert "session_key" in pre_match_text
    assert "driver_number" in pre_match_text
    assert "lap_end" not in pre_match_text
    assert "lap_end" in post_match_text


def test_immutable_collection_keeps_single_pre_group_match():
    captured = {}

    def fake_aggregate(pipeline, maxTimeMS=None):
        captured["pipeline"] = pipeline
        return _FakeCursor([])

    fake_collection = MagicMock()
    fake_collection.aggregate.side_effect = fake_aggregate
    fake_db = {"car_data": fake_collection}

    filters = {
        "session_key": [{"$eq": 11431}],
        "speed": [{"$gt": 300}],
    }

    with patch.object(db, "_get_mongo_db_async", return_value=fake_db):
        asyncio.run(db.get_documents("car_data", filters))

    stage_names = [list(stage.keys())[0] for stage in captured["pipeline"]]
    assert stage_names == ["$match", "$sort", "$group", "$replaceRoot", "$sort"]


def test_empty_pre_filters_falls_back_to_pre_group_match():
    captured = {}

    def fake_aggregate(pipeline, maxTimeMS=None):
        captured["pipeline"] = pipeline
        return _FakeCursor([])

    fake_collection = MagicMock()
    fake_collection.aggregate.side_effect = fake_aggregate
    fake_db = {"drivers": fake_collection}

    filters = {"driver_number": [{"$eq": 43}]}

    with patch.object(db, "_get_mongo_db_async", return_value=fake_db):
        asyncio.run(db.get_documents("drivers", filters))

    pipeline = captured["pipeline"]
    stage_names = [list(stage.keys())[0] for stage in pipeline]
    assert stage_names == ["$match", "$sort", "$group", "$replaceRoot", "$sort"]
    assert "driver_number" in str(pipeline[0]["$match"])
