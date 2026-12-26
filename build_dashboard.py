#!/usr/bin/env python3
"""Build interactive North Taiwan (北北基宜) real-estate dashboard (2012-2026).

Features:
- Two-tier filter: City (全部/台北市/新北市/基隆市/宜蘭縣) + Multi-select districts (up to 5 lines)
- 3 unit price modes: 牌價權狀單價 (default), 含陽台單價, 純主建物室內單價
- Building group toggle: 集合住宅 vs. 透天厝
- Presale vs. existing-home premium (≥5y, 5–15y, 15–30y, 30y+)
- NLSC Taiwan map of gross rental yield across all ~60 北北基宜 districts
"""

from __future__ import annotations

import json
from pathlib import Path

import pandas as pd

CITY_ORDER = ["台北市", "新北市", "基隆市", "宜蘭縣", "桃園市"]

# Approximate centroid coordinates for 北北基宜 districts
DISTRICT_COORDS: dict[str, tuple[float, float]] = {
    # 台北市
    "台北市|中正區": (25.0324, 121.5182), "台北市|大同區": (25.0635, 121.5130),
    "台北市|中山區": (25.0685, 121.5335), "台北市|松山區": (25.0598, 121.5576),
    "台北市|大安區": (25.0268, 121.5436), "台北市|萬華區": (25.0308, 121.4979),
    "台北市|信義區": (25.0306, 121.5718), "台北市|士林區": (25.0928, 121.5250),
    "台北市|北投區": (25.1318, 121.5015), "台北市|內湖區": (25.0830, 121.5904),
    "台北市|南港區": (25.0545, 121.6152), "台北市|文山區": (24.9900, 121.5700),
    # 新北市
    "新北市|板橋區": (25.0118, 121.4590), "新北市|三重區": (25.0615, 121.4867),
    "新北市|中和區": (24.9990, 121.4995), "新北市|永和區": (25.0080, 121.5150),
    "新北市|新莊區": (25.0357, 121.4322), "新北市|新店區": (24.9678, 121.5416),
    "新北市|土城區": (24.9722, 121.4435), "新北市|蘆洲區": (25.0848, 121.4737),
    "新北市|樹林區": (24.9910, 121.4200), "新北市|汐止區": (25.0660, 121.6460),
    "新北市|鶯歌區": (24.9540, 121.3540), "新北市|三峽區": (24.9340, 121.3690),
    "新北市|淡水區": (25.1695, 121.4430), "新北市|瑞芳區": (25.1088, 121.8060),
    "新北市|五股區": (25.0840, 121.4380), "新北市|泰山區": (25.0580, 121.4310),
    "新北市|林口區": (25.0775, 121.3910), "新北市|深坑區": (25.0020, 121.6150),
    "新北市|石碇區": (24.9910, 121.6590), "新北市|坪林區": (24.9370, 121.7110),
    "新北市|三芝區": (25.2580, 121.5000), "新北市|石門區": (25.2900, 121.5660),
    "新北市|八里區": (25.1460, 121.3980), "新北市|平溪區": (25.0250, 121.7380),
    "新北市|雙溪區": (25.0330, 121.8650), "新北市|貢寮區": (25.0210, 121.9080),
    "新北市|金山區": (25.2220, 121.6370), "新北市|萬里區": (25.1770, 121.6890),
    "新北市|烏來區": (24.8650, 121.5510),
    # 基隆市
    "基隆市|仁愛區": (25.1282, 121.7418), "基隆市|信義區": (25.1275, 121.7635),
    "基隆市|中正區": (25.1475, 121.7685), "基隆市|中山區": (25.1460, 121.7310),
    "基隆市|安樂區": (25.1345, 121.7100), "基隆市|暖暖區": (25.0990, 121.7365),
    "基隆市|七堵區": (25.0965, 121.7010),
    # 宜蘭縣
    "宜蘭縣|宜蘭市": (24.7540, 121.7540), "宜蘭縣|羅東鎮": (24.6770, 121.7670),
    "宜蘭縣|蘇澳鎮": (24.5950, 121.8420), "宜蘭縣|頭城鎮": (24.8570, 121.8230),
    "宜蘭縣|礁溪鄉": (24.8230, 121.7670), "宜蘭縣|壯圍鄉": (24.7490, 121.7870),
    "宜蘭縣|員山鄉": (24.7450, 121.7200), "宜蘭縣|冬山鄉": (24.6360, 121.7920),
    "宜蘭縣|五結鄉": (24.6850, 121.7980), "宜蘭縣|三星鄉": (24.6660, 121.6520),
    "宜蘭縣|大同鄉": (24.6200, 121.5500), "宜蘭縣|南澳鄉": (24.4620, 121.7990),
    # 桃園市
    "桃園市|桃園區": (24.9936, 121.3010), "桃園市|中壢區": (24.9537, 121.2250),
    "桃園市|平鎮區": (24.9457, 121.2183), "桃園市|八德區": (24.9310, 121.2845),
    "桃園市|楊梅區": (24.9075, 121.1458), "桃園市|蘆竹區": (25.0456, 121.2925),
    "桃園市|大溪區": (24.8805, 121.2869), "桃園市|龍潭區": (24.8648, 121.2165),
    "桃園市|龜山區": (24.9924, 121.3375), "桃園市|大園區": (25.0645, 121.1965),
    "桃園市|觀音區": (25.0358, 121.0825), "桃園市|新屋區": (24.9722, 121.1060),
    "桃園市|復興區": (24.8195, 121.3515),
}


