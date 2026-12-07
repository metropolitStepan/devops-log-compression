"""Reproduce the gzip experiment and save the measurements."""

import argparse
import csv
import gzip
import hashlib
import json
import platform
import random
import statistics
import time
import zlib
from dataclasses import asdict, dataclass, fields
from datetime import datetime, timedelta, timezone
from pathlib import Path


LEVELS = (1, 6, 9)
PROFILES = ("repeated-id", "unique-id")
ENDPOINTS = ("/", "/health", "/api/items", "/api/events", "/static/app.js")
STATUSES = (200, 200, 200, 200, 201, 404, 503)
START = datetime(2026, 12, 1, tzinfo=timezone.utc)


@dataclass(frozen=True)
class Sample:
    profile: str
    round: int
    order: int
    level: int
    input_bytes: int
    archive_bytes: int
    compression_ns: int
    decompression_ns: int


def generate_logs(events: int, profile: str, seed: int) -> bytes:
    """Change only the contents of trace_id between input profiles."""
    events_rng = random.Random(seed)
    trace_rng = random.Random(seed + 1)
    lines = []
    for index in range(events):
        trace = index % 128 if profile == "repeated-id" else trace_rng.getrandbits(128)
        event = {
            "timestamp": (START + timedelta(seconds=index // 10)).isoformat(),
            "service": "catalog",
            "method": "GET",
            "path": events_rng.choice(ENDPOINTS),
            "status": events_rng.choice(STATUSES),
            "response_bytes": events_rng.randint(256, 9024),
            "duration_ms": events_rng.randint(1, 250),
            "trace_id": f"{trace:032x}",
        }
        lines.append(json.dumps(event, separators=(",", ":")))
    return ("\n".join(lines) + "\n").encode("utf-8")


def timed_round(data: bytes, level: int) -> tuple[bytes, int, int]:
    start = time.perf_counter_ns()
    archive = gzip.compress(data, compresslevel=level, mtime=0)
    compression_ns = time.perf_counter_ns() - start

    start = time.perf_counter_ns()
    restored = gzip.decompress(archive)
    decompression_ns = time.perf_counter_ns() - start

    if restored != data:
        raise ValueError(f"Round trip failed for gzip level {level}")
    return archive, compression_ns, decompression_ns


def run_study(events: int, repeats: int, seed: int) -> tuple[list[Sample], dict]:
    samples = []
    datasets = []
    for profile in PROFILES:
        data = generate_logs(events, profile, seed)
        input_digest = hashlib.sha256(data).hexdigest()

        # One unmeasured warm-up per level, also used to verify reproducible output.
        archive_digests = {}
        for level in LEVELS:
            archive, _, _ = timed_round(data, level)
            archive_digests[level] = hashlib.sha256(archive).hexdigest()

        order_rng = random.Random(seed + 2)
        for round_number in range(1, repeats + 1):
            levels = list(LEVELS)
            order_rng.shuffle(levels)
            for position, level in enumerate(levels, start=1):
                archive, compression_ns, decompression_ns = timed_round(data, level)
                if hashlib.sha256(archive).hexdigest() != archive_digests[level]:
                    raise ValueError(f"Archive differs between runs at gzip level {level}")
                samples.append(
                    Sample(
                        profile,
                        round_number,
                        position,
                        level,
                        len(data),
                        len(archive),
                        compression_ns,
                        decompression_ns,
                    )
                )
        datasets.append({"profile": profile, "bytes": len(data), "sha256": input_digest})

    metadata = {
        "recorded_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "environment": {
            "os": platform.system(),
            "os_version": platform.mac_ver()[0] or platform.release(),
            "architecture": platform.machine(),
            "python": platform.python_version(),
            "zlib_runtime": zlib.ZLIB_RUNTIME_VERSION,
        },
        "events_per_profile": events,
        "repeats_per_level": repeats,
        "warmups_per_level": 1,
        "seed": seed,
        "datasets": datasets,
    }
    return samples, metadata


def summarize(samples: list[Sample]) -> list[dict]:
    rows = []
    for profile in PROFILES:
        for level in LEVELS:
            group = [s for s in samples if s.profile == profile and s.level == level]
            input_bytes = group[0].input_bytes
            archive_bytes = group[0].archive_bytes
            compression = [s.compression_ns / 1e6 for s in group]
            decompression = [s.decompression_ns / 1e6 for s in group]
            q1, _, q3 = statistics.quantiles(compression, n=4, method="inclusive")
            rows.append(
                {
                    "profile": profile,
                    "level": level,
                    "input_bytes": input_bytes,
                    "archive_bytes": archive_bytes,
                    "archive_pct_of_input": 100 * archive_bytes / input_bytes,
                    "compression_ms_median": statistics.median(compression),
                    "compression_ms_q1": q1,
                    "compression_ms_q3": q3,
                    "decompression_ms_median": statistics.median(decompression),
                }
            )
    return rows


def write_results(destination: Path, samples: list[Sample], metadata: dict) -> None:
    destination.mkdir(parents=True, exist_ok=True)
    with (destination / "samples.csv").open("w", encoding="utf-8", newline="") as file:
        writer = csv.DictWriter(
            file, fieldnames=[field.name for field in fields(Sample)], lineterminator="\n"
        )
        writer.writeheader()
        writer.writerows(map(asdict, samples))

    summary = summarize(samples)
    for filename, contents in (("metadata.json", metadata), ("summary.json", summary)):
        (destination / filename).write_text(
            json.dumps(contents, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )

    print("Профиль       Уровень   Архив, байт  Сжатие, мс  Распаковка, мс")
    for row in summary:
        print(
            f"{row['profile']:<14}{row['level']:>7}{row['archive_bytes']:>14}"
            f"{row['compression_ms_median']:>12.2f}{row['decompression_ms_median']:>16.2f}"
        )
    print(f"Замеры и параметры запуска сохранены в {destination}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--events", type=int, default=50_000, help="Событий на профиль")
    parser.add_argument("--repeats", type=int, default=9, help="Замеров на уровень")
    parser.add_argument("--seed", type=int, default=20261207)
    parser.add_argument("--output", type=Path, default=Path("results/latest"))
    args = parser.parse_args()
    if args.events < 1:
        parser.error("--events должен быть положительным")
    if args.repeats < 3:
        parser.error("--repeats должен быть не меньше 3")
    samples, metadata = run_study(args.events, args.repeats, args.seed)
    write_results(args.output, samples, metadata)


if __name__ == "__main__":
    main()
