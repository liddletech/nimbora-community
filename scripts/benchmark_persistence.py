"""Measure immediate writes and deferred bursts against temporary snapshots."""

import argparse
import os
import statistics
import tracemalloc
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter

from localstack.state.snapshot_io import JsonSnapshot


def benchmark(path: Path, entries: int, writes: int, deferred: bool) -> None:
    if deferred:
        from localstack.state.persistence import DeferredSnapshot

        snapshot = DeferredSnapshot(path, "MANUAL", 15)
    else:
        snapshot = JsonSnapshot(path)
    state = {str(i): {"value": "x" * 1024} for i in range(entries)}
    times = []
    for revision in range(writes):
        state["revision"] = revision
        start = perf_counter()
        snapshot.save(state)
        times.append((perf_counter() - start) * 1000)

    tracemalloc.start()
    state["revision"] = writes
    snapshot.save(state)
    peak = tracemalloc.get_traced_memory()[1]
    tracemalloc.stop()
    flush_ms = 0.0
    if deferred:
        start = perf_counter()
        snapshot.flush()
        flush_ms = (perf_counter() - start) * 1000
    if JsonSnapshot(path).load() != state:
        raise RuntimeError("Saved state did not round-trip")
    print(
        entries,
        round(statistics.median(times), 2),
        round(peak / 1024),
        round(flush_ms, 2),
        flush=True,
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--deferred", action="store_true", help="Flush once after all saves")
    parser.add_argument("--encrypted", action="store_true", help="Use a disposable encryption key")
    parser.add_argument("--entries", type=int, nargs="+", default=[10, 1000])
    parser.add_argument("--writes", type=int, default=15)
    args = parser.parse_args()
    if min(args.entries) < 1 or args.writes < 1:
        parser.error("entries and writes must be positive")
    print("entries median_save_ms peak_save_KiB flush_ms")
    with TemporaryDirectory() as directory:
        root = Path(directory)
        if args.encrypted:
            key = root / "key"
            key.write_bytes(os.urandom(32))
            os.environ["PERSISTENCE_KEY_FILE"] = str(key)
        for entries in args.entries:
            benchmark(root / "state.json", entries, args.writes, args.deferred)


if __name__ == "__main__":
    main()
