#!/usr/bin/env python3
"""Genera statistiche e controlli di qualità da JSON e CSV del progetto."""
import argparse
import json
from pathlib import Path

import pandas as pd


STATISTICHE = ["count", "mean", "median", "std", "min", "max"]


def leggi_json(percorso: Path) -> pd.DataFrame:
    contenuto = json.loads(percorso.read_text(encoding="utf-8-sig"))
    if isinstance(contenuto, dict):
        elementi = contenuto.get("data", [])
    elif isinstance(contenuto, list):
        elementi = [r for elemento in contenuto for r in elemento.get("data", [])] if contenuto and isinstance(contenuto[0], dict) and "data" in contenuto[0] else contenuto
    else:
        return pd.DataFrame()
    righe = []
    for record in elementi:
        if not isinstance(record, dict):
            continue
        misure = record.get("misurazioni", {})
        if not isinstance(misure, dict):
            continue
        riga = {k: v for k, v in misure.items()}
        riga.update(timestamp=record.get("timestamp"), percorso=record.get("id_path", "senza_id"), file=percorso.name)
        righe.append(riga)
    if not righe:
        return pd.DataFrame()
    df = pd.DataFrame(righe)
    df["timestamp"] = pd.to_datetime(df["timestamp"], errors="coerce", utc=True)
    return df


def leggi_csv(percorso: Path) -> pd.DataFrame:
    df = pd.read_csv(percorso, encoding="utf-8-sig")
    df.columns = df.columns.str.strip()
    richieste = {"ladata", "orario"}
    if not richieste.issubset(df.columns):
        return pd.DataFrame()
    df["timestamp"] = pd.to_datetime(df["ladata"].astype(str).str.strip() + " " + df["orario"].astype(str).str.strip(), dayfirst=True, errors="coerce", utc=False)
    df["file"] = percorso.name
    df["percorso"] = percorso.stem
    return df


def statistiche(df: pd.DataFrame, gruppo: list[str], output: Path, nome: str) -> None:
    esclusi = set(gruppo + ["timestamp", "file", "percorso", "ladata", "orario"])
    colonne = [c for c in df.columns if c not in esclusi]
    numeriche = df[colonne].apply(pd.to_numeric, errors="coerce")
    dati = pd.concat([df[gruppo].reset_index(drop=True), numeriche.reset_index(drop=True)], axis=1)
    righe = []
    for chiave, blocco in dati.groupby(gruppo, dropna=False):
        if not isinstance(chiave, tuple):
            chiave = (chiave,)
        for metrica in colonne:
            valori = blocco[metrica].dropna()
            if valori.empty:
                continue
            riga = dict(zip(gruppo, chiave))
            riga.update(metrica=metrica, count=len(valori), mean=valori.mean(), median=valori.median(), std=valori.std(), min=valori.min(), max=valori.max())
            righe.append(riga)
    if righe:
        pd.DataFrame(righe).to_csv(output / nome, index=False, encoding="utf-8-sig")


def processa_json(paths: list[Path], output: Path) -> int:
    frames = []
    for path in paths:
        try:
            df = leggi_json(path)
            if not df.empty:
                frames.append(df)
        except (OSError, json.JSONDecodeError, ValueError) as exc:
            print(f"JSON ignorato {path.name}: {exc}")
    if not frames:
        return 0
    df = pd.concat(frames, ignore_index=True)
    df.to_csv(output / "misure_json_normalizzate.csv", index=False, encoding="utf-8-sig")
    statistiche(df, ["file"], output, "statistiche_json_per_file.csv")
    statistiche(df, ["percorso"], output, "statistiche_json_per_percorso.csv")
    valido = df.dropna(subset=["timestamp"]).copy()
    metriche = [c for c in df.columns if c not in {"timestamp", "file", "percorso"}]
    if not valido.empty:
        for col in metriche:
            valido[col] = pd.to_numeric(valido[col], errors="coerce")
        hourly = valido.set_index("timestamp")[metriche].resample("1h").mean().dropna(how="all").reset_index()
        hourly.to_csv(output / "andamento_orario_json.csv", index=False, encoding="utf-8-sig")
        anomalies = []
        for metrica in metriche:
            vals = pd.to_numeric(valido[metrica], errors="coerce")
            q1, q3 = vals.quantile(.25), vals.quantile(.75)
            spread = q3 - q1
            mask = (vals < q1 - 1.5 * spread) | (vals > q3 + 1.5 * spread)
            for i in valido.index[mask.fillna(False)]:
                anomalies.append({"file": valido.at[i, "file"], "percorso": valido.at[i, "percorso"], "timestamp": valido.at[i, "timestamp"], "metrica": metrica, "valore": vals.at[i], "limite_inferiore": q1 - 1.5 * spread, "limite_superiore": q3 + 1.5 * spread})
        pd.DataFrame(anomalies, columns=["file", "percorso", "timestamp", "metrica", "valore", "limite_inferiore", "limite_superiore"]).to_csv(output / "possibili_anomalie_iqr.csv", index=False, encoding="utf-8-sig")
    return len(df)


def processa_csv(paths: list[Path], output: Path) -> int:
    frames = []
    for path in paths:
        try:
            df = leggi_csv(path)
            if not df.empty:
                frames.append(df)
        except (OSError, pd.errors.ParserError, UnicodeError) as exc:
            print(f"CSV ignorato {path.name}: {exc}")
    if not frames:
        return 0
    df = pd.concat(frames, ignore_index=True)
    df.to_csv(output / "misure_csv_normalizzate.csv", index=False, encoding="utf-8-sig")
    statistiche(df, ["file"], output, "statistiche_csv_per_file.csv")
    orari = df.dropna(subset=["timestamp"]).copy()
    metriche = [c for c in df.columns if c not in {"timestamp", "file", "percorso", "ladata", "orario"}]
    for c in metriche:
        orari[c] = pd.to_numeric(orari[c], errors="coerce")
    if not orari.empty:
        orari = orari.set_index("timestamp")[metriche].resample("1h").mean().dropna(how="all").reset_index()
        orari.to_csv(output / "andamento_orario_csv.csv", index=False, encoding="utf-8-sig")
    return len(df)


def raccogli(path: Path, pattern: str) -> list[Path]:
    if path.is_file():
        return [path]
    return sorted(path.rglob(pattern)) if path.is_dir() else []


def main() -> None:
    parser = argparse.ArgumentParser(description="Statistiche, andamento orario e valori anomali per JSON e CSV.")
    parser.add_argument("--json", type=Path, help="File JSON o cartella dei JSON (ricerca ricorsiva)")
    parser.add_argument("--csv", type=Path, help="File CSV o cartella dei CSV (ricerca ricorsiva)")
    parser.add_argument("-o", "--output", type=Path, default=Path("output"), help="Cartella dei report")
    args = parser.parse_args()
    if not args.json and not args.csv:
        parser.error("Indica almeno --json o --csv")
    args.output.mkdir(parents=True, exist_ok=True)
    n_json = processa_json(raccogli(args.json, "*.json"), args.output) if args.json else 0
    n_csv = processa_csv(raccogli(args.csv, "*.csv"), args.output) if args.csv else 0
    if not n_json and not n_csv:
        parser.error("Nessun record leggibile trovato negli input selezionati")
    print(f"Analisi completata: {n_json} record JSON e {n_csv} record CSV.")
    print(f"Report salvati in: {args.output.resolve()}")


if __name__ == "__main__":
    main()
