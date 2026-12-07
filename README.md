# Analisi qualità dell’aria

Piccolo progetto Python derivato da `mappa_json.py` e `mappa_pm25.py`. Produce mappe HTML interattive e report statistici da misure ambientali.

## Funzioni

- Mappa da JSON: visualizza i percorsi selezionabili nel browser; il menu “Colora per” permette di cambiare variabile e aggiorna colori e tooltip. Le variabili incluse si indicano con `--metrics` (PM10 predefinito).
- Mappa PM2.5: abbina CSV temporale e punti GPX tramite interpolazione dei timestamp.
- Analisi JSON/CSV: statistiche per file e percorso, normalizzazione in tabelle, medie orarie e individuazione di possibili valori anomali con criterio IQR.

## Requisiti e installazione

Servono Python 3.10 o successivo. Apri PowerShell nella cartella del progetto e crea l’ambiente virtuale:

```powershell
py -m venv .venv
```

Installa le dipendenze senza attivare l’ambiente:

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

Questo metodo evita modifiche alla policy di esecuzione di PowerShell. Per i comandi successivi usa `\.venv\Scripts\python.exe` al posto di `python`.

### Attivazione facoltativa in PowerShell

Se preferisci attivare l’ambiente, quando PowerShell blocca gli script puoi consentire l’esecuzione **solo nella finestra corrente**:

```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
.\.venv\Scripts\Activate.ps1
```

La modifica termina chiudendo la finestra PowerShell. Non aggiungere una barra finale dopo `Activate.ps1`.

## Report statistici

Analizza un singolo JSON o una cartella (anche ricorsiva):

```powershell
.\.venv\Scripts\python.exe .\analizza_dati.py --json "C:\percorso\misure.json" -o .\output
.\.venv\Scripts\python.exe .\analizza_dati.py --json "C:\percorso\json" -o .\output
```

Analizza CSV singoli o in cartella:

```powershell
.\.venv\Scripts\python.exe .\analizza_dati.py --csv "C:\percorso\misure.csv" -o .\output
.\.venv\Scripts\python.exe .\analizza_dati.py --csv "C:\percorso\csv" -o .\output
```

Puoi passare entrambi gli input nella stessa esecuzione. Il CSV deve avere `ladata` e `orario`; tutte le colonne numeriche diventano metriche. Per i JSON si leggono le misure nel campo `misurazioni` e i metadati `timestamp` e `id_path`.

I report includono statistiche descrittive (conteggio, media, mediana, deviazione standard, minimo e massimo), medie orarie e righe potenzialmente anomale secondo la regola 1,5×IQR. Sono controlli esplorativi: gli outlier non sono automaticamente errori del sensore.

## Mappe

```powershell
.\.venv\Scripts\python.exe .\mappa_json.py "C:\percorso\misure.json" --metrics PM10 PM1 CO2 -o .\output\mappa_percorsi.html --max-gap-km 2
.\.venv\Scripts\python.exe .\mappa_pm25.py "C:\percorso\misure.csv" "C:\percorso\traccia.gpx" --timezone Europe/Rome -o .\output\mappa_pm25.html
```

I CSV per la mappa devono contenere `ladata`, `orario` e `PM2.5` (data `gg/mm/aaaa`, ora `HH:MM:SS`). Il GPX deve avere punti con timestamp. La cartografia di sfondo richiede Internet.

## Cartelle

`dati/` per input, `output/` per report e mappe. Gli input originali non vengono duplicati qui: usa percorsi espliciti.

## Output generati

I report statistici vengono scritti nella cartella indicata con `-o` (predefinita: `output/`). Se analizzi JSON e CSV insieme, vengono creati entrambi i gruppi di report.

| File | Contenuto |
| --- | --- |
| `misure_json_normalizzate.csv` | Misure JSON appiattite in righe, con timestamp, ID percorso e file sorgente. |
| `statistiche_json_per_file.csv` | Conteggio, media, mediana, deviazione standard, minimo e massimo per metrica e file JSON. |
| `statistiche_json_per_percorso.csv` | Le stesse statistiche raggruppate per ID percorso. |
| `andamento_orario_json.csv` | Media delle misure per ora, usando i timestamp JSON convertiti in UTC. |
| `possibili_anomalie_iqr.csv` | Valori JSON fuori dall’intervallo Q1−1,5×IQR / Q3+1,5×IQR, con i limiti calcolati per metrica. |
| `misure_csv_normalizzate.csv` | Righe CSV con timestamp ricomposto da `ladata` e `orario`, più file sorgente e nome percorso. |
| `statistiche_csv_per_file.csv` | Statistiche descrittive per metrica e file CSV. |
| `andamento_orario_csv.csv` | Media delle misure CSV per ora, secondo gli orari riportati nei file. |

I file `andamento_orario_*.csv` aggregano le misure valide per ora. Il report IQR è generato per i JSON; gli outlier sono possibili anomalie da verificare, non errori certi.

Le mappe sono file HTML interattivi, salvati nel percorso specificato con `-o` (predefiniti: `mappa_percorsi.html` e `mappa_pm25.html` nella cartella corrente). La mappa JSON consente di selezionare percorso e variabile nel browser. La mappa PM2.5 mostra il tracciato GPX colorato in base ai valori interpolati dal CSV.

## Crediti

Progetto realizzato in collaborazione con l'[Istituto di Tecnologie e Intelligenza Ambientale (ITIAm)](https://www.cnr.it/it/istituto/046/istituto-di-tecnologie-e-intelligenza-ambientale-itiam).
