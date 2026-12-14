import statistics
import tracemalloc
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter

from localstack.state.snapshot_io import JsonSnapshot

print("entries median_ms peak_KiB")
with TemporaryDirectory() as d:
    for n in (10, 1000):
        s = JsonSnapshot(Path(d) / "state.json")
        state = {str(i): {"value": "x" * 1024} for i in range(n)}
        times = []
        for i in range(15):
            state["revision"] = i
            t = perf_counter()
            s.save(state)
            times.append((perf_counter() - t) * 1000)
        tracemalloc.start()
        s.save(state)
        peak = tracemalloc.get_traced_memory()[1]
        tracemalloc.stop()
        print(n, round(statistics.median(times), 2), round(peak / 1024), flush=True)
