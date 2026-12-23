"""Rysunki do zadań (SVG od modelu): sprawdzenie i wyświetlanie."""

import re
import xml.etree.ElementTree as ET

import streamlit as st

_SVG = "http://www.w3.org/2000/svg"


def oczysc(svg: str) -> str:
    """Zwraca poprawny SVG na białym tle albo "", gdy to nie jest rysunek."""
    svg = re.sub(r"^```\w*|```$", "", (svg or "").strip()).strip()
    try:
        if "<!DOCTYPE" in svg or "<!ENTITY" in svg:
            return ""
        korzen = ET.fromstring(svg)
    except ET.ParseError:
        return ""
    if korzen.tag not in ("svg", f"{{{_SVG}}}svg") or len(korzen) == 0:
        return ""
    if korzen.tag == "svg":
        korzen.set("xmlns", _SVG)  # bez tego przeglądarka nie narysuje obrazka
    ramka = (korzen.get("viewBox") or "").replace(",", " ").split()
    if len(ramka) == 4:
        # białe tło, żeby czarne linie były widoczne także w ciemnym motywie
        x, y, szer, wys = ramka
        tlo = ET.Element("rect", x=x, y=y, width=szer, height=wys, fill="white")
        korzen.insert(0, tlo)
    ET.register_namespace("", _SVG)
    return ET.tostring(korzen, encoding="unicode")


def pokaz_rysunek(zadanie: dict) -> None:
    # st.image wstawia SVG jako obrazek, więc ewentualne skrypty w nim się nie uruchomią
    if zadanie.get("rysunek"):
        st.image(zadanie["rysunek"], width=420)
