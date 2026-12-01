# Rozwój i testowanie 0!n

Do zmiany Studio użyj kopii roboczej repozytorium. Pakiet wheel służy do instalacji aplikacji. Kopia robocza zawiera ponadto skrypty startowe, testy, narzędzia i materiały, na których Studio może analizować własny kod. Poniższe polecenia zakładają PowerShell w katalogu głównym projektu.

## Środowisko deweloperskie

Projekt deklaruje Python 3.11 lub nowszy. Do budowania używa `setuptools.build_meta` i setuptools w wersji co najmniej 68. Lista zależności wykonawczych Pythona w `pyproject.toml` jest pusta. Analizator JavaScript może dodatkowo uruchomić Node.js, a integracje modeli i usług potrzebują własnego środowiska. Przy braku Node moduł analizy przechodzi do ograniczonego rozpoznawania leksykalnego i zapisuje diagnozę w wyniku. [Metadane pakietu](../../pyproject.toml) · [Implementacja analizatora](../../src/lion_studio/source_structure.py)

```powershell
uv sync
$py = (Resolve-Path '.\.venv\Scripts\python.exe').Path
& $py -B .\run_studio.py
```

W PyCharm jako interpreter wybierz `.venv\Scripts\python.exe`, jako skrypt `run_studio.py`, a jako katalog roboczy korzeń projektu. Start bez argumentów sprawdza port 18765, tożsamość serwera, katalog źródeł i bazę. Jeśli zgadzają się z bieżącym projektem, otwiera przeglądarkę i kończy proces startowy kodem 0. Serwer działa dalej w procesie, który pierwotnie go uruchomił. Jawne argumenty uruchamiają standardową ścieżkę serwera. [Launcher](../../run_studio.py)

Do ręcznego sprawdzania zmian w interfejsie można uruchomić osobną instancję na wolnym porcie z nowym katalogiem danych. Poniższe wywołanie wyłącza automatyczny start usług i przeglądarki. Testowy interfejs będzie dostępny na `http://127.0.0.1:18766/`.

```powershell
$workspaceTest = Join-Path ([IO.Path]::GetTempPath()) ('0n-dev-' + [guid]::NewGuid())
& $py -B .\run_studio.py --workspace $workspaceTest --port 18766 --no-runtime --no-native-browser --no-browser
```

## Jak dobrać test

| Zmiana | Pierwszy test | Co sprawdza |
| --- | --- | --- |
| Start z IDE i ponowne użycie serwera | `tests/test_run_studio_existing_instance.py` | Dokładne powiązanie z projektem, zachowanie jawnych opcji oraz obsługę rzeczywistych błędów startu. |
| Składnia LPCL i kontrakty faz | `tests/test_studio_lpcl.py` | Wynik kanonicznej kompilacji, poprzedni dialekt, rozróżnienie skrótu tekstu i skrótu IR oraz zgodność plików z manifestem pochodzenia. |
| Publikacja artefaktu | `tests/test_studio_artifact_registry.py` | Historię rewizji i rozstrzygnięcie konkurencyjnych zapisów na SQLite. |
| Przenośna definicja projektu | `tests/test_project_definition.py` | Odtworzenie publicznych pól i geometrii oraz reguły kolizji z istniejącą rewizją. |
| Obserwacja projektu na żywo | `tests/test_live_workspace.py`, `tests/test_live_operator_overlay.py`, `tests/test_live_watch_git.py` | Generacje, pokrycie niepełnego odczytu, zachowanie ręcznych zmian oraz dowody sygnalizowane przez system plików i repozytorium. |
| Przegląd obserwacji źródeł przez LOCAL | `tests/test_supervision_agent.py` | Powiązanie inferencji z pokwitowaniem, ochronę prywatnych danych i wykrycie zmiany generacji jeszcze podczas odpowiedzi modelu. |
| Adapter usługi lub tożsamość rozmowy | `tests/test_runtime_bridge.py`, `tests/test_studio_r8_2_conversations.py` | Kontrakt żądania i odpowiedzi, tożsamość rozmowy i zachowanie przy powtórzeniu. |
| Indeksowanie kodu źródłowego | `tools/test_index_sources.py` | Odczyt struktury bez wykonania analizowanego kodu, skróty plików i oznaczenie luk w odczycie. |
| Powiązanie dokumentu ze źródłem lub zmiana nazwy symbolu | `tests/test_studio_documentation_r8.py` | Odczyt mapy, utworzenie powiązania, wykrycie rozbieżności bajtów lub sygnatury i zachowanie wcześniejszej rewizji. |
| Ewolucja procesu lub wybór kandydata | `tests/test_studio_evolution.py`, `tests/test_studio_artifact_evolution.py` | Powtarzalność symulacji, dane wejściowe następnej generacji i wpływ niezgodnego odczytu. |
| Publikacja zmian źródeł | `tests/test_meta_sbom_problem_publication.py`, `tests/test_git_finalization_r95.py` | Zatrzymanie na decyzji operatora, ponowienie zapisu oraz końcowy stan Git. |

