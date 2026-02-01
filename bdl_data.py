from __future__ import annotations

import io
import os
import time
import sqlite3
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, Iterable, List, Tuple, Optional, Any

import requests
import numpy as np
import pandas as pd

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt


BASE_DIR = Path(__file__).resolve().parent
INSTANCE_DIR = BASE_DIR / "instance"
DB_PATH = INSTANCE_DIR / "app.sqlite"

BDL_BASE_URL = "https://bdl.stat.gov.pl/api/v1"

# Przeciętne miesięczne wynagrodzenia brutto (ogółem)
VAR_WAGES_AVG = 64428

UNIT_LEVEL_POLAND = 0
UNIT_LEVEL_VOIV = 2

DEFAULT_YEARS = list(range(2002, 2025))
PAGE_SIZE = 100 

GREEN_DARK = "#2e6a47"
GREEN = "#4a9c68"
GREEN_LIGHT = "#a8d5ba"
GRID = "#d7eadf"


class BdlClient:
    def __init__(self, client_id: str | None = None, timeout_s: int = 30) -> None:
        self.client_id = (client_id or "").strip() or None
        self.timeout_s = timeout_s

    def _headers(self) -> Dict[str, str]:
        h = {"Accept": "application/json", "User-Agent": "student-flask-wages/1.0"}
        if self.client_id:
            h["X-ClientId"] = self.client_id
        return h

    def get(self, path: str, params: List[Tuple[str, str]]) -> dict:
        url = f"{BDL_BASE_URL}{path}"
        for attempt in range(1, 6):
            r = requests.get(url, params=params, headers=self._headers(), timeout=self.timeout_s)
            if r.status_code == 429:
                time.sleep(min(2**attempt, 20))
                continue

            if r.status_code == 412:
                raise RuntimeError(
                    f"BDL API returned 412 (Precondition Failed). "
                    f"Response: {r.text}"
                )

            r.raise_for_status()
            return r.json()

        raise RuntimeError("BDL API: too many requests (429). Spróbuj później lub użyj X-ClientId.")


def _connect() -> sqlite3.Connection:
    INSTANCE_DIR.mkdir(parents=True, exist_ok=True)
    return sqlite3.connect(DB_PATH)


def fetch_wages_poland(
    years: Iterable[int] = DEFAULT_YEARS, client: BdlClient | None = None
) -> List[Tuple[int, float]]:
    """Zwraca [(rok, wartość)] dla Polski (unit-level=0)."""
    client = client or BdlClient(os.getenv("BDL_CLIENT_ID"))
    params: List[Tuple[str, str]] = [
        ("format", "json"),
        ("unit-level", str(UNIT_LEVEL_POLAND)),
        ("page-size", str(PAGE_SIZE)),
        ("page", "0"),
    ]
    for y in years:
        params.append(("year", str(int(y))))

    data = client.get(f"/data/by-variable/{VAR_WAGES_AVG}", params=params)
    results = data.get("results", [])
    if not results:
        return []

    values = results[0].get("values", [])
    out: List[Tuple[int, float]] = []
    for item in values:
        try:
            out.append((int(item["year"]), float(item["val"])))
        except Exception:
            continue
    out.sort(key=lambda t: t[0])
    return out


def fetch_wages_voivodeships(year: int, client: BdlClient | None = None) -> List[Tuple[str, str, float]]:
    """Zwraca [(unit_id, unit_name, value)] dla województw (unit-level=2) dla jednego roku."""
    client = client or BdlClient(os.getenv("BDL_CLIENT_ID"))
    params: List[Tuple[str, str]] = [
        ("format", "json"),
        ("unit-level", str(UNIT_LEVEL_VOIV)),
        ("page-size", str(PAGE_SIZE)),
        ("page", "0"),
        ("year", str(int(year))),
    ]
    data = client.get(f"/data/by-variable/{VAR_WAGES_AVG}", params=params)
    results = data.get("results", [])
    out: List[Tuple[str, str, float]] = []

    for row in results:
        unit_id = str(row.get("id"))
        unit_name = str(row.get("name"))
        values = row.get("values", [])
        if not values:
            continue
        v = values[0].get("val", None)
        if v is None:
            continue
        try:
            out.append((unit_id, unit_name, float(v)))
        except Exception:
            continue

    out.sort(key=lambda t: t[2], reverse=True)
    return out


