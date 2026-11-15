# Benchmarks

Run them yourself:

```
make bench
```

or `PYTHONPATH=src python bench/run.py`. The script uses `timeit` from the standard library and reports the best of five repeats, so the numbers are a floor for one CPU core, not a throughput promise. Compare runs on the same machine only.

The per-year exception lists, FedACH closures and per-date window lists are cached on the calendar and schedule objects, as they would be in a long-running service; the "cold" row builds a fresh `FedACH` each time, which includes computing a year of processing gaps. The day-by-day walk is the obvious implementation, shown for comparison.

## Results

Python 3.13.5 on x86_64 (linux), November 15, 2026:

| case | µs/op | ops/s |
|---|---:|---:|
| is_business_day | 0.22 | 4,565,809 |
| add 1 business days (jump) | 3.16 | 316,049 |
| add 10 business days (jump) | 3.10 | 322,838 |
| add 250 business days (jump) | 5.25 | 190,513 |
| add 2500 business days (jump) | 10.80 | 92,562 |
| add 250 business days (day-by-day walk) | 88.78 | 11,263 |
| add 2500 business days (day-by-day walk) | 916.84 | 1,091 |
| sub 250 business days | 5.29 | 189,211 |
| count over 10 years | 5.88 | 170,079 |
| FedACH settle, warm caches | 8.23 | 121,498 |
| FedACH settle, cold (new schedule object) | 2,267.40 | 441 |
| FedACH windows for one processing date, cached | 0.08 | 12,742,847 |
| FedACH latest_receipt | 11.46 | 87,235 |
| Fedwire settle | 10.21 | 97,911 |
| FedNow cycle date | 1.91 | 522,579 |
| tplus T+1 with cutoff | 6.00 | 166,689 |
| quote across four rail options | 35.20 | 28,407 |
| wall_to_utc (normal hour) | 1.21 | 826,604 |
| wall_to_utc (DST gap) | 6.93 | 144,338 |
