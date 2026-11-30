# Aktualizacja istniejącego 0!n do Studio R7

W przykładach historycznych `OPERATOR` oznacza konto właściciela instalacji. Przed użyciem polecenia wstaw właściwą nazwę konta i ścieżkę profilu.

R7 zachowuje projekt PyCharm, dotychczasowe modele i funkcje Studio. Dodaje wspólną bazę `workspace/studio.sqlite3`, rejestr artefaktów, relacji i analiz, własną przestrzeń źródłową aplikacji, rozdzielone grafy wersji oraz przygotowanie kandydata aplikacji. Domyślnym celem aktualizatora jest `C:\Users\OPERATOR\PycharmProjects\0!n`. Jeśli projekt jest gdzie indziej, podaj jego rzeczywistą ścieżkę przez `-Target`.

## 1. Zapisz pracę, zatrzymaj procesy i zachowaj dane

Zapisz modele i pliki w PyCharm. Wyeksportuj potrzebny szkic, jeżeli nie można go jeszcze zapisać. Zatrzymaj Studio w konsoli PyCharm oraz niezależny broker, jeśli używa tego samego workspace. Zamknięcie karty przeglądarki nie zatrzymuje serwera. Sprawdź również, czy inna karta lub konfiguracja nie korzysta z drugiego procesu.

Przed pierwszym uruchomieniem R7 zrób pełną kopię używanego katalogu danych do osobnego miejsca. Domyślnie jest to `C:\Users\OPERATOR\PycharmProjects\0!n\workspace`; jeżeli uruchamiasz aplikację z `--workspace`, skopiuj wskazany tam katalog. Kopiuj cały folder przy zatrzymanych procesach, nie wybrane pliki `.sqlite3`. Ewentualne pliki WAL i towarzyszące są częścią stanu. Kopię przechowaj poza projektem i nie używaj jej jako aktywnego workspace.

Ta kopia jest potrzebna niezależnie od kopii plików kodu wykonywanej przez instalator. Instalator nie migruje danych, natomiast pierwszy start R7 zmienia aktywny `studio.sqlite3`. Rollback instalatora przywraca kod, nie przywraca automatycznie workspace do stanu sprzed migracji.

## 2. Rozpakuj kompletne wydanie obok projektu

Rozpakuj pakiet R7 do osobnego folderu, np. `D:\Aktualizacje\0n-Studio-R7`. Nie rozpakowuj go na istniejący projekt i nie uruchamiaj drugiej aplikacji z folderu aktualizacji. W kompletnym pakiecie muszą być m.in. `APPLY_R7.ps1`, `install_upgrade.py`, `UPGRADE_MANIFEST.json` i `run_studio.py`.

Otwórz PowerShell w tym rozpakowanym folderze. Skrypt korzysta najpierw z interpretera projektu `.venv\Scripts\python.exe`, a następnie szuka dostępnego Pythona 3.11 lub nowszego. Jeśli trzeba wskazać interpreter ręcznie, użyj `-PythonExe` z dokładną ścieżką z konfiguracji PyCharm.

## 3. Najpierw odczytaj plan

Dla domyślnego celu:

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\APPLY_R7.ps1
```

Dla innego projektu i jawnego interpretera:

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\APPLY_R7.ps1 -Target 'D:\Projekty\0!n' -PythonExe 'D:\Python312\python.exe'
```

W drugim poleceniu zastąp obie przykładowe ścieżki rzeczywistymi. `-ExecutionPolicy Bypass` dotyczy tylko tego procesu PowerShell; skrypt nie zmienia trwale polityki systemowej. Bez `-Apply` aktualizator sprawdza pakiet i przygotowuje plan, ale nie zapisuje zarządzanych plików projektu.

Przeczytaj cel, listę plików do zmiany, konflikty i zachowywane ścieżki. Celem ma być istniejący projekt PyCharm, a nie folder rozpakowanej aktualizacji. Instalator zachowuje m.in. `.git`, `.idea`, `.venv`, `uv.lock`, `workspace`, `results`, `.0n-migration.json`, istniejące `docs/legacy-lion` i pliki użytkownika spoza manifestu. Lista zachowanych ścieżek w rzeczywistym planie jest rozstrzygająca.

