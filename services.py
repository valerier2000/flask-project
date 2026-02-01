from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from typing import List, Optional, Tuple

from bdl_data import compute_insights, build_chart_svg, WagesInsights


@dataclass(frozen=True)
class ReportData:
    pl_series: List[Tuple[int, float]]
    latest_year: Optional[int]
    voiv_rows: List[Tuple[str, str, float]]
    insights: WagesInsights


class WagesRepository:
    """Tylko DB. Bez obliczeń."""
    def __init__(self, conn_factory):
        self._conn_factory = conn_factory

    def fetch_pl_series(self) -> List[Tuple[int, float]]:
        conn: sqlite3.Connection = self._conn_factory()
        rows = conn.execute("SELECT year, value FROM wages_pl ORDER BY year").fetchall()
        conn.close()
        return [(int(r["year"]), float(r["value"])) for r in rows]

    def fetch_latest_voiv_year(self) -> Optional[int]:
        conn: sqlite3.Connection = self._conn_factory()
        row = conn.execute("SELECT MAX(year) AS y FROM wages_voiv").fetchone()
        conn.close()
        return int(row["y"]) if row and row["y"] else None

    def fetch_voiv_rows(self, year: int) -> List[Tuple[str, str, float]]:
        conn: sqlite3.Connection = self._conn_factory()
        rows = conn.execute(
            "SELECT unit_id, unit_name, value FROM wages_voiv WHERE year = ? ORDER BY value DESC",
            (year,),
        ).fetchall()
        conn.close()
        return [(str(r["unit_id"]), str(r["unit_name"]), float(r["value"])) for r in rows]


class ReportService:
    """Repo + analiza (Pandas/NumPy)."""
    def __init__(self, repo: WagesRepository, silesia_name: str = "ŚLĄSKIE") -> None:
        self.repo = repo
        self.silesia_name = silesia_name

    def get_report(self) -> ReportData:
        pl_series = self.repo.fetch_pl_series()
        latest_year = self.repo.fetch_latest_voiv_year()

        voiv_rows: List[Tuple[str, str, float]] = []
        if latest_year is not None:
            voiv_rows = self.repo.fetch_voiv_rows(latest_year)

        insights = compute_insights(pl_series=pl_series, voiv_rows=voiv_rows, silesia_name=self.silesia_name)
        return ReportData(pl_series=pl_series, latest_year=latest_year, voiv_rows=voiv_rows, insights=insights)


class ChartService:
    """Buduje SVG na żądanie."""
    def __init__(self, report_service: ReportService) -> None:
        self.report_service = report_service

    def get_chart_svg(self, chart_name: str) -> bytes:
        allowed = {
            "pl_trend",
            "pl_yoy",
            "pl_index",
            "pl_ma3",
            "voiv_bar",
            "voiv_hist",
            "voiv_top10",
        }
        if chart_name not in allowed:
            raise KeyError("Nieznany wykres.")

        report = self.report_service.get_report()
        if not report.pl_series or report.latest_year is None or not report.voiv_rows:
            raise ValueError("Brak danych. Kliknij „Odśwież dane”.")

        return build_chart_svg(
            chart_name=chart_name,
            pl_series=report.pl_series,
            voiv_year=report.latest_year,
            voiv_rows=report.voiv_rows,
        )
