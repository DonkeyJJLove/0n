# R16.9.9 — blokady źródeł i dalsza weryfikacja

W przykładach historycznych `OPERATOR` oznacza konto właściciela instalacji. Przed użyciem polecenia wstaw właściwą nazwę konta i ścieżkę profilu.

Baza: R16.9.8 (`0.16.9.post8`). Nowa wersja: `0.16.9.post9`, panel `16.9.9-rc1`.

Zatrzymaj Studio przyciskiem Stop w PyCharm i zamknij broker tego projektu. Rozpakuj `LION_FIX_R16_9_9.zip` do Downloads, poza projektem. W folderze zawierającym `APPLY_R16_9_9.py` wykonaj:

```powershell
& 'C:\Users\OPERATOR\PycharmProjects\0!n\.venv\Scripts\python.exe' -B .\APPLY_R16_9_9.py -Apply
```

Bez `-Apply` otrzymasz wyłącznie plan. Plik `.py` uruchamiaj przez Python, nie przez `powershell -File`. Instalator sprawdza procesy tego projektu; zamknięcie karty przeglądarki nie zatrzymuje backendu. Komunikat o aktywnych procesach podaje ich PID; aktualizacja nie zatrzymuje ich samodzielnie.

Instalator wymaga zgodnego manifestu R16.9.8 i zachowanych plików zarządzanych. Weryfikuje integralność, tworzy kopię i zapisuje nowy manifest na końcu. Nieznane lokalne zmiany blokują nadpisanie. Workspace, bazy, misje, bindy, sesje, cookies i konfiguracja modeli pozostają w projekcie. Historyczny fixture HTML jest pomijany przed odczytem bazy i wykluczony ze źródeł paczki. Instalacja nie wymaga wyłączania ochrony antywirusowej.

Po instalacji uruchom Studio, odśwież panel przez Ctrl+F5 i sprawdź wersję `16.9.9-rc1`. Otwórz zachowaną misję. Czytaj jej rzeczywisty stan, rundę i wskazany brak: wymagane źródła, dowód weryfikacji, nieustalony wynik próby albo brak możliwości wykonawcy wymagają różnych działań. Zero prób w bieżącej rundzie nie oznacza ucięcia odpowiedzi modelu ani braku wcześniejszej pracy. Pierwsza propozycja i jej recenzja mogły już się zakończyć.

Dla zachowanej misji z zatrzymaną korektą workera przejdź przez **Backend / komunikacja → Funkcje → Misja rozwoju → Zapisane misje…**, wybierz misję i użyj **Odczytaj stan**. Jeżeli backend dopuści kontynuację, wybierz **Przygotuj kontynuację workera**. To otwiera podgląd nowego programu i jego budżetu; nie uruchamia modelu. Po sprawdzeniu podglądu wybierz **Uruchom kontynuację workera**. Zachowany plan drugiej rundy i jego podstawa pozostają wejściem kontynuacji; nie trzeba odtwarzać zarysu ani planowania SaaS.

Przy `NEEDS_SOURCE` sprawdź wskazane pliki lub zakresy, rundę i jej podstawę źródeł. W rundzie korekty problem może dotyczyć przypięcia pierwotnego zakresu do już zmienionego, zachowanego kandydata. W takim przypadku odczytaj dopuszczoną kontynuację korekty; samo ponowne dodawanie tych samych źródeł nie rozwiązuje rozbieżności. Sam komunikat nie uruchamia modeli ani nie rozszerza źródeł. Przy `NEEDS_VERIFICATION` zachowany kandydat może przejść do osobnego programu weryfikacji, jeśli backend udostępni taką operację i potwierdzi bieżące przypięcia. Obejrzyj podgląd oraz budżet i uruchom właściwy program jawnie. Kontynuacja pozostaje związana z istniejącym kandydatem i dowodami.

Wynik nieustalony wymaga odczytu dokładnej istniejącej próby; nie jest poleceniem ponownej inferencji. Dotychczasowe limity workera, LPCL/1.2, kontrola źródeł, recenzja SaaS i dopuszczenie zapisu nadal obowiązują. Znaczenie stanów i granice aktualizacji opisuje `docs/R16_9_9_HANDOFF_PL.md`.

Nowy kontrakt `KNOWN_ANCHOR_FEEDBACK_V1` pozwala na ograniczoną korektę kompletnej propozycji z dokładnie rozpoznanym błędem kotwicy `NOT_FOUND` lub `AMBIGUOUS`. Wykorzystuje istniejącą drugą próbę danej jednostki; nie zwiększa limitów. Błędna kotwica nie jest dopasowywana przybliżeniem i nie prowadzi do zapisu. Pierwszy rzeczywisty probe LOCAL tego wydania pozostał odrzucony jako `KNOWN_REJECTED`; jego wynik jest zachowany, a nie zastąpiony późniejszym wynikiem.

Instalacja nie usuwa ani nie uruchamia misji i nie stosuje ich propozycji kodu. Cofnięcie plików: uruchom ten sam instalator z `-RollbackBackup` i pełną ścieżką kopii podaną po instalacji. Bez `-Apply` zobaczysz plan; z `-Apply` przywrócisz pliki. Przed cofnięciem zatrzymaj Studio i broker. Cofnięcie kodu zachowuje historię baz oraz zmiany zapisane przez odrębne misje.

Wyniki i granice potwierdzenia zawiera `reports/r16_9_9/validation.json` w zatwierdzonej paczce. Testy z kontrolowanymi odpowiedziami i odczyt istniejącej misji nie potwierdzają nowego obiegu z żywym SaaS ani ukończenia dowolnego zadania.
