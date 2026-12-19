"""Edytor wzorów dla ucznia (MathLive). Każdy wiersz to osobny wzór w LaTeX-u."""

import streamlit as st

# MathLive jest pobierany z CDN przez przeglądarkę ucznia, więc urządzenie musi mieć internet
_ADRES = "https://cdn.jsdelivr.net/npm/mathlive@0.105"

_CSS = """
.ew math-field { display: block; width: 100%; font-size: 1.3rem; margin-bottom: 0.4rem;
  padding: 0.3rem; border: 1px solid #999; border-radius: 0.5rem; background: white; color: black; }
.ew button { padding: 0.25rem 0.8rem; border: 1px solid #999; border-radius: 0.5rem;
  background: transparent; color: inherit; cursor: pointer; }
.ew p { margin: 0 0 0.4rem; font-size: 0.875rem; }
body { --keyboard-zindex: 1000100; }
"""

_JS = """
export default async function ({ parentElement, setStateValue }) {
  const korzen = parentElement.querySelector(".ew");
  if (korzen.dataset.gotowe) return;
  korzen.dataset.gotowe = "1";
  const opis = document.createElement("p");
  opis.textContent = "Wzory i obliczenia (klawiatura z symbolami: ikona po prawej; Enter dodaje wiersz)";
  korzen.append(opis);
  try {
    const { MathfieldElement } = await import("ADRES/+esm");
    MathfieldElement.fontsDirectory = "ADRES/fonts";
    MathfieldElement.soundsDirectory = null;

    const wiersze = document.createElement("div");
    const wyslij = () => setStateValue("wzory",
      [...wiersze.querySelectorAll("math-field")].map((p) => p.value).filter((v) => v.trim()));
    // nowe pole przyjmuje fokus dopiero po zamontowaniu w stronie
    const ustawFokus = (pole) => setTimeout(() => pole.focus(), 50);
    const dodaj = () => {
      const pole = new MathfieldElement();
      pole.addEventListener("input", wyslij);
      pole.addEventListener("keydown", (e) => {
        if (e.key === "Enter") { e.preventDefault(); ustawFokus(dodaj()); }
      });
      wiersze.append(pole);
      return pole;
    };
    const przycisk = document.createElement("button");
    przycisk.type = "button";
    przycisk.textContent = "+ nowy wiersz";
    przycisk.onclick = () => ustawFokus(dodaj());
    korzen.append(wiersze, przycisk);
    dodaj();
  } catch (blad) {
    opis.textContent = "Nie udało się wczytać edytora wzorów. Wpisz odpowiedź w polu tekstowym.";
  }
}
""".replace("ADRES", _ADRES)

_komponent = st.components.v2.component(
    "edytor_wzorow", html='<div class="ew"></div>', css=_CSS, js=_JS, isolate_styles=False
)


def edytor_wzorow(klucz: str) -> list[str]:
    wynik = _komponent(key=klucz, default={"wzory": []}, on_wzory_change=lambda: None)
    return [str(w) for w in (wynik.wzory or [])]


def polacz(tekst: str, wzory: list[str]) -> str:
    """Odpowiedź do zapisu: tekst, a pod nim każdy wzór w osobnym wierszu między $."""
    czesci = [tekst.strip()] + [f"${w.replace('$', '')}$" for w in wzory]
    return "\n".join(c for c in czesci if c)


def pokaz_odpowiedz(odpowiedz: str) -> None:
    """Wzory rysuje jako matematykę, resztę jako zwykły tekst (bez interpretowania Markdown)."""
    for wiersz in odpowiedz.split("\n"):
        if len(wiersz) > 2 and wiersz.startswith("$") and wiersz.endswith("$"):
            st.latex(wiersz[1:-1])
        elif wiersz:
            st.text(wiersz)
