# Access to Opportunity in Atlanta

**Where do high rent burdens and limited transit access to jobs overlap?** This project compares 530 census tracts across Fulton and DeKalb counties, using scheduled weekday trips at 8 a.m. and 8 p.m. It also tests how the results change when riders can make one transfer or walk farther to their first stop.

[Explore the interactive map](https://alanpessoa1.github.io/atlanta-access-to-opportunity/) · [Tract results](results/tract_access.csv) · [Walking sensitivity results](results/first_walk_sensitivity.csv)

## What the analysis found

| Question | Result |
| --- | --- |
| How common was rent burden? | 50.5% of renter households with a reported rent-to-income ratio in Fulton and 58.5% in DeKalb spent at least 30% of income on gross rent. |
| Where did the two barriers overlap? | 100 of 521 tracts with a defined rent-burden rate had at least 50% of renters burdened and fewer than 10,000 jobs reachable at both times in the one-ride model. Of these tracts, 52 were in Fulton and 48 in DeKalb. |
| How sensitive was the overlap to the jobs threshold? | The overlap covered 84 tracts at 5,000 jobs, 100 at 10,000 jobs, and 135 at 20,000 jobs. |
| What changed when one transfer was allowed? | Estimated access increased at either departure time in 332 of all 530 tracts and in 16 of the 100 flagged tracts. Four of the 100 reached at least 10,000 jobs at one or both times. |
| What changed when the first walk could be longer? | Among the 76 flagged tracts with zero modeled access at both times, 36 gained access at one or both times and 40 stayed at zero when the first walk cap increased from 10 to 20 minutes in the one-ride model. |

## How access was estimated

- Each trip starts at a Census tract reference point and has a 45-minute budget covering walking, waiting and riding. Departures use the MARTA schedule active on Tuesday, May 5, 2026, in local time.
- Walking is approximated by straight-line distance at 80 meters per minute. The baseline allows a 10-minute initial walk and one ride. The transfer scenario allows up to two rides, a transfer walk of up to 400 meters, and a two-minute transfer buffer.
- A job block contributes its 2024 workplace job count once per origin and departure time if its reference point can be reached within the budget. Job destinations cover Georgia blocks in the input file. Service comes from the historical MARTA bus, rail and streetcar schedule.
- ACS 2020–2024 five-year estimates measure gross rent as a share of household income. The analysis excludes households for which the ratio was uncomputed and leaves nine tract rates undefined. County percentages use household totals.

These are modeled snapshots of scheduled access to existing jobs. They use tract and block reference points, do not model walk-only trips or other operators, and do not capture the street network, actual delays, job vacancies or whether jobs match residents' needs. The scenario comparisons describe what changes under the model assumptions.

## Reproduce the results

Download the five source files into a `data/` directory beside `analysis.py`. Keep the compressed files intact.

| Source | File |
| --- | --- |
| Census ACS 2020–2024, table B25070 | [acsdt5y2024-b25070.dat](https://www2.census.gov/programs-surveys/acs/summary_file/2024/table-based-SF/data/5YRData/acsdt5y2024-b25070.dat) |
| Census LEHD LODES 2024 workplace counts | [ga_wac_S000_JT00_2024.csv.gz](https://lehd.ces.census.gov/data/lodes/LODES8/ga/wac/ga_wac_S000_JT00_2024.csv.gz) |
| MARTA historical GTFS archive via Mobility Database | [mdb-368-202604190110.zip](https://files.mobilitydatabase.org/mdb-368/mdb-368-202604190110/mdb-368-202604190110.zip) |
| Census TIGER/Line 2024 Georgia tracts | [tl_2024_13_tract.zip](https://www2.census.gov/geo/tiger/TIGER2024/TRACT/tl_2024_13_tract.zip) |
| Census TIGER/Line 2024 Georgia tabulation blocks | [tl_2024_13_tabblock20.zip](https://www2.census.gov/geo/tiger/TIGER2024/TABBLOCK20/tl_2024_13_tabblock20.zip) |

From the repository root, run with Python 3.13:

```sh
python -m pip install -r requirements.txt
python analysis.py
```

The script regenerates both CSVs in `results/` and rebuilds the interactive map in `docs/`. To serve the map locally, run `python -m http.server --directory docs 8000` and open [http://localhost:8000](http://localhost:8000).
