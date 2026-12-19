"""Interfejs Streamlit. Uruchomienie: streamlit run app.py"""

import os

import streamlit as st

from ocenianie import BladSprawdzania, przygotuj_zdjecie, raport, sprawdz_prace, wynik_koncowy


def klucz_z_konfiguracji() -> str:
    try:
        return st.secrets["ANTHROPIC_API_KEY"]
    except (KeyError, FileNotFoundError):
        return os.environ.get("ANTHROPIC_API_KEY", "")


st.set_page_config(page_title="Sprawdzanie zadań", page_icon="📝", layout="wide")
st.title("📝 Sprawdzanie zadań ze zdjęć")

with st.sidebar:
    st.header("Ustawienia")
    klucz = klucz_z_konfiguracji()
    if klucz:
        st.success("Klucz API wczytany")
    else:
        klucz = st.text_input("Klucz API Anthropic", type="password")
    wskazowki = st.text_area(
        "Wskazówki do oceniania (opcjonalnie)",
        placeholder="Np. treść zadań, klucz odpowiedzi,\nzad. 1 – 2 pkt, zad. 2 – 5 pkt",
        height=200,
    )

pliki = st.file_uploader(
    "Dodaj zdjęcia pracy (kolejne strony)",
    type=["jpg", "jpeg", "png", "webp", "heic"],
    accept_multiple_files=True,
)

zdjecia = []
if pliki:
    try:
        zdjecia = [przygotuj_zdjecie(p.getvalue()) for p in pliki]
    except BladSprawdzania as e:
        st.error(str(e))
        st.stop()
    for kolumna, (nr, zdjecie) in zip(st.columns(4) * len(zdjecia), enumerate(zdjecia, 1)):
        kolumna.image(zdjecie, caption=f"Strona {nr}")

# zmiana zdjęć usuwa poprzednią ocenę, żeby nie przypisać jej do innej pracy
identyfikator = tuple(p.file_id for p in pliki)
if st.session_state.get("identyfikator") != identyfikator:
    st.session_state.identyfikator = identyfikator
    st.session_state.pop("wynik", None)

if st.button("Sprawdź zadania", type="primary", disabled=not zdjecia):
    st.session_state.pop("wynik", None)
    try:
        with st.spinner("Sprawdzam pracę, to może potrwać kilka minut..."):
            st.session_state.wynik = sprawdz_prace(zdjecia, wskazowki, klucz)
        st.session_state.proba = st.session_state.get("proba", 0) + 1
    except BladSprawdzania as e:
        st.error(str(e))

wynik = st.session_state.get("wynik")
if wynik:
    st.divider()
    miejsce_na_wynik = st.container()

    st.subheader("Punktacja")
    st.caption("Możesz poprawić procenty i punkty. Wynik końcowy przeliczy się sam.")
    tabela = st.data_editor(
        [
            {"Zadanie": z.numer, "Ocena [%]": z.procent, "Punkty": float(z.punkty_max)}
            for z in wynik.zadania
        ],
        column_config={
            "Ocena [%]": st.column_config.NumberColumn(min_value=0, max_value=100, step=1, required=True),
            "Punkty": st.column_config.NumberColumn(min_value=0.5, step=0.5, required=True),
        },
        disabled=["Zadanie"],
        hide_index=True,
        key=f"tabela_{st.session_state.proba}",
    )
    procenty = [w["Ocena [%]"] for w in tabela]
    punkty = [w["Punkty"] for w in tabela]

    koncowy = wynik_koncowy(procenty, punkty)
    with miejsce_na_wynik:
        st.metric("Wynik końcowy", f"{koncowy:.1f}%")
        st.progress(min(koncowy / 100, 1.0))
        if any(z.do_weryfikacji for z in wynik.zadania):
            st.warning("Niektóre zadania (⚠️) wymagają sprawdzenia przez nauczyciela.")

    st.subheader("Komentarze do zadań")
    for z, procent in zip(wynik.zadania, procenty):
        ikona = "⚠️" if z.do_weryfikacji else "✅" if procent >= 80 else "🟡" if procent >= 40 else "❌"
        with st.expander(f"{ikona} Zadanie {z.numer}: {procent:.0f}%", expanded=True):
            st.markdown(f"**Treść:** {z.tresc}")
            st.markdown(f"**Rozwiązanie ucznia:** {z.rozwiazanie_ucznia}")
            st.markdown(f"**Komentarz:** {z.komentarz}")
            st.markdown(f"**Poprawne rozwiązanie:** {z.poprawne_rozwiazanie}")

    st.subheader("Podsumowanie")
    st.markdown(wynik.podsumowanie)
    st.download_button("Pobierz raport", raport(wynik, procenty, punkty), "ocena.md", "text/markdown")
    st.caption("Ocena wygenerowana przez AI. Przed wystawieniem oceny sprawdź ją samodzielnie.")