Trzy zestawy można uruchomić z publicznych źródeł po `uv sync`. W sprawdzonej kopii przeszło wszystkich 39 przypadków.

```powershell
foreach ($suite in 'test_studio_lpcl.py', 'test_studio_artifact_registry.py', 'test_run_studio_existing_instance.py') {
    & $py -B -m unittest discover -v -s tests -p $suite
    if ($LASTEXITCODE -ne 0) { throw "Błąd zestawu $suite" }
}
```

Szerszą regresję uruchamia polecenie `& $py -B .\run_checks.py`. Runner dodaje `src` i `tools` do ścieżek importu, także dla potomnych interpreterów. Odkrywa `tests/test_*.py`, dołącza test indeksatora z `tools`, a następnie oblicza geometrię referencyjną o 24 wierzchołkach, 36 krawędziach i 14 ścianach. Niektóre historyczne próby wymagają prywatnych zapisów, w tym `context_receipt_live_r16_7_6.json` i `saas_readiness_incident_r16_9_20.json`. Publiczne repozytorium ich nie zawiera. Wynik szerszej regresji zależy więc od dostępności jej danych wejściowych. Weryfikację połączenia z modelem wykonuje się oddzielnie. Jej wynik obejmuje identyfikator żądania, odbiór odpowiedzi i odczyt tej odpowiedzi w pierwotnym wątku. [Runner](../../run_checks.py) · [Geometria](../../tools/geometry_profile.py)

Siedem zestawów `test_upgrade_installer_*` sprawdza aktualizacje R14, R15, R15.1, R15.2, R16, R16.1 i R16.2. Każdy odczytuje własny skrypt wejściowy z katalogu paczki, np. `APPLY_R14.py` lub `APPLY_R16_2.py`. Do odtworzenia tych prób potrzebne są oryginalne skrypty z właściwych paczek. Tych siedmiu plików brakowało już w bazowym commicie `f73b4cf`. Zakres pozostałych zachowanych skryptów i manifestów podaje [wykaz archiwum wydań](../../archive/releases/README.md).

## Budowa i sprawdzenie wheel

Do wydania pobierz treść wskazanego commita przez `git archive`. Osobny katalog zapobiega dołączeniu lokalnych plików pasujących do wzorców zasobów pakietu, np. roboczego skryptu w `web/`. Poniższe polecenia tworzą sdist, budują wheel z tego sdist i porównują jego zasoby z wyeksportowanymi źródłami.

```powershell
$wydanie = New-Item -ItemType Directory -Path (Join-Path $env:TEMP ('0n-release-' + [guid]::NewGuid()))
$zrodla = Join-Path $wydanie.FullName 'source'
$wynik = Join-Path $wydanie.FullName 'dist'
$zip = Join-Path $wydanie.FullName 'source.zip'
git archive --format=zip "--output=$zip" HEAD
if ($LASTEXITCODE -ne 0) { throw 'Błąd eksportu drzewa Git' }
Expand-Archive -LiteralPath $zip -DestinationPath $zrodla
uv build --sdist --out-dir $wynik $zrodla
if ($LASTEXITCODE -ne 0) { throw 'Błąd budowy sdist' }
$sdist = Get-ChildItem -LiteralPath $wynik -Filter '*.tar.gz'
uv build --wheel --out-dir $wynik $sdist.FullName
if ($LASTEXITCODE -ne 0) { throw 'Błąd budowy wheel' }
$wheel = Get-ChildItem -LiteralPath $wynik -Filter '*.whl'
& $py -B (Join-Path $zrodla 'tools/check_studio_wheel.py') $wheel.FullName
if ($LASTEXITCODE -ne 0) { throw 'Błąd kontroli zasobów wheel' }
```

