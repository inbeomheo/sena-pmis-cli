from __future__ import annotations

import csv
from dataclasses import dataclass
from html import unescape
from html.parser import HTMLParser
from pathlib import Path
from typing import Iterable
import re


@dataclass(frozen=True)
class WorkerItem:
    mpw_idx: str
    mpw_chk_idx: str
    mpw_type: str
    tds: tuple[str, ...]

    @property
    def company(self) -> str:
        return self.tds[1] if len(self.tds) > 1 else ""

    @property
    def category(self) -> str:
        return self.tds[2] if len(self.tds) > 2 else ""

    @property
    def masked_name(self) -> str:
        return self.tds[3] if len(self.tds) > 3 else ""

    @property
    def birth(self) -> str:
        return self.tds[5] if len(self.tds) > 5 else ""

    @property
    def trade(self) -> str:
        return self.tds[6] if len(self.tds) > 6 else ""

    @property
    def job(self) -> str:
        return self.tds[7] if len(self.tds) > 7 else ""

    @property
    def team_leader(self) -> str:
        return self.tds[17] if len(self.tds) > 17 else ""


@dataclass(frozen=True)
class InOutEvent:
    name: str
    date: str
    time: str
    kind: str
    code: str
    full_timestamp: str


class _InputParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.fields: dict[str, str] = {}

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag.lower() != "input":
            return
        d = {k.lower(): v or "" for k, v in attrs}
        name = d.get("name") or d.get("id")
        if name:
            self.fields[name] = d.get("value", "")


class _TableParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.rows: list[dict[str, object]] = []
        self._in_tr = False
        self._in_td = False
        self._td_parts: list[str] = []
        self._current_tds: list[str] = []
        self._current_onclicks: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        tag = tag.lower()
        if tag == "tr":
            self._in_tr = True
            self._current_tds = []
            self._current_onclicks = []
        elif tag == "td" and self._in_tr:
            self._in_td = True
            self._td_parts = []
        if self._in_tr:
            for k, v in attrs:
                if k and k.lower() == "onclick" and v:
                    self._current_onclicks.append(unescape(v))

    def handle_endtag(self, tag: str) -> None:
        tag = tag.lower()
        if tag == "td" and self._in_td:
            text = re.sub(r"\s+", " ", "".join(self._td_parts)).strip()
            self._current_tds.append(text)
            self._td_parts = []
            self._in_td = False
        elif tag == "tr" and self._in_tr:
            self.rows.append({"tds": tuple(self._current_tds), "onclicks": tuple(self._current_onclicks)})
            self._in_tr = False

    def handle_data(self, data: str) -> None:
        if self._in_td:
            self._td_parts.append(data)


def extract_hidden_fields(html: str) -> dict[str, str]:
    p = _InputParser()
    p.feed(html)
    return p.fields


def _table_rows(html: str) -> list[dict[str, object]]:
    p = _TableParser()
    p.feed(html)
    return p.rows


def _popup_args(onclick: str) -> tuple[str, str, str] | None:
    if "popupTimebook" not in onclick:
        return None
    args = re.findall(r"'([^']*)'", onclick)
    if len(args) < 2:
        return None
    return args[0], args[1], args[2] if len(args) > 2 and args[2] else "S"


def parse_worker_items(html: str) -> list[WorkerItem]:
    items: list[WorkerItem] = []
    seen: set[tuple[str, str]] = set()
    for row in _table_rows(html):
        tds = row["tds"]  # type: ignore[assignment]
        for onclick in row["onclicks"]:  # type: ignore[index]
            args = _popup_args(str(onclick))
            if not args:
                continue
            key = (args[0], args[1])
            if key in seen:
                continue
            seen.add(key)
            items.append(WorkerItem(mpw_idx=args[0], mpw_chk_idx=args[1], mpw_type=args[2], tds=tuple(tds)))
    return items


def parse_inout_events(html: str, work_date: str) -> list[InOutEvent]:
    events: list[InOutEvent] = []
    for row in _table_rows(html):
        tds = list(row["tds"])  # type: ignore[index]
        if len(tds) < 5:
            continue
        kind = tds[2].strip().upper()
        if kind not in {"IN", "OUT"}:
            continue
        minute_ts = tds[1].strip()
        if not minute_ts.startswith(work_date):
            continue
        full_ts = tds[4].strip() or minute_ts
        parts = full_ts.split(" ", 1)
        date = parts[0] if parts else work_date
        time = parts[1] if len(parts) > 1 else (minute_ts.split(" ", 1)[1] if " " in minute_ts else "")
        if time.count(":") == 1:
            time += ":00"
        events.append(InOutEvent(name=tds[0].strip(), date=date, time=time, kind=kind, code=tds[3].strip(), full_timestamp=full_ts))
    return events


def load_workers_json(path: Path) -> list[WorkerItem]:
    import json

    data = json.loads(path.read_text(encoding="utf-8"))
    if isinstance(data, dict) and "items" in data:
        data = data["items"]
    return [
        WorkerItem(
            mpw_idx=str(x["mpw_idx"]),
            mpw_chk_idx=str(x["mpw_chk_idx"]),
            mpw_type=str(x.get("mpw_type") or "S"),
            tds=tuple(str(v) for v in x.get("tds", [])),
        )
        for x in data
    ]


def save_workers_json(items: Iterable[WorkerItem], path: Path) -> None:
    import json

    path.parent.mkdir(parents=True, exist_ok=True)
    data = [
        {"mpw_idx": it.mpw_idx, "mpw_chk_idx": it.mpw_chk_idx, "mpw_type": it.mpw_type, "tds": list(it.tds)}
        for it in items
    ]
    path.write_text(json.dumps({"items": data}, ensure_ascii=False, indent=2), encoding="utf-8")


def events_to_pipe_rows(site_label: str, worker: WorkerItem, events: Iterable[InOutEvent]) -> list[list[str]]:
    rows: list[list[str]] = []
    for e in events:
        rows.append([
            site_label,
            worker.category,
            e.name,
            worker.masked_name,
            worker.birth,
            worker.trade,
            worker.job,
            e.date,
            e.time,
            e.kind,
            e.code,
            worker.team_leader,
        ])
    return rows


PIPE_HEADERS = ["현장", "구분", "이름", "마스킹명", "생년월일", "공종", "직책", "일자", "시간", "IN_OUT", "코드", "팀장"]


def write_pipe_csv(path: Path, rows: Iterable[Iterable[str]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as f:
        w = csv.writer(f, delimiter="|", lineterminator="\n")
        w.writerow(PIPE_HEADERS)
        w.writerows(rows)
