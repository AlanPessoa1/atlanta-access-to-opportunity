"""Compare scheduled job access with one ride and with up to one transfer."""

from functools import lru_cache

import numpy as np
import pandas as pd

EARTH_RADIUS_M = 6_371_000
WALK_SPEED_M_PER_SECOND = 80 / 60
TRIP_SECONDS = 45 * 60
FIRST_WALK_LIMIT_M = 800
TRANSFER_WALK_LIMIT_M = 400
TRANSFER_BUFFER_SECONDS = 120
DEPARTURE_HOURS = (8, 20)


def estimate_transfer_access(tract_points, timed_stops, stop_coords, job_locations):
    """Return the original and one-transfer job counts for each tract and hour."""
    stop_indices = pd.Series(np.arange(len(stop_coords)), index=stop_coords.index)
    stop_lat = np.radians(stop_coords["stop_lat"].to_numpy())
    stop_lon = np.radians(stop_coords["stop_lon"].to_numpy())
    block_lat = np.radians(job_locations["block_lat"].to_numpy())
    block_lon = np.radians(job_locations["block_lon"].to_numpy())
    jobs = job_locations["C000"].to_numpy()

    events = timed_stops.sort_values(["trip_id", "stop_sequence"]).copy()
    events["stop_index"] = events["stop_id"].map(stop_indices)
    if events["stop_index"].isna().any():
        raise ValueError("Some scheduled events have no stop coordinates")
    events["stop_index"] = events["stop_index"].astype(int)
    events["position"] = events.groupby("trip_id", sort=False).cumcount()
    events["arrival_s"] = events["arrival"].dt.total_seconds()
    events["departure_s"] = events["departure"].dt.total_seconds()

    trips = {}
    for trip_id, rows in events.groupby("trip_id", sort=False):
        trips[trip_id] = (
            rows["stop_index"].to_numpy(),
            rows["arrival_s"].to_numpy(),
            rows["drop_off_type"].fillna(0).eq(0).to_numpy(),
        )

    boardings = events.loc[events["pickup_type"].fillna(0).eq(0)]
    boards_by_hour = {}
    for hour in DEPARTURE_HOURS:
        start = hour * 3600
        in_window = boardings["departure_s"].between(start, start + TRIP_SECONDS)
        boards_by_hour[hour] = {
            stop: list(rows[["trip_id", "position", "departure_s"]].itertuples(index=False, name=None))
            for stop, rows in boardings.loc[in_window].groupby("stop_index", sort=False)
        }

    def ride_arrivals(ready, boardings_at_stop, deadline):
        earliest_boarding = {}
        for stop in np.flatnonzero(ready <= deadline):
            for trip, position, departure in boardings_at_stop.get(stop, ()):
                if departure < ready[stop]:
                    continue
                previous = earliest_boarding.get(trip)
                if previous is None or position < previous[0]:
                    earliest_boarding[trip] = (position, departure)

        result = np.full(len(stop_coords), np.inf)
        for trip, (position, departure) in earliest_boarding.items():
            stations, times, can_exit = trips[trip]
            after_boarding = slice(position + 1, None)
            downstream = times[after_boarding]
            valid = can_exit[after_boarding] & (downstream >= departure) & (downstream <= deadline)
            np.minimum.at(result, stations[after_boarding][valid], downstream[valid])
        return result

    @lru_cache(maxsize=None)
    def transfer_stops(stop):
        distances = EARTH_RADIUS_M * np.hypot(
            stop_lat - stop_lat[stop],
            (stop_lon - stop_lon[stop]) * np.cos(stop_lat[stop]),
        )
        nearby = np.flatnonzero(distances <= TRANSFER_WALK_LIMIT_M)
        seconds = distances[nearby] / WALK_SPEED_M_PER_SECOND + TRANSFER_BUFFER_SECONDS
        return nearby, seconds

    @lru_cache(maxsize=None)
    def jobs_near_stop(stop):
        limit = WALK_SPEED_M_PER_SECOND * TRIP_SECONDS
        north = EARTH_RADIUS_M * (block_lat - stop_lat[stop])
        candidates = np.flatnonzero(np.abs(north) <= limit)
        east = EARTH_RADIUS_M * (block_lon[candidates] - stop_lon[stop]) * np.cos(stop_lat[stop])
        distances = np.hypot(north[candidates], east)
        close = distances <= limit
        return candidates[close], distances[close]

    def count_jobs(arrivals, deadline):
        reached = np.zeros(len(jobs), dtype=bool)
        for stop in np.flatnonzero(arrivals <= deadline):
            candidates, distances = jobs_near_stop(stop)
            within_budget = distances <= (deadline - arrivals[stop]) * WALK_SPEED_M_PER_SECOND
            reached[candidates[within_budget]] = True
        return int(jobs[reached].sum())

    rows = []
    for tract_id, latitude, longitude in tract_points[
        ["tract_id", "origin_lat", "origin_lon"]
    ].itertuples(index=False, name=None):
        latitude, longitude = np.radians([latitude, longitude])
        distances = EARTH_RADIUS_M * np.hypot(
            stop_lat - latitude, (stop_lon - longitude) * np.cos(latitude)
        )
        walk_seconds = np.where(distances <= FIRST_WALK_LIMIT_M, distances / WALK_SPEED_M_PER_SECOND, np.inf)
        row = {"tract_id": tract_id}
        for hour in DEPARTURE_HOURS:
            start = hour * 3600
            deadline = start + TRIP_SECONDS
            boardings_at_stop = boards_by_hour[hour]
            first = ride_arrivals(start + walk_seconds, boardings_at_stop, deadline)
            transfer_ready = np.full(len(stop_coords), np.inf)
            for stop in np.flatnonzero(first <= deadline - TRANSFER_BUFFER_SECONDS):
                nearby, seconds = transfer_stops(stop)
                transfer_ready[nearby] = np.minimum(transfer_ready[nearby], first[stop] + seconds)
            second = ride_arrivals(transfer_ready, boardings_at_stop, deadline)
            row[f"direct_jobs_{hour:02d}"] = count_jobs(first, deadline)
            row[f"jobs_with_transfer_{hour:02d}"] = count_jobs(np.minimum(first, second), deadline)
        rows.append(row)
    return pd.DataFrame(rows).astype({"tract_id": "string"})
