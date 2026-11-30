# Studio 0!n R8 — aktualizacja i odbiór pracy

W przykładach historycznych `OPERATOR` oznacza konto właściciela instalacji. Przed użyciem polecenia wstaw właściwą nazwę konta i ścieżkę profilu.

R8 porządkuje związek między modelem, plikiem, historią i rzeczywistym wykonaniem. Dodaje eksplorator plików obok struktury projektu, analizę wnętrza plików, odwracalne plany zmian źródeł, geometrię opisaną metrykami grafu oraz wersjonowane powiązania dokumentacji z kodem. Zachowuje rejestr artefaktów, dotychczasowe modele, Mission Control, LPCL i pozostałe zakładki. Dostępność zewnętrznego runtime jest pokazywana jako wynik sprawdzenia połączenia, a nie jako domyślny sukces.

## Aktualizacja istniejącego projektu PyCharm

Zapisz pracę i zatrzymaj Studio oraz niezależny broker używający tego samego workspace. Zamknięcie przeglądarki nie zatrzymuje serwera. Przy zatrzymanych procesach zachowaj pełną kopię aktywnego katalogu `workspace`, łącznie z ewentualnymi plikami WAL. Kopia kodu wykonywana przez instalator nie zastępuje kopii danych. Cofnięcie instalacji kodu nie cofa automatycznie zmian w bazie.

Rozpakuj kompletne wydanie do osobnego katalogu. Nie nakładaj ręcznie ZIP na aktywny projekt. Domyślny cel pozostaje `C:\Users\OPERATOR\PycharmProjects\0!n`. Otwórz PowerShell w katalogu zawierającym `APPLY_R8.ps1` i najpierw odczytaj plan:

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File ".\APPLY_R8.ps1"
```

Po sprawdzeniu właściwego celu i braku nierozstrzygniętych konfliktów zastosuj ten sam pakiet:

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File ".\APPLY_R8.ps1" -Apply
```

`Bypass` dotyczy tylko uruchamianego procesu PowerShell. Nie trzeba zmieniać trwale polityki systemowej. Dla innego położenia projektu podaj `-Target` zarówno w planie, jak i w wykonaniu. Przy konflikcie porównaj lokalną wersję z wydaniem; nie usuwaj pliku tylko po to, żeby zniknął komunikat. Instalator zachowuje workspace, Git, konfigurację PyCharm, środowisko wirtualne i pliki użytkownika spoza manifestu. Szczegółowy wynik instalatora oraz rzeczywista lista zachowywanych ścieżek rozstrzygają zakres aktualizacji.

Uruchom `run_studio.py` z dotychczasowego projektu i interpretera w PyCharm. Jeżeli broker działa jako osobny proces, uruchom ponownie także jego nową wersję; nowy interfejs nie dodaje automatycznie providerów do pozostawionego starego procesu. Odśwież przeglądarkę przez Ctrl+F5. Do współpracy z kodem używaj roota pokazanego przez eksplorator źródeł; nie zgaduj go z nazwy artefaktu na scenie.

## Pliki i wnętrze artefaktu

W lewym panelu wybierz `Pliki` zamiast `Struktura projektu`. Przełącznik zachowuje model na scenie i udostępnia rzeczywistą strukturę skonfigurowanego katalogu źródłowego. Pole wyszukiwania filtruje bieżący katalog; nie jest obietnicą indeksowania całego dysku. Ścieżka jest względna wobec roota wskazanego przez brokera. Pliki innego repozytorium widoczne w federacyjnym modelu nie stają się przez to zapisywalne w tym root.

Otwórz plik Python i sprawdź jego tekst, deklaracje klas i funkcji, importy i statyczne wywołania. Plik Markdown udostępnia sekcje. Możesz wskazać symbol lub sekcję, obejrzeć ich zakres i otworzyć analizę. Kandydaci wywołań są wynikami analizy statycznej; dynamiczny dispatch, generowany kod i rzeczywisty przebieg programu wymagają innych obserwacji. Parser nie importuje badanego modułu.

Po otwarciu wnętrza w 3D funkcja ma własne elementy kontraktu, wejścia i wyjścia, ciało i miejsca wywołań. Dzięki temu nawet funkcja bez zagnieżdżonych definicji nie prowadzi do pustej sceny. Syntetyczny fragment nie jest osobną deklaracją, którą można usunąć ze źródła. Wywołania pozostają kandydatami i nie są wykonywane przez samą nawigację.

