"""Aplikacja odpytująca ucznia. Uruchomienie: ./uruchom.sh"""

import csv
import hashlib
import hmac
import io
import logging
import os
import time

import streamlit as st

import arkusz
import baza
from edytor import edytor_wzorow, pokaz_odpowiedz, polacz
from ocenianie import BladSprawdzania, przygotuj_zdjecie
from rysunek import pokaz_rysunek
from quiz_ai import generuj_zadania, ocen_odpowiedz, ocena_szkolna

MAKS_ZDJEC = 4
ZAPAS_SEKUND = 10  # na wysłanie zdjęcia po upływie czasu
SEKUND_NA_OTWARCIE = 60  # na kliknięcie "Pokaż zadanie"


def ustawienie(nazwa: str) -> str:
    try:
        return str(st.secrets[nazwa])
    except (KeyError, FileNotFoundError):
        return os.environ.get(nazwa, "")


def wyslij_do_arkusza(token: str) -> str:
    """Zwraca "" po udanym zapisie albo opis problemu. Dane i tak zostają w bazie."""
    plik, ident = ustawienie("GOOGLE_PLIK_KONTA"), ustawienie("GOOGLE_ID_ARKUSZA")
    if not (plik and ident):
        return "Arkusz Google nie jest skonfigurowany."
    try:
        arkusz.wyslij(token, os.path.expanduser(plik), ident)
    except Exception as e:  # brak sieci, złe uprawnienia, limit Google - nie przerywamy pracy
        logging.exception("Błąd zapisu do arkusza")
        return f"{type(e).__name__}: {e}"
    return ""


# ---------------------------------------------------------------- uczeń

def formularz_startu():
    st.subheader("Rozpocznij odpytywanie")
    klasy = baza.klasy()
    if not klasy:
        st.info("Nauczyciel nie dodał jeszcze listy klas.")
        return
    with st.form("start"):
        kod = st.text_input("Kod od nauczyciela", max_chars=6)
        uczen = st.text_input("Imię i nazwisko", max_chars=60)
        klasa = st.selectbox("Klasa", klasy, index=None, placeholder="Wybierz klasę")
        if not st.form_submit_button("Zaczynam", type="primary"):
            return
    q = baza.quiz(kod)
    if not q or not q["aktywny"]:
        st.error("Nie ma takiego otwartego sprawdzianu. Sprawdź kod.")
    elif len(uczen.split()) < 2 or not klasa:
        st.error("Podaj imię i nazwisko oraz wybierz klasę.")
    elif baza.czy_podchodzil(q["kod"], uczen, klasa):
        st.error("Ta osoba już zaczęła ten sprawdzian. Wróć do swojej karty w przeglądarce "
                 "albo poproś nauczyciela o zresetowanie podejścia.")
    else:
        try:
            zadania = q["zadania"]
            if q["osobne"]:
                with st.spinner("Układam Twoje zadania, to może potrwać minutę..."):
                    # imię i nazwisko ucznia nie są wysyłane do modelu
                    zadania = generuj_zadania(q["opis"], q["liczba"], q["poziom"],
                                              baza.material(q["kod"]),
                                              ustawienie("ANTHROPIC_API_KEY"))
        except BladSprawdzania as e:
            st.error(str(e))
            return
        # w trybie osobnym czas zadań bierze się z ustawień sprawdzianu
        zadania = [{"czas": q["czas"]} | z for z in zadania]
        token = baza.nowe_podejscie(q["kod"], uczen, klasa, zadania)
        if token:
            st.query_params["t"] = token  # odświeżenie strony nie gubi postępu
            st.rerun()
        st.error("Ta osoba już zaczęła ten sprawdzian.")


def werdykt(procent: int) -> str:
    if procent >= 75:
        return "✅ Dobrze"
    return "🟡 Częściowo dobrze" if procent >= 30 else "❌ Źle"


