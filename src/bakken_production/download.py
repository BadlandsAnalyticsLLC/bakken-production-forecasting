"""Download and validate public ND DMR monthly production workbooks."""

from __future__ import annotations

import argparse
import hashlib
import json
import logging
import os
import tempfile
import time
import zipfile
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path

import requests

LOG = logging.getLogger(__name__)
BASE_URL = "https://www.dmr.nd.gov/oilgas/mpr"
RETRYABLE_STATUS = {429, 500, 502, 503, 504}
DEFAULT_OUTPUT = Path("data/raw/monthly_production")


class DownloadError(Exception):
    """A report could not be downloaded or validated."""

    def __init__(self, message: str, status_code: int | None = None):
        super().__init__(message)
        self.status_code = status_code


@dataclass(frozen=True, order=True)
class Month:
    year: int
    month: int

    @classmethod
    def parse(cls, value: str) -> Month:
        try:
            parsed = datetime.strptime(value, "%Y-%m")
        except ValueError as exc:
            raise ValueError(f"Invalid month {value!r}; expected YYYY-MM") from exc
        if parsed.strftime("%Y-%m") != value:
            raise ValueError(f"Invalid month {value!r}; expected YYYY-MM")
        return cls(parsed.year, parsed.month)

    def filename(self) -> str:
        return f"{self.year:04d}_{self.month:02d}.xlsx"


