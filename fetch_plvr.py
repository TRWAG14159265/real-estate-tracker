#!/usr/bin/env python3
"""Download and clean MOI real-estate actual price registration (實價登錄) 2021-2026.

Targets:
  - 新北市 土城區 / 板橋區 (prefix: f)
  - 宜蘭縣 宜蘭市           (prefix: g)

Datasets inside each quarterly ZIP:
  - *_lvr_land_a.csv : 不動產買賣 (sales)
  - *_lvr_land_b.csv : 預售屋買賣 (presale)
  - *_lvr_land_c.csv : 不動產租賃 (rental)

Output:
  data/raw/<season>.zip         (cached, resumable)
  data/sales.parquet
  data/presale.parquet
  data/rental.parquet
"""

from __future__ import annotations

import argparse
import csv
import io
import re
import time
import urllib.error
import urllib.request
import zipfile
from pathlib import Path

import pandas as pd

SEASON_URL = "https://plvr.land.moi.gov.tw/DownloadSeason?season={season}&type=zip&fileName=lvr_landcsv.zip"
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/120.0.0.0 Safari/537.36"
)

SQM_TO_PING = 0.3025
TARGET_CITIES = {
    "a": "台北市",
    "f": "新北市",
    "c": "基隆市",
    "g": "宜蘭縣",
    "h": "桃園市",
}
# None = include ALL districts in the city
TARGET_DISTRICTS: dict[str, set[str] | None] = {
    "a": None,
    "f": None,
    "c": None,
    "g": None,
    "h": None,
}
EXCLUDE_NOTE_KEYWORDS = ("親友", "員工", "特殊關係", "二親等", "毛胚", "含增建", "未登記", "急買急賣", "共有人")
RESIDENTIAL_TYPES = {
    "住宅大樓(11層含以上有電梯)": "集合住宅",
    "華廈(10層含以下有電梯)": "集合住宅",
    "公寓(5樓含以下無電梯)": "集合住宅",
    "套房(1房1廳1衛)": "集合住宅",
    "透天厝": "透天厝",
}


def roc_date_to_ym(val: object) -> tuple[int | None, int | None]:
    s = str(val or "").strip()
    if not s.isdigit() or len(s) < 6:
        return None, None
    # e.g. 1130512 -> 113 / 05
    roc_y = int(s[:-4])
    m = int(s[-4:-2])
    if not (1 <= m <= 12) or roc_y < 1 or roc_y > 200:
        return None, None
    return roc_y + 1911, m


def to_num(val: object) -> float:
    s = str(val or "").replace(",", "").strip()
    if not s:
        return 0.0
    try:
        return float(s)
    except ValueError:
        return 0.0


def build_seasons(start_year: int, end_year: int) -> list[str]:
    out = []
    for y in range(start_year, end_year + 1):
        roc = y - 1911
        for q in (1, 2, 3, 4):
            out.append(f"{roc}S{q}")
    return out


def download_season(season: str, raw_dir: Path, timeout: int = 90) -> Path | None:
    out_zip = raw_dir / f"{season}.zip"
    if out_zip.exists() and out_zip.stat().st_size > 10_000:
        return out_zip

    url = SEASON_URL.format(season=season)
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            blob = resp.read()
        if len(blob) < 10_000 or not blob.startswith(b"PK"):
            print(f"[SKIP] {season}: not a valid ZIP ({len(blob)} bytes)")
            return None
        raw_dir.mkdir(parents=True, exist_ok=True)
        out_zip.write_bytes(blob)
        print(f"[DL  ] {season}: {len(blob) / 1024 / 1024:.2f} MB")
        return out_zip
    except urllib.error.HTTPError as e:
        print(f"[SKIP] {season}: HTTP {e.code}")
        return None
    except Exception as e:
        print(f"[ERR ] {season}: {e}")
        return None


def is_excluded_note(note: object) -> bool:
    s = "" if note is None or pd.isna(note) else str(note)
    return any(kw in s for kw in EXCLUDE_NOTE_KEYWORDS)