@st.fragment(run_every=1)
def zegar(token: str, nr: int, limit: float):
    uplynelo = baza.uplynelo(token, nr)
    if uplynelo > limit + ZAPAS_SEKUND:
        st.rerun()  # cała strona: zamknie zadanie
    zostalo = max(0, int(limit - uplynelo))
    tekst = f"⏱️ Pozostały czas: **{zostalo // 60}:{zostalo % 60:02d}**"
    if zostalo > 30:
        st.info(tekst)
    else:
        st.error(tekst + " - wyślij odpowiedź teraz!")


@st.fragment(run_every=1)
def zegar_otwarcia(od: float):
    zostalo = SEKUND_NA_OTWARCIE - (time.time() - od)
    if zostalo < -2:  # zapas na kliknięcie w ostatniej sekundzie
        st.rerun()
    st.warning(f"Kliknij „Pokaż zadanie” w ciągu **{max(0, int(zostalo))} s**, "
               "inaczej zadanie przepadnie (0%).")


def odpytywanie(p: dict):
    q = baza.quiz(p["kod"])
    token = p["token"]
    zadania = p["zadania"]
    oceny = baza.odpowiedzi(token)
    nr = next((i for i in range(len(zadania)) if i not in oceny), None)
    st.subheader(q["tytul"])
    st.caption(f"{p['uczen']}, klasa {p['klasa']}. Nie zamykaj tej karty.")
    if nr is None:
        podsumowanie(p, q, oceny)
        return
    st.progress(len(oceny) / len(zadania), text=f"Odpowiedzi: {len(oceny)} z {len(zadania)}")
    if komunikat := st.session_state.pop("komunikat", None):
        st.info(komunikat)
    if not q["aktywny"]:
        st.warning("Nauczyciel zamknął ten sprawdzian.")
        return

    limit = zadania[nr]["czas"] * 60
    if baza.uplynelo(token, nr) is None:
        od = baza.rozpocznij_czekanie(token, nr)
        if time.time() - od > SEKUND_NA_OTWARCIE + 2:
            baza.zapisz_odpowiedz(token, nr, "", [], 0, "Zadanie nieotwarte w ciągu 1 minuty.", False)
            if nr + 1 < len(zadania):
                # zegar następnego rusza od końca poprzedniego, więc zamknięcie karty go nie wstrzymuje
                baza.rozpocznij_czekanie(token, nr + 1, od + SEKUND_NA_OTWARCIE)
            else:
                wyslij_do_arkusza(token)
            st.session_state.komunikat = f"Zadanie {nr + 1} przepadło: nie zostało otwarte na czas."
            st.rerun()
        czas = f"Czas: {zadania[nr]['czas']:g} min." if limit else "Bez limitu czasu."
        st.markdown(f"**Zadanie {nr + 1} z {len(zadania)}.** {czas}")
        if limit:
            st.caption("Po upływie czasu zadanie zamyka się z wynikiem 0%, "
                       "więc wyślij odpowiedź przed końcem.")
        zegar_otwarcia(od)
        if st.button("Pokaż zadanie", type="primary"):
            baza.rozpocznij_zadanie(token, nr)
            st.rerun()
        return

    miejsce_na_zegar = st.empty()
    st.markdown(f"### Zadanie {nr + 1}")
    st.markdown(zadania[nr]["tresc"])
    pokaz_rysunek(zadania[nr])
    st.caption(f"Punkty: {zadania[nr]['punkty']:g}")
    with st.form(f"odpowiedz_{nr}"):
        tekst = st.text_area("Twoja odpowiedź słowami", max_chars=5000, height=100)
        wzory = edytor_wzorow(f"wzory_{token}_{nr}")
        pliki = st.file_uploader("...lub zdjęcie rozwiązania z zeszytu",
                                 type=["jpg", "jpeg", "png", "webp", "heic"],
                                 accept_multiple_files=True)
        lewa, prawa = st.columns(2)
        wyslane = lewa.form_submit_button("Wyślij odpowiedź", type="primary")
        nie_wiem = prawa.form_submit_button("Nie wiem (0%)")

    tekst = polacz(tekst, wzory)
    po_czasie = bool(limit) and baza.uplynelo(token, nr) > limit + ZAPAS_SEKUND
    komunikat = "Odpowiedź zapisana."
    if po_czasie:
        baza.zapisz_odpowiedz(token, nr, tekst, [], 0, "Czas minął przed wysłaniem odpowiedzi.",
                              bool(tekst.strip() or pliki))
        komunikat = f"Czas na zadanie {nr + 1} minął."
    elif nie_wiem:
        baza.zapisz_odpowiedz(token, nr, "(nie wiem)", [], 0, "Zadanie pominięte.", False)
    else:
        blad = ""
        if wyslane and not tekst.strip() and not pliki:
            blad = "Wpisz odpowiedź, wzór albo dodaj zdjęcie."
        elif wyslane and len(pliki) > MAKS_ZDJEC:
            blad = f"Dodaj najwyżej {MAKS_ZDJEC} zdjęcia."
        elif wyslane:
            try:
                zdjecia = [przygotuj_zdjecie(plik.getvalue()) for plik in pliki]
                # podczas sprawdzania zegar nie jest rysowany, więc nie przerwie zapytania
                with st.spinner("Sprawdzam odpowiedź..."):
                    o = ocen_odpowiedz(zadania[nr], tekst, zdjecia, bool(q["pokaz"]),
                                       ustawienie("ANTHROPIC_API_KEY"))
            except BladSprawdzania as e:
                blad = str(e)
        if blad or not wyslane:
            if blad:
                st.error(blad)
            if limit:
                with miejsce_na_zegar:
                    zegar(token, nr, limit)
            return
        baza.zapisz_odpowiedz(token, nr, tekst, zdjecia, o.procent, o.komentarz, o.do_weryfikacji)

    st.session_state.komunikat = komunikat
    if len(baza.odpowiedzi(token)) == len(zadania):
        wyslij_do_arkusza(token)
    st.rerun()


