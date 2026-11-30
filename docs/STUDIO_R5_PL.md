# LION Polyhedral Studio R5 · LION 2.0 / 0!n

W przykładach historycznych `OPERATOR` oznacza konto właściciela instalacji. Przed użyciem polecenia wstaw właściwą nazwę konta i ścieżkę profilu.

R5 rozwija Studio jako edytor artefaktów, katalog źródeł i klient istniejących usług LION. Naprawia puste indeksy, reset katalogu i nawigację źródeł; dodaje manipulator CAD, widoki relacji oraz pokład z Mission Control, flotą, modelami i dwoma powierzchniami LPCL. Sama aplikacja nadal ma własny model artefaktowy. Opisy, kontrakty i geometria pozostają dostępne w tym samym standardzie projektu v2.

## Aktualizacja projektu w PyCharm

Zatrzymaj uruchomione Studio w PyCharm. Rozpakuj kompletny pakiet R5 w Downloads, obok dotychczasowego projektu. W PowerShell przejdź do rozpakowanego folderu zawierającego `APPLY_R5.ps1` i `install_upgrade.py`. Najpierw możesz obejrzeć plan:

```powershell
.\APPLY_R5.ps1
```

Aby zastosować aktualizację po ponownej kontroli planu:

```powershell
.\APPLY_R5.ps1 -Apply
```

Prefiks `.\` oznacza skrypt z bieżącego katalogu; PowerShell wymaga go przy takim uruchomieniu. Domyślny cel to `C:\Users\OPERATOR\PycharmProjects\0!n`. Inny katalog można wskazać parametrem `-Target`. Instalator zachowuje środowisko `.venv`, `.idea`, repozytorium Git, `workspace`, `results` i pliki użytkownika spoza manifestu. Przed zmianą tworzy kopię w `.lion-upgrade-backups`; lokalne konflikty zatrzymują cały zapis. Porównaj i scal wskazane pliki, zachowując ich dotychczasowe wersje.

Po instalacji uruchom **`run_studio.py` z dotychczasowego projektu PyCharm**, a w przeglądarce użyj Ctrl+F5. Domyślny adres Studio to `http://127.0.0.1:18765`; przy zajętym porcie dodaj w konfiguracji uruchomienia `--port 18766`. Nie uruchamiaj równocześnie starego i nowego serwera na tym samym porcie.

## `writeups`: wybór prawdziwego źródła

Otwórz **Architektura / Git → Repozytoria / Git**. Podaj `C:\Users\OPERATOR\PycharmProjects\writeups` w polu pełnej ścieżki i użyj **Sprawdź repozytorium**. Pole **Źródło indeksu** ma dwa znaczenia:

| Źródło | Co jest modelowane | Pochodzenie |
| --- | --- | --- |
| Git — wybrany commit | Rekurencyjne, zapisane drzewo wskazanej gałęzi, tagu lub commita | commit, tree, blob, SHA-256 i odnośnik do Git, gdy dostępny |
| Bieżące pliki lokalne — także bez Git | Faktyczne foldery i pliki z dysku, w tym lokalne zmiany i pliki nieśledzone | lokalna ścieżka, SHA-256 przeczytanych bajtów i digest inventory; bez fikcyjnego commita |

Dla odtworzenia bieżącej struktury dyskowej `writeups` wybierz **Bieżące pliki lokalne**, pozostaw analizę symboli i sekcji, ustaw **Limit plików indeksu** — domyślnie 10 000, maksymalnie 20 000 — a następnie kliknij **Indeksuj wybrane źródło**. Tryb działa również w katalogu posiadającym `.git`. Nie wymaga zmiany właściciela repozytorium ani ustawień `safe.directory`.

Git z błędem odczytu lub nieistniejącym refem pokazuje diagnostykę. Studio nie zastępuje takiego błędu automatycznie plikami roboczymi. Folder bez `.git` może zostać rozpoznany jako źródło lokalne. Obie podstawy można później porównywać jako oddzielne katalogi/snapshoty.

Indeks obejmuje hierarchię folderów i plików, klasy i funkcje Python, nagłówki dokumentów tekstowych oraz statyczne odnośniki między obecnymi dokumentami. Kod nie jest importowany ani uruchamiany podczas analizy. Pliki PDF i inne formaty binarne otrzymują deskryptor pliku; indeksowanie nie oznacza wydobycia z nich pełnej semantyki. Relacja `document_link` potwierdza zapisany odnośnik, a relacja importu jest kandydatem statycznym.

