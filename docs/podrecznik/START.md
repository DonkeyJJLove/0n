# Pierwsze uruchomienie Studio 0!n

Studio jest lokalną aplikacją z interfejsem przeglądarkowym. Możesz utworzyć projekt, zbudować graf artefaktów, zweryfikować połączenia i zapisać wynik na własnym komputerze. Rozmowy z modelami oraz wykonywanie misji wymagają dodatkowych usług. Ten przewodnik prowadzi przez start, test gotowości oraz utworzenie projektu po odblokowaniu pracy.

## Windows i PowerShell

Do uruchomienia źródeł potrzebujesz Pythona 3.11 lub nowszego. W deklaracji pakietu rdzeń nie ma zewnętrznych zależności Pythona. Komendy wykonaj w katalogu zawierającym `run_studio.py`, `src` i `specs`. Po świeżym pobraniu repozytorium utwórz środowisko, wybierając zainstalowaną wersję interpretera.

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -B .\run_studio.py --no-runtime --no-native-browser
```

Pierwsza komenda jest potrzebna przy tworzeniu nowego środowiska. Druga uruchamia edytor z wyłączonym startem usług profilu i transportu SaaS. Okno terminala utrzymuje serwer. Otwórz w przeglądarce **http://127.0.0.1:18765/**. Przy pierwszym uruchomieniu Studio tworzy lokalny workspace i projekt opisujący kod aplikacji. W tym samym terminalu `Ctrl+C` zatrzymuje uruchomioną instancję.

Aby pracować ze skonfigurowanymi wcześniej usługami na własnym stanowisku, po zakończeniu powyższego procesu uruchom z katalogu projektu:

```powershell
.\.venv\Scripts\python.exe -B .\run_studio.py
```

W PyCharmie wybierz interpreter projektu `.venv\Scripts\python.exe`, plik `run_studio.py` i katalog projektu jako katalog roboczy. Zwykły **Run** bez dodatkowych argumentów rozpoznaje wcześniej uruchomioną instancję dla tego samego katalogu źródeł i domyślnej bazy. W takim przypadku launcher otwiera jej adres i może zakończyć się kodem 0 od razu. Na stanowisku ze środowiskiem projektu dostępny jest także skrypt `START_0N.ps1`.

## Wynik testu startowego

Podczas rozruchu aktywny jest panel **Projekt i pliki**. Pokazuje etap pracy i wyniki poszczególnych prób. Po przejściu testów Studio wczytuje wybrany projekt, a następnie udostępnia scenę. Kliknij wskaźnik, by odczytać wynik i przyczynę blokady. Operacje robocze wymagają pozytywnego wyniku testu. Przy uruchomieniu z opcją `--no-runtime` usługi profilu muszą już działać, aby ich testy mogły się powieść. Do diagnostyki blokady możesz użyć interfejsu uruchomionego Studio. [Nadzór i test startowy](NADZOR.md)

## Osobny projekt demonstracyjny

Po uzyskaniu `READY` wybierz **Nowy projekt**. W polu **Punkt wyjścia** wybierz szablon demonstracyjny `demo`, nadaj projektowi nazwę i zatwierdź. W drzewie zobaczysz „Etap A · producent”, „Etap B · plan ×2” i odbiorców warunkowych. Kliknij **Sprawdź model**, a potem **Symuluj**. Na dole przełącz się na **Walidacja** albo **Symulacja** i odczytaj wynik. **Zapisz** utrwala zmiany projektu. Historię i eksport omawia [podręcznik operatora](OBSLUGA.md).

![Scena projektu demonstracyjnego z bryłami, inspektorem obiektu i drzewem projektu](obrazy/scena.png)

## Katalog danych i opcje startu

Domyślny katalog danych przy uruchomieniu ze źródeł to `workspace` w katalogu projektu. Główna baza Studio to `workspace/studio.sqlite3`. Rejestry, pliki z indeksami, diagnostyka i usługi towarzyszące mogą posiadać własne bazy i katalogi.

| Opcja launchera | Zastosowanie |
| --- | --- |
| `--port NUMER` | Wybiera lokalny port HTTP. Studio wiąże się z adresem pętli zwrotnej. |
| `--workspace KATALOG` | Wskazuje odrębny katalog danych. Użyj go do demonstracji i prób odtworzeniowych. |
| `--no-browser` | Pozostawia otwarcie interfejsu w przeglądarce operatorowi. |
| `--no-native-browser` | Wyłącza start przeglądarkowego transportu SaaS w tle. |
| `--no-runtime` | Wyłącza start usług z profilu podczas uruchamiania Studio. |
| `--broker-url` i `--broker-token-file` | Wybierają skonfigurowany niezależny broker na loopback i plik poświadczenia. Używaj zgodnie z konfiguracją własnego brokera. |

Dla osobnej, równolegle działającej próby użyj osobnego portu **i** osobnego katalogu danych:

```powershell
.\.venv\Scripts\python.exe -B .\run_studio.py --port 18766 --workspace .\workspace-demo --no-runtime --no-native-browser
```

Uruchomienie z jawnymi opcjami realizuje wskazaną konfigurację. Gdy jej port jest zajęty, rozpoznaj właściciela według [instrukcji diagnostycznej](UTRZYMANIE.md).

## Powiązanie Studio z własnym stanowiskiem

Do pracy z lokalnym grafem wystarcza czysta kopia projektu. Aby podłączyć własny transport lub korzystać z innego katalogu repozytoriów, utwórz prywatny plik `configs/deployment-bindings.local.json`. Podawaj tylko pola stosowane przez daną integrację. Ten sam katalog repozytoriów możesz wskazać dla jednej sesji PowerShell.

```powershell
$env:LION_STUDIO_REPOSITORIES_ROOT = Join-Path $env:USERPROFILE 'PycharmProjects'
```

Równoważnym polem w pliku JSON jest `repositories_root`. Pozostałe pola to `project_url` dla projektu SaaS, `windows_host` i `linux_host` dla identyfikatorów z rejestru SentinelX, `owner_sid` i `windows_hostname` dla wykonawców przypisanych do właściciela oraz `electron_path` dla pełnej ścieżki aplikacji Electron. Zmienna środowiskowa danego pola ma pierwszeństwo przed plikiem. Zmienna `LION_STUDIO_BINDINGS_FILE` pozwala podać osobną ścieżkę do pliku JSON. Po zmianie konfiguracji uruchom ponownie proces Studio w tej sesji. [Nazwy zmiennych i format pól](../../src/lion_studio/deployment_bindings.py)

## Co oznaczają numery wersji

W wydaniu LIVE `GET /api/health` zwraca wersję serwera `16.9.69-rc4` oraz PID i skróty SHA-256 modułów obserwacji i powiadomień w polu `live_build`. W `pyproject.toml` widnieje wersja dystrybucji Pythona `0.16.9.post58`. Numer poprawki stanowiska i numer ze starszej instrukcji instalacyjnej także mają własny zakres. W zgłoszeniu podaj wynik lokalnego `/api/health`, rewizję Git, polecenie startu, port i używany katalog danych.

Źródła instrukcji: [launcher](../../run_studio.py), [konfiguracja pakietu](../../pyproject.toml), [skrypt PowerShell](../../START_0N.ps1), [serwer i parser opcji](../../src/lion_studio/server.py).

### Kontrola źródeł brokera po aktualizacji

Jeżeli Studio działa, a istniejący profil stanowiska zgłasza `RUNTIME_FILE_PIN_CHANGED`, odczytaj diagnostykę przygotowania brokera. Dla oryginalnego profilu obsługiwanego przez tę poprawkę lokalne archiwum stanowiska dostarcza 16 plików manifestu i jeden pomocnik konfiguracji, razem z oryginalną strukturą `tools/`. Katalogiem tych plików jest `runtime/browser_bridge/source-capsule-r16_5_1/` pod katalogiem danych Studio. Podczas przywracania należy zachować oryginalne bajty. Studio sprawdza pełną zawartość i sumy SHA-256 przed konfiguracją i uruchomieniem. Dodatkowy plik, także pamięć podręczna Pythona, zatrzymuje operację. Zawartość kapsuły należy przechowywać wyłącznie w prywatnej kopii stanowiska. Pozostałe profile nadal korzystają z własnych ścieżek i przypisanych im sum.
