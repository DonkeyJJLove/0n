# LION Studio R16.9.14 — przygotowanie zmian komponentów UI

W przykładach historycznych `OPERATOR` oznacza konto właściciela instalacji. Przed użyciem polecenia wstaw właściwą nazwę konta i ścieżkę profilu.

Wymagana instalacja R16.9.13. Rozpakuj ZIP poza katalogiem projektu, np. w Downloads.
Zatrzymaj Studio w PyCharm przed użyciem `-Apply`.

W katalogu zawierającym `APPLY_R16_9_14.py` wykonaj:

```powershell
& 'C:\Users\OPERATOR\PycharmProjects\0!n\.venv\Scripts\python.exe' -B .\APPLY_R16_9_14.py -Apply
```

Bez `-Apply` instalator pokaże plan. Nie uruchamiaj pliku `.py` przez `powershell.exe -File`.
Po instalacji uruchom Studio i odśwież jego stronę przez Ctrl+F5.

## Zakres poprawki

Nowe zarysy LOCAL mają limit 30 000 znaków całego promptu LPCL, łącznie z opisem,
instrukcjami, schematem i kontekstem. Transport lokalny przyjmuje tyle samo.
Oddzielnie pozostają sprawdzane bajty wejścia oraz rzeczywista pojemność modelu
na podstawie jego chat template i tokenizera. Model nie dostaje obciętego wejścia.
Aktualizacja nie zmienia uruchomionego modelu, jego n_ctx ani budżetu odpowiedzi.

Zapisane programy bez nowego kontraktu wejścia nadal mają poprzedni limit 12 000.
Ich odczyt nie uruchamia nowej inferencji. Zwiększony limit obowiązuje po przygotowaniu
nowej misji. Kontrakty wejścia istniejących workerów pozostają zgodne z R16.9.13.

Historia i kontynuacja rozpoznają zarówno tekstowy identyfikator komponentu UI,
jak i jego postać obiektową. Zmiana celu, komponentu, projektu lub snapshotu nadal
zatrzymuje kontynuację. Powtórzenie tego samego limitu nie jest nowym dowodem postępu.

Definicje manipulatora sceny, manipulatora obiektu i widoczności/relacji obejmują
teraz `scene-controls.css`. Szerokość panelu i rozmiar kostki mogą więc być przedmiotem
zmiany na podstawie wskazania komponentu. Nowa definicja ma nową rewizję.

Uzupełniono także powiązania sześciu istniejących sekcji rozwoju: źródeł,
odczytu poprzednich wysyłek, komunikatu o wysyłce, sceny misji, etapów i zarysu LOCAL.

Automatyczne raporty instancji UI wysyłają zmienione obserwacje. Jawne odświeżenie
i okresowy heartbeat nadal odświeżają obecność instancji. Przerwane połączenie klienta
jest rejestrowane bez ponownego wysyłania błędu na ten sam zamknięty socket.

## Zachowanie wyników poprzedniej pracy

Paczka obsługuje czystą bazę R16.9.13 i dokładnie zaobserwowaną bazę z wynikiem
zakończonej misji w `run_studio.py`. Tego pliku nie nadpisuje. Inne, nieznane zmiany
zarządzanych plików nadal wymagają rozpatrzenia konfliktu — nie są automatycznie usuwane.
Misje, projekty, konfiguracja modelu i sesja SaaS pozostają w swoim miejscu.

Instalator tworzy kopię zmienianych plików i zapisuje manifest na końcu.
Wycofanie wymaga wskazania konkretnego katalogu kopii:

```powershell
& 'C:\Users\OPERATOR\PycharmProjects\0!n\.venv\Scripts\python.exe' -B .\APPLY_R16_9_14.py -RollbackBackup 'PEŁNA_ŚCIEŻKA_KOPII' -Apply
```

## Próba po instalacji

Otwórz ponownie manipulator na scenie i przygotuj nową misję z opisem zmiany.
W przypiętych źródłach powinien wystąpić `scene-controls.css`, a w preflight zarysu
limit 30 000 znaków. Uruchom dokładnie przygotowany program przyciskiem aplikacji.
Poprzednie zadanie i jego diagnostyka są zachowane.

`WYNIK_TESTOW.json` zawiera wyniki testów tej paczki. Kontrolowane odpowiedzi dostawców
w testach nie są dowodem nowej rozmowy na rzeczywistym koncie SaaS.
