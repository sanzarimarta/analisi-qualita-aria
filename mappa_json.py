#!/usr/bin/env python3

import os
import argparse
import json
import math
from collections import defaultdict
from datetime import datetime
from pathlib import Path

import folium
from branca.element import Element


def distanza_km(a, b):
    """Distanza in km tra due punti (latitudine, longitudine)."""
    lat1, lon1 = map(math.radians, a)
    lat2, lon2 = map(math.radians, b)

    dlat = lat2 - lat1
    dlon = lon2 - lon1
    h = (
        math.sin(dlat / 2) ** 2
        + math.cos(lat1) * math.cos(lat2) * math.sin(dlon / 2) ** 2
    )
    return 6371.0 * 2 * math.asin(math.sqrt(h))


def colore_valore(valore, minimo, massimo):
    """Scala dal verde al giallo, arancione e rosso."""
    tappe = [
        (0.00, (0, 128, 0)),
        (0.35, (255, 220, 0)),
        (0.70, (255, 128, 0)),
        (1.00, (180, 0, 0)),
    ]

    if massimo <= minimo:
        posizione = 0.0
    else:
        posizione = (valore - minimo) / (massimo - minimo)
    posizione = max(0.0, min(1.0, posizione))

    for i in range(len(tappe) - 1):
        p1, c1 = tappe[i]
        p2, c2 = tappe[i + 1]
        if posizione <= p2:
            frazione = (posizione - p1) / (p2 - p1)
            rgb = tuple(
                round(c1[j] + frazione * (c2[j] - c1[j]))
                for j in range(3)
            )
            return "#{:02x}{:02x}{:02x}".format(*rgb)

    return "#b40000"


def carica_percorsi(file_json, metriche, salto_massimo_km):
    with file_json.open("r", encoding="utf-8") as f:
        contenuto = json.load(f)

    if isinstance(contenuto, dict) and isinstance(contenuto.get("data"), list):
        elementi = [contenuto]
    elif isinstance(contenuto, list):
        elementi = contenuto
    else:
        raise ValueError("Il JSON deve contenere una lista di percorsi o un oggetto con campo 'data'.")

    punti_per_percorso = defaultdict(list)
    metriche_trovate = []

    for elemento in elementi:
        for record in elemento.get("data", []):
            try:
                coordinate = record["geom"]["coordinates"]
                lon, lat = float(coordinate[0]), float(coordinate[1])
                misurazioni = record.get("misurazioni", {})
                valori = {}
                for metrica, valore in misurazioni.items():
                    if metriche is not None and metrica not in metriche:
                        continue
                    try:
                        valori[metrica] = float(valore)
                    except (TypeError, ValueError):
                        continue
                    if metrica not in metriche_trovate:
                        metriche_trovate.append(metrica)
                if not valori:
                    continue
                timestamp = str(record["timestamp"])
                id_path = str(record["id_path"])

                # Esclude coordinate fuori dai limiti geografici validi.
                if not (-90 <= lat <= 90 and -180 <= lon <= 180):
                    continue

                # Verifica che il timestamp sia interpretabile e ordinabile.
                datetime.fromisoformat(timestamp.replace("Z", "+00:00"))

                punti_per_percorso[id_path].append({
                    "lat": lat,
                    "lon": lon,
                    "valori": valori,
                    "timestamp": timestamp,
                })
            except (KeyError, TypeError, ValueError, IndexError):
                # Record incompleto o privo della metrica richiesta.
                continue

    if not punti_per_percorso:
        raise ValueError(
            "Nessun record valido trovato con misure numeriche. "
            "Controlla il campo misurazioni nel JSON."
        )

    percorsi = {}
    esclusi_per_salti = 0

    for id_path, punti in punti_per_percorso.items():
        punti.sort(key=lambda p: datetime.fromisoformat(
            p["timestamp"].replace("Z", "+00:00")
        ))

        # Divide il percorso in tratti quando due punti consecutivi sono
        # troppo distanti. I tratti di un solo punto isolato vengono ignorati.
        tratti = []
        tratto_corrente = [punti[0]]

        for punto in punti[1:]:
            precedente = tratto_corrente[-1]
            distanza = distanza_km(
                (precedente["lat"], precedente["lon"]),
                (punto["lat"], punto["lon"]),
            )

            if distanza > salto_massimo_km:
                if len(tratto_corrente) >= 2:
                    tratti.append(tratto_corrente)
                else:
                    esclusi_per_salti += len(tratto_corrente)
                tratto_corrente = [punto]
            else:
                tratto_corrente.append(punto)

        if len(tratto_corrente) >= 2:
            tratti.append(tratto_corrente)
        elif len(punti) == 1:
            # Consente di mostrare anche un percorso con una sola misura.
            tratti.append(tratto_corrente)
        else:
            esclusi_per_salti += len(tratto_corrente)

        if tratti:
            percorsi[id_path] = tratti

    if not percorsi:
        raise ValueError(
            "Non restano tratti visualizzabili. Prova ad aumentare "
            "--max-gap-km."
        )

    return percorsi, esclusi_per_salti, metriche_trovate


