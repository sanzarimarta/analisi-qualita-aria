#!/usr/bin/env python3

import argparse
import os.path
from datetime import timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import folium
import gpxpy
import numpy as np
import pandas as pd
from branca.colormap import LinearColormap


def leggi_csv(percorso_csv: Path, fuso_orario: str) -> pd.DataFrame:
    df = pd.read_csv(percorso_csv)
    df.columns = df.columns.str.strip()

    colonne_richieste = {"ladata", "orario", "PM2.5"}
    mancanti = colonne_richieste - set(df.columns)
    if mancanti:
        raise ValueError(
            f"Nel CSV mancano le colonne richieste: {', '.join(sorted(mancanti))}"
        )

    # Il formato del CSV è mese/giorno/anno, ad esempio 7/7/2026.
    data_ora = pd.to_datetime(
        df["ladata"].astype(str).str.strip()
        + " "
        + df["orario"].astype(str).str.strip(),
        format="%d/%m/%Y %H:%M:%S",
        errors="coerce",
    )

    df["pm25"] = pd.to_numeric(df["PM2.5"], errors="coerce")
    df["time_utc"] = (
        data_ora.dt.tz_localize(ZoneInfo(fuso_orario))
        .dt.tz_convert("UTC")
    )

    df = df.dropna(subset=["time_utc", "pm25"]).sort_values("time_utc")

    if df.empty:
        raise ValueError("Il CSV non contiene misurazioni valide di PM2.5.")

    return df[["time_utc", "pm25"]]


def leggi_punti_gpx(percorso_gpx: Path) -> list[dict]:
    with percorso_gpx.open("r", encoding="utf-8") as file:
        gpx = gpxpy.parse(file)

    punti = []
    for track in gpx.tracks:
        for segmento in track.segments:
            for punto in segmento.points:
                if punto.time is None:
                    continue

                # GPX normalmente specifica già il fuso (spesso UTC).
                # Se manca, interpretiamo il timestamp come UTC.
                data_ora = punto.time
                if data_ora.tzinfo is None:
                    data_ora = data_ora.replace(tzinfo=timezone.utc)

                punti.append({
                    "lat": punto.latitude,
                    "lon": punto.longitude,
                    "time_utc": data_ora.astimezone(timezone.utc),
                })

    if len(punti) < 2:
        raise ValueError("Il GPX deve contenere almeno due punti con timestamp.")

    return punti


def crea_mappa(
    misure: pd.DataFrame,
    punti: list[dict],
    percorso_output: Path,
) -> None:
    # np.interp richiede tempi crescenti. Convertiamo i timestamp in nanosecondi.
    tempi_csv = pd.to_datetime(misure["time_utc"], utc=True).astype("int64").to_numpy()
    valori_csv = misure["pm25"].to_numpy(dtype=float)

    tempi_gpx = np.array(
        [pd.Timestamp(p["time_utc"]).value for p in punti],
        dtype=np.int64,
    )
    valori_gpx = np.interp(tempi_gpx, tempi_csv, valori_csv)

    vmin = float(np.min(valori_gpx))
    vmax = float(np.max(valori_gpx))
    if vmin == vmax:
        vmax = vmin + 1.0

    colori = ["green", "yellow", "orange", "red", "darkred"]
    scala = LinearColormap(
        colors=colori,
        vmin=vmin,
        vmax=vmax,
        caption="PM2.5 (unità riportate dal sensore)",
    )

    centro = [
        float(np.mean([p["lat"] for p in punti])),
        float(np.mean([p["lon"] for p in punti])),
    ]
    #mappa = folium.Map(location=centro, zoom_start=15, tiles="OpenStreetMap")
    mappa = folium.Map(
        location=centro,
        zoom_start=15,
        tiles=None,
        control_scale=True,
    )

    folium.TileLayer(
        tiles=(
            "https://server.arcgisonline.com/ArcGIS/rest/services/"
            "World_Street_Map/MapServer/tile/{z}/{y}/{x}"
        ),
        attr="Tiles © Esri",
        name="Esri World Street Map",
    ).add_to(mappa)

    # Disegna il percorso a tratti, colorando ciascun tratto secondo la media
    # dei valori PM2.5 interpolati ai suoi due estremi.
    for i in range(len(punti) - 1):
        p1, p2 = punti[i], punti[i + 1]
        pm25 = float((valori_gpx[i] + valori_gpx[i + 1]) / 2)
        colore = scala(pm25)

        ora = pd.Timestamp(p1["time_utc"]).strftime("%H:%M:%S UTC")
        tooltip = f"{ora} — PM2.5: {pm25:.1f}"

        folium.PolyLine(
            locations=[
                [p1["lat"], p1["lon"]],
                [p2["lat"], p2["lon"]],
            ],
            color=colore,
            weight=6,
            opacity=0.85,
            tooltip=tooltip,
        ).add_to(mappa)

    folium.Marker(
        [punti[0]["lat"], punti[0]["lon"]],
        tooltip="Inizio percorso",
        icon=folium.Icon(color="green", icon="play"),
    ).add_to(mappa)

    folium.Marker(
        [punti[-1]["lat"], punti[-1]["lon"]],
        tooltip="Fine percorso",
        icon=folium.Icon(color="red", icon="stop"),
    ).add_to(mappa)

    scala.add_to(mappa)
    mappa.fit_bounds([[p["lat"], p["lon"]] for p in punti])
    mappa.save(str(percorso_output))


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Crea una mappa del percorso GPX colorata per PM2.5."
    )
    parser.csv = "./dati_prova/csv/E1/2026-6-23-8-33-35_E1.csv"
    parser.gpx = "./gpx/23_giu_2026_08_34_14_E1.gpx"
    parser.add_argument("csv", type=Path, help="Percorso del file CSV")
    parser.add_argument("gpx", type=Path, help="Percorso del file GPX")
    parser.add_argument(
        "-o",
        "--output",
        type=Path,
        default=Path("mappa_pm25.html"),
        help="File HTML da generare (default: mappa_pm25.html)",
    )
    parser.add_argument(
        "--timezone",
        default="Europe/Rome",
        help="Fuso orario degli orari nel CSV (default: Europe/Rome)",
    )
    args = parser.parse_args()
    #args.csv = Path(os.path.join(".\dati_prova\csv\E1", "2026-6-23-8-33-35_E1.csv"))
    #args.gpx = Path(os.path.join(".\dati_prova\gpx", "23_giu_2026_08_34_14_E1.gpx"))

    misure = leggi_csv(args.csv, args.timezone)
    punti = leggi_punti_gpx(args.gpx)
    crea_mappa(misure, punti, args.output)

    print(f"Mappa creata: {args.output.resolve()}")


if __name__ == "__main__":
    main()