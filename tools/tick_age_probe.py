"""Read-only MT5 tick freshness probe for the forward-demo symbols.

This utility only connects, reads ticks, queries Windows time-sync status, and
disconnects. It has no dependency on deployment startup or order operations.
"""

from __future__ import annotations

import argparse
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
import statistics
import subprocess
import sys
import time
from typing import Any


REPO_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_CONFIG = REPO_ROOT / "deploy" / "v2" / "configs" / "forward_demo.yaml"
DEFAULT_ENV = REPO_ROOT / ".env"
DEFAULT_SYMBOLS = ("EURUSD", "GBPUSD", "GBPJPY")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Read-only MT5 tick age probe.")
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    parser.add_argument("--env-file", type=Path, default=DEFAULT_ENV)
    parser.add_argument("--duration-seconds", type=int, default=300)
    parser.add_argument("--sample-interval-seconds", type=float, default=1.0)
    return parser


def _ensure_utc(value: Any) -> datetime:
    if not isinstance(value, datetime):
        raise RuntimeError("MT5 tick did not provide a datetime timestamp")
    if value.tzinfo is None:
        raise RuntimeError("MT5 tick timestamp is timezone-naive")
    return value.astimezone(timezone.utc)


def _w32tm_status() -> tuple[str, str, str]:
    try:
        completed = subprocess.run(
            ["w32tm", "/query", "/status"],
            capture_output=True,
            check=False,
            text=True,
            timeout=15,
        )
    except Exception as exc:
        return "W32TM_ERROR", "NOT_AVAILABLE", f"{type(exc).__name__}: {exc}"
    output = (completed.stdout or completed.stderr).strip()
    source = "NOT_FOUND"
    last_sync = "NOT_FOUND"
    for line in output.splitlines():
        normalized = line.strip()
        if normalized.lower().startswith("source:"):
            source = normalized.split(":", 1)[1].strip()
        elif normalized.lower().startswith("last successful sync time:"):
            last_sync = normalized.split(":", 1)[1].strip()
    return source, last_sync, output or "NO_OUTPUT"


def _summarize(samples: list[dict[str, Any]]) -> list[str]:
    by_symbol: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for sample in samples:
        by_symbol[str(sample["symbol"])].append(sample)
    lines: list[str] = []
    for symbol in DEFAULT_SYMBOLS:
        symbol_samples = by_symbol.get(symbol, [])
        changes = [sample for sample in symbol_samples if sample.get("tick_changed")]
        intervals = [
            (current["observed_at_utc"] - previous["observed_at_utc"]).total_seconds()
            for previous, current in zip(changes, changes[1:])
        ]
        first_age = changes[0]["age_seconds"] if changes else None
        median_interval = statistics.median(intervals) if intervals else None
        maximum_interval = max(intervals) if intervals else None
        # A future-dated broker tick is clock skew, not a fresh tick.
        fresh_samples = [
            sample
            for sample in symbol_samples
            if 0.0 <= sample["age_seconds"] <= 5.0
        ]
        negative_age_samples = [sample for sample in symbol_samples if sample["age_seconds"] < 0.0]
        fresh_sample_percent = (100.0 * len(fresh_samples) / len(symbol_samples)) if symbol_samples else None
        negative_age_percent = (
            100.0 * len(negative_age_samples) / len(symbol_samples)
            if symbol_samples
            else None
        )
        estimated_clock_skew_seconds = (
            statistics.median([-sample["age_seconds"] for sample in changes])
            if changes
            else None
        )
        observed_span_seconds = (
            (symbol_samples[-1]["observed_at_utc"] - symbol_samples[0]["observed_at_utc"]).total_seconds()
            if len(symbol_samples) >= 2
            else 0.0
        )
        new_ticks_per_minute = (
            60.0 * len(changes) / observed_span_seconds
            if observed_span_seconds > 0.0
            else None
        )
        lines.append(
            "TICK_AGE_SUMMARY | "
            f"symbol={symbol} | new_ticks_observed={len(changes)} | "
            f"samples_age_0_to_5_seconds_percent={_format_float(fresh_sample_percent)} | "
            f"samples_age_negative_percent={_format_float(negative_age_percent)} | "
            f"estimated_clock_skew_seconds={_format_float(estimated_clock_skew_seconds, none_value='n/a')} | "
            f"new_ticks_per_minute={_format_float(new_ticks_per_minute)} | "
            f"median_observed_interval_seconds={_format_float(median_interval)} | "
            f"max_observed_interval_seconds={_format_float(maximum_interval)} | "
            f"first_new_tick_age_seconds={_format_float(first_age)}"
        )
    return lines