def extract_clean_rows(zip_path: Path, kind: str, min_year: int = 2012, max_year: int = 2026) -> pd.DataFrame:
    """kind: 'a' (sales), 'b' (presale), 'c' (rental)."""
    frames = []
    with zipfile.ZipFile(zip_path, "r") as zf:
        names_lower = {n.lower(): n for n in zf.namelist()}
        for prefix, districts in TARGET_DISTRICTS.items():
            fname = f"{prefix}_lvr_land_{kind}.csv"
            actual = names_lower.get(fname)
            if not actual:
                continue
            raw_bytes = zf.read(actual)
            try:
                df = pd.read_csv(io.BytesIO(raw_bytes), encoding="utf-8-sig", dtype=str, low_memory=False, on_bad_lines="skip")
            except Exception:
                df = pd.read_csv(
                    io.BytesIO(raw_bytes),
                    encoding="utf-8-sig",
                    encoding_errors="replace",
                    dtype=str,
                    engine="python",
                    quoting=csv.QUOTE_NONE,
                    on_bad_lines="skip",
                )
            if df.empty or len(df) < 2:
                continue
            # Drop the English sub-header row (row 0 in MOI CSVs)
            first_val = str(df.iloc[0].get("鄉鎮市區", "")).strip()
            if "village" in first_val.lower() or "district" in first_val.lower() or "The" in first_val:
                df = df.iloc[1:].copy()

            df["鄉鎮市區"] = df["鄉鎮市區"].fillna("").astype(str).str.strip()
            df = df[df["鄉鎮市區"] != ""].copy()
            if districts is not None:
                df = df[df["鄉鎮市區"].isin(districts)].copy()
            if df.empty:
                continue
            city_name = TARGET_CITIES.get(prefix, prefix)

            # Filter residential only
            btype_col = "建物型態"
            if btype_col not in df.columns:
                continue
            df["bldg_group"] = df[btype_col].astype(str).str.strip().map(RESIDENTIAL_TYPES)
            df = df[df["bldg_group"].notna()].copy()
            if df.empty:
                continue

            # Exclude non-residential main use & 1st-floor shops
            if "主要用途" in df.columns:
                use = df["主要用途"].fillna("").astype(str)
                df = df[use.str.contains("住家", na=False) | (use.str.strip() == "")]
            if "備註" in df.columns:
                df = df[~df["備註"].fillna("").astype(str).map(is_excluded_note)]
            if "移轉層次" in df.columns:
                df = df[df["移轉層次"].fillna("").astype(str).str.strip() != "一層"]

            if kind in ("a", "b"):
                date_col = "交易年月日"
                price_col = "總價元"
                area_col = "建物移轉總面積平方公尺"
            else:
                date_col = "租賃年月日"
                price_col = "總額元"
                area_col = "建物總面積平方公尺"

            records = []
            for _, row in df.iterrows():
                y, m = roc_date_to_ym(row.get(date_col))
                if y is None or y < min_year or y > max_year:
                    continue
                total_price = to_num(row.get(price_col))
                total_area_sqm = to_num(row.get(area_col))
                if total_price <= 0 or total_area_sqm <= 0:
                    continue

                park_price = to_num(row.get("車位總價元", 0))
                park_area_sqm = to_num(row.get("車位移轉總面積平方公尺", row.get("車位面積平方公尺", 0)))
                net_price = total_price - park_price
                net_area_sqm = total_area_sqm - park_area_sqm
                if net_price <= 0 or net_area_sqm <= 5:
                    continue

                main_sqm = to_num(row.get("主建物面積", 0))
                sub_sqm = to_num(row.get("附屬建物面積", 0))
                balcony_sqm = to_num(row.get("陽台面積", 0))
                sub_total_sqm = sub_sqm + balcony_sqm

                gross_ping = net_area_sqm * SQM_TO_PING
                main_ping = main_sqm * SQM_TO_PING if main_sqm > 0 else 0.0
                indoor_with_bal_ping = (main_sqm + sub_total_sqm) * SQM_TO_PING if (main_sqm + sub_total_sqm) > 0 else 0.0

                # Price unit: 萬/坪 (sales/presale) or 元/月 (rental)
                if kind in ("a", "b"):
                    price_val = net_price / 10000.0  # 萬元
                    unit_gross = price_val / gross_ping
                    unit_main = price_val / main_ping if main_ping > 1.0 else None
                    unit_bal = price_val / indoor_with_bal_ping if indoor_with_bal_ping > 1.0 else None
                    # Sanity filter (remove obvious entry errors)
                    if not (10.0 <= unit_gross <= 250.0):
                        continue
                else:
                    price_val = net_price  # 月租金（元）
                    unit_gross = price_val / gross_ping
                    unit_main = price_val / main_ping if main_ping > 1.0 else None
                    unit_bal = price_val / indoor_with_bal_ping if indoor_with_bal_ping > 1.0 else None
                    if not (2500.0 <= price_val <= 200_000.0):
                        continue

                # Building age
                comp_y, _ = roc_date_to_ym(row.get("建築完成年月"))
                age = (y - comp_y) if comp_y is not None and 0 <= (y - comp_y) <= 100 else None

                # Public area ratio (meaningful for 集合住宅)
                pub_ratio = None
                if row["bldg_group"] == "集合住宅" and main_ping > 0 and gross_ping > 0:
                    r_val = 1.0 - (main_ping / gross_ping)
                    if 0.0 <= r_val <= 0.65:
                        pub_ratio = round(r_val * 100.0, 1)

                addr = str(row.get("土地位置建物門牌", "")).strip()
                q = (m - 1) // 3 + 1
                records.append({
                    "city": city_name,
                    "district": row["鄉鎮市區"],
                    "year": y,
                    "quarter": q,
                    "yq": f"{y}Q{q}",
                    "bldg_group": row["bldg_group"],
                    "bldg_type": str(row.get(btype_col, "")).strip(),
                    "address": addr,
                    "rooms": int(to_num(row.get("建物現況格局-房", 0))),
                    "age": age,
                    "gross_ping": round(gross_ping, 2),
                    "main_ping": round(main_ping, 2) if main_ping else None,
                    "pub_ratio_pct": pub_ratio,
                    "net_price": round(price_val, 2),
                    "unit_gross": round(unit_gross, 2),
                    "unit_bal": round(unit_bal, 2) if unit_bal else None,
                    "unit_main": round(unit_main, 2) if unit_main else None,
                })

            if records:
                frames.append(pd.DataFrame(records))

    if not frames:
        return pd.DataFrame()
    return pd.concat(frames, ignore_index=True)


