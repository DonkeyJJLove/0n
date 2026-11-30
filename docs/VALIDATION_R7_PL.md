# Odbiór techniczny Studio R7

Wydanie: 0.7.0, 18 października 2026. Podstawa: rzeczywiste bajty przekazanego archiwum `0!n.zip`, a nie zastana etykieta `MANIFEST.json`. Wszystkie zmiany i próby instalacji wykonano na kopiach. Nie zmieniano projektu uruchomionego na komputerze użytkownika.

## Co zmienia wydanie

Siedem dotychczasowych magazynów otrzymuje jeden aktywny plik `workspace/studio.sqlite3`. Zachowane tabele nadal mają swoich właścicieli: model projektu, katalog źródłowy, wiedza, odczyty, LPCL, broker plikowy i routing. Wspólna trwałość nie scala ich uprawnień ani historii w jeden rodzaj zdarzenia. Sześć dawnych plików jest importowanych transakcyjnie; oryginały pozostają niezmienione.

Nowy `ArtifactRegistry` przechowuje tożsamości, rewizje, relacje, członkostwa źródłowe, analizy i odrębną historię geometrii. Projekcja sceny nie zastępuje pełnej bazy. Stronicowanie pozwala dotrzeć do rekordów spoza widoku; scena jest ograniczona do 450 obiektów. Zmiana źródła nie nadpisuje ręcznie utrzymywanej głowy artefaktu. Stare analizy pozostają dostępne ze stanem nieaktualności, gdy zmieniły się ich zależności.

Automatyczne odwzorowanie obejmuje zapisane artefakty i relacje projektów, pełne katalogi, przyjęte głowy odczytów oraz opisy i algorytmy wiedzy. Programy LPCL i dzienniki brokera/routingu mają już wspólną trwałość oraz dotychczasowe panele; ich automatyczne tożsamości rejestrowe pozostają następnym przyrostem. Ręczny opis z referencją źródłową nie jest automatycznym adapterem.

## Mapa implementacji

| Moduł | Odpowiedzialność |
|---|---|
| `workspace_db.py` | Połączenie z jedną SQLite, WAL, import dawnych tabel, kontrola kolizji i diagnostyka zmienionych kopii historycznych |
| `artifact_registry.py` | Wersjonowany rejestr, synchronizacja źródeł, analizy, relacje, projekcje i atomowe scalanie edycji |
| `self_workspace.py` | Projekt startowy Studio, zachowanie ręcznej pracy, jawny odczyt źródeł i podgląd nowej migawki |
| `version_organization.py` | Lokalny graf commitów i referencji Git, odrębny od historii artefaktów |
| `foundations.py` i `configs/artifact-metaform.json` | Wersjonowane deklaracje fundamentu: aplikacja, metaforma, profile, pamięć, analiza i proces rozwoju |
| `spawn.py` | Przygotowanie ograniczonej kopii źródeł przez istniejący broker, manifest i odczyt kontrolny |
| `routing_broker.py` | Niezależny routing, także jawny provider `studio.spawn.prepare` |
| `web/artifact-registry.js` i `.css` | Przeglądanie i edycja bazy, wersje, analizy, własny workspace i kandydat aplikacji |
| `install_upgrade.py` i `APPLY_R7.ps1` | Plan, kontrola konfliktów, kopia zarządzanych plików, apply i rollback kodu |

Zachowano deklaracje funkcji i klas zastanego `src`; porównanie AST nie wykazało usunięć. Jest to kontrola ciągłości interfejsu, a nie samodzielny dowód zgodności zachowania.

## Sprawdzone przypadki

Testy rejestru obejmują konkurencyjny zapis, źródłowe przypięcia, ręczne przejęcie opisu, wycofanie i zastąpienie obiektu, nieaktualność analiz, duży katalog, paginację, uszkodzone odczyty i atomowe wycofanie niepoprawnej ramy. Test edycji 3D sprawdza cały zapis przy jednym nieaktualnym przypięciu: żadna część takiej operacji nie zostaje przyjęta. Zmiana położenia lub obrotu zapisuje geometrię bez nowej rewizji znaczenia. Źródłowe bindingi CoreAPI na kaflu i porcie pozostają referencjami i nie stają się aktywnymi wywołaniami.

Testy samoopisu sprawdzają ponowne otwarcie z zachowaniem edycji i wybranego projektu startowego, odczyt filesystem/Git bez zmiany źródła lub HEAD oraz podgląd odświeżenia bez nadpisania projektu. Pełny statyczny graf wywołań jest przechowywany w przypiętej migawce katalogu. Scena zawiera liczbę krawędzi i referencję z hashem. Regresja z 3000/3001 zagnieżdżonymi krawędziami potwierdza zachowanie pełnych danych i poprawną symulację algorytmu; ponowne osadzenie pełnego grafu w scenie kontrolnie odtwarza odmowę budżetu JSON.

