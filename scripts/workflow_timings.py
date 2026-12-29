"""Render a GitHub Actions jobs response as a Markdown timing summary."""

import json
import sys
from datetime import datetime


def seconds(value: str) -> int:
    return int(datetime.fromisoformat(value.replace("Z", "+00:00")).timestamp())


def duration(seconds: int) -> str:
    return f"{seconds // 60}m {seconds % 60:02d}s"


def span(rows: list[tuple[str, int, int, str]]) -> int:
    return max(row[2] for row in rows) - min(row[1] for row in rows)


def report(response: dict) -> None:
    print("## Verification timings\n")
    rows = [
        (job["name"], seconds(job["started_at"]), seconds(job["completed_at"]), job["conclusion"])
        for job in response["jobs"]
        if job.get("started_at") and job.get("completed_at") and job["conclusion"] != "skipped"
    ]
    if not rows:
        print("No completed jobs available.")
        return
    if response.get("total_count", 0) > len(response["jobs"]):
        print("Partial results. Additional job pages are available.\n")
    print("Completed jobs in this attempt, measured before the persistence gate finishes.\n")
    print(f"- Elapsed from first job start to last completion: {duration(span(rows))}")
    print(f"- Combined runner time: {duration(sum(end - start for _, start, end, _ in rows))}")
    upgrades = [row for row in rows if row[0].split(" / ")[-1].startswith("upgrade (")]
    if upgrades:
        print(f"- Upgrade matrix ({len(upgrades)} jobs): {duration(span(upgrades))}")
    else:
        print("- No upgrade jobs completed in this attempt.")
    print("\n| Job | Result | Duration |\n| --- | --- | ---: |")
    for name, start, end, result in sorted(rows, key=lambda row: row[1] - row[2]):
        print(f"| {name} | {result} | {duration(end - start)} |")


if __name__ == "__main__":
    report(json.load(sys.stdin))
