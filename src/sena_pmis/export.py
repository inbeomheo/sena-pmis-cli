from __future__ import annotations

from pathlib import Path
from typing import Iterable
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from .parser import PIPE_HEADERS

HEADER_FILL = PatternFill("solid", fgColor="305496")
IN_FILL = PatternFill("solid", fgColor="E2EFDA")
OUT_FILL = PatternFill("solid", fgColor="FCE4D6")
WARN_FILL = PatternFill("solid", fgColor="FFF2CC")


def _date_set(rows: list[list[str]]) -> list[str]:
    return sorted({r[7] for r in rows if len(r) > 7 and r[7]})


def _add_log_sheet(wb: Workbook, sheet_name: str, rows: list[list[str]], title: str) -> None:
    ws = wb.active if wb.active.title == "Sheet" else wb.create_sheet(sheet_name)
    ws.title = sheet_name[:31]
    ws.cell(row=1, column=1, value=title).font = Font(bold=True, size=14)
    ws.merge_cells(start_row=1, start_column=1, end_row=1, end_column=len(PIPE_HEADERS))
    ws.cell(row=1, column=1).alignment = Alignment(horizontal="center")
    for col, name in enumerate(PIPE_HEADERS, start=1):
        c = ws.cell(row=3, column=col, value=name)
        c.font = Font(bold=True, color="FFFFFF")
        c.fill = HEADER_FILL
        c.alignment = Alignment(horizontal="center")
    for r_idx, row in enumerate(rows, start=4):
        for c_idx, val in enumerate(row, start=1):
            c = ws.cell(row=r_idx, column=c_idx, value=val)
            c.alignment = Alignment(horizontal="center")
            if c_idx == 10 and val == "IN":
                c.fill = IN_FILL
            elif c_idx == 10 and val == "OUT":
                c.fill = OUT_FILL
    widths = [20, 9, 12, 12, 12, 12, 14, 12, 11, 8, 8, 14]
    for i, w in enumerate(widths, start=1):
        ws.column_dimensions[get_column_letter(i)].width = w
    ws.freeze_panes = "A4"


def _person_summary(rows: list[list[str]]) -> dict[str, dict[str, object]]:
    by_person: dict[str, dict[str, object]] = {}
    for row in rows:
        person_key = f"{row[7]}|{row[2]}"
        d = by_person.setdefault(person_key, {"date": row[7], "name": row[2], "masked": row[3], "category": row[1], "job": row[6], "ins": [], "outs": []})
        if row[9] == "IN":
            d["ins"].append(row[8])  # type: ignore[index]
        elif row[9] == "OUT":
            d["outs"].append(row[8])  # type: ignore[index]
    return by_person


def _add_person_sheet(wb: Workbook, rows: list[list[str]]) -> None:
    by_person = _person_summary(rows)
    ws2 = wb.create_sheet("사람별 정리")
    headers = ["일자", "이름", "마스킹명", "구분", "직책", "첫 IN", "마지막 OUT", "IN 수", "OUT 수", "중간출입"]
    for col, name in enumerate(headers, start=1):
        c = ws2.cell(row=1, column=col, value=name)
        c.font = Font(bold=True, color="FFFFFF")
        c.fill = HEADER_FILL
        c.alignment = Alignment(horizontal="center")
    def sort_key(item: tuple[str, dict[str, object]]) -> tuple[str, str]:
        d = item[1]
        ins = d["ins"]  # type: ignore[assignment]
        return (str(d["date"]), (ins or ["99"])[0])  # type: ignore[index]
    for r_idx, (_key, d) in enumerate(sorted(by_person.items(), key=sort_key), start=2):
        ins = sorted(d["ins"])  # type: ignore[arg-type]
        outs = sorted(d["outs"])  # type: ignore[arg-type]
        outing = max(0, min(len(ins), len(outs)) - 1)
        values = [d["date"], d["name"], d["masked"], d["category"], d["job"], ins[0] if ins else "", outs[-1] if outs else "", len(ins), len(outs), outing]
        for c_idx, val in enumerate(values, start=1):
            c = ws2.cell(row=r_idx, column=c_idx, value=val)
            c.alignment = Alignment(horizontal="center")
            if c_idx == 10 and outing:
                c.fill = WARN_FILL
    for i, w in enumerate([12, 12, 12, 9, 14, 11, 11, 8, 8, 9], start=1):
        ws2.column_dimensions[get_column_letter(i)].width = w


def _add_daily_summary_sheet(wb: Workbook, rows: list[list[str]]) -> None:
    ws = wb.create_sheet("날짜별 요약")
    headers = ["일자", "출역자", "IN 이벤트", "OUT 이벤트", "전체 이벤트", "중간출입 인원"]
    for col, name in enumerate(headers, start=1):
        c = ws.cell(row=1, column=col, value=name)
        c.font = Font(bold=True, color="FFFFFF")
        c.fill = HEADER_FILL
        c.alignment = Alignment(horizontal="center")
    for r_idx, date in enumerate(_date_set(rows), start=2):
        day_rows = [r for r in rows if r[7] == date]
        by_person = _person_summary(day_rows)
        values = [
            date,
            len({r[2] for r in day_rows}),
            sum(1 for r in day_rows if r[9] == "IN"),
            sum(1 for r in day_rows if r[9] == "OUT"),
            len(day_rows),
            sum(1 for d in by_person.values() if min(len(d["ins"]), len(d["outs"])) > 1),  # type: ignore[arg-type]
        ]
        for c_idx, val in enumerate(values, start=1):
            ws.cell(row=r_idx, column=c_idx, value=val).alignment = Alignment(horizontal="center")
    for i, w in enumerate([12, 10, 10, 10, 10, 14], start=1):
        ws.column_dimensions[get_column_letter(i)].width = w


def _add_summary_sheet(wb: Workbook, rows: list[list[str]], title: str) -> None:
    ws3 = wb.create_sheet("요약")
    people_by_date = {(r[7], r[2]) for r in rows}
    summary = [
        ("제목", title),
        ("일자", ", ".join(_date_set(rows))),
        ("출역자-일자 건수", len(people_by_date)),
        ("고유 인원", len({r[2] for r in rows})),
        ("IN 이벤트", sum(1 for r in rows if r[9] == "IN")),
        ("OUT 이벤트", sum(1 for r in rows if r[9] == "OUT")),
        ("전체 이벤트", len(rows)),
    ]
    for r, (k, v) in enumerate(summary, start=1):
        ws3.cell(row=r, column=1, value=k).font = Font(bold=True)
        ws3.cell(row=r, column=2, value=v)
    ws3.column_dimensions["A"].width = 18
    ws3.column_dimensions["B"].width = 60


def write_xlsx(path: Path, rows: Iterable[Iterable[str]], title: str) -> None:
    rows = [list(r) for r in rows]
    path.parent.mkdir(parents=True, exist_ok=True)
    wb = Workbook()
    _add_log_sheet(wb, "출역로그", rows, title)
    _add_person_sheet(wb, rows)
    if len(_date_set(rows)) > 1:
        _add_daily_summary_sheet(wb, rows)
    _add_summary_sheet(wb, rows, title)
    wb.save(path)