Kontrola porównuje rzeczywiste bajty interfejsu, danych aplikacji, parsera Acorn oraz dokumentów pochodzenia z tymi w archiwum wheel. Brak zasobu, jego powtórzenie lub zmiana treści kończy sprawdzenie błędem. Do wydania trafia atlas `ai_platform_architecture.public.json.gz`. Jeżeli na komputerze deweloperskim istnieją prywatny atlas, zapis zdarzenia w moście, lokalna konfiguracja wdrożenia lub skrypt właściciela przeglądarki, kontrola porównuje z nimi także zawartość archiwum. Wykrywa przeniesienie identycznych bajtów pod inną nazwą. Stare pliki prywatne pozostawione w katalogu wynikowym powodują przerwanie kolejnego budowania. W takim przypadku zbuduj pakiet w świeżej kopii źródeł. [Kontrola pakietu](../../tools/check_studio_wheel.py) · [Warunki budowania](../../src/lion_studio/_public_build.py)

W próbie z 30 listopada 2026 r. kontrola wykryła sześć pominiętych zasobów w starszej konfiguracji. Po poprawce oba warianty, czyste źródła publikacji oraz izolowana kopia z prywatnymi danymi operatora, przeszły sprawdzenie 89 zasobów. W obu archiwach nie było żadnego z dwóch prywatnych plików. Zainstalowana kopia na Windows wczytała publiczny atlas, uruchomiła UI, zwróciła `ok: true` w `/api/health`, skompilowała domyślny program LPCL i przetworzyła próbkę JavaScript przez Acorn 8.18.0. Próba używała tymczasowej bazy i opcji `--no-runtime`.

Dystrybucja udostępnia polecenia `lion-polyhedral-studio` i `lion-polyhedral-demo`. W instalacji samego wheel, bez korzenia źródłowego, Studio oznacza własny projekt jako `SOURCE_ROOT_NOT_CONFIGURED`. Do przeglądania i rozwoju kodu Studio, pracy ze skryptem `r24_conversations.py` oraz profilami wdrożeniowymi użyj checkoutu. [Obsługa katalogu źródeł](../../src/lion_studio/self_workspace.py)

## Wersje, wyniki i zmiany

1. Ustal bazowy commit, właściciela zmienianego zachowania i test z tabeli. Dla zmiany kontraktu sprawdź wcześniejsze dane, powtórzenie operacji i warunki odrzucenia. W modelu dokumentacji powiąż rzeczywisty symbol z plikiem w `docs/model/`. Po edycji przypiętego dokumentu lub źródła odczytaj wynik audytu i zapisz nową rewizję po przeglądzie. [Model dokumentacji](../model/README.md)
2. Opisz zachowanie dla użytkownika w odpowiednim rozdziale podręcznika. Gdy zmienia się właściciel operacji, zaktualizuj także [architekturę](architektura.md). Zmianę trasy HTTP lub zakresu źródeł odzwierciedl w generowanym indeksie. W checkoutcie dodaj nowe pliki do indeksu Git, następnie wykonaj `python docs/podrecznik/generuj_indeks.py . docs/podrecznik/indeks-zrodel-api.json` i obejrzyj różnice.
3. Wykonaj wybrane regresje. Po zmianie zasobów aplikacji zbuduj wheel i uruchom kontrolę jego zawartości. Sprawdź `git diff --cached --name-status` przed commitem i zachowaj liczbę testów, błędy lub pominięcia w wyniku rzeczywistego przebiegu. Dzienniki operatora zapisuj w jego katalogu danych.
4. Po opublikowaniu źródeł porównaj `git rev-parse HEAD` z pierwszą kolumną wyniku `git ls-remote origin refs/heads/main` dla wydania z `main`. Po wdrożeniu sprawdź stan nowego przebiegu startowego i jego `run_id`. [Nadzór](NADZOR.md)