Coverage opisuje ograniczenia: maksymalnie 20 000 plików na indeks, do 1 MiB jednego odczytu i 32 MiB łącznej treści, ograniczenia głębokości/czasu/węzłów oraz metadane pominiętych źródeł. Skan lokalny odwiedza najpierw korzeń i kolejne równoległe poziomy folderów. Duży, głęboki zbiór wyników nie zużywa więc limitu przed dokumentami korzenia i równoległymi modułami. Katalogi `runs` nie są globalnie wykluczane: mogą zawierać istotne dowody. Odczyt zakończony limitem ma jawny status PARTIAL. Sekrety, katalogi generowane, vendor i linki/junctions pozostają granicami bez rekursywnego odczytu. Lokalny skan nie jest atomowym snapshotem całego dysku. Zmiana zawartości powoduje nowy digest źródła; ścieżkowe ID obiektów pozwalają zachować punkt odniesienia do porównania.

## Pełny katalog i wejście do wnętrza

Po indeksowaniu Studio wybiera nowy katalog i czyści wcześniejsze filtry. **Cały katalog** zeruje wyszukiwanie, rodzaj, warstwę, wybrane wnętrze, szczegóły i stronę wyników. **Korzenie drzewa** również czyści filtry i pokazuje bezpośrednie korzenie modelu. Pusty historyczny katalog `UNKNOWN` ma diagnostykę i przycisk ponownego indeksowania zamiast komunikatu o udanym odczycie.

**Otwórz katalog w 3D** otwiera dzieci jedynego korzenia źródłowego, więc repozytorium nie pozostaje pojedynczą zamkniętą bryłą. Przy wielu korzeniach zachowuje się poziom federacji. **Wnętrze**, dwuklik artefaktu i ścieżka nad sceną pobierają kolejne poziomy pełnego katalogu. Scena ładuje ograniczony zakres i stronę dzieci; pełny katalog pozostaje w bazie. Przy wejściu do innego zakresu stary filtr obiektów jest usuwany.

**Model projektu** pokazuje projektowaną kompozycję, a **Drzewo źródeł** zachowuje źródłowych rodziców. Dla lokalnego indeksu pasek wskazuje snapshot plików; dla Git — przypięte źródło. Linie agregowane opisują relacje między głębszymi gałęziami. Odnośniki kontekstu są nawigacyjne; nie są nowo utworzonymi podobiektami. Przycisk **Katalog ↗** otwiera właściwy katalog i wskazany obiekt.

Jeżeli w atlasie federacji wejdziesz do `writeups` z zerem dzieci, wybierz **Indeksuj / otwórz lokalne wnętrze** w pustej scenie lub inspektorze. Studio przeniesie skonfigurowaną ścieżkę do formularza repozytorium. Gdy istnieje już model tego samego folderu, możesz go jawnie otworzyć bez kolejnego skanowania. W przeciwnym razie wybierz źródło, zaindeksuj i otwórz nowy katalog w 3D. **Wróć do federacji** odtworzy poprzedni model, szkic, zaznaczenie i historię cofania. Wnętrze źródła pozostaje osobnym katalogiem; grafy nie są automatycznie scalane. Niezapisane szkice obu widoków są zachowywane w pamięci bieżącej karty, z ostrzeżeniem przed jej zamknięciem; do trwałego zachowania użyj zapisu projektu.

## Panel CAD i widoki relacji

Półprzezroczysty **Nawigator 3D** w scenie ma kostkę orientacji, siedem widoków: izometryczny, przód, tył, lewo, prawo, góra i dół. Orbita obraca kamerę, Pan przesuwa kamerę, plus/minus zmieniają przybliżenie, **Cel** zbliża zaznaczenie. **Home** przywraca izometrię bieżącego wnętrza, a dopasowanie obejmuje bieżący zakres. Powrót do korzenia katalogu odbywa się ścieżką nad sceną; to inna operacja niż ustawienie kamery.

Po zaznaczeniu artefaktu rozwiń **Manipulator obiektu**. Ruch, Obrót i Skala działają uchwytami lub przez wartości liczbowe i **Zastosuj**. Wybierz oś ekranową albo globalną X/Y/Z. Snap ruchu używa podanego kroku, obrót ma krok 15°, skala 0,1. Obrót jest zapisany w `metadata.view_rotation` w stopniach, pozycja w `position`, a wielkość w `size`. Zmiana geometrii ma cofanie/ponawianie; nie zmienia sama w sobie kontraktu ani rewizji semantycznej artefaktu. Escape anuluje podgląd przeciągania.