def podsumowanie(p: dict, q: dict, oceny: dict):
    procent = baza.wynik(p["token"])
    zdobyte, maks = baza.punkty(p["token"])
    ocena, nazwa = ocena_szkolna(procent)
    st.success("To wszystko. Twoje odpowiedzi są zapisane.")
    a, b, c = st.columns(3)
    a.metric("Punkty", f"{zdobyte:g} / {maks:g}")
    b.metric("Wynik", f"{procent:.0f}%")
    c.metric(f"Ocena: {nazwa}", ocena)
    st.caption("Ocenę zaproponowała sztuczna inteligencja. Ostateczną wystawia nauczyciel.")
    for nr, zadanie in enumerate(p["zadania"]):
        o = oceny[nr]
        pkt = round(o["procent"] * zadanie["punkty"] / 100, 2)
        with st.container(border=True):
            st.markdown(f"**Zadanie {nr + 1}: {werdykt(o['procent'])}** "
                        f"({pkt:g} / {zadanie['punkty']:g} pkt)")
            st.markdown(zadanie["tresc"])
            pokaz_rysunek(zadanie)
            st.markdown(f"**Komentarz:** {o['komentarz']}")
            if q["pokaz"]:
                with st.expander("Poprawne rozwiązanie"):
                    st.markdown(zadanie["odpowiedz_wzorcowa"])


# ---------------------------------------------------------------- nauczyciel

