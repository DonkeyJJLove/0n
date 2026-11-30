# LION R16.9.23 — rzeczywiste sprawdzenia manipulatora

W przykładach historycznych `OPERATOR` oznacza konto właściciela instalacji. Przed użyciem polecenia wstaw właściwą nazwę konta i ścieżkę profilu.

Ta aktualizacja dodaje wykonawcę testów CAD, osobny program sprawdzenia zachowanego kandydata i przekazanie wyników negatywnych do nowej misji naprawczej. Nie wykonuje instalacji ani zadania użytkownika sama.

## Instalacja

Wymagana jest kompletna R16.9.22. Rozpakuj ZIP w Downloads, poza projektem. Zatrzymaj uruchomienie Studio przyciskiem Stop w PyCharm oraz jego broker. Zamknięcie karty nie zatrzymuje procesu backendu.

W katalogu rozpakowanego pakietu uruchom:

```powershell
& 'C:\Users\OPERATOR\PycharmProjects\0!n\.venv\Scripts\python.exe' -B .\APPLY_R16_9_23.py -Apply
```

Bez `-Apply` powstaje wyłącznie plan. Aktualizacja weryfikuje dotychczasowy manifest i lokalne zmiany, tworzy kopię plików, zapisuje manifest jako ostatni i obsługuje rollback. Zachowuje oba znane warianty R16.9.22, w tym pracę w run_studio.py. Nie zawiera run_studio.py ani historycznego wykluczonego fixture. Nie zatrzymuje innych procesów ani nie zmienia ochrony systemu.

Po instalacji uruchom run_studio.py i odśwież UI przez Ctrl+F5.

## Zachowany kandydat z NEEDS_VERIFICATION

1. Otwórz misję „Weryfikacja” z kandydatem i sekcję „Test układu CAD · ukryty renderer”.
2. Wpisz proporcję szerokości `2`. Wybierz wymagania, które ma sprawdzić ten profil, i kliknij „Przygotuj program testów CAD”.
3. Przejrzyj nowy program i kliknij „Uruchom weryfikację”. Przygotowanie nie wykonuje testów ani wysyłki.
4. Odczytaj „Przypadki testowe”. Jeżeli pomiar nie przejdzie, wybierz „Przygotuj poprawkę na podstawie testów”. Powstanie nowa misja z tym samym celem, źródłami i wskazaniami testów. Jej start jest osobny. Poprzednie misje i kandydat pozostają w historii.

Aktualny kandydat 166 → 332 px ma potwierdzone przepełnienie: scena 340 px, panel 332 px, lewa krawędź −4 px. Nie jest to gotowa poprawka responsywności. Sprawdzenie zatrzyma go przed ponowną oceną SaaS; wyniki posłużą do planu poprawki. Pakiet nie wpisuje kontrolnej poprawki z testów do Twojego projektu.

## Zakres dowodu

Profil CAD_UI_NATIVE_BROWSER_V1 uruchamia istniejący Electron o określonym SHA w osobnym, niewidocznym rendererze z tymczasowym profilem. Nie otwiera sesji SaaS. Obsługuje trzy przypięte pliki CAD: scene-controls.css, scene-controls.js, renderer.js. Mierzy rzeczywisty DOM i viewport, sprawdza cele kliknięcia, kamerę, transformacje, klawiaturę, snap, walidację pól, readonly, anulowanie przeciągnięcia i picking. Testy wskaźnika korzystają z wejścia webContents, nie z pulpitu użytkownika.

Model i historia undo w scenariuszu są kontrolowaną atrapą. Testy przycisków undo/redo nie dowodzą działania całej bazy i backendu Studio. Profil nie uruchamia dowolnych komend ani dowolnych wygenerowanych testów. Recenzent otrzymuje zakres i wyniki, aby ocenić pokrycie wymagań. Składnia, zachowanie, ocena SaaS i potwierdzenia zapisu pozostają osobnymi dowodami.

Dowód wiąże treść kandydata, piny źródeł, parametry testu, implementację checkera i pakiet zmiany. Odczyt zachowanej obserwacji nie uruchamia ponownie przeglądarki. Błąd testu blokuje ocenę/zapis, a brak wykonania nie staje się PASS. Nowa propozycja korzysta ze wskazań nieudanego testu; powtarzanie tej samej obserwacji nie znosi limitu generacji.

Plik WYNIK_TESTOW.json zawiera kwalifikację testów. Nie jest deklaracją sprawności całej aplikacji ani wykonania bieżącego zadania w Twojej sesji SaaS.