W **Widoczność i relacje** wybierz bryły z relacjami, sieć relacji lub jedną relację. **Izoluj relację i końce** pokazuje wskazane połączenie z jego obiektami, również gdy znajdują się na różnych poziomach załadowanego wycinka. Lista obejmuje do 250 relacji wycinka oraz aktualne zaznaczenie. Relację spoza załadowanego zakresu najpierw odszukaj w katalogu. **Przywróć zakres** kończy izolację.

Skróty działają, gdy fokus jest w scenie: O — orbita, P — pan, G — ruch, R — obrót, S — skala, X/Y/Z — wybór osi, F — cel, Home — dopasowanie, plus/minus — zoom. Ctrl+Z i Ctrl+Shift+Z korzystają z historii edycji. Pola formularzy zachowują własne zachowanie klawiatury.

## Wspólny pokład sterowania

Pokład pozostawia widoczną scenę nad zakładkami. Jego wysokość można zmieniać separatorem, strzałkami na separatorze lub przyciskiem rozwinięcia. Zakładki przewijają się w jednym wierszu; Left/Right/Home/End wybierają zakładkę. Escape zamyka pokład z zachowaniem szkiców.

| Zakładka | Działanie |
| --- | --- |
| Mission Control | Odczyt misji istniejącego LION, faz, stanów i źródeł; jawny wybór misji |
| Flota | Drony logiczne i workery wybranej misji, kontrakty, filtr, projekcja w 3D oraz ręczne projektowanie wykonawców |
| Modele | Discovery modeli, odczyt śladów i jawne wywołanie gateway albo wybranego modelu lokalnego |
| LPCL Panel | Osobne źródła i operacje dla kanonicznego RUN/PHASE i panelowego klucz=wartość |
| Rozmowy | Rekordy rozmów udostępnione przez runtime oraz odnośniki do paneli źródłowych |
| Terminal API | Polecenia CoreAPI generowane z obiektów, portów, kontraktów i bindingów providera |
| Opisy | Wersjonowane opisy artefaktów i relacji, założenia, dowody, hipotezy i źródła |
| Algorytmy | Konfiguracje transformacji, warunki, jednostki, symulacja i ślad kandydata |
| Kod / plan | Lokalne bindingi plikowe brokera, plan zmian, digest, symulacja, wykonanie i readback |
| Połączenie | Adresy istniejących usług, stan źródeł i opcjonalne odświeżanie |

Funkcje dawnego lokalnego panelu Mission Control R4 są obecnie w **Kod / plan**. Nazwa Mission Control odnosi się w R5 do istniejącej usługi LION. Źródłowe panele Electron i SaaS otwierają się odnośnikami w osobnych kartach; Studio pokazuje ich dane przez adaptery. Sesja SaaS nie jest emulowana w iframe.

## Połączenie z działającym LION

Studio i wewnętrzne CoreAPI wywołują niezależny RoutingBroker. Broker posiada adapter runtime; adresy usług konfigurujemy po stronie tego brokera. Domyślne lokalne originy to:

| Usługa | Domyślny adres |
| --- | --- |
| Mission Control | `http://127.0.0.1:8766` |
| Gateway / broker poznawczy | `http://127.0.0.1:8780` |
| Lokalny serwer modeli | `http://127.0.0.1:8772` |

Otwórz **Połączenie**, sprawdź adresy i użyj **Zapisz połączenie i sprawdź źródła**. Usługi muszą już działać i być osiągalne z procesu brokera. Zapisywanie konfiguracji nie uruchamia serwisów. Obsługiwany jest HTTP do literalnego adresu loopback z jawnym portem; `localhost`, zewnętrzny DNS, dane uwierzytelniające w URL i przekierowania są odrzucane. `workspace/runtime.json` przechowuje konfigurację. Opcjonalne ścieżki do plików tokenów są obsługiwane wyłącznie przez backend.

Statusy CONNECTED, PARTIAL, UNAVAILABLE i DISABLED wynikają z bieżących prób odczytu. Sam CONNECTED nie dowodzi przeprowadzenia inferencji ani wykonania misji. Domyślnie nie ma ciągłego pollingu. Checkbox włącza odświeżanie widocznych paneli co 10 sekund; zamknięcie pokładu je zatrzymuje. Błąd odczytu usuwa poprzednią migawkę z bieżącego renderowania. `focus_mission_id=null` pozostaje brakiem aktywnego wskazania; operator może osobno wybrać misję historyczną.

