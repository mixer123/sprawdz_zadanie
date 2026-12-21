"""Baza SQLite: sprawdziany, podejścia uczniów i odpowiedzi. Dane leżą w folderze dane/."""

import json
import os
import secrets
import shutil
import sqlite3
import time
from contextlib import closing
from datetime import datetime
from pathlib import Path

KATALOG = Path(os.environ.get("ODPYTYWANIE_DANE") or Path(__file__).parent / "dane")

SCHEMAT = """
CREATE TABLE IF NOT EXISTS klasy (nazwa TEXT PRIMARY KEY);
CREATE TABLE IF NOT EXISTS quizy (
    kod TEXT PRIMARY KEY, tytul TEXT, opis TEXT, liczba INTEGER, poziom TEXT,
    osobne INTEGER, pokaz INTEGER, zadania TEXT, aktywny INTEGER DEFAULT 1, utworzono TEXT, czas REAL);
CREATE TABLE IF NOT EXISTS podejscia (
    token TEXT PRIMARY KEY, kod TEXT, uczen TEXT, klasa TEXT, klucz TEXT, zadania TEXT,
    start TEXT, koniec TEXT, wyslano INTEGER DEFAULT 0, UNIQUE (kod, klucz));
CREATE TABLE IF NOT EXISTS odpowiedzi (
    token TEXT, nr INTEGER, tekst TEXT, zdjec INTEGER, procent INTEGER, komentarz TEXT,
    weryfikacja INTEGER, czas TEXT, PRIMARY KEY (token, nr));
CREATE TABLE IF NOT EXISTS czekanie (token TEXT, nr INTEGER, start REAL, PRIMARY KEY (token, nr));
CREATE TABLE IF NOT EXISTS pokazane (token TEXT, nr INTEGER, start REAL, PRIMARY KEY (token, nr));
"""


def _sql(zapytanie: str, parametry: tuple = ()) -> list[dict]:
    KATALOG.mkdir(exist_ok=True)
    with closing(sqlite3.connect(KATALOG / "odpytywanie.db", timeout=30)) as baza:
        baza.row_factory = sqlite3.Row
        with baza:
            return [dict(w) for w in baza.execute(zapytanie, parametry).fetchall()]


def przygotuj() -> None:
    KATALOG.mkdir(exist_ok=True)
    with closing(sqlite3.connect(KATALOG / "odpytywanie.db")) as baza:
        baza.executescript(SCHEMAT)


def teraz() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M")


def _klucz_ucznia(uczen: str, klasa: str) -> str:
    return " ".join(uczen.split()).casefold() + "|" + "".join(klasa.split()).casefold()


# --- klasy ---

def klasy() -> list[str]:
    nazwy = [w["nazwa"] for w in _sql("SELECT nazwa FROM klasy")]
    # "2a" przed "10a": najpierw według numeru, potem litery
    return sorted(nazwy, key=lambda n: (len(n) - len(n.lstrip("0123456789")), n.casefold()))


def ustaw_klasy(nazwy: list[str]) -> None:
    """Zastępuje całą listę. Zapisane już wyniki zachowują swoją klasę."""
    czyste = {"".join(n.split()) for n in nazwy} - {""}
    _sql("DELETE FROM klasy")
    for nazwa in czyste:
        _sql("INSERT INTO klasy VALUES (?)", (nazwa,))


# --- sprawdziany ---

def dodaj_quiz(tytul: str, opis: str, liczba: int, poziom: str, osobne: bool, pokaz: bool,
               zadania: list[dict], pliki: list[tuple[str, bytes]], czas: float = 0) -> str:
    alfabet = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"  # bez mylących 0/O i 1/I
    kod = "".join(secrets.choice(alfabet) for _ in range(6))
    _sql("INSERT INTO quizy VALUES (?,?,?,?,?,?,?,?,1,?,?)",
         (kod, tytul, opis, liczba, poziom, int(osobne), int(pokaz), json.dumps(zadania), teraz(), czas))
    for nr, (nazwa, dane) in enumerate(pliki):
        folder = KATALOG / "materialy" / kod
        folder.mkdir(parents=True, exist_ok=True)
        (folder / f"{nr:02d}{Path(nazwa).suffix.lower()}").write_bytes(dane)
    return kod


def material(kod: str) -> list[tuple[str, bytes]]:
    folder = KATALOG / "materialy" / kod
    return [(p.name, p.read_bytes()) for p in sorted(folder.glob("*"))]


def quiz(kod: str) -> dict | None:
    wiersze = _sql("SELECT * FROM quizy WHERE kod=?", (kod.strip().upper(),))
    if not wiersze:
        return None
    return wiersze[0] | {"zadania": json.loads(wiersze[0]["zadania"])}


def quizy() -> list[dict]:
    return _sql("SELECT kod, tytul, aktywny, osobne, utworzono FROM quizy ORDER BY rowid DESC")


def ustaw_aktywny(kod: str, aktywny: bool) -> None:
    _sql("UPDATE quizy SET aktywny=? WHERE kod=?", (int(aktywny), kod))


def usun_quiz(kod: str) -> None:
    """Trwale usuwa sprawdzian razem z podejściami, odpowiedziami, zdjęciami i materiałami."""
    for w in _sql("SELECT token FROM podejscia WHERE kod=?", (kod,)):
        usun_podejscie(w["token"])
    _sql("DELETE FROM quizy WHERE kod=?", (kod,))
    shutil.rmtree(KATALOG / "materialy" / kod, ignore_errors=True)


# --- podejścia uczniów ---