Edycja tekstu tworzy szkic. Zapis szkicu najpierw przygotowuje plan z dokładnym hashem poprzednich bajtów, ograniczonym podglądem różnicy i informacją o możliwym wpływie. Podgląd różnicy ma limit 262 144 znaków; `diff_truncated=true` oznacza, że nie pokazano jej w całości. Plan obejmuje do 128 plików i 4 MiB wraz z przypiętymi zależnościami, a pojedynczy plik do 1 MiB. Dopiero jawne zastosowanie planu przez brokera zmienia źródła i zapisuje receipt z odczytem wyniku. Przy zmianie pliku od chwili przygotowania plan zostaje zablokowany; interfejs nie przesuwa po cichu przypięcia na nową wersję. Po zmianie potrzebny jest ponowny odczyt lub indeksowanie modelu, a odpowiednie powiązania dokumentacji mogą wykazywać rozbieżność.

## Usuwanie i historia

Są trzy różne zakresy operacji. Usunięcie elementu z widoku zmienia model sceny. Wycofanie artefaktu z rejestru zapisuje `TOMBSTONE` i zachowuje jego historię. Usunięcie źródła jest osobnym planem brokera i może obejmować plik, ograniczone drzewo katalogu, funkcję Python albo sekcję Markdown. Żadna z pierwszych dwóch operacji nie jest skrótem do usunięcia plików.

W planie usunięcia obejrzyj dokładne pliki, hashe, różnicę i kandydatów zależności. Usunięcie funkcji nie przepisuje automatycznie jej callerów ani kontraktów. Gdy usuwany element jest jedyną instrukcją w ciele klasy lub innego zakresu Python, plan może jawnie wstawić `pass`, żeby zachować składnię. Źródła przed zmianą i dziennik są przechowywane w tej samej bazie workspace. `Przywróć` korzysta z receipt i także sprawdza bieżący stan; późniejsza edycja może wymagać ręcznego uzgodnienia. Nie traktuj lokalnej historii jako zamiennika zewnętrznej kopii danych.

Na czas zastosowania planu zatrzymaj automatyczne zapisy narzędzi pracujących na wskazanych plikach. Obsługiwany i testowany model współpracy obejmuje zapisy edytora przez podmianę pliku. Nie deklarujemy atomowego porównania i zapisu wobec obcego procesu, który nadal pisze bezpośrednio do już otwartego pliku. Konflikt może wymagać przeglądu zachowanej kwarantanny zamiast automatycznego nadpisania. Zachowanie na Windows/NTFS wymaga lokalnego odbioru.

W `Architektura / Git` można archiwizować model i przywrócić go z archiwum. Archiwalny model znika z domyślnej listy, lecz pozostaje dostępny po włączeniu `Pokaż modele z archiwum`. Historia, źródła i eksport pozostają dostępne; edycję otwiera jawne przywrócenie. Archiwizacja modelu nie usuwa repozytorium. Domyślnego projektu startowego nie można zarchiwizować, zanim wskażesz inny aktywny projekt jako startowy.

## Geometria struktury

Otwórz `Geometria struktury`, wybierz zakres i naciśnij `Analizuj`. Profil `dependency_layers/v1` wylicza warstwy grafu, silnie i słabo spójne składowe, cykle, głębokość zawierania i odległości mierzone liczbą krawędzi. Wyniki dotyczą załadowanego wycinka, a nie całego repozytorium lub federacji.

W propozycji współrzędna X koduje warstwę DAG po zwinięciu cykli, Y rozdziela rodziny na danym poziomie, a Z rozdziela składowe. Odległość i kąty w scenie mają jednostkę i profil; inspektor pokazuje je obok metryk grafu. Deklarowany poziom abstrakcji pozostaje osobną wartością z odwołaniem do ramy, a siła relacji jest `UNKNOWN`, dopóki nie zostanie jawnie zdefiniowana wraz ze znaczeniem i źródłem.

`Zastosuj układ` zmienia tylko położenia w kopii modelu przez mechanizm edycji widoku. Zachowuje chronione pozycje oraz kontekst nawigacji i wymaga ponownej analizy, jeżeli model zmienił się po podglądzie. Zapis projektu utrwala widok. Przesunięcie bryły nie edytuje kodu i nie tworzy samo z siebie nowej zależności.

## Baza artefaktów i dokumentacja

W `Baza artefaktów` wyszukiwarka znajduje się stale nad rekordami i zakładkami. Szukaj po nazwie, tożsamości lub ścieżce; dodatkowe filtry zawężają rodzaj i kwalifikację. Rejestr jest miejscem wspólnych tożsamości, relacji, rewizji i analiz. Ograniczony widok 3D jest projekcją wyniku, a nie całą bazą. Poprawiono tworzenie kontrolek przeglądarki: `input.list` jest właściwością tylko do odczytu, dlatego odwołanie do `datalist` jest ustawiane jako atrybut. Taki błąd mógł wcześniej przerwać budowanie panelu przed pokazaniem wyszukiwarki.