def main() -> int:
    parser = argparse.ArgumentParser(description="Fetch MOI actual price registration 2021-2026.")
    parser.add_argument("--start-year", type=int, default=2021)
    parser.add_argument("--end-year", type=int, default=2026)
    parser.add_argument("--sleep", type=float, default=1.5)
    parser.add_argument("--raw-dir", default="data/raw")
    parser.add_argument("--out-dir", default="data")
    args = parser.parse_args()

    raw_dir = Path(args.raw_dir)
    out_dir = Path(args.out_dir)
    seasons = build_seasons(args.start_year, args.end_year)
    print(f"Seasons: {seasons[0]} .. {seasons[-1]} ({len(seasons)} quarters)")

    sales_list, presale_list, rental_list = [], [], []
    for s in seasons:
        zp = download_season(s, raw_dir)
        if zp is None:
            continue
        time.sleep(args.sleep)
        sa = extract_clean_rows(zp, "a", min_year=args.start_year, max_year=args.end_year)
        pb = extract_clean_rows(zp, "b", min_year=args.start_year, max_year=args.end_year)
        rc = extract_clean_rows(zp, "c", min_year=args.start_year, max_year=args.end_year)
        if not sa.empty:
            sales_list.append(sa)
        if not pb.empty:
            presale_list.append(pb)
        if not rc.empty:
            rental_list.append(rc)
        print(f"  parsed {s}: sales={len(sa):,}, presale={len(pb):,}, rental={len(rc):,}")

    out_dir.mkdir(parents=True, exist_ok=True)
    for name, lst in [("sales", sales_list), ("presale", presale_list), ("rental", rental_list)]:
        if lst:
            full = pd.concat(lst, ignore_index=True).drop_duplicates()
            p = out_dir / f"{name}.parquet"
            full.to_parquet(p, index=False, compression="zstd")
            print(f"[OK] {p}: {len(full):,} cleaned rows ({p.stat().st_size / 1024:.1f} KB)")
        else:
            print(f"[WARN] {name}: no rows collected.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