Konflikt oznacza lokalną zmianę wymagającą porównania. Nie usuwaj pliku ani nie wymuszaj nadpisania, aby wyczyścić raport. Zachowaj lokalne bajty i uzgodnij zmianę z wersją wydania. Dopiero wtedy ponów plan. Zastany stary `MANIFEST.json` może zawierać nieaktualny numer wydania; instalator R7 używa przypięć rzeczywistych bajtów zaakceptowanej podstawy, a nie samej etykiety wersji.

## 4. Zastosuj i sprawdź wynik

Po poprawnym planie bez nierozstrzygniętych konfliktów:

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\APPLY_R7.ps1 -Apply
```

Jeżeli w planie użyto `-Target` lub `-PythonExe`, podaj te same opcje także z `-Apply`. Skrypt ponawia kontrolę, zapisuje kopię zmienianych plików i po instalacji sprawdza zgodność zarządzanych hashy. Zanotuj podaną ścieżkę kopii w `.lion-upgrade-backups` oraz katalog logów. Domyślny katalog logów znajduje się pod `%TEMP%\0n-studio-upgrade-r7`, w osobnym podfolderze przebiegu; zawiera plan, wynik stosowania i weryfikację.

Nie uruchamiaj Studio w trakcie aktualizacji. Przy błędzie przeczytaj wynik i logi. Bez potwierdzonego końca nie zakładaj, że wszystkie pliki zostały zmienione. Zachowaj kopię i dziennik operacji przed kolejną próbą.

## 5. Pierwszy start i migracja wspólnej bazy

Uruchom `run_studio.py` z dotychczasowego projektu PyCharm z tym samym workspace i interpreterem. Domyślny adres to `http://127.0.0.1:18765`; inny port może wynikać z zapisanych argumentów. Po starcie odśwież przeglądarkę przez **Ctrl+F5**. Nie uruchamiaj równolegle drugiej instancji tylko dlatego, że pierwszy odczyt dużego katalogu trwa dłużej.

R7 używa jednego aktywnego pliku `studio.sqlite3`. Przy pierwszym dostępie importuje znane trwałe tabele z dawnych `architecture.sqlite3`, `knowledge.sqlite3`, `readings.sqlite3`, `control.sqlite3`, `broker.sqlite3` i `routing.sqlite3`. Import jest transakcyjny, uwzględnia zatwierdzone dane WAL, zachowuje oryginalne pliki i odbudowuje projekcje wyszukiwania. Ponowne otwarcie nie duplikuje danych.

Stare pliki pozostają kopiami historycznymi, a aktywne operacje R7 trafiają do wspólnej bazy. Nie uruchamiaj równolegle R6 zapisującego do starych baz. Późniejsza zmiana takiej bazy daje diagnostykę `LEGACY_CHANGED_NOT_REIMPORTED`; nie następuje automatyczny reimport. Konflikt lub uszkodzone dane zatrzymują migrację i wycofują jej zmiany. Nie naprawiaj tego przez kasowanie źródłowej bazy — zachowaj workspace, odczytaj komunikat i porównaj wskazane dane.

Wspólna baza i zakres **Bazy artefaktów** są różne. Automatyczna synchronizacja rejestru obejmuje artefakty i relacje zapisanych projektów, węzły i relacje pełnych katalogów, przyjęte głowy odczytów `reading_heads` oraz opisy i algorytmy wiedzy. Programy LPCL, brokerowe bindings/plans/runs oraz routingowe runs/meta i receipts pozostają w tej samej `studio.sqlite3` i są dostępne w dotychczasowych panelach, lecz nie mają jeszcze automatycznych tożsamości ani członkostw rejestru. Można utworzyć ich ręczny opis przez API `put` z `sources`; nie zapewnia to automatycznego odświeżania źródła. Brak takiego rekordu w wyszukiwarce artefaktów nie oznacza utraty programu lub dziennika podczas migracji.

Pierwsze uruchomienie tworzy własną przestrzeń Studio jako projekt, zachowując dotychczasowe projekty w wyborze. Jawnie ustawiony projekt startowy pozostaje preferencją. **Moje Studio → Ustaw bieżący projekt jako startowy** przyjmuje zapisany projekt; zapisz albo zachowaj szkic przed zmianą. **Odśwież samoopis — podgląd** tworzy nową projekcję źródłową, bez nadpisania projektu i kodu.

