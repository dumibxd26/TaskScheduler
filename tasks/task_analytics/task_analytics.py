"""Fixed-size transaction ETL: generate, group/sort, or export a gzip archive."""

import gzip
import os
import random
import shutil
import struct
from collections import defaultdict
from pathlib import Path

from tasks.emulation import TaskReport, stage_parent_inputs


ROW = struct.Struct("<III")  # account, day, amount (cents)
KINDS = {"ingest": "io", "aggregate": "memory", "archive": "cpu"}


def generate(path, rows):
    rng = random.Random(2026)
    with path.open("wb") as output:
        for _ in range(rows):
            output.write(ROW.pack(rng.randrange(4096), rng.randrange(30), rng.randrange(100_000)))


def aggregate(source, destination):
    balances = defaultdict(int)
    with source.open("rb") as stream:
        while block := stream.read(ROW.size * 8192):
            for account, day, amount in ROW.iter_unpack(block):
                balances[account, day] += amount
    with destination.open("w", encoding="ascii", newline="\n") as output:
        for (account, day), total in sorted(balances.items()):
            output.write(f"{account},{day},{total}\n")


def main():
    stage = os.environ.get("TS_STAGE", "ingest")
    rows = int(os.environ.get("TS_ROWS", "1000000"))
    if stage not in KINDS or rows <= 0:
        raise ValueError("invalid stage or row count")
    inputs = Path(os.environ.get("TS_INPUTS_DIR", "/data/inputs"))
    outputs = Path(os.environ.get("TS_OUTPUTS_DIR", "/data/outputs"))
    inputs.mkdir(parents=True, exist_ok=True)
    outputs.mkdir(parents=True, exist_ok=True)
    # Calibration submits independent tasks. Prepare an identical input fixture
    # outside measured work, never replacing a missing/failed workflow transfer.
    fixture = stage != "ingest" and not os.environ.get("generated_file_path")
    source = inputs / "transactions.bin"
    if fixture:
        if any(k.startswith("TS_PARENT_") for k in os.environ):
            raise ValueError("transaction parent did not publish a file")
        generate(source, rows)
    report = TaskReport(KINDS[stage])
    staged = stage_parent_inputs(str(inputs))
    if stage == "ingest":
        destination = outputs / "transactions.bin"
        generate(destination, rows)
    else:
        if not fixture:
            source, = inputs.glob("ts_parent_*-transactions.bin")
        if source.stat().st_size != rows * ROW.size:
            raise ValueError("transaction input has incorrect size")
        if stage == "aggregate":
            destination = outputs / "balances.csv"
            aggregate(source, destination)
        else:
            destination = outputs / "transactions.bin.gz"
            with source.open("rb") as raw, gzip.GzipFile(
                    destination, mode="wb", compresslevel=6, mtime=0) as archive:
                shutil.copyfileobj(raw, archive)
    size = destination.stat().st_size
    report.emulation.update(fixed_rows=rows, stage=stage, standalone_fixture=fixture)
    report.emit({"generated_file_path": destination.name, "bytes_written": size,
                 "rows": rows}, io_bytes_read=0 if stage == "ingest" else rows * ROW.size,
                io_bytes_written=size, output_bytes_by_field={"generated_file_path": size},
                staged=staged)


if __name__ == "__main__":
    main()
