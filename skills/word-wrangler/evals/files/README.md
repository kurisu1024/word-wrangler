# Larkfell weather station

A small logger on Larkfell hill reads five instruments every 30 minutes. It writes one row for each reading to a file for that day in `data/`.

Each night, `daily_summary.py` adds one row to `summary.csv`: the day's high, its low, and its rain.

Day files stay in `data/` until someone copies them to the backup drive. This folder is a copy from the logger, and it has only three days of data.

## Units

- Temperature: degrees Celsius
- Humidity: percent
- Wind speed: meters per second
- Wind direction: degrees from north
- Rain: tips of the rain gauge's bucket, changed to millimeters in the summary

All times are in Coordinated Universal Time.
