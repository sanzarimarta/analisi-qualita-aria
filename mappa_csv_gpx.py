#!/usr/bin/env python3
"""Mappa un percorso GPX colorato secondo una misura selezionabile nel browser."""

import argparse
import json
from datetime import timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import folium
import gpxpy
import numpy as np
import pandas as pd
from branca.element import Element

METRICHE_CSV = ["CO2", "TCO2", "RHCO2", "PM1", "PM2.5", "PM4", "PM10", "RHPM", "TPM", "VOCi", "NOXi"]


def leggi_csv(percorso_csv: Path, fuso_orario: str) -> tuple[pd.DataFrame, list[str]]:
    df = pd.read_csv(percorso_csv, encoding="utf-8-sig")
    df.columns = df.columns.str.strip()
    colonne_base = {"ladata", "orario"}
    mancanti = colonne_base - set(df.columns)
    if mancanti:
        raise ValueError(f"Nel CSV mancano le colonne richieste: {', '.join(sorted(mancanti))}")

    metriche = [m for m in METRICHE_CSV if m in df.columns]
    if not metriche:
        raise ValueError("Il CSV non contiene nessuna variabile supportata: " + ", ".join(METRICHE_CSV))

    data_ora = pd.to_datetime(
        df["ladata"].astype(str).str.strip() + " " + df["orario"].astype(str).str.strip(),
        format="%d/%m/%Y %H:%M:%S",
        errors="coerce",
    )
    df["time_utc"] = data_ora.dt.tz_localize(ZoneInfo(fuso_orario)).dt.tz_convert("UTC")
    for metrica in metriche:
        df[metrica] = pd.to_numeric(df[metrica], errors="coerce")
    df = df.dropna(subset=["time_utc"]).sort_values("time_utc")
    metriche = [m for m in metriche if df[m].notna().any()]
    if df.empty or not metriche:
        raise ValueError("Il CSV non contiene timestamp e misure valide per le variabili supportate.")
    return df[["time_utc", *metriche]], metriche


def leggi_punti_gpx(percorso_gpx: Path) -> list[dict]:
    with percorso_gpx.open("r", encoding="utf-8") as file:
        gpx = gpxpy.parse(file)
    punti = []
    for track in gpx.tracks:
        for segmento in track.segments:
            for punto in segmento.points:
                if punto.time is None:
                    continue
                data_ora = punto.time
                if data_ora.tzinfo is None:
                    data_ora = data_ora.replace(tzinfo=timezone.utc)
                punti.append({
                    "lat": float(punto.latitude),
                    "lon": float(punto.longitude),
                    "time_utc": data_ora.astimezone(timezone.utc),
                })
    if len(punti) < 2:
        raise ValueError("Il GPX deve contenere almeno due punti con timestamp.")
    return punti


def interpola_misure(misure: pd.DataFrame, punti: list[dict], metriche: list[str]) -> tuple[list[dict], dict]:
    tempi_gpx = np.array([pd.Timestamp(p["time_utc"]).value for p in punti], dtype=np.int64)
    valori_per_metrica = {}
    for metrica in metriche:
        subset = misure.dropna(subset=[metrica]).sort_values("time_utc")
        tempi_csv = pd.to_datetime(subset["time_utc"], utc=True).astype("int64").to_numpy()
        valori_csv = subset[metrica].to_numpy(dtype=float)
        if len(tempi_csv) == 1:
            valori_per_metrica[metrica] = np.full(len(tempi_gpx), valori_csv[0], dtype=float)
        else:
            valori_per_metrica[metrica] = np.interp(tempi_gpx, tempi_csv, valori_csv)

    payload = []
    for i, punto in enumerate(punti):
        payload.append({
            "lat": punto["lat"],
            "lon": punto["lon"],
            "timestamp": pd.Timestamp(punto["time_utc"]).strftime("%Y-%m-%d %H:%M:%S UTC"),
            "valori": {metrica: float(valori[i]) for metrica, valori in valori_per_metrica.items()},
        })
    limiti = {metrica: [float(np.min(valori)), float(np.max(valori))] for metrica, valori in valori_per_metrica.items()}
    return payload, limiti