def months_between(start: Month, end: Month) -> Iterable[Month]:
    if end < start:
        raise ValueError("End month must be on or after start month")
    for index in range(start.year * 12 + start.month - 1, end.year * 12 + end.month):
        yield Month(index // 12, index % 12 + 1)


def validate_xlsx(path: Path) -> None:
    """Verify the complete ZIP container and essential Excel workbook members."""
    try:
        with zipfile.ZipFile(path) as workbook:
            members = set(workbook.namelist())
            required = {"[Content_Types].xml", "xl/workbook.xml"}
            if not required.issubset(members) or not any(
                name.startswith("xl/worksheets/") and name.endswith(".xml")
                for name in members
            ):
                raise DownloadError(f"Not an XLSX workbook: {path}")
            bad_member = workbook.testzip()
            if bad_member is not None:
                raise DownloadError(f"Corrupt XLSX member {bad_member}: {path}")
    except (OSError, zipfile.BadZipFile, EOFError) as exc:
        raise DownloadError(f"Invalid XLSX file: {path}: {exc}") from exc


@dataclass
class RateLimiter:
    min_interval: float
    clock: object = time.monotonic
    sleep: object = time.sleep
    last_request: float | None = field(default=None, init=False)

    def wait(self) -> None:
        now = self.clock()
        if self.last_request is not None:
            delay = self.min_interval - (now - self.last_request)
            if delay > 0:
                self.sleep(delay)
        self.last_request = self.clock()


def _write_json_atomic(path: Path, value: dict) -> None:
    fd, temporary = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(value, handle, indent=2, sort_keys=True)
            handle.write("\n")
        os.replace(temporary, path)
    finally:
        Path(temporary).unlink(missing_ok=True)


def download_month(
    month: Month,
    output_dir: Path,
    *,
    session: requests.Session,
    limiter: RateLimiter,
    retries: int = 2,
    backoff: float = 1.0,
    timeout: float = 30.0,
    sleep=time.sleep,
) -> Path:
    """Stream one workbook into raw storage; never overwrite an existing one."""
    if retries < 0 or backoff < 0 or timeout <= 0 or limiter.min_interval < 0:
        raise ValueError(
            "Retries and delays must be nonnegative; timeout must be positive"
        )
    output_dir.mkdir(parents=True, exist_ok=True)
    destination = output_dir / month.filename()
    if destination.exists():
        validate_xlsx(destination)
        LOG.info("Existing valid workbook preserved: %s", destination)
        return destination

    url = f"{BASE_URL}/{month.filename()}"
    for attempt in range(retries + 1):
        limiter.wait()
        response = None
        try:
            response = session.get(url, stream=True, timeout=timeout)
            if response.status_code != 200:
                status = response.status_code
                if status in RETRYABLE_STATUS and attempt < retries:
                    LOG.warning("HTTP %s for %s; retrying", status, url)
                    sleep(backoff * 2**attempt)
                    continue
                raise DownloadError(f"HTTP {status} for {url}", status_code=status)

            fd, temporary = tempfile.mkstemp(
                prefix=f".{destination.name}.", dir=output_dir
            )
            digest = hashlib.sha256()
            byte_count = 0
            try:
                with os.fdopen(fd, "wb") as handle:
                    for chunk in response.iter_content(chunk_size=1024 * 1024):
                        if chunk:
                            handle.write(chunk)
                            digest.update(chunk)
                            byte_count += len(chunk)
                validate_xlsx(Path(temporary))
                provenance = {
                    "source_url": url,
                    "response_url": response.url,
                    "retrieved_at_utc": datetime.now(UTC).isoformat(),
                    "sha256": digest.hexdigest(),
                    "size_bytes": byte_count,
                    "http_status": response.status_code,
                    "content_type": response.headers.get("Content-Type"),
                    "last_modified": response.headers.get("Last-Modified"),
                    "etag": response.headers.get("ETag"),
                }
                # A second process may have created the file during this request.
                if destination.exists():
                    validate_xlsx(destination)
                    return destination
                # An exclusive hard link prevents a concurrent writer from
                # replacing raw data between the existence check and publish.
                try:
                    os.link(temporary, destination)
                except FileExistsError:
                    validate_xlsx(destination)
                    return destination
                _write_json_atomic(destination.with_suffix(".json"), provenance)
                LOG.info("Downloaded %s (%s bytes)", destination, byte_count)
                return destination
            finally:
                Path(temporary).unlink(missing_ok=True)
        except requests.RequestException as exc:
            if attempt >= retries:
                raise DownloadError(f"Network failure for {url}: {exc}") from exc
            LOG.warning("Network failure for %s: %s; retrying", url, exc)
            sleep(backoff * 2**attempt)
        finally:
            if response is not None:
                response.close()
    raise AssertionError("unreachable")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--start", required=True, type=Month.parse, metavar="YYYY-MM")
    parser.add_argument("--end", required=True, type=Month.parse, metavar="YYYY-MM")
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument(
        "--results-json", type=Path, help="Write per-month download outcomes as JSON"
    )
    parser.add_argument(
        "--retries", type=int, default=2, help="Extra attempts per month"
    )
    parser.add_argument(
        "--min-interval", type=float, default=1.0, help="Seconds between requests"
    )
    parser.add_argument(
        "--backoff", type=float, default=1.0, help="Initial retry delay in seconds"
    )
    parser.add_argument(
        "--timeout", type=float, default=30.0, help="Request timeout in seconds"
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.end < args.start:
        parser.error("--end must be on or after --start")
    if (
        args.retries < 0
        or args.min_interval < 0
        or args.backoff < 0
        or args.timeout <= 0
    ):
        parser.error("retries and delays must be nonnegative; timeout must be positive")
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    failed = 0
    total = 0
    outcomes = {
        "start": f"{args.start.year:04d}-{args.start.month:02d}",
        "end": f"{args.end.year:04d}-{args.end.month:02d}",
        "recorded_at_utc": datetime.now(UTC).isoformat(),
        "url_pattern": f"{BASE_URL}/YYYY_MM.xlsx",
        "min_interval_seconds": args.min_interval,
        "retries": args.retries,
        "months": [],
    }
    limiter = RateLimiter(args.min_interval)
    with requests.Session() as session:
        for month in months_between(args.start, args.end):
            total += 1
            existed = (args.output_dir / month.filename()).exists()
            try:
                path = download_month(
                    month,
                    args.output_dir,
                    session=session,
                    limiter=limiter,
                    retries=args.retries,
                    backoff=args.backoff,
                    timeout=args.timeout,
                )
                outcome = {
                    "month": f"{month.year:04d}-{month.month:02d}",
                    "status": "existing" if existed else "downloaded",
                    "file": str(path),
                }
            except (DownloadError, OSError) as exc:
                failed += 1
                LOG.error("%s: %s", month.filename(), exc)
                outcome = {
                    "month": f"{month.year:04d}-{month.month:02d}",
                    "status": (
                        "unavailable"
                        if isinstance(exc, DownloadError)
                        and exc.status_code in (404, 410)
                        else "failed"
                    ),
                    "error": str(exc),
                    "http_status": (
                        exc.status_code if isinstance(exc, DownloadError) else None
                    ),
                }
            outcomes["months"].append(outcome)
            if args.results_json:
                args.results_json.parent.mkdir(parents=True, exist_ok=True)
                _write_json_atomic(args.results_json, outcomes)
    LOG.info("Completed %s month(s); %s failed", total, failed)
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