def _format_float(value: float | None, *, none_value: str = "none") -> str:
    return none_value if value is None else f"{value:.3f}"


def run_probe(*, config_path: Path, env_path: Path, duration_seconds: int, sample_interval_seconds: float) -> int:
    if duration_seconds <= 0:
        raise ValueError("duration_seconds must be positive")
    if sample_interval_seconds <= 0:
        raise ValueError("sample_interval_seconds must be positive")
    if str(REPO_ROOT) not in sys.path:
        sys.path.insert(0, str(REPO_ROOT))

    from tsp_v2.adapters.mt5_bridge import MT5Bridge
    from tsp_v2.config import load_config

    config = load_config(config_path=config_path, env_path=env_path)
    bridge = MT5Bridge(
        terminal_path=config.secrets.mt5_terminal_path,
        login=config.secrets.mt5_login,
        password=config.secrets.mt5_password,
        server=config.secrets.mt5_server,
    )
    source, last_sync, raw_w32tm = _w32tm_status()
    print(f"W32TM_STATUS | source={source} | last_successful_sync_time={last_sync}")
    print(f"W32TM_RAW | {raw_w32tm.replace(chr(10), ' | ')}")
    samples: list[dict[str, Any]] = []
    previous_tick_times: dict[str, datetime] = {}
    started_monotonic = time.monotonic()
    deadline = started_monotonic + duration_seconds
    try:
        status = bridge.connect()
        if not status.ok:
            raise RuntimeError(f"MT5 connection failed: {status.message}")
        print(
            "TICK_AGE_PROBE_START | "
            f"duration_seconds={duration_seconds} | sample_interval_seconds={sample_interval_seconds} | "
            f"symbols={','.join(DEFAULT_SYMBOLS)}"
        )
        next_sample_at = started_monotonic
        while time.monotonic() < deadline:
            for symbol in DEFAULT_SYMBOLS:
                observed_at_utc = datetime.now(tz=timezone.utc)
                tick = dict(bridge.latest_tick(symbol))
                tick_time_utc = _ensure_utc(tick.get("time", tick.get("timestamp")))
                previous_time = previous_tick_times.get(symbol)
                # The first observation establishes the baseline; only a later
                # timestamp change counts as a newly observed broker tick.
                tick_changed = previous_time is not None and tick_time_utc != previous_time
                # Keep the sign: a negative value is evidence that the broker
                # timestamp is ahead of the local PC clock.
                age_seconds = (observed_at_utc - tick_time_utc).total_seconds()
                sample = {
                    "symbol": symbol,
                    "tick_time_utc": tick_time_utc,
                    "observed_at_utc": observed_at_utc,
                    "age_seconds": age_seconds,
                    "tick_changed": tick_changed,
                }
                samples.append(sample)
                previous_tick_times[symbol] = tick_time_utc
                print(
                    "TICK_AGE_SAMPLE | "
                    f"symbol={symbol} | tick_time_utc={tick_time_utc.isoformat()} | "
                    f"observed_at_utc={observed_at_utc.isoformat()} | age_seconds={age_seconds:.3f} | "
                    f"tick_changed={str(tick_changed).lower()}"
                )
            next_sample_at += sample_interval_seconds
            sleep_seconds = next_sample_at - time.monotonic()
            if sleep_seconds > 0:
                time.sleep(sleep_seconds)
        for line in _summarize(samples):
            print(line)
        return 0
    finally:
        bridge.disconnect()


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return run_probe(
            config_path=args.config,
            env_path=args.env_file,
            duration_seconds=args.duration_seconds,
            sample_interval_seconds=args.sample_interval_seconds,
        )
    except Exception as exc:
        print(f"TICK_AGE_PROBE_FAILED | error={type(exc).__name__}: {exc}")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