Odczyt `/process` przez istniejący Mission Control może synchronizować jego projekcję i zapisywać ją w bazie upstream. Adapter nie uznaje tego za uruchomienie lub aktywację misji. Sterowanie wymagające istniejącego operator control pozostaje w jego panelu źródłowym.

## LPCL: źródło, kompilacja i rejestracja

**Studio · kanoniczny RUN / PHASE** używa źródłowo przypiętego kompilatora. Można wczytać wzór, zapisać dokładną wersję programu, skompilować IR i obejrzeć kontrakty faz. Te operacje służą lokalnemu modelowaniu i nie rejestrują misji w LION.

**LION Panel · klucz=wartość / LPCL 1.2** odpowiada rzeczywistemu ingressowi gateway. Wczytaj **Wzór LPCL dla LION Panel**, uzupełnij program i wybierz **Sprawdź w LION Panel**. Rejestracja jest oddzielnym przyciskiem **Zarejestruj w Mission Control**. Adapter przekazuje dokładne źródło i sprawdza digest odpowiedzi. Upstream nadal wymaga poprawnego programu, kontraktów i aktualności źródeł. Rejestracja nie wywołuje aktywacji misji.

Przełączenie powierzchni zachowuje jej własny szkic; nie konwertuje tekstu między dialektami. Zmiana bajtów programu oznacza zmianę source digest. Gdy wynik rejestracji jest niejednoznaczny, odczytaj Mission Control przed ponownym wysłaniem programu.

## Flota i modele jako artefakty

W **Flota** wybierz misję i sprawdź rzeczywiście odczytane drony i workery. **Wstaw flotę jako artefakty 3D** wprowadza do modelu źródłowo oznaczone obiekty, stany i relacje. Dron logiczny, pod/workload workera i material process gateway mają odrębne tożsamości. Licznik zadanej floty nie tworzy sam z siebie obserwowanych instancji. Zniknięcie obiektu z następnej obserwacji jest oznaczane, z zachowaniem wcześniejszych referencji i relacji projektu.

**Nowy dron logiczny** i **Nowy worker** tworzą projektowane artefakty z 14 ścianami, kontraktem, portami i klasą `DESIGNED_OFFLINE`. Mogą być dodane bez połączenia z usługami. Nie powołują procesów. Pozycja, zawieranie, role i relacje mogą być dalej modelowane; zapisz projekt, aby zachować wynik. Provider i kontrakt wykonania muszą zostać jawnie związane przed użyciem przez CoreAPI.

W **Modele** kanał gateway korzysta z istniejącego routingu LION. Kanał lokalny wymaga ID zwróconego przez discovery i jawnego budżetu 16–2048 tokenów. **Wyślij przez broker LION** wykonuje żądanie dopiero po kliknięciu. Odpowiedź wraz z pochodzeniem pozostaje propozycją tekstową. Kontekst kolejnego wywołania obejmuje najwyżej trzy pełne wymiany i 48 KiB; długa odpowiedź nie jest po cichu obcinana i ponownie używana jako oryginalna rozmowa.

## Granice opisu i dalsza dokumentacja

W 0!n artefakt i relacja tworzą wspólną jednostkę modelowania. Zawieranie, poziom abstrakcji, topologia źródeł, kontrakt komunikacji i położenie na ekranie są osobnymi własnościami. Geometria wskazuje role i porty, a wywołanie musi przejść przez rzeczywisty binding, kontrakt, rewizję i broker. Projektowany worker, obserwowany worker i nadane uprawnienie wykonania mają różne źródła prawdy.

Przyrost R4 zachowano w [STUDIO_R4_PL.md](STUDIO_R4_PL.md), formalne rozdzielenie semantycznego payloadu 9D i transportu w [CORE_API_AND_ROUTING_R4_PL.md](CORE_API_AND_ROUTING_R4_PL.md), a założenia epistemiczne w [PHILOSOPHY_0N_PL.md](PHILOSOPHY_0N_PL.md). Instrukcja 200-stronicowa R3.1 opisuje wcześniejszy interfejs; niniejszy plik rozlicza zachowanie i nazwy R5. Testy transportu, modeli i renderera oraz odbiór rzeczywistych usług są osobnymi dowodami. Bieżący stan odbioru wydania należy odczytać z dołączonego raportu R5; niniejsza instrukcja nie ustanawia wyniku live PASS.
