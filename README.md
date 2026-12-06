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


## Crediti

Progetto realizzato in collaborazione con l'[Istituto di Tecnologie e Intelligenza Ambientale (ITIAm)](https://www.cnr.it/it/istituto/046/istituto-di-tecnologie-e-intelligenza-ambientale-itiam).
