# Adelaide Metro public transport dashboard

A Python and Power BI project that joins trip updates and vehicle positions from Adelaide Metro's GTFS Realtime feeds. The map shows vehicle positions from the current feed snapshot. A single trip can appear on several rows because each row represents a stop update.

[Download the Power BI template](map%20visual.pbit) · [View the original map export](map%20visual.pdf)

## Run the demo

Use Python 3.10+ and Power BI Desktop for the report template.

```sh
python -m pip install -r requirements.txt
python adelaidemetro_liveanalytics.py --demo
```

Open [`/data`](http://127.0.0.1:5000/data) for two synthetic stop updates and [`/status`](http://127.0.0.1:5000/status) for the source and refresh status. Keep the server running while opening the Power BI template. If prompted, select Anonymous access for the local address. To run on another port, update the data-source URL in each of the template's three Power Query queries.

For live data, run `python adelaidemetro_liveanalytics.py` while connected to the internet. Use **Refresh** in Power BI Desktop to load a new snapshot. The local API limits refresh attempts to once per minute and retains the last good snapshot if a request fails. Check `/status` and the source timestamp when interpreting the map. An initial feed failure returns HTTP 503. A successful pull of an older upstream feed can still contain old positions.

## Interpret the data

| Field | Meaning |
| --- | --- |
| `trip_id`, `route_id`, `stop_id` | Feed identifiers. The same trip can have updates for several stops. |
| `arrival_delay`, `departure_delay` | Seconds relative to schedule. A reported zero means on time. Null means the feed supplied no delay value. |
| `latitude`, `longitude`, `speed` | Values from a matching vehicle feed entry. Coordinates can be absent. GTFS speed is measured in metres per second. |
| `timestamp` | Trip update Unix timestamp in UTC seconds when provided. |

The template filters rows without coordinates out of the map. This prototype displays snapshots and does not accumulate a vehicle history.

Data source and attribution: [Adelaide Metro – Department for Infrastructure and Transport, South Australia](https://www.adelaidemetro.com.au/developer-info).