def crea_mappa(percorsi, metriche, metrica_iniziale, output):
    limiti = {
        metrica: (
            min(punto["valori"][metrica] for tratti in percorsi.values()
                for tratto in tratti for punto in tratto if metrica in punto["valori"]),
            max(punto["valori"][metrica] for tratti in percorsi.values()
                for tratto in tratti for punto in tratto if metrica in punto["valori"]),
        )
        for metrica in metriche
        if any(metrica in punto["valori"] for tratti in percorsi.values()
               for tratto in tratti for punto in tratto)
    }
    metriche = list(limiti)
    if not metriche:
        raise ValueError("Nessuna delle metriche richieste contiene valori validi.")
    if metrica_iniziale not in metriche:
        metrica_iniziale = metriche[0]

    # La mappa iniziale è centrata sul primo percorso.
    primo_tratto = next(iter(percorsi.values()))[0]
    centro = [
        sum(p["lat"] for p in primo_tratto) / len(primo_tratto),
        sum(p["lon"] for p in primo_tratto) / len(primo_tratto),
    ]

    mappa = folium.Map(location=centro, zoom_start=15, tiles=None)

    # Tile Esri, normalmente utilizzabili senza API key.
    # Per usi pubblici o intensivi, verifica le condizioni del provider.
    folium.TileLayer(
        tiles=(
            "https://server.arcgisonline.com/ArcGIS/rest/services/"
            "World_Street_Map/MapServer/tile/{z}/{y}/{x}"
        ),
        attr="Tiles © Esri",
        name="Esri World Street Map",
        overlay=False,
        control=False,
    ).add_to(mappa)

    dati_js = {}
    for id_path, tratti in percorsi.items():
        tratti_js = []

        for tratto in tratti:
            punti_js = []
            for punto in tratto:
                punti_js.append({
                    "lat": punto["lat"],
                    "lon": punto["lon"],
                    "valori": punto["valori"],
                    "timestamp": punto["timestamp"],
                })

            tratti_js.append(punti_js)

        conteggio = sum(len(tratto) for tratto in tratti)
        dati_js[id_path] = {
            "tratti": tratti_js,
            "conteggio": conteggio,
        }

    # JSON sicuro da inserire in uno script HTML.
    json_dati = json.dumps(dati_js, ensure_ascii=False).replace("</", "<\\/")
    json_limiti = json.dumps(limiti, ensure_ascii=False)
    json_metriche = json.dumps(metriche, ensure_ascii=False)

    script_html = f"""
    <div id="percorso-selettore"
         style="position: fixed; top: 12px; left: 50px; z-index: 9999;
                background: white; padding: 10px 12px; border-radius: 5px;
                box-shadow: 0 1px 5px rgba(0,0,0,.4);
                font: 14px Arial, sans-serif;">
      <label for="scelta-percorso"><b>Percorso:</b></label>
      <select id="scelta-percorso" style="max-width: 260px; margin-left: 6px;">
      </select>
      <div style="font-size: 12px; margin-top: 6px;">
        <label for="scelta-metrica"><b>Colora per:</b></label>
        <select id="scelta-metrica" style="max-width: 180px; margin-left: 4px;"></select>
      </div>
    </div>

    <div style="display:none; position: fixed; bottom: 25px; left: 12px; z-index: 9999;
                background: white; padding: 7px 10px; border-radius: 4px;
                box-shadow: 0 1px 5px rgba(0,0,0,.35);
                font: 12px Arial, sans-serif;">
      <span style="color:green">■</span> basso
      <span style="color:#ffdc00">■</span>
      <span style="color:#ff8000">■</span>
      <span style="color:#b40000">■</span> alto
    </div>

    <div id="legenda-variabile" style="position:fixed; top:12px; right:12px; z-index:9999;
         background:white; padding:9px 11px; border-radius:5px;
         box-shadow:0 1px 5px rgba(0,0,0,.35); font:12px Arial,sans-serif;">
    </div>

    <script>
    window.addEventListener("load", function() {{
        const map = {mappa.get_name()};
        const percorsi = {json_dati};
        const limiti = {json_limiti};
        const metriche = {json_metriche};
        const selettore = document.getElementById("scelta-percorso");
        const selettoreMetrica = document.getElementById("scelta-metrica");
        const legendaVariabile = document.getElementById("legenda-variabile");
        let metricaAttiva = {json.dumps(metrica_iniziale)};
        let layerAttivo = null;

        metriche.forEach(function(metrica) {{
            const option = document.createElement("option");
            option.value = metrica;
            option.textContent = metrica;
            selettoreMetrica.appendChild(option);
        }});
        selettoreMetrica.value = metricaAttiva;

        function escapeHtml(testo) {{
            return String(testo).replace(/[&<>"']/g, function(c) {{
                return {{
                    "&": "&amp;", "<": "&lt;", ">": "&gt;",
                    '"': "&quot;", "'": "&#39;"
                }}[c];
            }});
        }}

        Object.keys(percorsi).sort((a, b) =>
            a.localeCompare(b, undefined, {{numeric: true}})
        ).forEach(function(id) {{
            const option = document.createElement("option");
            option.value = id;
            option.textContent =
                "Percorso " + id + " (" + percorsi[id].conteggio + " misure)";
            selettore.appendChild(option);
        }});

        function mostraPercorso(id) {{
            if (layerAttivo) {{
                map.removeLayer(layerAttivo);
            }}

            layerAttivo = L.featureGroup();
            const rangeMetrica = limiti[metricaAttiva];
            legendaVariabile.innerHTML = "<b>" + escapeHtml(metricaAttiva) + "</b><br>" +
                Number(rangeMetrica[0]).toFixed(2) + " basso" +
                " <span style='display:inline-block;width:90px;height:10px;vertical-align:middle;" +
                "background:linear-gradient(to right,#008000,#64b400,#b4dc00,#ffdc00,#ffa500,#f05000,#b40000)'></span> " +
                Number(rangeMetrica[1]).toFixed(2) + " alto";
            const coordinatePerBounds = [];

            percorsi[id].tratti.forEach(function(tratto) {{
                const coordinate = tratto.map(p => [p.lat, p.lon]);
                coordinatePerBounds.push(...coordinate);

                if (coordinate.length >= 2) {{
                    for (let i = 0; i < tratto.length - 1; i++) {{
                        const a = tratto[i];
                        const b = tratto[i + 1];
                        const range = limiti[metricaAttiva];
                        const va = a.valori[metricaAttiva];
                        const vb = b.valori[metricaAttiva];
                        const valoreTratto = va === undefined ? vb :
                            (vb === undefined ? va : (va + vb) / 2);
                        const colore = valoreTratto === undefined ? "#888888" :
                            coloreValore(valoreTratto, range[0], range[1]);

                        L.polyline(
                            [[a.lat, a.lon], [b.lat, b.lon]],
                            {{color: colore, weight: 6, opacity: 0.9}}
                        ).addTo(layerAttivo);
                    }}
                }}

                tratto.forEach(function(p) {{
                    const valore = p.valori[metricaAttiva];
                    const colore = valore === undefined ? "#888888" :
                        coloreValore(valore, limiti[metricaAttiva][0], limiti[metricaAttiva][1]);
                    const contenuto =
                        "<b>" + escapeHtml(metricaAttiva) + ":</b> " +
                        (valore === undefined ? "dato non disponibile" : Number(valore).toFixed(2)) +
                        "<br><b>Ora:</b> " + escapeHtml(p.timestamp);

                    L.circleMarker([p.lat, p.lon], {{
                        radius: 4,
                        color: colore,
                        fillColor: colore,
                        fillOpacity: 0.95,
                        weight: 1
                    }}).bindTooltip(contenuto).addTo(layerAttivo);
                }});
            }});

            layerAttivo.addTo(map);

            if (coordinatePerBounds.length === 1) {{
                map.setView(coordinatePerBounds[0], 16);
            }} else if (coordinatePerBounds.length > 1) {{
                map.fitBounds(coordinatePerBounds, {{padding: [25, 25]}});
            }}
        }}

        function coloreValore(valore, minimo, massimo) {{
            const stops = [[0,[0,128,0]],[0.15,[100,180,0]],[0.3,[180,220,0]],
                [0.45,[255,220,0]],[0.6,[255,165,0]],[0.8,[240,80,0]],[1,[180,0,0]]];
            const t = massimo <= minimo ? 0 : Math.max(0, Math.min(1, (valore-minimo)/(massimo-minimo)));
            for (let i=0; i<stops.length-1; i++) {{
                if (t <= stops[i+1][0]) {{
                    const f=(t-stops[i][0])/(stops[i+1][0]-stops[i][0]);
                    const rgb=stops[i][1].map((v,j)=>Math.round(v+f*(stops[i+1][1][j]-v)));
                    return "#"+rgb.map(v=>v.toString(16).padStart(2,"0")).join("");
                }}
            }}
            return "#b40000";
        }}

        selettore.addEventListener("change", function() {{
            mostraPercorso(selettore.value);
        }});
        selettoreMetrica.addEventListener("change", function() {{
            metricaAttiva = selettoreMetrica.value;
            mostraPercorso(selettore.value);
        }});

        if (selettore.options.length > 0) {{
            mostraPercorso(selettore.value);
        }}
    }});
    </script>
    """

    mappa.get_root().html.add_child(Element(script_html))
    mappa.save(str(output))


