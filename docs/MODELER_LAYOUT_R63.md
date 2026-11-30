# R63 — układ modelera

Właściciel prezentacji: `web/modeler-layout.js` i `web/modeler-layout.css`.
Reguły deklaruje `data/workspace_contracts.json::modeler_layout`.

## Dwa czytniki i jedna scena

- Po lewej: Niezbędnik artefaktu, czyli dotychczasowy inspektor wyboru.
- Po prawej: Projekt i pliki, z istniejącymi zakładkami Struktura projektu
  i Pliki. Współrzędne modelu i nawigacja źródłowa są częścią eksploratora.
- Pośrodku: istniejący CanvasScene i jego aktualna perspektywa. Usunięto
  stały napis MODEL LOKALNY, który nie był obserwacją stanu modelu.

Na dużym ekranie lewy czytnik ma 326–435 px (23vw), prawy 360–540 px
(27vw). Granice wynikają z czytelności formularzy i ścieżek źródeł. Przy
szerokości poniżej 1280 px oba czytniki działają jako szuflady dostępne
z bocznych szyn. Nie ma poziomego przewijania całej aplikacji. W niskim oknie dziennik
ma proporcjonalnie mniejszą wysokość, a opis nad sceną jest zwarty.

Zwinięcie nie usuwa węzłów, nie odtwarza formularzy, nie zmienia projektu,
rewizji, wyboru ani celu uruchomionej misji. Lokalna preferencja obejmuje
tylko dwa booleany zwinięcia paneli. Nie zapisuje wyborów ani danych misji.

## Maksymalizacja

Przycisk w pasku sceny powiększa ten sam canvas na obszar aplikacji.
Dodatkowy manipulator udostępnia oba czytniki, pliki, dziennik, Manual,
Autonomy i polecenia ukrytego menu. Polecenia wywołują istniejące przyciski
właścicieli, z ponownym sprawdzeniem disabled/inert. Nie powstaje nowy
wykonawca operacji. Dziennik i czytniki są tymczasowymi nakładkami.

Esc najpierw opuszcza inspekcję Ctrl+U lub dialog zgodnie z ich dotychczasowym
właścicielem; aktywne przeciąganie ma własne anulowanie. Następnie Esc zamyka
menu/szufladę, a potem przywraca układ. Wyjście z maksymalizacji nie usuwa
zaznaczenia. Rozmiar bufora canvas i pole projekcji aktualizuje istniejący
ResizeObserver; manipulator dolny ma osobny margines projekcji.

## Diagnostyka

Wskaźniki odczytują wyłącznie istniejące GET `/api/runtime/status?refresh=1`
i `/api/debug/report`, co 30 sekund w widocznym oknie. Żądania są ograniczone
czasowo, bez nakładających się cykli. Nie uruchamiają usług ani modeli.

- ✓ działa: udana obserwacja konkretnej funkcji, np. odpowiedź HTTP.
- − wyłączone: usługa/rejestrator wyłączone konfiguracją.
- × niedostępne: obserwowana niedostępność.
- ◦ port: sam nasłuch TCP, bez potwierdzenia protokołu lub misji.
- ? nie sprawdzono: brak odpowiedniej obserwacji.

LOCAL/Gateway/Misje pokazują zdrowie HTTP, Sesja widoczność edytora,
Dziennik stan rejestratora. SaaS E2E pozostaje niepotwierdzony — ten widok
nie wysyła zapytania testowego. Kolor nie zastępuje symbolu, opisu i pełnej
podpowiedzi. Nieudany lub przeterminowany odczyt nie zachowuje zielonego
stanu poprzedniej obserwacji. Kliknięcie wskaźnika otwiera istniejącą
diagnostykę aplikacji.

Nie zmieniono kontraktów inteligencji, zamrożonych podmiotów misji, historii,
LPCL ani autoryzacji. Nowe powierzchnie interfejsu są jawnie zagnieżdżone
w katalogu komponentów, aby zachować inspekcję Ctrl+U i źródłowy metamodel.