def czy_podchodzil(kod: str, uczen: str, klasa: str) -> bool:
    return bool(_sql("SELECT 1 FROM podejscia WHERE kod=? AND klucz=?",
                     (kod, _klucz_ucznia(uczen, klasa))))


def nowe_podejscie(kod: str, uczen: str, klasa: str, zadania: list[dict]) -> str | None:
    """Zwraca token podejścia albo None, gdy ten uczeń już zaczął ten sprawdzian."""
    # same cyfry i litery a-f: edytor wzorów odrzuca nazwy zawierające "__"
    token = secrets.token_hex(16)
    try:
        _sql("INSERT INTO podejscia (token, kod, uczen, klasa, klucz, zadania, start) "
             "VALUES (?,?,?,?,?,?,?)",
             (token, kod, " ".join(uczen.split()), "".join(klasa.split()),
              _klucz_ucznia(uczen, klasa), json.dumps(zadania), teraz()))
    except sqlite3.IntegrityError:
        return None
    return token


def podejscie(token: str) -> dict | None:
    wiersze = _sql("SELECT * FROM podejscia WHERE token=?", (token,))
    if not wiersze:
        return None
    return wiersze[0] | {"zadania": json.loads(wiersze[0]["zadania"])}


def podejscia(kod: str) -> list[dict]:
    tokeny = _sql("SELECT token FROM podejscia WHERE kod=? ORDER BY klasa, uczen", (kod,))
    return [podejscie(w["token"]) for w in tokeny]


def usun_podejscie(token: str) -> None:
    _sql("DELETE FROM odpowiedzi WHERE token=?", (token,))
    _sql("DELETE FROM pokazane WHERE token=?", (token,))
    _sql("DELETE FROM czekanie WHERE token=?", (token,))
    _sql("DELETE FROM podejscia WHERE token=?", (token,))
    shutil.rmtree(KATALOG / "zdjecia" / token, ignore_errors=True)


# --- czas na zadanie ---

def rozpocznij_zadanie(token: str, nr: int) -> None:
    """Uruchamia zegar zadania. Kolejne wywołania (np. po odświeżeniu) go nie zerują."""
    _sql("INSERT OR IGNORE INTO pokazane VALUES (?,?,?)", (token, nr, time.time()))


def uplynelo(token: str, nr: int) -> float | None:
    """Sekundy od pokazania zadania albo None, gdy uczeń go jeszcze nie widział."""
    wiersze = _sql("SELECT start FROM pokazane WHERE token=? AND nr=?", (token, nr))
    return time.time() - wiersze[0]["start"] if wiersze else None


def rozpocznij_czekanie(token: str, nr: int, start: float | None = None) -> float:
    """Zapamiętuje, od kiedy uczeń widzi przycisk "Pokaż zadanie", i zwraca ten moment."""
    _sql("INSERT OR IGNORE INTO czekanie VALUES (?,?,?)", (token, nr, start or time.time()))
    return _sql("SELECT start FROM czekanie WHERE token=? AND nr=?", (token, nr))[0]["start"]


# --- odpowiedzi ---

def zapisz_odpowiedz(token: str, nr: int, tekst: str, zdjecia: list[bytes], procent: int,
                     komentarz: str, weryfikacja: bool) -> None:
    """Pierwsza zapisana odpowiedź wygrywa, drugi raz tego samego zadania nie można oddać."""
    if _sql("SELECT 1 FROM odpowiedzi WHERE token=? AND nr=?", (token, nr)):
        return
    _sql("INSERT OR IGNORE INTO odpowiedzi VALUES (?,?,?,?,?,?,?,?)",
         (token, nr, tekst, len(zdjecia), procent, komentarz, int(weryfikacja), teraz()))
    if zdjecia:
        folder = KATALOG / "zdjecia" / token
        folder.mkdir(parents=True, exist_ok=True)
        for i, jpeg in enumerate(zdjecia):
            (folder / f"{nr}_{i}.jpg").write_bytes(jpeg)
    if len(odpowiedzi(token)) >= len(podejscie(token)["zadania"]):
        _sql("UPDATE podejscia SET koniec=? WHERE token=? AND koniec IS NULL", (teraz(), token))


def odpowiedzi(token: str) -> dict[int, dict]:
    return {w["nr"]: w for w in _sql("SELECT * FROM odpowiedzi WHERE token=?", (token,))}


def zdjecia_odpowiedzi(token: str, nr: int) -> list[bytes]:
    return [p.read_bytes() for p in sorted((KATALOG / "zdjecia" / token).glob(f"{nr}_*.jpg"))]


def popraw_ocene(token: str, nr: int, procent: int) -> None:
    """Poprawka nauczyciela; wynik trzeba potem wysłać do arkusza jeszcze raz."""
    _sql("UPDATE odpowiedzi SET procent=?, weryfikacja=0 WHERE token=? AND nr=?", (procent, token, nr))
    _sql("UPDATE podejscia SET wyslano=0 WHERE token=?", (token,))


def ustaw_wyslano(token: str) -> None:
    _sql("UPDATE podejscia SET wyslano=1 WHERE token=?", (token,))


def wynik(token: str) -> float:
    """Średnia ważona punktami; zadania bez odpowiedzi liczą się jako 0%."""
    zadania = podejscie(token)["zadania"]
    oceny = odpowiedzi(token)
    suma = sum(z["punkty"] for z in zadania)
    return sum(oceny.get(nr, {}).get("procent", 0) * z["punkty"]
               for nr, z in enumerate(zadania)) / suma


def punkty(token: str) -> tuple[float, float]:
    """(zdobyte, możliwe)."""
    zadania = podejscie(token)["zadania"]
    maks = sum(z["punkty"] for z in zadania)
    return round(wynik(token) * maks / 100, 2), maks