## 6. Krótki odbiór operatora

Po aktualizacji wykonaj następujący przepływ:

1. Otwórz znany projekt i sprawdź jego model, rewizję oraz historię. Wykonaj znaną operację, np. walidację lub symulację, i porównaj oczekiwany wynik.
2. Otwórz **Baza artefaktów → Artefakty**, wyszukaj obiekt, przejrzyj źródła, **Relacje**, **Analizy** i **Historię**. Paginacja rejestru jest niezależna od limitu sceny.
3. Na własnym rekordzie użyj **Edytuj deklarację**, zapisz i sprawdź kolejną rewizję. Uruchom analizę, zmień rekord i odczytaj jej aktualność. Analizy są deterministycznym opisem struktury, sąsiedztwa lub pochodzenia, nie dowodem pełnej semantyki.
4. Otwórz wycinek w 3D i wróć do poprzedniego widoku. Jawne scalenie edycji rejestru rozlicza przypięcia; sam ruch bryły nie zmienia bajtów źródła.
5. W **Wersje i Git** użyj **Odczytaj lokalne wersje Git**. Dotyczy to korzenia uruchomionego Studio. Brak repozytorium lub commita powinien dać jawną niedostępność, a nie fikcyjną historię.
6. W **Moje Studio** sprawdź projekt startowy, jawnie odśwież podgląd samoopisu, otwórz go i wróć. Następnie zrestartuj serwer i sprawdź odtworzenie zapisanych danych.

**Utwórz kandydata aplikacji** przygotowuje przez istniejący broker kopie dozwolonych źródeł UTF-8 i manifest, z receiptem i readbackiem. **Otwórz Kod / plan** prowadzi do dokładnego bindingu. PREPARED nie oznacza uruchomienia ani podmiany aplikacji. Wynik jawnie raportuje brak zasobów binarnych, np. katalogu `.json.gz`, i nie deklaruje kompletnej uruchamialnej dystrybucji. Nie uruchamiaj ani nie wdrażaj takiej kopii na podstawie samego statusu przygotowania.

## 7. Wycofanie kodu i odtworzenie danych to dwa działania

Zatrzymaj Studio i powiązane procesy. W folderze wydania odczytaj plan rollbacku dla rzeczywistej kopii utworzonej przez instalator:

```powershell
python .\install_upgrade.py --rollback 'C:\Users\OPERATOR\PycharmProjects\0!n\.lion-upgrade-backups\NAZWA_KOPII'
```

Po sprawdzeniu planu powtórz polecenie z `--apply`, używając właściwego interpretera. Jeśli plik zmienił się po aktualizacji, rollback zatrzyma się, aby nie zniszczyć późniejszej pracy. Zapisz tę zmianę i rozstrzygnij ją przed ponowieniem.

Rollback kodu nie cofa migracji danych. Jeśli trzeba wrócić także do stanu workspace sprzed pierwszego startu R7, zachowaj bieżący folder pod inną nazwą i odtwórz pełną wcześniejszą kopię w oryginalnym miejscu, przy zatrzymanych procesach. W ten sposób pozostaje także późniejszy stan R7 do porównania. Przywrócenie dawnej kopii oznacza powrót danych do chwili jej wykonania; potrzebne późniejsze modele najpierw wyeksportuj i zachowaj osobno.

## 8. Dokumentacja i zakres sprawdzenia

Metaforma i granice implementacji: [ARTIFACT_META_FORM_R7_PL.md](ARTIFACT_META_FORM_R7_PL.md). Jeden dalszy prompt badawczo-wykonawczy: [PROMPT_BADAWCZO_WYKONAWCZY_0N_R7_PL.md](PROMPT_BADAWCZO_WYKONAWCZY_0N_R7_PL.md). Dokumenty R6/R5 zachowują opis poprzednich funkcji i epok.

W tym przyroście potwierdzono migrację na izolowanej kopii przekazanych danych, testy rejestru i kontrolowane przygotowanie kandydata. Nie deklaruje to przeprowadzenia aktualizacji na komputerze użytkownika ani wykonania instalatora w Windows. Wyniki konkretnego wydania należy odczytywać z dołączonych raportów; obecność skryptu PowerShell nie jest świadectwem jego uruchomienia na danym stanowisku.