def upsert_wages_to_db(
    pl_series: List[Tuple[int, float]],
    voiv_year: int,
    voiv_rows: List[Tuple[str, str, float]],
) -> None:
    """
    WAŻNE: jeśli voiv_rows jest puste, NIE kasujemy starych danych.
    Dzięki temu nie skończysz z wages_voiv = 0 i latest_year = None.
    """
    conn = _connect()
    try:
        conn.execute("BEGIN")

        conn.executemany(
            "INSERT INTO wages_pl(year, value) VALUES(?, ?) "
            "ON CONFLICT(year) DO UPDATE SET value=excluded.value",
            pl_series,
        )

        if voiv_rows:
            conn.execute("DELETE FROM wages_voiv WHERE year = ?", (voiv_year,))
            conn.executemany(
                "INSERT INTO wages_voiv(year, unit_id, unit_name, value) VALUES(?, ?, ?, ?)",
                [(voiv_year, uid, name, val) for (uid, name, val) in voiv_rows],
            )

        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def refresh_all(years: Iterable[int] = DEFAULT_YEARS) -> int:
    """BDL -> DB. Zwraca latest_year. Bez generowania wykresów na dysk."""
    years = list(years)
    if not years:
        raise ValueError("years is empty")

    client = BdlClient(os.getenv("BDL_CLIENT_ID"))

    pl_series = fetch_wages_poland(years=years, client=client)
    if not pl_series:
        raise RuntimeError("BDL: brak danych dla Polski (wages_pl)")

    latest_year = max(y for y, _ in pl_series)

    voiv_rows = fetch_wages_voivodeships(year=latest_year, client=client)
    if not voiv_rows:
        raise RuntimeError(f"BDL: brak danych dla województw (wages_voiv) dla roku {latest_year}")

    upsert_wages_to_db(pl_series, latest_year, voiv_rows)
    return latest_year


# =========================
# Matplotlib -> SVG (na żądanie)
# =========================

def _fig_to_svg_bytes(fig: plt.Figure) -> bytes:
    buf = io.BytesIO()
    fig.savefig(buf, format="svg", bbox_inches="tight")
    plt.close(fig)
    buf.seek(0)
    return buf.read()


