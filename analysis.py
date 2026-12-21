"""Reproduce the Atlanta job-access analysis and its interactive map."""

import argparse
import io
import zipfile
from pathlib import Path

import pandas as pd
import shapefile

from build_map import build_map
from tract_access import estimate_tract_access
from tract_transfer_access import estimate_transfer_access

COUNTIES = {"13121": "Fulton", "13089": "DeKalb"}
SERVICE_DATE = "20260505"
RENT_COLUMNS = [f"B25070_E{i:03d}" for i in range(7, 11)]
ROOT = Path(__file__).resolve().parent


def load_housing(data):
    rents = pd.read_csv(data / "acsdt5y2024-b25070.dat", sep="|", dtype={"GEO_ID": "string"})
    rents = rents.loc[rents["GEO_ID"].str.fullmatch(r"1400000US(13121|13089)\d{6}", na=False)].copy()
    rents["tract_id"] = rents["GEO_ID"].str[-11:]
    rents["county"] = rents["tract_id"].str[:5].map(COUNTIES)
    rents["rent_burdened"] = rents[RENT_COLUMNS].sum(axis=1, min_count=len(RENT_COLUMNS))
    denominator = rents["B25070_E001"] - rents["B25070_E011"]
    rents["rent_burden_pct"] = 100 * rents["rent_burdened"] / denominator.where(denominator.gt(0))
    return rents[["tract_id", "county", "rent_burdened", "rent_burden_pct"]]


def read_points(archive_path, id_field, lat_field, lon_field, is_needed):
    with zipfile.ZipFile(archive_path) as archive:
        dbf = next(name for name in archive.namelist() if name.endswith(".dbf"))
        reader = shapefile.Reader(dbf=io.BytesIO(archive.read(dbf)))
        fields = [id_field, lat_field, lon_field]
        return [
            (row[id_field], float(row[lat_field]), float(row[lon_field]))
            for row in reader.iterRecords(fields=fields)
            if is_needed(row[id_field])
        ]


def load_geography(data):
    tracts = read_points(
        data / "tl_2024_13_tract.zip", "GEOID", "INTPTLAT", "INTPTLON",
        lambda tract: tract[:5] in COUNTIES,
    )
    tract_points = pd.DataFrame(tracts, columns=["tract_id", "origin_lat", "origin_lon"])
    jobs = pd.read_csv(
        data / "ga_wac_S000_JT00_2024.csv.gz", usecols=["w_geocode", "C000"],
        dtype={"w_geocode": "string"},
    )
    job_blocks = set(jobs["w_geocode"])
    blocks = read_points(
        data / "tl_2024_13_tabblock20.zip", "GEOID20", "INTPTLAT20", "INTPTLON20",
        job_blocks.__contains__,
    )
    blocks = pd.DataFrame(blocks, columns=["w_geocode", "block_lat", "block_lon"])
    locations = jobs.merge(blocks, on="w_geocode", how="left", validate="one_to_one")
    if locations[["block_lat", "block_lon"]].isna().any().any():
        raise ValueError("Some blocks in the LODES jobs file lack Census reference points.")
    return tract_points, locations


def load_service(path):
    weekday = pd.to_datetime(SERVICE_DATE, format="%Y%m%d").day_name().lower()
    with zipfile.ZipFile(path) as archive:
        calendar = pd.read_csv(archive.open("calendar.txt"), dtype=str)
        exceptions = pd.read_csv(archive.open("calendar_dates.txt"), dtype=str)
        trips = pd.read_csv(archive.open("trips.txt"), dtype=str)
        stops = pd.read_csv(
            archive.open("stops.txt"), usecols=["stop_id", "stop_lat", "stop_lon"],
            dtype={"stop_id": "string"},
        ).set_index("stop_id")
        times = pd.read_csv(
            archive.open("stop_times.txt"),
            usecols=["trip_id", "stop_id", "stop_sequence", "arrival_time", "departure_time",
                     "pickup_type", "drop_off_type"],
            dtype={"trip_id": "string", "stop_id": "string"},
        )
    valid = (
        calendar[weekday].eq("1") & calendar["start_date"].le(SERVICE_DATE)
        & calendar["end_date"].ge(SERVICE_DATE)
    )
    active = set(calendar.loc[valid, "service_id"])
    changes = exceptions.loc[exceptions["date"].eq(SERVICE_DATE)]
    active.update(changes.loc[changes["exception_type"].eq("1"), "service_id"])
    active.difference_update(changes.loc[changes["exception_type"].eq("2"), "service_id"])
    times = times.loc[times["trip_id"].isin(trips.loc[trips["service_id"].isin(active), "trip_id"])].copy()
    for column in ("arrival", "departure"):
        times[column] = pd.to_timedelta(times[f"{column}_time"])
    return times, stops


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, default=ROOT / "data")
    parser.add_argument("--out", type=Path, default=ROOT / "results")
    parser.add_argument("--map", type=Path, default=ROOT / "docs" / "index.html")
    args = parser.parse_args()
    housing = load_housing(args.data)
    points, jobs = load_geography(args.data)
    times, stops = load_service(args.data / "mdb-368-202604190110.zip")
    access = estimate_transfer_access(points, times, stops, jobs)
    result = housing.merge(access, on="tract_id", validate="one_to_one").sort_values("tract_id")
    for hour in ("08", "20"):
        result[f"jobs_gained_{hour}"] = result[f"jobs_with_transfer_{hour}"] - result[f"direct_jobs_{hour}"]

    high_rent = result["rent_burden_pct"].ge(50)
    both = high_rent & result[["direct_jobs_08", "direct_jobs_20"]].lt(10_000).all(axis=1)
    zeros = result.loc[both & result[["direct_jobs_08", "direct_jobs_20"]].eq(0).all(axis=1), "tract_id"]
    walk_test = estimate_tract_access(
        points.loc[points["tract_id"].isin(zeros)], times, stops, jobs, initial_walk_minutes=20,
    ).sort_values("tract_id")
    args.out.mkdir(parents=True, exist_ok=True)
    result.to_csv(args.out / "tract_access.csv", index=False)
    walk_test.to_csv(args.out / "first_walk_sensitivity.csv", index=False)
    build_map(result, args.data / "tl_2024_13_tract.zip", args.map)
    print(f"Tracts screened: {result['rent_burden_pct'].notna().sum()} of {len(result)}")
    print(f"Flagged at the 10,000-job cutoff: {both.sum()}")
    print(f"Flagged tracts gaining access with a transfer: {(both & result[['jobs_gained_08','jobs_gained_20']].gt(0).any(axis=1)).sum()}")
    print(f"Still zero with a 20-minute first walk: {walk_test[['jobs_08','jobs_20']].eq(0).all(axis=1).sum()} of {len(walk_test)}")


if __name__ == "__main__":
    main()
