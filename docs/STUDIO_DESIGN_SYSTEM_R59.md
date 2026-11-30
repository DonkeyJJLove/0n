# LION Studio — wspólny język interfejsu R59

Punktem odniesienia są Generacja i Historia Panelu Głównego R58: granatowa przestrzeń pracy, cyjanowy akcent, powierzchnie o czytelnej głębokości, dyskretne obramowania oraz oddzielone kontekst, sterowanie i obserwacje. Celem jest jedno środowisko modelowania, z zachowaniem odpowiedzialności istniejących modułów.

## Właściciel i kompozycja

`web/studio-theme.css` jest właścicielem wspólnej palety, typografii, skali kontrolek, obramowań oraz oprawy okien. Starsze arkusze modułów korzystają z jego tokenów `--lion-*` zamiast osobnych wartości barw. Zgodne aliasy `--ui-*` i dotychczasowe `--panel`, `--line`, `--accent` utrzymują istniejące komponenty. Wersjonowany kontrakt `data/workspace_contracts.json:design_system` opisuje role i źródła, nie duplikuje palety. Katalog `data/ui_components.json` wiąże każdą definicję UI ze wspólnym motywem i powłoką jako źródłami implementacji; materializacja LION otrzymuje ich rzeczywiste hashe. Rewizje definicji rosną, lecz identyfikatory komponentów pozostają stałe. Stare odwołanie z numerem rewizji wymaga ponownego wyboru aktualnej definicji.

`workspace-shell.js` składa oprawę nad istniejącymi węzłami DOM. Nie klonuje przycisków, nie zastępuje ich handlerów, nie zmienia zaznaczenia, źródeł ani programu misji. Przyciski dodane później trafiają do właściwej grupy. Powtórna dekoracja ma być bezczynna względem drzewa, gdy nie pojawił się nowy element. Zagnieżdżone akcje Help pozostają zachowane przy zmianie etykiety zakładki.

Okna dialogowe i Pokład sterowania otrzymują ten sam znak, hierarchię nagłówka, grupę, powierzchnię nawigacji i statusy. Okna techniczne bez elementu header zachowują swój oryginalny nagłówek przeniesiony do wspólnej oprawy. Guardy zamykania, szkice, źródła i efekty należą nadal do odpowiednich właścicieli.

## Ergonomia modelera

Główne okno dzieli pracę na strukturę projektu, scenę i inspektor; dziennik zajmuje osobny pas. Nawigacja grupuje modelowanie, architekturę, analizę, wiedzę, dane, system i widok. Najczęstsze operacje projektu i wejście do Panelu Głównego pozostają w nagłówku aplikacji. Nawigacja dostosowuje się do dostępnej szerokości; mniejsze okna zachowują przewijanie i dostęp do istniejących paneli wysuwanych.

Wysokość nagłówka i paska narzędzi jest mierzona przez ResizeObserver, aby panele wysuwane zaczynały się pod rzeczywistą nawigacją. Zmiana układu nie wprowadza fałszywej informacji o wybranym artefakcie i nie dodaje tekstu do pola nazwy sceny. Scena korzysta z własnego istniejącego mechanizmu resize i kadrowania.

Barwy tła, siatki, tekstu i zaznaczenia renderera pochodzą ze wspólnego źródła prezentacji. Kolory rodzajów artefaktów i osi pozostają danymi dziedzinowymi. Geometryczna reprezentacja, identyfikatory, wersje, wybór i kierunki relacji nie są operacją motywu.

## Zasady statusów i dostępności

Kolor uzupełnia nazwę oraz położenie statusu. Cyjan oznacza interakcję, zieleń pozytywną obserwację, bursztyn uwagę lub historię, róż błąd; fiolet pozostaje dla odpowiednich ról procesu. Barwa ani zgodność wyglądu nie są dowodem wykonania lub autoryzacją. Historia nadal opisuje zachowany etap, a oczekiwanie bieżącego procesu zachowuje własny stan.

Kontrolki mają wspólne stany focus/hover/disabled. Zachowane są etykiety, klawiatura, role tablist i istniejące skróty edytora. Kontrast tekstu jest weryfikowany w natywnym rendererze. Przy prefers-reduced-motion dekoracyjne przejścia są wyłączane, a status pozostaje czytelny bez animacji.

## Zakres weryfikacji

R59 podlega testom istniejących właścicieli i osobnej próbie rzeczywistego HTTP/Electron: główne okno, zmiana rozmiaru i bufora sceny, Generacja, Historia, starsze zakładki Panelu Głównego, architektura/Git, funkcjonalności, źródła, baza artefaktów, dokumentacja, geometria, Help, diagnostyka, formularz i Pokład. Próba zachowuje tożsamość węzłów i handlery po grupowaniu, sprawdza powtórną dekorację, focus klawiatury i brak uruchomienia misji lub providera przez zmianę wyglądu.

Dowody natywne mają dokładny wektor źródeł. Kontrolowany zapis PREPARED służy do wyświetlenia Historii i nie jest wykonaną misją. Osobna kontrolowana próba raportowa R58 sprawdza zachowanie istniejącego procesu pod nową oprawą. Prawdziwa instalacja pozostaje operacją operatora przez zweryfikowany pakiet z kopią i rollbackiem.