def safe_median(s: pd.Series, min_n: int = 3) -> float | None:
    vals = pd.to_numeric(s, errors="coerce").dropna()
    if len(vals) < min_n:
        return None
    return round(float(vals.median()), 2)


def build_payload(data_dir: Path) -> dict:
    sales = pd.read_parquet(data_dir / "sales.parquet")
    presale = pd.read_parquet(data_dir / "presale.parquet")
    rental = pd.read_parquet(data_dir / "rental.parquet")

    for df in (sales, presale, rental):
        if "city" not in df.columns:
            df["city"] = df["district"].map(lambda d: "宜蘭縣" if "宜蘭" in str(d) else "新北市")
        df["key"] = df["city"].astype(str) + "|" + df["district"].astype(str)

    all_yqs = sorted(set(sales["yq"].unique().tolist()) | set(presale["yq"].unique().tolist()))
    keys = sorted(
        set(sales["key"].unique().tolist()),
        key=lambda k: (CITY_ORDER.index(k.split("|")[0]) if k.split("|")[0] in CITY_ORDER else 99, k.split("|")[1]),
    )
    city_districts: dict[str, list[str]] = {c: [] for c in CITY_ORDER}
    for k in keys:
        c, d = k.split("|", 1)
        city_districts.setdefault(c, []).append(k)

    # 1. Quarterly median unit price trends (key -> bg -> metric -> list)
    yq_idx = {yq: i for i, yq in enumerate(all_yqs)}
    trends: dict[str, dict[str, dict[str, list[float | None]]]] = {}
    for bg in ("集合住宅", "透天厝"):
        sub_bg = sales[sales["bldg_group"] == bg]
        trends[bg] = {}
        for metric in ("unit_gross", "unit_bal", "unit_main"):
            grp = sub_bg.groupby(["key", "yq"])[metric].agg(["median", "count"])
            tmap: dict[str, list[float | None]] = {}
            for (k, yq), row in grp.iterrows():
                if row["count"] < 3 or pd.isna(row["median"]):
                    continue
                arr = tmap.setdefault(k, [None] * len(all_yqs))
                arr[yq_idx[yq]] = round(float(row["median"]), 2)
            trends[bg][metric] = tmap

    # 2. District KPIs, presale premiums & rental yields (集合住宅)
    s_col = sales[sales["bldg_group"] == "集合住宅"]
    s_house = sales[sales["bldg_group"] == "透天厝"]
    p_col = presale[presale["bldg_group"] == "集合住宅"]
    r_col = rental[rental["bldg_group"] == "集合住宅"]

    district_stats = []
    for k in keys:
        c, d = k.split("|", 1)
        sc = s_col[s_col["key"] == k]
        sh = s_house[s_house["key"] == k]
        pc = p_col[p_col["key"] == k]
        rc = r_col[r_col["key"] == k]

        med_gross = safe_median(sc["unit_gross"])
        med_main = safe_median(sc["unit_main"])
        med_pub = safe_median(sc["pub_ratio_pct"])
        rent_unit = safe_median(rc["unit_gross"])   # 元/坪/月
        yield_pct = round((rent_unit * 12 / 10000.0) / med_gross * 100.0, 2) if (med_gross and rent_unit) else None

        pm = safe_median(pc["unit_gross"])
        old_all = safe_median(sc[sc["age"] >= 5]["unit_gross"])
        old_5_15 = safe_median(sc[(sc["age"] >= 5) & (sc["age"] < 15)]["unit_gross"])
        old_15_30 = safe_median(sc[(sc["age"] >= 15) & (sc["age"] < 30)]["unit_gross"])
        old_30 = safe_median(sc[sc["age"] >= 30]["unit_gross"])

        def pct(o: float | None) -> float | None:
            return round((pm - o) / o * 100.0, 1) if (pm and o) else None

        coord = DISTRICT_COORDS.get(k)
        district_stats.append({
            "key": k, "city": c, "district": d,
            "lat": coord[0] if coord else None,
            "lon": coord[1] if coord else None,
            "sales_n": int(len(sc)), "house_n": int(len(sh)),
            "presale_n": int(len(pc)), "rental_n": int(len(rc)),
            "med_gross": med_gross, "med_main": med_main, "med_pub": med_pub,
            "rent_unit": rent_unit, "yield_pct": yield_pct,
            "presale_med": pm,
            "old_all_med": old_all, "old_all_pct": pct(old_all),
            "old_5_15_pct": pct(old_5_15),
            "old_15_30_pct": pct(old_15_30),
            "old_30_pct": pct(old_30),
        })

    # City-level quick aggregate trend for default overview
    city_trends: dict[str, dict[str, dict[str, list[float | None]]]] = {}
    for bg in ("集合住宅", "透天厝"):
        sub_bg = sales[sales["bldg_group"] == bg]
        city_trends[bg] = {}
        for metric in ("unit_gross", "unit_bal", "unit_main"):
            grp = sub_bg.groupby(["city", "yq"])[metric].agg(["median", "count"])
            cmap: dict[str, list[float | None]] = {}
            for (c, yq), row in grp.iterrows():
                if row["count"] < 3 or pd.isna(row["median"]):
                    continue
                arr = cmap.setdefault(c, [None] * len(all_yqs))
                arr[yq_idx[yq]] = round(float(row["median"]), 2)
            city_trends[bg][metric] = cmap

    return {
        "yqs": all_yqs,
        "cities": CITY_ORDER,
        "city_districts": city_districts,
        "trends": trends,
        "city_trends": city_trends,
        "district_stats": district_stats,
        "totals": {
            "sales": int(len(sales)),
            "presale": int(len(presale)),
            "rental": int(len(rental)),
        },
    }


