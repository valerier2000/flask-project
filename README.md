# Panel Wynagrodzeń (GUS BDL + Flask)

Projekt studencki: analiza rzeczywistych danych statystycznych z **GUS Bank Danych Lokalnych (BDL)** oraz prezentacja wyników w aplikacji webowej.

## Funkcje
- pobieranie danych z publicznego API GUS BDL (JSON)
- zapis danych w SQLite: `instance/app.sqlite`
- logowanie użytkowników (Flask-Login) – raport dostępny tylko po zalogowaniu
- analiza danych (Pandas + NumPy): wzrost %, CAGR, dynamika r/r, statystyki województw
- wykresy (Matplotlib) generowane **na żądanie** w formacie **SVG** (`/chart/<nazwa>.svg`)

**Zmienna BDL używana w projekcie:**
- `64428` – „Przeciętne miesięczne wynagrodzenia brutto (ogółem)”

---

## Wymagania
- Python 3.12
- pip

---

## Instalacja
```bash
python -m venv .venv
# Windows: .venv\Scripts\activate
# macOS/Linux:
source .venv/bin/activate

pip install -r requirements.txt
```

---

## Konfiguracja (.env)
Utwórz plik `.env` w katalogu głównym projektu i ustaw:

- `FLASK_SECRET_KEY` – klucz sesji Flask (wymagane w produkcji)
- `BDL_CLIENT_ID` – opcjonalnie (zalecane), ClientId do API BDL wysyłany jako nagłówek `X-ClientId`

Przykład:
```env
FLASK_SECRET_KEY=twoj-super-klucz
BDL_CLIENT_ID=twoj-client-id-z-bdl
```

> Uwaga: API BDL ma ograniczenia (np. `page-size` max 100). Jeśli pojawi się 412/Precondition Failed, zwykle oznacza to błędne parametry zapytania lub problem z nagłówkiem/limitami.

---

## Uruchomienie aplikacji

### Opcja A (najprostsza – aplikacja sama tworzy tabele)
```bash
python app.py
```

Wejdź w przeglądarce:
- http://127.0.0.1:5000

Następnie:
1) Zarejestruj konto  
2) Zaloguj się  
3) Wejdź w raport i kliknij **„Odśwież dane”**

### Opcja B (jawna inicjalizacja bazy – opcjonalnie)
Jeśli chcesz utworzyć DB ręcznie przed uruchomieniem aplikacji:
```bash
python scripts/init_db.py
python app.py
```

---

## Aktualizacja danych
Dane pobierasz przyciskiem w aplikacji (**„Odśwież dane”**).

Technicznie endpoint uruchamia `refresh_all()`:
- pobiera dane z BDL (Polska + województwa dla najnowszego roku)
- zapisuje do SQLite
- zwraca `latest_year`

---

## Wykresy (SVG, na żądanie)
Wykresy **nie są zapisywane na dysk**. Są generowane dynamicznie:

- `/chart/pl_trend.svg`
- `/chart/pl_yoy.svg`
- `/chart/pl_index.svg`
- `/chart/pl_ma3.svg`
- `/chart/voiv_bar.svg`
- `/chart/voiv_hist.svg`
- `/chart/voiv_top10.svg`

Dzięki temu wykresy są zawsze spójne z danymi w DB.

---

## Struktura projektu (najważniejsze pliki)
- `app.py` – routing Flask, logowanie, endpointy `/report`, `/refresh-data`, `/chart/...`
- `bdl_data.py` – klient BDL + pobieranie danych + zapis do DB + analityka (Pandas/NumPy) + wykresy SVG
- `services.py` – warstwa serwisów (repozytorium DB, logika raportu, serwis wykresów)
- `templates/` – `base.html`, `login.html`, `register.html`, `report.html`
- `static/styles.css` – style UI
- `instance/app.sqlite` – baza danych SQLite (tworzona automatycznie)

---

## Jak otworzyć bazę SQLite (app.sqlite)
Opcje:
- DB Browser for SQLite
- VS Code: rozszerzenie „SQLite” / „SQLite Viewer”
- terminal:
```bash
sqlite3 instance/app.sqlite
.tables
SELECT * FROM wages_pl LIMIT 5;
```

---

## Źródła
- GUS Bank Danych Lokalnych (BDL): https://bdl.stat.gov.pl/
- API BDL: https://bdl.stat.gov.pl/api/v1/
# flask-project
# flask-project
