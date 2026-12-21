"""Estimate jobs reachable from tract points by one scheduled transit ride."""

from functools import lru_cache

import numpy as np
import pandas as pd

EARTH_RADIUS_M = 6_371_000
METERS_PER_MINUTE = 80
TRIP_MINUTES = 45
INITIAL_WALK_MINUTES = 10
DEPARTURE_HOURS = (8, 20)


def estimate_tract_access(
    tract_points, timed_stops, stop_coords, job_locations, initial_walk_minutes=INITIAL_WALK_MINUTES,):
    """Return one row per tract with job counts for 08:00 and 20:00."""
    boardings = timed_stops.loc[
        timed_stops["pickup_type"].fillna(0).eq(0),
        ["trip_id", "stop_id", "stop_sequence", "departure"],
    ].rename(columns={"stop_sequence": "boarding_sequence"})
    minutes = boardings["departure"].dt.total_seconds() / 60
    in_windows = (minutes // 60).isin(DEPARTURE_HOURS) & (minutes % 60).le(TRIP_MINUTES)
    boardings = boardings.loc[in_windows]
    alightings = timed_stops.loc[
        timed_stops["drop_off_type"].fillna(0).eq(0),
        ["trip_id", "stop_id", "stop_sequence", "arrival"],
    ]

    stop_lat = np.radians(stop_coords["stop_lat"])
    stop_lon = np.radians(stop_coords["stop_lon"])
    block_lat = np.radians(job_locations["block_lat"].to_numpy())
    block_lon = np.radians(job_locations["block_lon"].to_numpy())
    job_counts = job_locations["C000"].to_numpy()
    max_distance = TRIP_MINUTES * METERS_PER_MINUTE

    @lru_cache(maxsize=None)
    def jobs_near_stop(stop_id):
        latitude = stop_lat.at[stop_id]
        longitude = stop_lon.at[stop_id]
        north_m = EARTH_RADIUS_M * (block_lat - latitude)
        candidates = np.flatnonzero(np.abs(north_m) <= max_distance)
        east_m = EARTH_RADIUS_M * (block_lon[candidates] - longitude) * np.cos(latitude)
        distances = np.hypot(north_m[candidates], east_m)
        in_range = distances <= max_distance
        return candidates[in_range], distances[in_range]

    results = []
    for tract_id, origin_lat, origin_lon in tract_points[
        ["tract_id", "origin_lat", "origin_lon"]
    ].itertuples(index=False, name=None):
        latitude, longitude = np.radians([origin_lat, origin_lon])
        distances = EARTH_RADIUS_M * np.hypot(
            stop_lat - latitude, (stop_lon - longitude) * np.cos(latitude)
        )
        nearby = distances.loc[distances.le(initial_walk_minutes * METERS_PER_MINUTE)]
        walk_times = pd.to_timedelta(nearby / METERS_PER_MINUTE, unit="min").rename("walk_time")
        origin_boardings = boardings.merge(walk_times, left_on="stop_id", right_index=True)

        row = {"tract_id": tract_id}
        for hour in DEPARTURE_HOURS:
            start = pd.Timedelta(hours=hour)
            deadline = start + pd.Timedelta(minutes=TRIP_MINUTES)
            can_board = (
                origin_boardings["departure"].ge(start + origin_boardings["walk_time"])
                & origin_boardings["departure"].le(deadline)
            )
            rides = origin_boardings.loc[
                can_board, ["trip_id", "boarding_sequence", "departure"]
            ].merge(alightings, on="trip_id")
            valid = (
                rides["stop_sequence"].gt(rides["boarding_sequence"])
                & rides["arrival"].ge(rides["departure"])
                & rides["arrival"].le(deadline)
            )
            arrivals = rides.loc[valid].groupby("stop_id")["arrival"].min()

            reached = np.zeros(len(job_counts), dtype=bool)
            for stop_id, arrival in arrivals.items():
                candidates, distances = jobs_near_stop(stop_id)
                remaining_minutes = (deadline - arrival).total_seconds() / 60
                reached[candidates[distances <= remaining_minutes * METERS_PER_MINUTE]] = True

            row[f"jobs_{hour:02d}"] = int(job_counts[reached].sum())
        results.append(row)
    return pd.DataFrame(results, columns=["tract_id", "jobs_08", "jobs_20"]).astype(
        {"tract_id": "string"}
    )