def build_chart_svg(
    chart_name: str,
    pl_series: List[Tuple[int, float]],
    voiv_year: int,
    voiv_rows: List[Tuple[str, str, float]],
) -> bytes:
    """
    Obsługiwane wykresy:
      - pl_trend
      - pl_yoy
      - pl_index
      - pl_ma3
      - voiv_bar
      - voiv_hist
      - voiv_top10
    """
    years = [y for y, _ in pl_series]
    vals = [v for _, v in pl_series]

    if chart_name == "pl_trend":
        fig = plt.figure(figsize=(10, 5))
        ax = fig.add_subplot(111)
        ax.title.set_color(GREEN_DARK)
        ax.xaxis.label.set_color(GREEN_DARK)
        ax.yaxis.label.set_color(GREEN_DARK)
        ax.tick_params(colors=GREEN_DARK)
        ax.plot(years, vals, marker="o", color=GREEN_DARK, linewidth=2, markersize=4)
        ax.set_xlabel("Rok")
        ax.set_ylabel("PLN (brutto)")
        ax.set_title("Polska — trend wynagrodzeń")
        ax.grid(True, axis="y", linestyle="--", alpha=0.5, color=GRID)
        return _fig_to_svg_bytes(fig)

    if chart_name == "pl_yoy":
        if len(vals) < 2:
            raise ValueError("Za mało danych do wykresu YoY.")
        yoy_years = years[1:]
        yoy = []
        for i in range(1, len(vals)):
            prev = vals[i - 1]
            cur = vals[i]
            yoy.append(((cur / prev) - 1.0) * 100.0 if prev > 0 else np.nan)

        fig = plt.figure(figsize=(10, 5))
        ax = fig.add_subplot(111)
        ax.plot(yoy_years, yoy, marker="o", color=GREEN_DARK, linewidth=2, markersize=4)
        ax.axhline(0, linewidth=1, color=GREEN_LIGHT)
        ax.set_xlabel("Rok")
        ax.set_ylabel("Zmiana r/r (%)")
        ax.set_title("Polska — dynamika r/r (YoY)")
        ax.grid(True, axis="y", linestyle="--", alpha=0.5, color=GRID)
        return _fig_to_svg_bytes(fig)

    if chart_name == "pl_index":
        base = vals[0] if vals else 0
        if base <= 0:
            raise ValueError("Brak danych do indeksu.")
        idx = [(v / base) * 100.0 for v in vals]

        fig = plt.figure(figsize=(10, 5))
        ax = fig.add_subplot(111)
        ax.plot(years, idx, marker="o", color=GREEN_DARK, linewidth=2, markersize=4)
        ax.set_xlabel("Rok")
        ax.set_ylabel("Indeks (bazowy=100)")
        ax.set_title(f"Polska — indeks (rok bazowy {years[0]} = 100)")
        ax.grid(True, axis="y", linestyle="--", alpha=0.5, color=GRID)
        return _fig_to_svg_bytes(fig)

    if chart_name == "pl_ma3":
        if len(vals) < 3:
            raise ValueError("Za mało danych do średniej kroczącej 3-letniej.")
        s = pd.Series(vals, index=years).rolling(3).mean()
        fig = plt.figure(figsize=(10, 5))
        ax = fig.add_subplot(111)
        ax.plot(years, vals, marker="o", color=GREEN_LIGHT, linewidth=1.5, markersize=3, alpha=0.9, label="wartości")
        ax.plot(s.index.tolist(), s.values.tolist(), marker="o", label="średnia krocząca (3 lata)")

        ax.set_xlabel("Rok")
        ax.set_ylabel("PLN (brutto)")
        ax.set_title("Polska — wygładzony trend (średnia krocząca 3-letnia)")
        ax.grid(True, axis="y", linestyle="--", alpha=0.5, color=GRID)
        ax.legend()
        return _fig_to_svg_bytes(fig)

    # Voiv charts:
    names_all = [name for _, name, _ in voiv_rows]
    vvals_all = [v for _, _, v in voiv_rows]

    if chart_name == "voiv_bar":
        fig = plt.figure(figsize=(10, max(5, 0.35 * len(names_all))))
        ax = fig.add_subplot(111)
        ax.barh(names_all[::-1], vvals_all[::-1], color=GREEN_DARK, alpha=0.9)
        ax.set_xlabel("PLN (brutto)")
        ax.set_title(f"Województwa — ranking ({voiv_year})")
        ax.grid(True, axis="x", linestyle="--", alpha=0.5, color=GRID)
        return _fig_to_svg_bytes(fig)

    if chart_name == "voiv_hist":
        if not vvals_all:
            raise ValueError("Brak danych województw.")
        bins = min(12, max(6, len(vvals_all) // 2))
        fig = plt.figure(figsize=(10, 5))
        ax = fig.add_subplot(111)
        ax.hist(vvals_all, bins=bins, color=GREEN_DARK, alpha=0.85, edgecolor=GREEN_DARK)
        ax.set_xlabel("PLN (brutto)")
        ax.set_ylabel("Liczba województw")
        ax.set_title(f"Województwa — rozkład wartości ({voiv_year})")
        ax.grid(True, axis="y", linestyle="--", alpha=0.5, color=GRID)
        return _fig_to_svg_bytes(fig)

    if chart_name == "voiv_top10":
        top = voiv_rows[:10]
        names = [name for _, name, _ in top]
        vvals = [v for _, _, v in top]
        fig = plt.figure(figsize=(10, max(5, 0.45 * len(names))))
        ax = fig.add_subplot(111)
        ax.barh(names[::-1], vvals[::-1], color=GREEN_DARK, alpha=0.9)
        ax.set_xlabel("PLN (brutto)")
        ax.set_title(f"Województwa — TOP 10 ({voiv_year})")
        ax.grid(True, axis="x", linestyle="--", alpha=0.5, color=GRID)
        return _fig_to_svg_bytes(fig)

    raise KeyError("Unknown chart_name")


# =========================
# Analiza (Pandas + NumPy)
# =========================

@dataclass(frozen=True)
class WagesInsights:
    first_year: Optional[int]
    latest_year: Optional[int]
    latest_value: Optional[float]
    growth_pct: Optional[float]
    cagr_pct: Optional[float]
    yoy_latest_pct: Optional[float]
    voiv_count: int
    voiv_mean: Optional[float]
    top3: List[Tuple[str, float]]
    bottom3: List[Tuple[str, float]]
    silesia_value: Optional[float]
    silesia_rank: Optional[int]


def _as_mapping(row: Any) -> Dict[str, Any]:
    if hasattr(row, "keys"):
        return {k: row[k] for k in row.keys()}
    if isinstance(row, dict):
        return row
    return {}


def _to_pl_df(pl_series: Iterable[Any]) -> pd.DataFrame:
    records = []
    for r in pl_series:
        if isinstance(r, (tuple, list)) and len(r) >= 2:
            records.append({"year": int(r[0]), "value": float(r[1])})
        else:
            m = _as_mapping(r)
            if "year" in m and "value" in m:
                records.append({"year": int(m["year"]), "value": float(m["value"])})
    df = pd.DataFrame(records)
    if df.empty:
        return df
    return df.dropna().sort_values("year").reset_index(drop=True)


def _to_voiv_df(voiv_rows: Iterable[Any]) -> pd.DataFrame:
    records = []
    for r in voiv_rows:
        if isinstance(r, (tuple, list)) and len(r) >= 3:
            records.append({"unit_name": str(r[1]), "value": float(r[2])})
        else:
            m = _as_mapping(r)
            if "unit_name" in m and "value" in m:
                records.append({"unit_name": str(m["unit_name"]), "value": float(m["value"])})
    df = pd.DataFrame(records)
    if df.empty:
        return df
    return df.dropna().sort_values("value", ascending=False).reset_index(drop=True)


def compute_insights(pl_series: Iterable[Any], voiv_rows: Iterable[Any], silesia_name: str = "ŚLĄSKIE") -> WagesInsights:
    df_pl = _to_pl_df(pl_series)
    df_v = _to_voiv_df(voiv_rows)

    if df_pl.empty:
        return WagesInsights(
            first_year=None, latest_year=None, latest_value=None,
            growth_pct=None, cagr_pct=None, yoy_latest_pct=None,
            voiv_count=int(len(df_v)),
            voiv_mean=float(df_v["value"].mean()) if not df_v.empty else None,
            top3=[], bottom3=[],
            silesia_value=None, silesia_rank=None,
        )

    first_year = int(df_pl.iloc[0]["year"])
    latest_year = int(df_pl.iloc[-1]["year"])
    first_value = float(df_pl.iloc[0]["value"])
    latest_value = float(df_pl.iloc[-1]["value"])

    growth_pct = float((latest_value / first_value - 1.0) * 100.0) if first_value > 0 else None

    years_span = latest_year - first_year
    if first_value > 0 and years_span > 0:
        cagr_pct = float((np.power(latest_value / first_value, 1.0 / years_span) - 1.0) * 100.0)
    else:
        cagr_pct = None

    if len(df_pl) >= 2:
        prev = float(df_pl.iloc[-2]["value"])
        yoy_latest_pct = float((latest_value / prev - 1.0) * 100.0) if prev > 0 else None
    else:
        yoy_latest_pct = None

    voiv_count = int(len(df_v))
    voiv_mean = float(df_v["value"].mean()) if not df_v.empty else None

    top3 = [(str(r["unit_name"]), float(r["value"])) for _, r in df_v.head(3).iterrows()] if not df_v.empty else []
    bottom3 = [(str(r["unit_name"]), float(r["value"])) for _, r in df_v.tail(3).iterrows()] if not df_v.empty else []

    silesia_value = None
    silesia_rank = None
    if not df_v.empty:
        target = silesia_name.strip().lower()
        tmp = df_v.copy()
        tmp["_k"] = tmp["unit_name"].astype(str).str.strip().str.lower()
        match = tmp[tmp["_k"] == target]
        if not match.empty:
            silesia_value = float(match.iloc[0]["value"])
            idx = int(match.index[0])
            silesia_rank = idx + 1

    return WagesInsights(
        first_year=first_year,
        latest_year=latest_year,
        latest_value=latest_value,
        growth_pct=growth_pct,
        cagr_pct=cagr_pct,
        yoy_latest_pct=yoy_latest_pct,
        voiv_count=voiv_count,
        voiv_mean=voiv_mean,
        top3=top3,
        bottom3=bottom3,
        silesia_value=silesia_value,
        silesia_rank=silesia_rank,
    )