def nowy_sprawdzian():
    tytul = st.text_input("Tytuł", placeholder="Funkcja kwadratowa - klasa 2")
    opis = st.text_area("Materiał i wymagania", height=150,
                        placeholder="Np. postać kanoniczna i iloczynowa, miejsca zerowe. "
                                    "Bez zadań z parametrem.")
    pliki = st.file_uploader("Pliki z materiałem (opcjonalnie): PDF lub zdjęcia stron",
                             type=["pdf", "jpg", "jpeg", "png", "webp", "heic"],
                             accept_multiple_files=True)
    lewa, prawa = st.columns(2)
    liczba = lewa.number_input("Liczba zadań", 1, 15, 5)
    czas = prawa.number_input("Czas na jedno zadanie [min] (0 = bez limitu)", 0.0, 60.0, 3.0, 0.5)
    poziom = st.selectbox("Poziom", ["podstawowy", "rozszerzony"])
    osobne = st.radio("Zadania", ["Wspólne dla wszystkich (możesz je najpierw przejrzeć)",
                                  "Osobne dla każdego ucznia (bez przeglądu)"]).startswith("Osobne")
    pokaz = st.checkbox("Pokazuj uczniowi poprawne rozwiązanie po zakończeniu")
    rysunki = not osobne and st.checkbox("Dodaj rysunki do zadań z geometrii (przejrzyj je przed zapisaniem)")
    dane = [(p.name, p.getvalue()) for p in pliki]

    def zapisz(zadania):
        kod = baza.dodaj_quiz(tytul.strip(), opis.strip(), liczba, poziom, osobne, pokaz,
                              zadania, dane, czas)
        st.session_state.pop("szkic", None)
        st.success(f"Sprawdzian otwarty. Kod dla uczniów: **{kod}**")

    gotowe = bool(tytul.strip() and (opis.strip() or dane))
    if not gotowe:
        st.info("Podaj tytuł oraz opis materiału lub plik.")
    if osobne:
        if st.button("Utwórz sprawdzian", type="primary", disabled=not gotowe):
            zapisz([])
        return

    if st.button("Wygeneruj zadania", type="primary", disabled=not gotowe):
        try:
            with st.spinner("Układam zadania, to może potrwać kilka minut..."):
                szkic = generuj_zadania(opis, liczba, poziom, dane,
                                        ustawienie("ANTHROPIC_API_KEY"), rysunki)
            st.session_state.szkic = [z | {"czas": czas} for z in szkic]
            st.session_state.wersja = st.session_state.get("wersja", 0) + 1
        except BladSprawdzania as e:
            st.error(str(e))

    if "szkic" not in st.session_state:
        return
    st.markdown("**Przejrzyj i popraw zadania.** Możesz też dodawać i usuwać wiersze.")
    tabela = st.data_editor(
        st.session_state.szkic,
        num_rows="dynamic",
        key=f"szkic_{st.session_state.wersja}",
        column_config={
            "tresc": st.column_config.TextColumn("Treść", width="large", required=True),
            "odpowiedz_wzorcowa": st.column_config.TextColumn("Wzorzec", width="medium", required=True),
            "kryteria": st.column_config.TextColumn("Kryteria", default=""),
            "punkty": st.column_config.NumberColumn("Punkty", min_value=0.5, step=0.5,
                                                    default=1.0, required=True),
            "czas": st.column_config.NumberColumn("Czas [min]", min_value=0.0, step=0.5,
                                                  default=czas, required=True),
            "rysunek": None,  # kod SVG ukryty w tabeli, widać go w podglądzie
        },
    )
    zadania = [z | {"kryteria": z.get("kryteria") or "",
                    "czas": czas if z.get("czas") is None else z["czas"],
                    "rysunek": z.get("rysunek") or ""} for z in tabela
               if z.get("tresc") and z.get("odpowiedz_wzorcowa") and z.get("punkty")]
    z_rysunkami = any(z.get("rysunek") for z in zadania)
    with st.expander("Podgląd ze wzorami i rysunkami", expanded=z_rysunkami):
        for nr, z in enumerate(zadania, 1):
            st.markdown(f"**{nr}.** {z['tresc']}")
            if z.get("rysunek"):
                klucz = hashlib.md5(z["rysunek"].encode()).hexdigest()
                if st.checkbox("Usuń ten rysunek", key=f"usun_{nr}_{klucz}"):
                    zadania[nr - 1] = z | {"rysunek": ""}
                else:
                    pokaz_rysunek(z)
            st.caption("Wzorzec:")
            st.markdown(z["odpowiedz_wzorcowa"])
    if st.button("Zapisz i otwórz sprawdzian", disabled=not (gotowe and zadania)):
        zapisz(zadania)


