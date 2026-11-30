# LION / 0!n R16.8.2

W przykładach historycznych `OPERATOR` oznacza konto właściciela instalacji. Przed użyciem polecenia wstaw właściwą nazwę konta i ścieżkę profilu.

Ta aktualizacja jest przeznaczona dla R16.8.1. Rozpakuj `LION_FIX_R16_8_2.zip`
w Downloads, poza projektem. W PowerShell przejdź do folderu zawierającego
`APPLY_R16_8_2.py`.

Plan bez zapisu:

```powershell
& 'C:\Users\OPERATOR\PycharmProjects\0!n\.venv\Scripts\python.exe' -B .\APPLY_R16_8_2.py
```

Zatrzymaj Studio i broker tego projektu w PyCharm. Zamknięcie karty przeglądarki
nie zatrzymuje backendu. Następnie wykonaj:

```powershell
& 'C:\Users\OPERATOR\PycharmProjects\0!n\.venv\Scripts\python.exe' -B .\APPLY_R16_8_2.py -Apply
```

Uruchom `run_studio.py` i odśwież UI przez Ctrl+F5. Plik `.py` uruchamiaj Pythonem.
Instalator sprawdza manifest, zatrzymuje się przy nieznanych zmianach, zachowuje
workspace i historię misji oraz tworzy kopię przed zapisem. Nie kończy procesów
i nie wysyła promptów. Poprawne ponowne zastosowanie nie zapisuje plików ponownie.

Cofnięcie, przy zatrzymanym Studio:

```powershell
& 'C:\Users\OPERATOR\PycharmProjects\0!n\.venv\Scripts\python.exe' -B .\APPLY_R16_8_2.py -RollbackBackup 'PEŁNA_ŚCIEŻKA_KOPII' -Apply
```

## Interpretacja zadania przez model

Przygotuj nową misję. Oryginalny opis, np. „Dodaj na końcu podsumowanie działania
aplikacji.”, trafia bez zmian do istniejącego planera SaaS w prompcie LPCL 1.2.
Nie dodano osobnego modelu ani dodatkowej tury klasyfikacji. Model opisuje
interpretację w podsumowaniu planu, określa kroki oraz zadania workerów.

Kontekst początkowy zawiera wybrany artefakt lub jawnie wybrane przypięcia.
Dołączony katalog strukturalny pochodzi z rzeczywistych importów i symboli tych
źródeł. Słowa z opisu nie rozszerzają automatycznie zakresu o kolejne pliki.
Potrzebę dodatkowego pliku, zakresu kodu lub wyjaśnienia celu zgłasza model
w typowanym `needs`. Taka decyzja jest widoczna w UI i nie uruchamia workerów.

Jeżeli model potrzebuje dalszych źródeł, wybierz je i przygotuj następcę z nowym
zakresem. Przejrzyj prompt i uruchom go osobno. Wcześniejsza misja pozostaje
w historii. Planner deleguje do workerów LOCAL; ich propozycje przechodzą
kontrolę i ocenę SaaS przed dopuszczonym zapisem. Nadal obowiązują rzeczywiste
możliwości wykonawców: obecna ścieżka proponuje zmiany istniejących plików.
Potrzeba nowego wykonawcy lub innego efektu jest zgłaszana jawnie.

## Poprzednie nierozstrzygnięte oczekiwanie

Zbadany nowy szkic pozostawał `PREPARED` i nie został wysłany. Blokowała go
wcześniejsza misja `TIMED_OUT`: jej pakiet 13 zachował `SEND_COMMITTED` i jedną
wysyłkę bez zaobserwowanej odpowiedzi końcowej. To dwie różne operacje.

Nowa karta odzyskiwania wskazuje konkretną starą misję. Użyj „Odśwież”, a jeżeli
nie chcesz już jej odpowiedzi — „Zakończ oczekiwanie”. Ta jawna akcja przekazuje
dokładne identyfikatory do właściciela żądania. Bramka zwalnia blokadę dopiero po
odczycie stanu końcowego właściciela oraz zgodnego zdarzenia kanonicznego.
Anulowanie oczekiwania nie cofa wcześniejszego wysłania ani nie gwarantuje
fizycznego przerwania generacji w SaaS. Nie tworzy odpowiedzi i nie uruchamia
bieżącego szkicu. Jeśli odpowiedź już istnieje, następuje odczyt tej odpowiedzi.

Przy niedostępnym właścicielu lub niepełnym odczycie komunikat pozostaje jawny
i blokada jest zachowana. Odświeżenie ponawia odczyt; nie wysyła zadania drugi raz.
Po rozstrzygnięciu poprzedniego oczekiwania uruchom nową misję osobno.

## Zakres potwierdzenia

Testy kontrolowane sprawdzają przekazanie oryginalnego promptu, decyzję modelu
o brakujących źródłach, kontynuację z nowym zakresem, pracę wielu workerów,
kontrolę i zapis, odzyskiwanie dokładnego żądania, zachowanie historii oraz UI.
Odpowiedzi modeli w tych testach są kontrolowane. Szczegóły zawiera
`WYNIK_TESTOW.json` oraz dołączony raport QA.

Nowy pełny obieg z rzeczywistym SaaS ma status `NOT_VERIFIED`. Ostatnia obserwacja
linuxowego hosta transportu zwrotnego wykazała `offline`; aktualizacja aplikacji
nie jest dowodem jego ponownego połączenia. Działający lokalny port i widoczny
composer nie potwierdzają dostarczenia odpowiedzi przez ten host.

Nowy profil Node rozpoznaje się markerem `HIDDEN_SAAS_RECOVERY_V1`; stary proces
nie jest uznawany za nowy profil. Zachowano poprzednie konfiguracje i migrację.
Konfiguracja lokalnego modelu, sesja logowania i budżety czasu pozostają zachowane.
