# R16.5 — diagnostyka aplikacji i zgodność działającego brokera

W przykładach historycznych `OPERATOR` oznacza konto właściciela instalacji. Przed użyciem polecenia wstaw właściwą nazwę konta i ścieżkę profilu.

Wymagany zainstalowany R16.4. Aktualizacja źródłowa zachowuje workspace, profil SaaS, dane misji i własne pliki. Nie uruchamia pytań do SaaS podczas instalacji.

## Ustalona przyczyna

Odczyt Windows wykazał R16.4 w CHECKPOINT i nadal działający profil Node R16.2: PID 23404, profil 69699cf7e22e672ad34fde73…, main 45c2efed…. Z przygotowanej kopii i konfiguracji również wynikała R16.2. To nie była działająca nowa wersja okna logowania. Instalator pomijał wersjonowany launcher w rozpoznawaniu procesów; akcja logowania wymagała jedynie SCOPED_DISPATCH_READY, co dopuszczało stary panel. Nowy filtr sprawdzono na rzeczywistym Windows: wykrył Electron i oba jego launchery. Był to odczyt jako SYSTEM; nie potwierdza uruchomienia w sesji właściciela ani uwierzytelnienia.

## Instalacja

W widocznym starym panelu Electron wybierz **LION → Zakończ**. X jedynie ukrywa okno i nie kończy procesu. Zatrzymaj również Studio w PyCharm. Rozpakuj ZIP w Downloads, poza projektem. W folderze z APPLY_R16_5.py wykonaj:

```powershell
& 'C:\Users\OPERATOR\PycharmProjects\0!n\.venv\Scripts\python.exe' -B .\APPLY_R16_5.py -Apply
```

Bez -Apply otrzymasz plan. Jeżeli pozostał proces tego projektu, instalator poda PID i odmówi zapisu. Nie wyłącza zabezpieczeń i nie kończy procesów za użytkownika. Własne zmiany kodu blokują nadpisanie. Nie uruchamiaj pliku .py przez powershell.exe -File.

Uruchom dotychczasowe run_studio.py, odśwież UI przez Ctrl+F5. W górnym pasku jest **Diagnostyka**. W razie braku gotowości kliknij **Odczytaj stan**, a następnie **Połącz w tle**. Dokładny znany profil R16.2/R16.4 jest migrowany przez istniejących ownerów z kopią. Własna konfiguracja nie jest zastępowana.

Logowanie nie otwiera starego renderera. Wykryta obecna sesja daje SESSION_ALREADY_OBSERVED bez nawigacji i bez okna. Gdy właściwy nowy renderer wymaga logowania, jawna akcja otwiera tylko okno SaaS. Gotowość heurystyki composera nadal nie jest dowodem sesji konta, utworzenia wątku ani odpowiedzi modelu.

## Rejestrator

Diagnostyka jest częścią UI, bez nowej podstrony. Pokazuje wersję załadowanego backendu, wydanie plików, profil konfiguracji, przygotowany i działający main SHA, dostępność usług oraz konkretne blokady. Kafelki filtrują granice wykonania; zdarzenia można zawęzić do poziomu, identyfikatora śladu lub misji. Pokaż cały ślad łączy żądanie z jego zdarzeniami. Pobierz raport JSON zapisuje raport do przekazania w kolejnym zgłoszeniu.

Centralny rejestr obejmuje wszystkie żądania API aplikacji, odmowy i wyjątki, wywołania ControlPlane, połączenia RuntimeBridge, przygotowanie usług, przejścia misji i obiegu komunikacyjnego. Ślad jest przekazywany do wątku w tle i żądania Node. UI przechwytuje błędy startu, nieobsłużone obietnice i błędy fetch. Node rejestruje próbę pokazania panelu, otwarcie/ukrycie logowania, nieudaną nawigację i utratę renderera. Nie jest to instrumentacja każdej wewnętrznej funkcji zewnętrznych usług ai_platform ani diagnostyka wnętrza SaaS.

Workspace/diagnostics.sqlite3 zachowuje do 10 000 zdarzeń przez maksymalnie 7 dni przy kolejnych zapisach. Dziennik Node to workspace/diagnostics/browser-events.jsonl i jedna rotacja .1, po około 256 KiB. Końcowe zdarzenia można odczytać także po zakończeniu Node. Błąd zapisu diagnostyki jest jawny; nie przerywa właściwej operacji aplikacji. Wstrzymaj dziennik aplikacji dotyczy UI/backendu; Node ma osobny dziennik rotacyjny.

Do raportu nie trafiają treści promptów, odpowiedzi, kodu, nagłówków, plików poświadczeń ani pełne komunikaty wyjątków. Pozostają kody błędów, identyfikatory, statusy, czas, plik/wiersz/funkcja stosu oraz obserwowane wersje. Odczyt/eksport raportu nie loguje do SaaS, nie uruchamia usług i nie wysyła pytań. Połącz w tle jest oddzielną jawną operacją.

## Weryfikacja i ograniczenia

WYNIK_TESTOW.json dokumentuje regresję i zachowane wyniki początkowych nieudanych testów. Okno Electron wykonano z dokładnego przekształconego źródła na kontrolowanych granicach systemowych. UI sprawdzono w kontrolowanym środowisku DOM/Fetch, nie w natywnym przeglądarkowym układzie graficznym Windows. Przepływ dla rzeczywistego server.py sprawdzono z produkcyjnym serwerem i Hubem oraz kontrolowanym zewnętrznym właścicielem. Nowy kod nie został uruchomiony w sesji użytkownika Windows przez agenta SYSTEM. live_saas_roundtrip=NOT_VERIFIED; rzeczywiste wysyłki SaaS=0.

Po pierwszym odtworzeniu problemu otwórz Diagnostykę i pobierz raport. Nie trzeba zgadywać wersji procesu ani opierać się wyłącznie na zrzucie ekranu.

Rollback kodu po zatrzymaniu Studio i brokera:

```powershell
& 'C:\Users\OPERATOR\PycharmProjects\0!n\.venv\Scripts\python.exe' -B .\APPLY_R16_5.py -RollbackBackup 'dokładna ścieżka kopii z instalatora' -Apply
```

Rollback nie cofa danych workspace, dzienników ani późniejszej konfiguracji runtime. Własne zmiany blokują ich nadpisanie.