def main():
    parser = argparse.ArgumentParser(
        description="Crea una mappa interattiva dei percorsi nel JSON."
    )
    parser.add_argument("json", type=Path, help="File JSON di input")
    parser.add_argument(
        "-o", "--output",
        type=Path,
        default=Path("mappa_percorsi.html"),
        help="File HTML generato (default: mappa_percorsi.html)",
    )
    parser.add_argument(
        "--metrics", "--metric", nargs="+", default=None, dest="metriche",
        help="Facoltativamente limita le variabili del menu (default: tutte le numeriche nel JSON).",
    )
    parser.add_argument(
        "--max-gap-km",
        type=float,
        default=2.0,
        help="Distanza massima tra punti consecutivi prima di spezzare "
             "il tracciato (default: 2 km)",
    )
    args = parser.parse_args()

    percorsi, esclusi, metriche = carica_percorsi(
        args.json,
        args.metriche,
        args.max_gap_km,
    )
    crea_mappa(percorsi, metriche, metriche[0], args.output)

    print(f"Mappa creata: {args.output.resolve()}")
    print(f"Percorsi disponibili: {len(percorsi)}")
    if esclusi:
        print(
            f"Nota: {esclusi} punti isolati dopo salti GPS "
            "sono stati esclusi dal disegno."
        )


if __name__ == "__main__":
    main()
