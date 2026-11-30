# LION / 0!n R16.9 — pracownia misji

W przykładach historycznych `OPERATOR` oznacza konto właściciela instalacji. Przed użyciem polecenia wstaw właściwą nazwę konta i ścieżkę profilu.

Aktualizacja jest przeznaczona dla R16.8.2. Rozpakuj `LION_UPGRADE_R16_9.zip`
w Downloads, poza projektem. Otwórz PowerShell w folderze z `APPLY_R16_9.py`.

Plan bez zapisu:

```powershell
& 'C:\Users\OPERATOR\PycharmProjects\0!n\.venv\Scripts\python.exe' -B .\APPLY_R16_9.py
```

Zatrzymaj Studio i broker tego projektu w PyCharm, następnie wykonaj:

```powershell
& 'C:\Users\OPERATOR\PycharmProjects\0!n\.venv\Scripts\python.exe' -B .\APPLY_R16_9.py -Apply
```

Uruchom `run_studio.py`, wykonaj Ctrl+F5 i przygotuj nową misję. Aktualizacja
zachowuje stare misje, workspace, konfigurację lokalnego modelu i sesję SaaS.
Nie wznawia wcześniejszych operacji ani nie anuluje wcześniejszej wysyłki.
Instalator sprawdza manifest, tworzy kopię i zapisuje manifest na końcu.
Nieznane zmiany lub działające procesy projektu zatrzymują instalację przed
zapisem. Zamknięcie karty przeglądarki nie zatrzymuje backendu.

## Nowy przebieg

Wpisz opis zadania i wybierz artefakt. „Rozpisz lokalnie” uruchamia istniejący
model LOCAL, który otrzymuje oryginalny opis i kontekst wybranych źródeł w LPCL 1.2.
Model opisuje oczekiwany wynik, kroki, sprawdzenia i braki. Zarys pojawia się
w pracowni. Ten etap nie potrzebuje działającego połączenia z SaaS.

Po obejrzeniu zarysu „Uruchom flotę” przekazuje oryginalny opis i propozycję LOCAL
do SaaS. SaaS przygotowuje pełny plan, może poprawić zarys i rozdziela zadania
między logiczne drony konstruktorów. Ich wykonawcą jest obecnie wspólny lokalny
endpoint modelu, z osobnymi przypiętymi wywołaniami. Liczba figur na scenie nie
jest liczbą uruchomionych serwerów lub niezależnych maszyn.

Workery proponują zmiany. Aplikacja sprawdza zakres, hashe, format i dostępne
kontrole, a SaaS recenzuje wynik. Dopuszczony zapis wykonuje właściciel plików;
końcowy stan wynika z odczytu zapisanych bajtów. Ocena modelu i poprawna składnia
nie są ogólnym dowodem realizacji każdego celu.

Gdy potrzebne są dodatkowe źródła lub wyjaśnienie celu, model zgłasza konkretny
brak. Zmiana zakresu wymaga przygotowania następnej misji i osobnego uruchomienia.
Opis nie rozszerza automatycznie uprawnień do plików. Obecny wykonawca proponuje
zmiany istniejących, wybranych plików; inne efekty wymagają właściwego wykonawcy.

## Scena i stan pracy

Pracownia pokazuje scenę misji, bieżący etap i właściwą następną akcję. Artefakty
korzystają z geometrii modelera. Figury dronów i workerów pokazują ich rolę
i zaobserwowany stan. Relacje można wybrać, aby zobaczyć ich znaczenie.
Animacja oznacza aktywność bieżącego wywołania, a nie potwierdzenie wykonania.

Historia, pełne prompty, JSON, budżety i szczegóły połączenia pozostają dostępne
w rozwijanych sekcjach. Odświeżanie stanu zachowuje zaznaczenie sceny, otwarte
szczegóły i pozycję czytanego tekstu.

## Stara wysyłka i odzyskiwanie

Zbadany nowy szkic nie był wysłany. Bramkę SaaS zajmował pakiet 13 wcześniejszej
misji zakończonej timeoutem. Ta historia pozostaje oddzielona od bieżącej misji.
Nowy zarys LOCAL można przygotować mimo tej blokady. Przejście do SaaS wymaga
odczytu wcześniejszego wyniku lub jawnego zakończenia tamtego oczekiwania.

„Zakończ oczekiwanie” dotyczy dokładnej starej wysyłki. Wymaga odczytu stanu
właściciela i zgodnego zdarzenia kanonicznego. Nie tworzy odpowiedzi, nie cofa
wysłania i nie uruchamia nowej misji. Przy niepełnym odczycie blokada pozostaje.
Niepewny wynik LOCAL po restarcie również wymaga odczytu; system nie ponawia
wywołania automatycznie. Zachowany wynik może zostać uzgodniony bez ponownej
inferencji. Zmienione źródła lub binding uniemożliwiają użycie starego wyniku.

## Weryfikacja i cofnięcie

Wyniki i ograniczenia weryfikacji znajdują się w `WYNIK_TESTOW.json` i raporcie QA.
Testy z kontrolowanymi odpowiedziami nie dowodzą jakości odpowiedzi rzeczywistych
modeli. Dostępność hosta, lokalnego modelu i transportu SaaS są osobnymi faktami;
sam nasłuch portu nie potwierdza pełnej wymiany.

Przy zatrzymanym Studio można cofnąć aktualizację:

```powershell
& 'C:\Users\OPERATOR\PycharmProjects\0!n\.venv\Scripts\python.exe' -B .\APPLY_R16_9.py -RollbackBackup 'PEŁNA_ŚCIEŻKA_KOPII' -Apply
```
