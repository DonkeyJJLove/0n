# LION / 0!n R16.7.9 — korekta i worker LOCAL

W przykładach historycznych `OPERATOR` oznacza konto właściciela instalacji. Przed użyciem polecenia wstaw właściwą nazwę konta i ścieżkę profilu.

Aktualizacja wymaga kompletnej instalacji R16.7.8. Rozpakuj ZIP w Downloads,
poza projektem 0!n. Zatrzymaj run_studio.py w PyCharm, broker tego projektu oraz
supervisor ai_platform. Samo zamknięcie karty nie zatrzymuje backendu.

Z folderu zawierającego APPLY_R16_7_9.py uruchom jako dotychczasowy użytkownik
Windows OPERATOR:

```powershell
& 'C:\Users\OPERATOR\PycharmProjects\0!n\.venv\Scripts\python.exe' -B .\APPLY_R16_7_9.py -Apply -ConfigureLocalWorker
```

Flaga -ConfigureLocalWorker obejmuje również przypięty launcher modelu z ai_platform.
Sprawdza pełne SHA źródła supervisora, EXE, biblioteki implementacji i pliku GGUF,
tożsamość właściciela oraz bezczynność modelu. Weryfikacja dużego pliku modelu może
potrwać. Najpierw powstaje plan konfiguracji LOCAL, następnie instalowane są źródła
Studio, po czym wykonywany jest zweryfikowany plan właścicielski.

Launcher otrzymuje osobne wejście -ModelOnly: kontekst 8192 tokenów, reasoning budget
-1 i reasoning effort medium. Domyślny parametr serwera -n 384 pozostaje zachowany;
żądanie workera określa osobny limit odpowiedzi. Ta ścieżka uruchamia wyłącznie model.
Nie uruchamia panelu, WSL, floty ani misji i nie zmienia sesji SaaS. Obcy proces,
nieznane argumenty, zajęty slot lub zmieniony znany plik zatrzymują operację.
Sesja SYSTEM nie może wykonać restartu modelu należącego do OPERATOR.

Plan obu operacji bez zapisu:

```powershell
& 'C:\Users\OPERATOR\PycharmProjects\0!n\.venv\Scripts\python.exe' -B .\APPLY_R16_7_9.py -ConfigureLocalWorker
```

Samo -Apply, bez -ConfigureLocalWorker, aktualizuje Studio i pozostawia dotychczasową
konfigurację modelu. Nie zastępuje to przygotowania profilu LOCAL dla nowego workera.
Instalator zachowuje workspace, historię misji i pliki użytkownika, tworzy kopie
oraz zapisuje MANIFEST na końcu. Źródła Studio i zewnętrzny launcher mają odrębne
transakcje i kopie. Jeśli konfiguracja LOCAL nie powiedzie się po instalacji Studio,
instalator zgłasza ten etap; Studio może już być zaktualizowane. Helper kompensuje
własny zapis supervisora, o ile nie został równolegle zmieniony, a nieznany stan
procesu wymaga uzgodnienia. Nie uruchamia kolejnych prób restartu.

Uruchom run_studio.py i odśwież UI Ctrl+F5. Wydanie zachowuje transport i profil
sesji R16.7.8; dostępna sesja nie wymaga otwierania panelu SaaS. Utwórz nową misję.
Poprzednie misje są zachowane i nie są odtwarzane. Do próby statystyk wskaż
run_studio.py w jawnym wyborze źródeł i wpisz np. „Niech po zastopowaniu programu
wyświetlone zostaną jego statystyki, czas wykonania, etc…”. Podgląd programu pokazuje
rzeczywisty zakres; szersza zmiana może wymagać dodatkowych źródeł.

Worker korekty otrzymuje odrzucony kod, pełne istotne uwagi, kontrprzykłady oraz
kontrakt wszystkich dziewięciu sprawdzeń z oczekiwanym outcome i wyjątkiem. Pierwszy
prompt ma limit 8000 znaków, korekta 12000. Pełna ocena pozostaje w archiwum.
Przypięcia zapisu nadal dotyczą oryginalnych plików. Pierwsza propozycja i jedna
korekta pozostają jedynymi dwiema próbami w pierwotnym budżecie czasu.

Nowy program jawnie określa reasoning effort medium dla pierwszej propozycji oraz
low dla jedynej korekty. Obie fazy żądają odpowiedzi JSON i do 4096 tokenów odpowiedzi.
To stały kontrakt faz, a nie dodatkowa próba uruchamiana po błędzie. Profil launchera
pozostaje medium; żądanie korekty jawnie wskazuje low.
Kontrakt OWNER_BOUND_PATCH_V2 zawiera jedynie zmiany tekstu i indeks źródła:

```json
{"changes":[{"source_index":0,"old_text":"dokładny fragment","new_text":"poprawiony fragment"}]}
```

Aplikacja wiąże indeks z dokładnie przekazanym źródłem i sama dodaje jego ścieżkę,
SHA oraz tożsamość zlecenia. Nie przyjmuje zgadywanych hashy od modelu. Starsza
odpowiedź zawierająca schema nadal przechodzi ścisłą walidację bez naprawiania SHA.
Dopasowanie kotwicy, zakres, składnia, zachowanie i końcowa zgoda na zapis są nadal
sprawdzane niezależnie. Instrukcja SOURCE_WORKER_V2 jest przypięta w podglądzie programu.
Dla llama.cpp aplikacja mierzy rzeczywisty szablon i tokeny przed inferencją.
Efektywny limit wynosi min(żądany limit, aktywny kontekst − tokeny wejścia − 64).
Za mało miejsca kończy etap jawnym błędem, bez obcinania kodu lub uwag. Brak tekstu
końcowego również kończy etap błędem; diagnostyka zachowuje finish_reason, statystyki
tokenów i pomiar pojemności bez zapisywania wewnętrznego tekstu rozumowania modelu.

Weryfikator V2 sprawdza bezpieczne warianty monotonic/perf_counter, zakończenia,
wyjątki i argv launchera. Każdy przypadek pokazuje wynik oczekiwany i zaobserwowany.
Każdy niezerowy kod SystemExit oraz kod tekstowy oznacza FAILED, również 1 i string.
Sprawdzenia na atrapach nie uruchamiają Studio i nie zastępują próby jego zamknięcia
w sesji użytkownika. Historyczne programy zachowują verifier V1.

Zamrożony kod przeszedł 374 testy lokalne. Rzeczywisty model na izolowanej instancji
CPU poprawił obie odrzucone wersje zgłoszonego launchera: każda przeszła 9/9 sprawdzeń,
w 45,750 s i 52,347 s. Wcześniejsza nowa pierwsza propozycja medium również przeszła 9/9.
Nie zmieniono projektu użytkownika ani działającego modelu na 8772 i nie wysłano misji
SaaS. Ten wynik dotyczy konkretnego workflow launchera, nie wszystkich modeli i zadań.
Końcowy zestaw Windows przeszedł 97/97 testów w 13 procesach, bez pominięć.
Limit 15 s w fixture floty pozostał bez zmian. WYNIK_TESTOW.json oraz
reports/r16_7_9/validation.json określają zakres kwalifikacji, a raport
real_local_cpu_qualification.json zawiera ograniczone metadane i SHA kandydatów.

Właścicielski restart produkcyjny i nowa misja SaaS pozostają do sprawdzenia w sesji
użytkownika. Końcowe sprawdzenie ZIP będzie miało odrębny raport z jego dokładnym SHA;
archiwum pozostanie niezmienione po tym sprawdzeniu.