HTML_TEMPLATE = """<!DOCTYPE html>
<html lang="zh-Hant" data-theme="light">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>北北基宜桃 實價登錄分析儀表板 (2012–2026)</title>
  <link rel="icon" type="image/svg+xml" href="data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 100 100'%3E%3Ctext y='.9em' font-size='88'%3E%F0%9F%8F%A0%3C/text%3E%3C/svg%3E" />
  <script src="https://cdn.jsdelivr.net/npm/chart.js@4.4.4/dist/chart.umd.min.js"></script>
  <link rel="stylesheet" href="https://unpkg.com/leaflet@1.9.4/dist/leaflet.css" />
  <script src="https://unpkg.com/leaflet@1.9.4/dist/leaflet.js"></script>
  <style>
    :root{--bg:#f4f6f9;--surface:#fff;--surface2:#f8fafc;--border:#e5e7eb;--text:#111827;--muted:#6b7280;--accent:#2563eb;--grid:rgba(15,23,42,.08)}
    html[data-theme="dark"]{--bg:#0b1120;--surface:#111827;--surface2:#1e293b;--border:#263348;--text:#f3f4f6;--muted:#9ca3af;--accent:#60a5fa;--grid:rgba(148,163,184,.16)}
    html[data-theme="dark"] .leaflet-tile-pane{filter:invert(100%) hue-rotate(180deg) brightness(92%) contrast(92%)}
    *{box-sizing:border-box}
    body{margin:0;font-family:'Segoe UI','Microsoft JhengHei',sans-serif;background:var(--bg);color:var(--text)}
    .wrap{max-width:1280px;margin:0 auto;padding:18px}
    header{display:flex;flex-wrap:wrap;justify-content:space-between;align-items:center;gap:12px;margin-bottom:14px}
    h1{margin:0;font-size:22px}.sub{font-size:12px;color:var(--muted)}
    button,select{font:inherit;font-size:13px;padding:6px 11px;border-radius:8px;border:1px solid var(--border);background:var(--surface);color:var(--text);cursor:pointer}
    button.active{background:var(--accent);color:#fff;border-color:var(--accent)}
    .card{background:var(--surface);border:1px solid var(--border);border-radius:12px;padding:14px 16px;margin-bottom:16px}
    .card-hd{display:flex;flex-wrap:wrap;justify-content:space-between;align-items:center;gap:8px;margin-bottom:10px}
    .card-hd h3{margin:0;font-size:15px}
    .pill-row{display:flex;flex-wrap:wrap;gap:6px;align-items:center;margin-top:8px}
    .pill{font-size:12px;padding:4px 9px;border-radius:999px;border:1px solid var(--border);background:var(--surface2);cursor:pointer;user-select:none}
    .pill.selected{background:var(--accent);color:#fff;border-color:var(--accent)}
    .chart-box{position:relative;height:330px}
    table{width:100%;border-collapse:collapse;font-size:13px}
    th,td{padding:7px 9px;border-bottom:1px solid var(--border);text-align:right;white-space:nowrap}
    th:first-child,td:first-child{text-align:left}th{background:var(--surface2);color:var(--muted)}
    th.sortable{cursor:pointer;user-select:none}th.sortable:hover{color:var(--accent)}
    tr.clickable{cursor:pointer}tr.clickable:hover{background:var(--surface2)}
  </style>
</head>
<body>
<div class="wrap">
  <header>
    <div>
      <h1>🏠 北北基宜桃 實價登錄分析儀表板（2012–2026）</h1>
      <div class="sub" id="metaSub"></div>
    </div>
    <button id="themeBtn" onclick="toggleTheme()">🌙 深色</button>
  </header>

  <!-- 雙層篩選：縣市 + 行政區多選（最多 5 區疊圖） -->
  <div class="card">
    <div style="display:flex;flex-wrap:wrap;gap:8px;align-items:center;justify-content:space-between;">
      <div style="display:flex;flex-wrap:wrap;gap:6px;align-items:center;" id="cityBtns"></div>
      <div class="sub" id="selHint"></div>
    </div>
    <div class="pill-row" id="districtPills"></div>
  </div>

  <div class="card">
    <div class="card-hd">
      <h3>2012 → 2026 每坪單價趨勢（萬／坪）</h3>
      <div style="display:flex;gap:6px;flex-wrap:wrap;">
        <select id="bldgGroup" onchange="renderTrend()">
          <option value="集合住宅">大樓／華廈／公寓</option>
          <option value="透天厝">透天厝</option>
        </select>
        <button class="m-btn active" data-m="unit_gross" onclick="setMetric('unit_gross')">牌價權狀單價</button>
        <button class="m-btn" data-m="unit_bal" onclick="setMetric('unit_bal')">含陽台單價</button>
        <button class="m-btn" data-m="unit_main" onclick="setMetric('unit_main')">純主建物室內單價</button>
      </div>
    </div>
    <div class="chart-box"><canvas id="trendChart"></canvas></div>
  </div>

  <div class="card">
    <div class="card-hd">
      <h3>🗺️ 北北基宜桃 行政區租金毛投報率地圖（NLSC）</h3>
      <div class="sub">🟢 ≥ 2.5%　🟡 2.0–2.5%　🟠 1.5–2.0%　🔴 &lt; 1.5%（點擊氣泡查看明細）</div>
    </div>
    <div id="map" style="height:460px;border-radius:10px;border:1px solid var(--border);margin-bottom:12px;"></div>
    <div style="overflow-x:auto;">
      <table>
        <thead id="distHead"></thead>
        <tbody id="distTable"></tbody>
      </table>
    </div>
  </div>
</div>

<script>
const DATA = __PAYLOAD__;
const PALETTE = ['#2563eb','#059669','#ea580c','#7c3aed','#e11d48'];
let curCity = 'ALL';
let curMetric = 'unit_gross';
let selectedKeys = ['新北市|板橋區','新北市|土城區','宜蘭縣|宜蘭市'];
let trendChart = null, map = null, mapLayer = null;

function css(n){return getComputedStyle(document.documentElement).getPropertyValue(n).trim();}
function fmt(v, s=''){return (v===null||v===undefined||isNaN(v))?'-':`${Number(v).toLocaleString('en-US',{maximumFractionDigits:2})}${s}`;}
function toggleTheme(){
  const nxt=document.documentElement.getAttribute('data-theme')==='dark'?'light':'dark';
  document.documentElement.setAttribute('data-theme',nxt);
  document.getElementById('themeBtn').textContent=nxt==='dark'?'☀️ 淺色':'🌙 深色';
  renderTrend();
}
function initUI(){
  document.getElementById('metaSub').textContent =
    `買賣 ${fmt(DATA.totals.sales)} 筆 ｜ 預售 ${fmt(DATA.totals.presale)} 筆 ｜ 租賃 ${fmt(DATA.totals.rental)} 筆（共 ${DATA.district_stats.length} 行政區，已排除親友特殊交易／1樓店面／車位）`;
  const cb = document.getElementById('cityBtns');
  cb.innerHTML = `<button class="active" data-c="ALL" onclick="setCity('ALL')">全部 (5 縣市比較)</button>` +
    DATA.cities.map(c => `<button data-c="${c}" onclick="setCity('${c}')">${c}</button>`).join('') +
    `<button onclick="clearDistricts()" style="margin-left:6px;">重設區域</button>`;
  renderDistrictPills();
}
function setCity(c){
  curCity = c;
  document.querySelectorAll('#cityBtns button[data-c]').forEach(b=>b.classList.toggle('active', b.dataset.c===c));
  renderDistrictPills();
  renderTrend();
  renderMap();
  renderTable();
}
function clearDistricts(){
  selectedKeys = [];
  renderDistrictPills();
  renderTrend();
}
function toggleDistrict(k){
  const idx = selectedKeys.indexOf(k);
  if(idx >= 0) selectedKeys.splice(idx, 1);
  else if(selectedKeys.length < 5) selectedKeys.push(k);
  renderDistrictPills();
  renderTrend();
}
function renderDistrictPills(){
  const box = document.getElementById('districtPills');
  const keys = curCity === 'ALL'
    ? Object.values(DATA.city_districts).flat()
    : (DATA.city_districts[curCity] || []);
  const hint = document.getElementById('selHint');
  hint.textContent = selectedKeys.length
    ? `折線圖顯示已勾選 ${selectedKeys.length}/5 區：${selectedKeys.map(k=>k.split('|')[1]).join('、')}`
    : (curCity==='ALL' ? '未勾選特定區時，折線圖顯示 5 縣市整體中位數' : `請勾選 ${curCity} 行政區（最多 5 區疊圖）`);
  box.innerHTML = keys.map(k => {
    const [c, d] = k.split('|');
    const sel = selectedKeys.includes(k) ? 'selected' : '';
    return `<span class="pill ${sel}" onclick="toggleDistrict('${k}')">${curCity==='ALL' ? c.slice(0,2)+'・'+d : d}</span>`;
  }).join('');
}
function setMetric(m){
  curMetric = m;
  document.querySelectorAll('.m-btn').forEach(b=>b.classList.toggle('active', b.dataset.m===m));
  renderTrend();
}
function renderTrend(){
  if(trendChart) trendChart.destroy();
  const bg = document.getElementById('bldgGroup').value;
  let datasets = [];
  if(selectedKeys.length > 0){
    datasets = selectedKeys.map((k, i) => ({
      label: k.replace('|',' '),
      data: (DATA.trends[bg][curMetric][k] || []),
      borderColor: PALETTE[i % PALETTE.length],
      tension: 0.25, spanGaps: true,
    }));
  } else {
    const cities = curCity === 'ALL' ? DATA.cities : [curCity];
    datasets = cities.map((c, i) => ({
      label: c + '（整體）',
      data: (DATA.city_trends[bg][curMetric][c] || []),
      borderColor: PALETTE[i % PALETTE.length],
      tension: 0.25, spanGaps: true,
    }));
  }
  trendChart = new Chart(document.getElementById('trendChart'), {
    type:'line',
    data:{labels:DATA.yqs, datasets},
    options:{responsive:true,maintainAspectRatio:false,interaction:{mode:'index',intersect:false},
      plugins:{legend:{labels:{color:css('--text')}}},
      scales:{x:{ticks:{color:css('--muted')},grid:{color:css('--grid')}},y:{ticks:{color:css('--muted')},grid:{color:css('--grid')}}}}
  });
}
function renderMap(){
  if(!map){
    map = L.map('map').setView([25.00, 121.62], 10);
    L.tileLayer('https://wmts.nlsc.gov.tw/wmts/EMAP/default/GoogleMapsCompatible/{z}/{y}/{x}',{maxZoom:18,attribution:'&copy; 國土測繪中心 NLSC'}).addTo(map);
    mapLayer = L.layerGroup().addTo(map);
  }
  mapLayer.clearLayers();
  const list = DATA.district_stats.filter(r => r.lat && r.lon && (curCity==='ALL' || r.city===curCity));
  const bounds = [];
  list.forEach(r => {
    const y = r.yield_pct;
    const color = y===null?'#9ca3af':y>=2.5?'#16a34a':y>=2.0?'#eab308':y>=1.5?'#f97316':'#dc2626';
    const m = L.circleMarker([r.lat, r.lon], {radius: 9, fillColor: color, color:'#fff', weight:1.5, fillOpacity:0.88}).addTo(mapLayer);
    m.bindPopup(`<b>${r.city} ${r.district}</b><br>毛投報率：<b>${fmt(y,'%')}</b><br>權狀單價：${fmt(r.med_gross,' 萬/坪')}｜純室內：${fmt(r.med_main)}<br>公設比：${fmt(r.med_pub,'%')}｜月租：${fmt(r.rent_unit,' 元/坪')}<br>樣本：買 ${r.sales_n} / 預 ${r.presale_n} / 租 ${r.rental_n}`);
    bounds.push([r.lat, r.lon]);
  });
  if(bounds.length) map.fitBounds(bounds, {padding:[26,26]});
}
const TABLE_COLS = [
  { key:'label', label:'縣市 / 行政區' },
  { key:'med_gross', label:'權狀 (萬/坪)' },
  { key:'med_main', label:'純室內 (萬/坪)' },
  { key:'med_pub', label:'公設比' },
  { key:'presale_med', label:'預售 (萬/坪)' },
  { key:'old_all_pct', label:'vs ≥5年溢價' },
  { key:'rent_unit', label:'租金 (元/坪/月)' },
  { key:'yield_pct', label:'毛投報率' },
  { key:'sales_n', label:'樣本 (買/預/租)' },
];
let sortCol = 'med_gross';
let sortDir = 'desc';

function setSort(col){
  if(sortCol === col){
    sortDir = sortDir === 'desc' ? 'asc' : 'desc';
  } else {
    sortCol = col;
    sortDir = col === 'label' ? 'asc' : 'desc';
  }
  renderTable();
}

function renderTable(){
  document.getElementById('distHead').innerHTML = '<tr>' + TABLE_COLS.map(c => {
    const arrow = sortCol === c.key ? (sortDir === 'desc' ? ' ▼' : ' ▲') : '';
    return `<th class="sortable" onclick="setSort('${c.key}')">${c.label}${arrow}</th>`;
  }).join('') + '</tr>';

  const list = DATA.district_stats
    .filter(r => curCity==='ALL' || r.city===curCity)
    .sort((a,b) => {
      if(sortCol === 'label'){
        const av = a.city + a.district, bv = b.city + b.district;
        return sortDir === 'asc' ? av.localeCompare(bv, 'zh-Hant') : bv.localeCompare(av, 'zh-Hant');
      }
      const av = (a[sortCol] === null || a[sortCol] === undefined) ? (sortDir === 'desc' ? -Infinity : Infinity) : Number(a[sortCol]);
      const bv = (b[sortCol] === null || b[sortCol] === undefined) ? (sortDir === 'desc' ? -Infinity : Infinity) : Number(b[sortCol]);
      return sortDir === 'desc' ? (bv - av) : (av - bv);
    });
  document.getElementById('distTable').innerHTML = list.map(r =>
    `<tr class="clickable" onclick="toggleDistrict('${r.key}')">
      <td><b>${r.city} ${r.district}</b></td>
      <td>${fmt(r.med_gross)}</td>
      <td>${fmt(r.med_main)}</td>
      <td>${fmt(r.med_pub,'%')}</td>
      <td>${fmt(r.presale_med)}</td>
      <td>${r.old_all_pct!==null ? (r.old_all_pct>0?'+':'')+r.old_all_pct+'%' : '-'}</td>
      <td>${fmt(r.rent_unit)}</td>
      <td><b>${fmt(r.yield_pct,'%')}</b></td>
      <td>${r.sales_n} / ${r.presale_n} / ${r.rental_n}</td>
    </tr>`
  ).join('');
}

initUI();
renderTrend();
renderMap();
renderTable();
</script>
</body>
</html>
"""


def main() -> int:
    data_dir = Path("data")
    payload = build_payload(data_dir)
    out = data_dir / "dashboard.html"
    out.write_text(HTML_TEMPLATE.replace("__PAYLOAD__", json.dumps(payload, ensure_ascii=False)), encoding="utf-8")
    print(f"[OK] Generated {out} ({out.stat().st_size / 1024:.1f} KB) | {len(payload['district_stats'])} districts")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
