# Sprawdzanie zadań ze zdjęć

Aplikacja Streamlit: wgrywasz zdjęcia pracy, Claude sprawdza każde zadanie, pisze komentarz
i ocenia je w procentach. Wynik końcowy to średnia ważona punktami.

## Uruchomienie

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/streamlit run app.py
```

## Klucz API

Klucz tworzy się na https://platform.claude.com (płatne według zużycia, osobno od claude.ai).
Można go wpisać w panelu aplikacji albo zapisać w `.streamlit/secrets.toml`:

```toml
ANTHROPIC_API_KEY = "twój-klucz"
```

## Prywatność

Zdjęcia są wysyłane do API Anthropic. Najlepiej zasłoń imię i nazwisko ucznia.

## Odpytywanie uczniów (`odpytywanie.py`)

Druga aplikacja w tym folderze: nauczyciel określa materiał (opis, PDF, zdjęcia), Claude układa
zadania, uczeń odpowiada tekstem lub zdjęciem, a wyniki trafiają do bazy i Arkusza Google.

Nauczyciel ustawia liczbę zadań i czas na zadanie (przy wspólnym zestawie także osobno dla
każdego). Na kliknięcie „Pokaż zadanie” uczeń ma 1 minutę, inaczej zadanie
dostaje 0% i pojawia się następne. Zegar liczy serwer; po czasie (plus 10 s zapasu) zadanie dostaje 0%. Komentarze,
werdykt przy każdym zadaniu i sumę punktów uczeń widzi dopiero po ostatnim zadaniu.

Przy wspólnym zestawie można włączyć rysunki do zadań z geometrii (SVG). Zawsze je przejrzyj:
model może źle podpisać wierzchołek albo nie zachować proporcji.

Uczeń ma edytor wzorów (MathLive, `edytor.py`). Jego przeglądarka pobiera go z cdn.jsdelivr.net,
więc telefon lub komputer ucznia potrzebuje internetu.

1. `.venv/bin/pip install -r requirements.txt`
2. Dopisz do `.streamlit/secrets.toml` (obok klucza API):

```toml
HASLO_NAUCZYCIELA = "wymyśl-długie-hasło"
GOOGLE_PLIK_KONTA = "~/sekrety/konto-uslugi.json"
GOOGLE_ID_ARKUSZA = "id-z-adresu-arkusza"
```

Przed pierwszą lekcją dodaj klasy w panelu nauczyciela (zakładka „Klasy”).

3. `./uruchom.sh` i podaj uczniom adres oraz kod sprawdzianu. Panel nauczyciela: link na stronie startowej.

### Arkusz Google

1. W https://console.cloud.google.com utwórz projekt i włącz **Google Sheets API**.
2. Utwórz konto usługi (IAM i administracja → Konta usługi), dodaj klucz JSON i zapisz plik poza repozytorium.
3. Utwórz arkusz i udostępnij go (jako edytor) adresowi e-mail konta usługi.
4. Wpisz ścieżkę pliku i ID arkusza (fragment adresu między `/d/` a `/edit`) do `secrets.toml`.

Bez tej konfiguracji wyniki są tylko w `dane/odpytywanie.db`; można je pobrać jako CSV
albo wysłać do arkusza później przyciskiem w panelu.

### Warto wiedzieć

- Komputer musi być włączony i nie może się uśpić; uczniowie muszą być w tej samej sieci.
  Niektóre sieci szkolne blokują połączenia między urządzeniami - sprawdź przed lekcją.
- Połączenie w sieci szkolnej nie jest szyfrowane (HTTP). Nie używaj tu hasła z innych serwisów.
- Uczeń sam wpisuje nazwisko, więc pilnuj, kto pod kim odpowiada.
- Odpowiedzi i zdjęcia są wysyłane do API Anthropic (imię i nazwisko z formularza - nie).
  Arkusz Google zawiera nazwiska i oceny, więc udostępniaj go tylko uprawnionym.
- Każde generowanie zadań i każda oceniona odpowiedź to płatne zapytanie do API.
- Pierwszą aplikację (`app.py`) uruchamiaj z `--server.address localhost`, inaczej inni w sieci
  też mogą z niej korzystać na Twój koszt.