Wersja pakietu zadeklarowana w metadanych setuptools wynosi `0.16.9.post55`. Serwer w tej rewizji podaje `16.9.69-rc3` w `/api/health`. W zgłoszeniu błędu warto zapisać commit, wersję Pythona, obie wersje aplikacji, użyte polecenie oraz najmniejszy test odtwarzający problem. Przy zmianie kontraktu opisz także zachowanie dla wcześniejszych danych oraz ponowienia tej samej operacji. W przykładach i zgłoszeniach używaj danych syntetycznych. Aktywny workspace zawiera m.in. historię rozmów, bazy i konfigurację połączeń. [Metadane dystrybucji](../../pyproject.toml) · [Serwer Studio](../../src/lion_studio/server.py)

## Inwentaryzacja repozytorium

Z korzenia checkoutu wykonaj `python run_checks.py --repository`. Polecenie sprawdza klasyfikację plików commita `HEAD`, porównuje zapisany indeks źródeł z roboczą kopią oraz uruchamia testy inwentarza, powiązań dokumentacji i ewolucji. Wykonaj tę kontrolę również po utworzeniu commita, aby sprawdzić ostateczny układ plików przeznaczonych do publikacji.

Do sprawdzenia konkretnego wydania wybierz commit, zapisz jego pełny spis poza katalogiem roboczym i zweryfikuj raport dla tej samej rewizji. [Narzędzie inwentaryzacji](../../tools/repository_inventory.py)

```powershell
$rev = git rev-parse HEAD
$raport = Join-Path $env:TEMP "0n-repo-$rev.json"
python tools/repository_inventory.py --root . --ref $rev --output $raport
python tools/repository_inventory.py --root . --ref $rev --verify $raport
```

Inwentarz Git obejmuje pojedyncze pliki z wybranego drzewa, ich role, rozmiary i identyfikatory. Przykładowo kod wykonawczy należy do `src/`, testy do `tests/`, a instrukcje utrzymaniowe do `docs/podrecznik/`. Dla pliku nowego rodzaju sprawdź klasyfikację narzędzia. Wynik `--summary` ułatwia porównanie liczebności grup między rewizjami. Opcja `--check` stosuje reguły układu bieżącego repozytorium i kończy pracę kodem 1, gdy znajdzie naruszenie. Opcja `--verify` umożliwia sprawdzenie zgodności raportu także dla wcześniejszych układów katalogów.

Historyczne instalatory `APPLY_*` mają miejsce w `archive/releases/installers/`, a manifesty przeniesionych wydań w `archive/releases/manifests/`. Podczas odtwarzania dawnej aktualizacji sprawdź instrukcję dla jej numeru i użyj układu plików rozpakowanej paczki. Działające wejścia Studio, profile, zasoby dystrybucji i ich testy mają osobne miejsca w bieżącym drzewie. Zakres dystrybucji Pythona definiują [pyproject.toml](../../pyproject.toml) i [MANIFEST.in](../../MANIFEST.in). Wheel służy do uruchomienia aplikacji, archiwum sdist do budowy wheel, a checkout do pracy nad źródłami i pełnym zestawem testów.

Lokalny audyt obejmuje pliki znajdujące się obecnie na dysku, w tym pliki ignorowane i nieśledzone. Polecenie poniżej zapisuje lokalny raport poza checkoutem. Zawiera prywatne nazwy i ścieżki stanowiska. Do porównania wydań udostępniaj raport z drzewa Git. [Audyt kopii roboczej](../../tools/local_checkout_inventory.py)

```powershell
$lokalnyRaport = Join-Path $env:TEMP ('0n-stanowisko-' + [guid]::NewGuid() + '.json')
python tools/local_checkout_inventory.py --root . --output $lokalnyRaport
```