def crea_mappa(punti: list[dict], metriche: list[str], limiti: dict, output: Path) -> None:
    metriche_js = json.dumps(metriche, ensure_ascii=False)
    punti_js = json.dumps(punti, ensure_ascii=False).replace("</", "<\\/")
    limiti_js = json.dumps(limiti, ensure_ascii=False)
    iniziale = "PM2.5" if "PM2.5" in metriche else metriche[0]
    centro = [float(np.mean([p["lat"] for p in punti])), float(np.mean([p["lon"] for p in punti]))]
    mappa = folium.Map(location=centro, zoom_start=15, tiles=None, control_scale=True)
    folium.TileLayer(
        tiles="https://server.arcgisonline.com/ArcGIS/rest/services/World_Street_Map/MapServer/tile/{z}/{y}/{x}",
        attr="Tiles © Esri",
        name="Esri World Street Map",
    ).add_to(mappa)

    html = f"""
    <div style="position:fixed;top:12px;left:50px;z-index:9999;background:white;padding:10px 12px;border-radius:5px;box-shadow:0 1px 5px rgba(0,0,0,.4);font:14px Arial,sans-serif;">
      <label for="scelta-metrica"><b>Colora percorso per:</b></label>
      <select id="scelta-metrica" style="max-width:180px;margin-left:6px;"></select>
    </div>
    <div id="legenda" style="position:fixed;top:12px;right:12px;z-index:9999;background:white;padding:9px 11px;border-radius:5px;box-shadow:0 1px 5px rgba(0,0,0,.35);font:12px Arial,sans-serif;min-width:190px;"></div>
    <script>
    window.addEventListener("load", function() {{
      const map={mappa.get_name()}, punti={punti_js}, metriche={metriche_js}, limiti={limiti_js};
      const select=document.getElementById("scelta-metrica"), legenda=document.getElementById("legenda");
      let layer=null;
      metriche.forEach(m=>{{const o=document.createElement("option");o.value=m;o.textContent=m;select.appendChild(o);}});
      select.value={json.dumps(iniziale)};
      function colore(v,min,max) {{
        const stops=[[0,[0,128,0]],[.15,[100,180,0]],[.3,[180,220,0]],[.45,[255,220,0]],[.6,[255,165,0]],[.8,[240,80,0]],[1,[180,0,0]]];
        const t=max<=min?0:Math.max(0,Math.min(1,(v-min)/(max-min)));
        for(let i=0;i<stops.length-1;i++) if(t<=stops[i+1][0]) {{
          const f=(t-stops[i][0])/(stops[i+1][0]-stops[i][0]);
          const rgb=stops[i][1].map((x,j)=>Math.round(x+f*(stops[i+1][1][j]-x)));
          return "#"+rgb.map(x=>x.toString(16).padStart(2,"0")).join("");
        }}
        return "#b40000";
      }}
      function disegna() {{
        if(layer) map.removeLayer(layer);
        layer=L.featureGroup();
        const metrica=select.value, range=limiti[metrica], min=range[0], max=range[1];
        legenda.innerHTML="<b>"+metrica+"</b><div style='height:12px;margin:5px 0;border:1px solid #777;border-radius:2px;background:linear-gradient(to right,#008000,#64b400,#b4dc00,#ffdc00,#ffa500,#f05000,#b40000)'></div>"+
          "<div style='display:flex;justify-content:space-between'><span>"+min.toFixed(2)+" basso</span><span>"+max.toFixed(2)+" alto</span></div>";
        for(let i=0;i<punti.length-1;i++) {{
          const a=punti[i], b=punti[i+1], va=a.valori[metrica], vb=b.valori[metrica], v=(va+vb)/2;
          const ora=a.timestamp;
          L.polyline([[a.lat,a.lon],[b.lat,b.lon]],{{color:colore(v,min,max),weight:6,opacity:.88}})
            .bindTooltip("<b>"+metrica+":</b> "+v.toFixed(2)+"<br>"+ora).addTo(layer);
        }}
        punti.forEach((p,i)=>{{
          const v=p.valori[metrica];
          L.circleMarker([p.lat,p.lon],{{radius:3,color:colore(v,min,max),fillColor:colore(v,min,max),fillOpacity:.9,weight:1}})
            .bindTooltip("<b>"+metrica+":</b> "+v.toFixed(2)+"<br>"+p.timestamp).addTo(layer);
        }});
        L.marker([punti[0].lat,punti[0].lon],{{title:"Inizio percorso"}}).addTo(layer);
        L.marker([punti[punti.length-1].lat,punti[punti.length-1].lon],{{title:"Fine percorso"}}).addTo(layer);
        layer.addTo(map);
        map.fitBounds(punti.map(p=>[p.lat,p.lon]));
      }}
      select.addEventListener("change",disegna);
      disegna();
    }});
    </script>
    """
    mappa.get_root().html.add_child(Element(html))
    mappa.save(str(output))


def main() -> None:
    parser = argparse.ArgumentParser(description="Mappa GPX con selezione della variabile CSV nel browser.")
    parser.add_argument("csv", type=Path, help="CSV con misure ambientali")
    parser.add_argument("gpx", type=Path, help="Traccia GPX con punti temporizzati")
    parser.add_argument("-o", "--output", type=Path, default=Path("mappa_csv_gpx.html"), help="File HTML da generare")
    parser.add_argument("--timezone", default="Europe/Rome", help="Fuso degli orari nel CSV")
    args = parser.parse_args()

    misure, metriche = leggi_csv(args.csv, args.timezone)
    percorso = leggi_punti_gpx(args.gpx)
    punti, limiti = interpola_misure(misure, percorso, metriche)
    crea_mappa(punti, metriche, limiti, args.output)
    print(f"Mappa creata: {args.output.resolve()}")
    print(f"Variabili disponibili: {', '.join(metriche)}")


if __name__ == "__main__":
    main()