`Dokumentacja modelu` prowadzi do wersjonowanego katalogu `docs/model`. `Punkt wejścia` odczytuje rzeczywisty `architecture.index.json`. Nowe powiązanie wymaga istniejącego pliku źródłowego i dokumentu w tym katalogu; opcjonalny symbol Python umożliwia porównanie sygnatury. `Przypnij` zapisuje hashe i obserwację w SQLite. `Sprawdź aktualność` wykrywa zmianę bajtów, zmianę sygnatury, brak źródła albo nowszą rewizję opisu w istniejącym `KnowledgeStore`.

Przykład do pierwszego odbioru znajduje się w `docs/model/examples`: przypnij `affine.py` do `affine.function.json`, wybierz symbol `affine`, wykonaj audyt i obejrzyj historię. `Opis → podgląd kodu` obsługuje wyłącznie jawny profil liczbowy `identity`, `add`, `scale`, `affine`. `Kod → obserwacja dokumentacji` proponuje aktualizację zaobserwowanej sygnatury i lineage, zachowując deklarowaną operację. Przekazanie propozycji do brokera otwiera wspólny przegląd planu w eksploratorze i wymaga osobnego zastosowania. Plan przypina zarówno plik docelowy, jak i plik będący źródłem propozycji.

## Usługi, LPCL i rozmowa SaaS

Zakładka `Usługi` sprawdza zdefiniowane punkty health i pokazuje przyczynę niedostępności. Aby dopuścić uruchamianie lokalnych usług, skopiuj `configs/services.example.json` do aktywnego `workspace/services.json` i uzupełnij istniejące skrypty. Nie dopisuj fikcyjnych ścieżek do Mission Control lub gatewaya. Brak entrypointu oznacza `MISSING_START_CONFIGURATION`; przycisk nie tworzy brakującego produktu.

Start jest jawną operacją na wskazanych identyfikatorach usług. Uruchamiane są lokalne pliki Python w skonfigurowanym root przy użyciu bieżącego interpretera. Sąsiednie procesy, zdalne hosty i dowolne polecenia powłoki nie są sterowane tą funkcją. Sprawdzenie stanu nie uruchamia usług; nie istnieje bezterminowa pętla restartów. Połączenie health nie jest dowodem wykonania misji.

Menu obiektu udostępnia działania wyliczone z rzeczywistych lokalnych funkcji i dostępnego CoreAPI. LPCL pokazuje konkretną komendę, zakres, efekty i plan powiązany z obiektem. Gdy provider jest niedostępny, panel ma pokazywać ten stan zamiast potwierdzać wykonanie. Lokalne sprawdzenie modelu i symulacja pozostają dostępne bez udawania połączenia z zewnętrznym LION.

Wybranie związanego portu otwiera edytor LPCL z wybraną komendą oraz przypiętym modelem i rejestrem. Uzupełnij argumenty JSON i wybierz właściwą relację wejściową spośród wskazanych kontraktów, a potem przygotuj plan. Sam wybór pozycji menu nie wysyła pustego wywołania portu. Zmiana argumentów, komendy lub relacji unieważnia wcześniejszy plan wykonawczy; zmiana modelu wymaga ponownego odczytu akcji. Niezapisany bieżący model trzeba zapisać lub świadomie odrzucić przed archiwizacją.

SaaS w R8 posiada jawny tryb przekazania operatorowi: przygotuj wiadomość z kontekstem, skopiuj ją do istniejącego projektu ChatGPT, a odpowiedź zapisz do tej samej tury. System zachowuje identyfikator i hashe żądania, kontekstu i odpowiedzi. Stan `OPERATOR_RESPONSE_RECORDED` oznacza odnotowaną odpowiedź operatora, nie automatyczną inferencję ChatGPT ani uruchomienie polecenia. Rzeczywisty gateway lub inny transport wymaga własnej konfiguracji i testu.

## Granice odbioru

Testy na izolowanych plikach sprawdzają przypięcia, zmianę i przywracanie źródeł, analizę statyczną, historię i ograniczenia dokumentacji. Nie są dowodem działania lokalnej federacji, Mission Control na Windows ani jej zewnętrznych providerów. Odbiór operatora powinien potwierdzić faktyczny root źródeł, zapis i przywrócenie małego pliku testowego, widoczność wyszukiwarki, przełącznik plików, menu obiektu oraz rzeczywistą dostępność usług. R8 nie ogłasza ukończenia autonomicznej migracji całego wcześniejszego LION.
