from __future__ import annotations

import argparse
import datetime as dt
import json
import sys
import time
from pathlib import Path
from typing import Any

from .browser import collect_inout_with_browser
from .client import PMISClient
from .config import DEFAULT_SECRET_PATH, SiteProfile, get_site_profile, known_sites
from .export import write_xlsx
from .parser import events_to_pipe_rows, load_workers_json, parse_worker_items, save_workers_json, write_pipe_csv

DEFAULT_OUTPUT_DIR = Path.home() / "outputs" / "sena-pmis"


def parse_date(value: str) -> str:
    v = value.strip().lower()
    today = dt.date.today()
    if v == "today":
        return today.isoformat()
    if v == "yesterday":
        return (today - dt.timedelta(days=1)).isoformat()
    try:
        return dt.date.fromisoformat(v).isoformat()
    except ValueError as e:
        raise argparse.ArgumentTypeError("date must be YYYY-MM-DD, today, or yesterday") from e


def parse_date_range(date: str | None, start: str | None, end: str | None) -> list[str]:
    """Return one or more ISO dates. Raises SystemExit for CLI-friendly validation errors."""
    if date and (start or end):
        raise SystemExit("Use either --date or --from/--to, not both")
    if date:
        return [parse_date(date)]
    if bool(start) ^ bool(end):
        raise SystemExit("--from and --to must be provided together")
    if not start and not end:
        raise SystemExit("Provide --date or --from/--to")
    start_date = dt.date.fromisoformat(parse_date(start or ""))
    end_date = dt.date.fromisoformat(parse_date(end or ""))
    if start_date > end_date:
        raise SystemExit("--from must be earlier than or equal to --to")
    days = (end_date - start_date).days
    return [(start_date + dt.timedelta(days=i)).isoformat() for i in range(days + 1)]


def output_stem(site_key: str, dates: list[str]) -> str:
    if len(dates) == 1:
        return f"inout_{site_key}_{dates[0]}"
    return f"inout_{site_key}_{dates[0]}_{dates[-1]}"


def _summary_from_rows(profile: SiteProfile, dates: list[str], rows: list[list[str]], extra: dict[str, Any] | None = None) -> dict[str, Any]:
    summary: dict[str, Any] = {
        "site": profile.key,
        "label": profile.label,
        "dates": dates,
        "events": len(rows),
        "in_events": sum(1 for r in rows if r[9] == "IN"),
        "out_events": sum(1 for r in rows if r[9] == "OUT"),
    }
    if len(dates) == 1:
        summary["date"] = dates[0]
    if extra:
        summary.update(extra)
    return summary


def _write_outputs(profile: SiteProfile, dates: list[str], rows: list[list[str]], output_dir: Path, xlsx: bool) -> dict[str, str | None]:
    stem = output_stem(profile.key, dates)
    csv_path = output_dir / f"{stem}.pipe.csv"
    xlsx_path = output_dir / f"{stem}.xlsx"
    write_pipe_csv(csv_path, rows)
    if xlsx:
        date_label = dates[0] if len(dates) == 1 else f"{dates[0]} ~ {dates[-1]}"
        write_xlsx(xlsx_path, rows, f"{profile.label} {date_label} 출역로그")
    return {"csv": str(csv_path), "xlsx": str(xlsx_path) if xlsx else None}


def cmd_sites(_args: argparse.Namespace) -> int:
    for key, project, label in known_sites():
        print(f"{key}\t{project}\t{label}")
    return 0


def cmd_auth(args: argparse.Namespace) -> int:
    profile = get_site_profile(args.site, args.secrets)
    client = PMISClient(args.cookies)
    result = client.login(profile) if args.login else client.check()
    print(json.dumps({
        "ok": result.ok,
        "site": profile.key,
        "label": profile.label,
        "url": result.url,
        "body_length": result.body_length,
        "message": result.message,
        "cookies": str(client.cookie_path),
    }, ensure_ascii=False, indent=2))
    return 0 if result.ok else 2


def cmd_workers_from_html(args: argparse.Namespace) -> int:
    html = args.html.read_text(encoding="utf-8", errors="replace")
    items = parse_worker_items(html)
    save_workers_json(items, args.output)
    print(json.dumps({"workers": len(items), "output": str(args.output)}, ensure_ascii=False))
    return 0


def cmd_inout(args: argparse.Namespace) -> int:
    profile = get_site_profile(args.site, args.secrets)
    dates = parse_date_range(args.date, args.start, args.end)
    workers = load_workers_json(args.workers)
    client = PMISClient(args.cookies)
    all_rows: list[list[str]] = []
    per_date: list[dict[str, Any]] = []
    for date in dates:
        rows: list[list[str]] = []
        ok = 0
        empty = 0
        for i, worker in enumerate(workers, start=1):
            events = client.fetch_inout_events(profile, [worker], date)[0][1]
            if events:
                ok += 1
                rows.extend(events_to_pipe_rows(profile.label, worker, events))
            else:
                empty += 1
            if args.delay and i < len(workers):
                time.sleep(args.delay)
            if args.progress and (i % args.progress == 0 or i == len(workers)):
                print(f"{date} progress {i}/{len(workers)} workers, events={len(rows)}", file=sys.stderr)
        all_rows.extend(rows)
        per_date.append({
            "date": date,
            "workers": len(workers),
            "workers_with_events": ok,
            "workers_without_events": empty,
            "events": len(rows),
            "in_events": sum(1 for r in rows if r[9] == "IN"),
            "out_events": sum(1 for r in rows if r[9] == "OUT"),
        })
    files = _write_outputs(profile, dates, all_rows, args.output_dir, args.xlsx)
    summary = _summary_from_rows(profile, dates, all_rows, {"workers": len(workers), "per_date": per_date, **files})
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


