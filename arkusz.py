"""Zapis wyników do Arkusza Google (przez konto usługi)."""

import threading

import baza
from quiz_ai import ocena_szkolna

NAGLOWKI = {
    "Wyniki": ["ID", "Data", "Kod", "Sprawdzian", "Uczeń", "Klasa", "Punkty", "Maks. punktów", "Wynik [%]", "Ocena",
               "Do weryfikacji"],
    "Odpowiedzi": ["ID", "Uczeń", "Klasa", "Kod", "Nr", "Zadanie", "Odpowiedź", "Zdjęć",
                   "Ocena [%]", "Komentarz", "Do weryfikacji"],
}
_blokada = threading.Lock()  # kilku uczniów może kończyć jednocześnie


def wiersze(token: str) -> dict[str, list[list]]:
    """Wiersze arkusza dla jednego podejścia."""
    p = baza.podejscie(token)
    q = baza.quiz(p["kod"])
    oceny = baza.odpowiedzi(token)
    procent = baza.wynik(token)
    ocena, nazwa = ocena_szkolna(procent)
    zdobyte, maks = baza.punkty(token)
    weryfikacja = any(o["weryfikacja"] for o in oceny.values())
    return {
        "Wyniki": [[token, p["koniec"] or p["start"], p["kod"], q["tytul"], p["uczen"], p["klasa"],
                    zdobyte, maks, round(procent, 1), f"{ocena} ({nazwa})", "TAK" if weryfikacja else ""]],
        "Odpowiedzi": [
            [f"{token}:{nr}", p["uczen"], p["klasa"], p["kod"], nr + 1, p["zadania"][nr]["tresc"],
             o["tekst"], o["zdjec"], o["procent"], o["komentarz"], "TAK" if o["weryfikacja"] else ""]
            for nr, o in sorted(oceny.items())
        ],
    }


def _zakladka(dokument, nazwa: str):
    import gspread

    try:
        return dokument.worksheet(nazwa)
    except gspread.WorksheetNotFound:
        karta = dokument.add_worksheet(nazwa, rows=1000, cols=len(NAGLOWKI[nazwa]))
        karta.append_row(NAGLOWKI[nazwa])
        return karta


def wyslij(token: str, plik_konta: str, id_arkusza: str) -> None:
    """Dopisuje lub aktualizuje wiersze podejścia. Przy błędzie rzuca wyjątek."""
    import gspread

    with _blokada:
        dokument = gspread.service_account(filename=plik_konta).open_by_key(id_arkusza)
        for nazwa, nowe in wiersze(token).items():
            karta = _zakladka(dokument, nazwa)
            numery = {ident: nr for nr, ident in enumerate(karta.col_values(1), 1)}
            dopisz = []
            for wiersz in nowe:
                if wiersz[0] in numery:
                    # RAW: tekst ucznia zaczynający się od "=" nie stanie się formułą
                    karta.update([wiersz], f"A{numery[wiersz[0]]}", value_input_option="RAW")
                else:
                    dopisz.append(wiersz)
            if dopisz:
                karta.append_rows(dopisz, value_input_option="RAW")
    baza.ustaw_wyslano(token)