def csv_wynikow(lista: list[dict]) -> bytes:
    bufor = io.StringIO()
    pisarz = csv.writer(bufor, delimiter=";")
    pisarz.writerow(arkusz.NAGLOWKI["Wyniki"])
    for p in lista:
        wiersz = arkusz.wiersze(p["token"])["Wyniki"][0]
        # apostrof chroni przed uruchomieniem formuły wpisanej jako nazwisko
        pisarz.writerow([f"'{w}" if isinstance(w, str) and w[:1] in "=+-@" else w for w in wiersz])
    return bufor.getvalue().encode("utf-8-sig")


def usuwanie_sprawdzianu(q: dict, lista: list[dict]):
    kod = q["kod"]
    with st.expander("🗑️ Usuń sprawdzian"):
        st.warning(f"Usuniesz na zawsze sprawdzian „{q['tytul']}” ({kod}) oraz podejścia uczniów: "
                   f"{len(lista)}, z odpowiedziami, ocenami i zdjęciami. Tego nie da się cofnąć. "
                   "Wiersze wysłane już do Arkusza Google zostaną.")
        trwa = sum(not p["koniec"] for p in lista)
        if trwa:
            st.caption(f"Niedokończone podejścia: {trwa}. Jeśli ktoś właśnie pisze, poczekaj.")
        pewne = st.checkbox("Tak, chcę trwale usunąć ten sprawdzian", key=f"usun_pewne_{kod}")
        if st.button("Usuń sprawdzian", type="primary", disabled=not pewne, key=f"usun_{kod}"):
            baza.usun_quiz(kod)
            st.session_state.usunieto = f"Usunięto sprawdzian „{q['tytul']}” ({kod})."
            st.rerun()


def wyniki():
    if "usunieto" in st.session_state:
        st.success(st.session_state.pop("usunieto"))
    wszystkie = baza.quizy()
    if not wszystkie:
        st.info("Nie ma jeszcze żadnych sprawdzianów.")
        return
    opisy = {q["kod"]: f"{q['tytul']} ({q['kod']}, {q['utworzono']})" for q in wszystkie}
    kod = st.selectbox("Sprawdzian", opisy, format_func=opisy.get)
    q = baza.quiz(kod)
    aktywny = st.toggle("Otwarty dla uczniów", value=bool(q["aktywny"]), key=f"aktywny_{kod}")
    if aktywny != bool(q["aktywny"]):
        baza.ustaw_aktywny(kod, aktywny)

    lista = baza.podejscia(kod)
    usuwanie_sprawdzianu(q, lista)
    if st.button("Odśwież"):
        st.rerun()
    if not lista:
        st.info("Nikt jeszcze nie zaczął.")
        return
    tabela = []
    for p in lista:
        oceny = baza.odpowiedzi(p["token"])
        procent = baza.wynik(p["token"])
        tabela.append({
            "Uczeń": p["uczen"], "Klasa": p["klasa"],
            "Postęp": f"{len(oceny)}/{len(p['zadania'])}",
            "Wynik [%]": round(procent, 1), "Ocena": ocena_szkolna(procent)[0],
            "⚠️": "⚠️" if any(o["weryfikacja"] for o in oceny.values()) else "",
            "W arkuszu": "tak" if p["wyslano"] else "nie",
        })
    st.dataframe(tabela, hide_index=True)

    lewa, prawa = st.columns(2)
    lewa.download_button("Pobierz CSV", csv_wynikow(lista), f"wyniki_{kod}.csv", "text/csv")
    if prawa.button("Wyślij do Arkusza Google"):
        bledy = [b for p in lista if not p["wyslano"] and (b := wyslij_do_arkusza(p["token"]))]
        if bledy:
            st.error(f"Nie wysłano {len(bledy)}. {bledy[0]}")
        else:
            st.success("Arkusz jest aktualny.")

    st.subheader("Odpowiedzi ucznia")
    po_tokenie = {p["token"]: p for p in lista}
    token = st.selectbox("Uczeń", po_tokenie,
                         format_func=lambda t: f"{po_tokenie[t]['uczen']} ({po_tokenie[t]['klasa']})")
    p = po_tokenie[token]
    for nr, o in sorted(baza.odpowiedzi(token).items()):
        znak = "⚠️ " if o["weryfikacja"] else ""
        with st.expander(f"{znak}Zadanie {nr + 1}: {o['procent']}%"):
            st.markdown(p["zadania"][nr]["tresc"])
            pokaz_rysunek(p["zadania"][nr])
            st.caption("Odpowiedź ucznia:")
            pokaz_odpowiedz(o["tekst"])
            for jpeg in baza.zdjecia_odpowiedzi(token, nr):
                st.image(jpeg)
            st.caption("Komentarz:")
            st.markdown(o["komentarz"])
            nowa = st.number_input("Twoja ocena [%]", 0, 100, o["procent"], key=f"p_{token}_{nr}")
            if st.button("Zatwierdź ocenę", key=f"z_{token}_{nr}"):
                baza.popraw_ocene(token, nr, nowa)
                if p["koniec"]:
                    wyslij_do_arkusza(token)
                st.rerun()

    pewne = st.checkbox("Chcę trwale usunąć to podejście wraz z odpowiedziami", key=f"u_{token}")
    if st.button("Zresetuj podejście", disabled=not pewne):
        baza.usun_podejscie(token)
        st.rerun()


