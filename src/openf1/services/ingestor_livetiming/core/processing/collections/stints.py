from collections import defaultdict
from copy import deepcopy
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Iterator

from openf1.services.ingestor_livetiming.core.objects import (
    Collection,
    Document,
    Message,
)

# Topics giving the lap of each pit stop, from most to least reliable
PIT_TOPICS = ("PitStop", "PitStopSeries", "PitLaneTimeCollection")


@dataclass(eq=False)
class Stint(Document):
    meeting_key: int
    session_key: int
    stint_number: int
    driver_number: int
    lap_start: int
    lap_end: int
    compound: str | None = None
    tyre_age_at_start: int | None = None
    _date_start_last_lap: datetime | None = None
    # Lap range counted from lap updates as messages arrive. It is published
    # unless pit stops give the boundaries (see `_get_lap_ranges`).
    _counted_lap_start: int | None = None
    _counted_lap_end: int | None = None

    @property
    def unique_key(self) -> tuple:
        return (self.session_key, self.stint_number, self.driver_number)


@dataclass
class StintsCollection(Collection):
    name = "stints"
    source_topics = {"TimingAppData", "TimingData", "SessionInfo", *PIT_TOPICS}

    stints: defaultdict = field(default_factory=lambda: defaultdict(dict))
    updated_stints: set = field(
        default_factory=set
    )  # stints updated since last message
    # Laps of the pit stops of each driver, by source topic
    pit_laps: defaultdict = field(
        default_factory=lambda: defaultdict(lambda: defaultdict(set))
    )
    is_session_a_race: bool | None = None

    def _get_last_stint(self, driver_number: int) -> Stint | None:
        stint_numbers = self.stints[driver_number].keys()
        if len(stint_numbers) == 0:
            return None

        stint_numbers = [int(n) for n in stint_numbers]
        last_stint_number = max(stint_numbers)
        return self.stints[driver_number][last_stint_number]

    def _update_stint(
        self, driver_number: int, stint_number: int, property: str, value: any
    ):
        stint = self.stints[driver_number][stint_number]
        old_value = getattr(stint, property)
        if value != old_value:
            setattr(stint, property, value)
            self.updated_stints.add(stint)

    def _add_stint(self, driver_number: int, stint_number: int, timepoint: datetime):
        last_stint = self._get_last_stint(driver_number)

        # Sometimes, lap information arrives before stint information.
        # We detect this using time points and correct it.
        if (
            last_stint is not None
            and last_stint._date_start_last_lap is not None
            and timepoint - last_stint._date_start_last_lap < timedelta(seconds=10)
        ):
            last_stint._counted_lap_end -= 1

        lap_start = last_stint._counted_lap_end + 1 if last_stint is not None else 1
        new_stint = Stint(
            meeting_key=self.meeting_key,
            session_key=self.session_key,
            driver_number=driver_number,
            stint_number=stint_number,
            lap_start=lap_start,
            lap_end=lap_start,
            _counted_lap_start=lap_start,
            _counted_lap_end=lap_start,
        )
        self.stints[driver_number][stint_number] = new_stint
        self._update_lap_ranges(driver_number)

    def _get_lap_ranges(self, driver_number: int) -> list[tuple[int, int]]:
        """Returns the (lap_start, lap_end) of each stint of a driver, in order.

        Counting laps as messages arrive puts a boundary on the wrong lap when
        the new stint and the lap count update arrive in an unexpected order
        (#512), or when F1 opens a stint early, e.g. after a pit-lane start, and
        writes the real tyre into it at the next stop (#511). So in races, when
        a driver has exactly one stint more than pit stops, each stint after
        the first starts on the lap after its stop. Otherwise (stop without a
        tyre change, tyre change under red flag, stop not received yet), the
        counted ranges are used.
        """
        stints = [s for _, s in sorted(self.stints[driver_number].items())]
        counted = [(s._counted_lap_start, s._counted_lap_end) for s in stints]
        if not self.is_session_a_race or len(stints) < 2:
            return counted

        for topic in PIT_TOPICS:
            pit_laps = sorted(self.pit_laps[topic][driver_number])
            if len(pit_laps) != len(stints) - 1:
                continue
            lap_starts = [1] + [lap + 1 for lap in pit_laps]
            lap_ends = pit_laps + [max(counted[-1][1], lap_starts[-1])]
            return list(zip(lap_starts, lap_ends))

        return counted

    def _update_lap_ranges(self, driver_number: int):
        stints = [s for _, s in sorted(self.stints[driver_number].items())]
        lap_ranges = self._get_lap_ranges(driver_number)
        for stint, (lap_start, lap_end) in zip(stints, lap_ranges):
            for property, value in (("lap_start", lap_start), ("lap_end", lap_end)):
                self._update_stint(
                    driver_number=driver_number,
                    stint_number=stint.stint_number,
                    property=property,
                    value=value,
                )

    def _add_pit_lap(self, topic: str, driver_number: any, lap_number: any):
        try:
            driver_number = int(driver_number)
            lap_number = int(lap_number)
        except Exception:
            return
        self.pit_laps[topic][driver_number].add(lap_number)
        self._update_lap_ranges(driver_number)

    def _process_pit_message(self, message: Message):
        if message.topic == "PitStop":
            self._add_pit_lap(
                topic=message.topic,
                driver_number=message.content.get("RacingNumber"),
                lap_number=message.content.get("Lap"),
            )
            return

        pit_times = message.content.get("PitTimes")
        if not isinstance(pit_times, dict):
            return

        for driver_number, data in pit_times.items():
            if message.topic == "PitLaneTimeCollection":
                if isinstance(data, dict):
                    self._add_pit_lap(
                        topic=message.topic,
                        driver_number=driver_number,
                        lap_number=data.get("Lap"),
                    )
                continue

            # PitStopSeries
            if isinstance(data, dict):
                data = list(data.values())
            elif not isinstance(data, list):
                continue
            for pit_info in data:
                if isinstance(pit_info, dict) and isinstance(
                    pit_info.get("PitStop"), dict
                ):
                    self._add_pit_lap(
                        topic=message.topic,
                        driver_number=driver_number,
                        lap_number=pit_info["PitStop"].get("Lap"),
                    )

    def process_message(self, message: Message) -> Iterator[Stint]:
        if message.topic == "SessionInfo":
            session_type = message.content.get("Type")
            if isinstance(session_type, str):
                self.is_session_a_race = session_type.lower() == "race"

        elif message.topic in PIT_TOPICS:
            self._process_pit_message(message)

        elif message.topic == "TimingAppData":
            for driver_number, data in message.content["Lines"].items():
                try:
                    driver_number = int(driver_number)
                except Exception:
                    continue

                if not isinstance(data, dict):
                    continue

                stints_data = data.get("Stints")
                if stints_data:
                    if isinstance(stints_data, list):
                        # A keyframe lists every stint so far, in order
                        stints_number = list(range(len(stints_data)))
                    elif isinstance(stints_data, dict):
                        stints_number = sorted(list(stints_data.keys()))
                        stints_data = [v for _, v in sorted(list(stints_data.items()))]
                    else:
                        continue

                    for stint_number, stint_data in zip(stints_number, stints_data):
                        try:
                            stint_number = int(stint_number) + 1
                        except Exception:
                            continue

                        if stint_number not in self.stints[driver_number]:
                            self._add_stint(
                                driver_number=driver_number,
                                stint_number=stint_number,
                                timepoint=message.timepoint,
                            )

                        if not isinstance(stint_data, dict):
                            continue

                        if "Compound" in stint_data:
                            self._update_stint(
                                driver_number=driver_number,
                                stint_number=stint_number,
                                property="compound",
                                value=stint_data["Compound"],
                            )
                        if stint_data.get("StartLaps") is not None:
                            # `StartLaps` is the tyre age at fitting. F1 often corrects
                            # it just after the stint first appears, so always apply it.
                            self._update_stint(
                                driver_number=driver_number,
                                stint_number=stint_number,
                                property="tyre_age_at_start",
                                value=stint_data["StartLaps"],
                            )
                        elif "TotalLaps" in stint_data:
                            stint = self.stints[driver_number][stint_number]
                            if stint.tyre_age_at_start is None:
                                self._update_stint(
                                    driver_number=driver_number,
                                    stint_number=stint_number,
                                    property="tyre_age_at_start",
                                    value=stint_data["TotalLaps"],
                                )

        elif message.topic == "TimingData":
            if "Lines" not in message.content:
                return

            for driver_number, data in message.content["Lines"].items():
                try:
                    driver_number = int(driver_number)
                except Exception:
                    continue

                if not isinstance(data, dict):
                    continue

                if len(self.stints[driver_number]) == 0:
                    self._add_stint(
                        driver_number=driver_number,
                        stint_number=1,
                        timepoint=message.timepoint,
                    )

                if "NumberOfLaps" in data:
                    stint = self._get_last_stint(driver_number)
                    if stint is not None:
                        if data["NumberOfLaps"] is not None:
                            stint._counted_lap_end = data["NumberOfLaps"]
                            self._update_lap_ranges(driver_number)
                        self._update_stint(
                            driver_number=driver_number,
                            stint_number=stint.stint_number,
                            property="_date_start_last_lap",
                            value=message.timepoint,
                        )

        yield from deepcopy(self.updated_stints)
        self.updated_stints = set()