def cmd_browser_inout(args: argparse.Namespace) -> int:
    profile = get_site_profile(args.site, args.secrets)
    dates = parse_date_range(args.date, args.start, args.end)
    all_rows: list[list[str]] = []
    per_date: list[dict[str, Any]] = []
    for date in dates:
        result = collect_inout_with_browser(
            username=profile.username,
            password=profile.password,
            work_date=date,
            expected_project=profile.project,
            chrome_bin=args.chrome,
            headless=not args.show,
        )
        if result.get("error"):
            print(json.dumps({"date": date, **result}, ensure_ascii=False, indent=2), file=sys.stderr)
            return 1
        rows = result.pop("rows")
        # Browser rows use project code in first col; convert to human site label for exported files.
        for row in rows:
            row[0] = profile.label
        all_rows.extend(rows)
        per_date.append({
            "date": date,
            "workers": result.get("workers"),
            "workers_with_events": result.get("workersWithEvents"),
            "workers_without_events": result.get("workersWithoutEvents"),
            "events": len(rows),
            "in_events": sum(1 for r in rows if r[9] == "IN"),
            "out_events": sum(1 for r in rows if r[9] == "OUT"),
            "pjt_cd": result.get("pjtCd"),
            "pages": result.get("totalPages"),
        })
        print(f"{profile.key} {date}: workers={per_date[-1]['workers']} events={len(rows)}", file=sys.stderr)
    files = _write_outputs(profile, dates, all_rows, args.output_dir, args.xlsx)
    summary = _summary_from_rows(profile, dates, all_rows, {"per_date": per_date, **files})
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


def _add_date_args(parser: argparse.ArgumentParser) -> None:
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--date", help="YYYY-MM-DD, today, or yesterday")
    group.add_argument("--from", dest="start", help="start date, YYYY-MM-DD/today/yesterday")
    parser.add_argument("--to", dest="end", help="end date, YYYY-MM-DD/today/yesterday; required with --from")


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="sena-pmis", description="CLI helper for sena.doallpmis.com PMIS attendance logs")
    p.add_argument("--secrets", type=Path, default=DEFAULT_SECRET_PATH, help="secret env file path")
    p.add_argument("--cookies", type=Path, default=Path.home() / ".cache" / "sena-pmis" / "cookies.txt", help="cookie jar path")
    sub = p.add_subparsers(dest="cmd", required=True)

    s = sub.add_parser("sites", help="list built-in site profiles")
    s.set_defaults(func=cmd_sites)

    a = sub.add_parser("auth", help="check or login with a site profile")
    a.add_argument("--site", required=True, help="green/cho")
    a.add_argument("--login", action="store_true", help="perform login before checking")
    a.set_defaults(func=cmd_auth)

    w = sub.add_parser("workers-from-html", help="parse popupTimebook worker tokens from a saved PMIS list HTML file")
    w.add_argument("html", type=Path)
    w.add_argument("--output", "-o", type=Path, required=True)
    w.set_defaults(func=cmd_workers_from_html)

    io = sub.add_parser("inout", help="fetch IN/OUT events for workers JSON and export CSV/XLSX")
    io.add_argument("--site", required=True, help="green/cho")
    _add_date_args(io)
    io.add_argument("--workers", type=Path, required=True, help="workers JSON from workers-from-html or browser collector")
    io.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT_DIR)
    io.add_argument("--xlsx", action="store_true")
    io.add_argument("--delay", type=float, default=0.2, help="delay between worker requests")
    io.add_argument("--progress", type=int, default=25, help="stderr progress interval")
    io.set_defaults(func=cmd_inout)

    bio = sub.add_parser("browser-inout", help="login with Chrome, collect workers, fetch IN/OUT, and export in one command")
    bio.add_argument("--site", required=True, help="green/cho")
    _add_date_args(bio)
    bio.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT_DIR)
    bio.add_argument("--xlsx", action="store_true")
    bio.add_argument("--chrome", default="google-chrome", help="Chrome/Chromium binary")
    bio.add_argument("--show", action="store_true", help="show browser instead of headless mode")
    bio.set_defaults(func=cmd_browser_inout)
    return p


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return args.func(args)
    except KeyboardInterrupt:
        print("cancelled", file=sys.stderr)
        return 130
    except SystemExit as e:
        if isinstance(e.code, str):
            print(f"ERROR: {e.code}", file=sys.stderr)
            return 2
        raise
    except Exception as e:
        print(f"ERROR: {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