Testy Git używają rzeczywistych tymczasowych repozytoriów. Sprawdzają rodziców commitów, ucięcie widoku, tagi anotowane i lekkie, referencję do obiektu innego niż commit oraz odmowę przypisania repozytorium nadrzędnego do zwykłego podkatalogu. Odczyt nie wykonuje fetch ani checkout.

Testy spawnu sprawdzają zgodność bajtów i SHA, limity, wyłączenia, dowiązania, ochronę edycji kandydata, retry po restarcie, wznowienie po przygotowaniu planu, kompensację błędu i odszukanie pierwotnego planu po ponad 200 innych planach. Wszystkie materialne zapisy przechodzą przez istniejące `create_binding`, `propose` i `execute`. Status PREPARED nie oznacza uruchomienia procesu ani podmiany bieżącego Studio.

Rzeczywisty serwer HTTP i klient w tym samym środowisku przeszły przepływ: projekt startowy → odświeżenie → dokładna rewizja katalogu → rejestr → relacja → projekcja → edycja → konflikt → analiza → kandydat z receiptem. Sprawdzono odmowy tokenu, Origin i Host. Moduły JavaScript przeszły kontrolę składni oraz test DOM/API obejmujący 37 wywołań, zachowanie szkicu przy konflikcie, historię tylko do odczytu, domyślny projekt i przejścia panelu.

Geometria referencyjna: 24 wierzchołki, 36 krawędzi, 14 ścian, charakterystyka Eulera 2; każda krawędź należy do dwóch ścian. Osobno przeszły testy narzędzia indeksowania źródeł. Zestawienie liczby testów i ostatecznych wyników znajduje się w `reports/R7_VALIDATION.json`.

## Próba na przekazanych danych

Na izolowanej kopii workspace porównano liczby i hashe wierszy, łącznie z rowid, w 17 trwałych tabelach. Zachowano obie historie projektów, pięć migawek katalogowych i istniejące przebiegi routingu. Weryfikacja integralności SQLite oraz łańcuchów historii przeszła. Stare pliki baz pozostały bitowo niezmienione.

Rejestr udostępnił wszystkie 49 398 członkostw katalogowych; sprawdzono ostatnią stronę zapytania i pięć próbek pełnych payloadów. Pierwsza synchronizacja trwała około 30,3 s, a pominięcie sześciu niezmienionych ram około 0,01 s w środowisku próby. Są to pomiary jednej kopii, nie gwarantowane czasy na komputerze użytkownika. Próba nie oznacza wykonania wszystkich możliwych migracji starych wersji LION.

Instalator sprawdzono na czterech kopiach: rzeczywistym archiwum użytkownika oraz kanonicznych R4, R5 i R6. Sprawdzono niezerowy plan zmiany, zgodność zarządzanych plików, zachowanie nieobjętych aktualizacją danych, odmowę konfliktu, ponowne apply bez zapisów i dokładny rollback. Rollback instalatora przywraca kod; nie odwraca późniejszych operacji w bazie. Przed pierwszym uruchomieniem należy zachować pełną kopię zamkniętego workspace, zgodnie z instrukcją aktualizacji.

## Granice odbioru

Nie wykonano skryptu PowerShell w Windows ani aktualizacji na docelowym stanowisku PyCharm. Przeglądarka testowa nie mogła połączyć się z lokalnym serwerem (`ERR_CONNECTION_REFUSED` między środowiskami); wygląd sceny, WebGL i obsługa myszy wymagają odbioru operatora. Test DOM/API nie jest testem renderowania 3D.

Spawn przygotowuje dopuszczone pliki tekstowe UTF-8. Nie kopiuje binarnego atlasu `.json.gz` i nie deklaruje kompletnej uruchamialnej dystrybucji. Nie generuje nowego kodu, nie aktywuje kandydata i nie uruchamia samoczynnej przebudowy LION. Integracje runtime zachowują istniejące kontrakty; ich lokalne testy nie potwierdzają dostępności zewnętrznej instalacji.

Formaty R7 stanowią wdrożony fundament oraz jawny zakres następnych badań. Nie ma tu dowodu matematycznej optymalności ośmiościanu ściętego, pełnego rozumienia semantyki dowolnego obiektu ani nieograniczonego samorozwoju. Kryteria sprawdzania tych tez zawiera dołączony prompt badawczo-wykonawczy.
