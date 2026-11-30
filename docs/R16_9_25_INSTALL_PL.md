# R16.9.25 — instalacja

W przykładach historycznych `OPERATOR` oznacza konto właściciela instalacji. Przed użyciem polecenia wstaw właściwą nazwę konta i ścieżkę profilu.

Aktualizacja wymaga R16.9.24. Rozpakuj ZIP w Downloads, poza projektem 0!n.
Zatrzymaj `run_studio.py` w PyCharm i proces brokera należący do tego projektu.
Samo zamknięcie karty nie zatrzymuje serwera. Instalator wskazuje wykryte procesy;
nie zamyka innych aplikacji i nie wymaga wyłączenia ochrony antywirusowej.

W PowerShell przejdź do rozpakowanego katalogu zawierającego skrypt:

```powershell
& 'C:\Users\OPERATOR\PycharmProjects\0!n\.venv\Scripts\python.exe' -B .\APPLY_R16_9_25.py
& 'C:\Users\OPERATOR\PycharmProjects\0!n\.venv\Scripts\python.exe' -B .\APPLY_R16_9_25.py -Apply
```

Pierwsze polecenie wyświetla plan. Drugie stosuje go po pełnej kontroli bazy,
tworzy kopię zmienianych plików i zapisuje manifest jako ostatni krok.
Ponowne zastosowanie tego samego pakietu nie powtarza zmian.
Własny `run_studio.py`, workspace, misje, wyniki i pliki spoza manifestu pozostają zachowane.
Wykluczony historyczny fixture HTML nie jest odczytywany ani dostarczany.

Uruchom aplikację zwykłym `run_studio.py`, odśwież UI przez Ctrl+F5 i otwórz
**Backend / Komunikacja → Pętla Tygrysa** w kontekście wybranego obiektu.
Użyj **Nowe zadanie**, opisz rezultat, przygotuj program i uruchom go w tle.
Zakończona stara misja jest doświadczeniem; aktualizacja nie wysyła ponownie jej pytań
ani nie uruchamia zapisu pod jej wcześniejszym kontraktem.

Panel **Realizacja celu** pokazuje przypięte źródła, zlecenia workerów, pliki kandydatów,
sprawdzenia oraz rzeczywisty stan zapisu. Odpowiedź SaaS sama nie oznacza zmiany pliku.

Wycofanie: użyj ścieżki kopii wypisanej przez instalator:

```powershell
& 'C:\Users\OPERATOR\PycharmProjects\0!n\.venv\Scripts\python.exe' -B .\APPLY_R16_9_25.py -RollbackBackup '<ścieżka-kopii>' -Apply
```

Szczegółowe zakresy i wyniki weryfikacji są w `WYNIK_TESTOW.json` oraz osobnym pliku QA.