def lista_klas():
    tekst = st.text_area("Klasy, każda w osobnym wierszu", value="\n".join(baza.klasy()),
                         height=200, placeholder="1a\n2b\n3tm")
    st.caption("Uczeń wybiera klasę z tej listy. Usunięcie klasy nie usuwa zapisanych wyników.")
    if st.button("Zapisz klasy"):
        baza.ustaw_klasy(tekst.splitlines())
        st.success(f"Zapisane klasy: {', '.join(baza.klasy()) or 'brak'}")


def nauczyciel():
    haslo = ustawienie("HASLO_NAUCZYCIELA")
    if not haslo:
        st.error("Ustaw HASLO_NAUCZYCIELA w pliku .streamlit/secrets.toml.")
        return
    if not st.session_state.get("zalogowany"):
        with st.form("logowanie"):
            podane = st.text_input("Hasło nauczyciela", type="password")
            if st.form_submit_button("Zaloguj"):
                if hmac.compare_digest(podane.encode(), haslo.encode()):
                    st.session_state.zalogowany = True
                    st.rerun()
                time.sleep(2)  # spowalnia zgadywanie
                st.error("Złe hasło.")
        return
    if st.button("Wyloguj"):
        st.session_state.zalogowany = False
        st.rerun()
    karta_nowy, karta_wyniki, karta_klasy = st.tabs(["Nowy sprawdzian", "Wyniki", "Klasy"])
    with karta_nowy:
        nowy_sprawdzian()
    with karta_wyniki:
        wyniki()
    with karta_klasy:
        lista_klas()


st.set_page_config(page_title="Odpytywanie", page_icon="🎓")
baza.przygotuj()
st.title("🎓 Odpytywanie")

biezace = baza.podejscie(st.query_params.get("t", ""))
if biezace:
    odpytywanie(biezace)  # uczeń w trakcie nie widzi panelu nauczyciela
elif st.query_params.get("panel") == "nauczyciel":
    nauczyciel()
else:
    formularz_startu()
    st.markdown('<a href="?panel=nauczyciel" target="_self">Panel nauczyciela</a>',
                unsafe_allow_html=True)
