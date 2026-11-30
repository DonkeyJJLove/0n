# Instalacja R16.9.24

W przykładach historycznych `OPERATOR` oznacza konto właściciela instalacji. Przed użyciem polecenia wstaw właściwą nazwę konta i ścieżkę profilu.

Aktualizacja dokładnej instalacji R16.9.23. Zachowuje poprzednie misje, lokalną konfigurację modeli, workspace, nieujęte pliki użytkownika i zaakceptowaną lokalną zmianę `run_studio.py`. Nie kasuje ani nie odtwarza wcześniejszych wysyłek.

1. Rozpakuj `LION_FIX_R16_9_24.zip` w Downloads, poza `C:\Users\OPERATOR\PycharmProjects\0!n`.
2. Zatrzymaj Studio w PyCharm i jego backend. Zamknięcie karty przeglądarki nie zatrzymuje serwera. Instalator sprawdza procesy tego projektu i nie zatrzymuje ich sam.
3. Otwórz PowerShell w rozpakowanym `LION_FIX_R16_9_24`.

Plan bez zapisu:

```powershell
& 'C:\Users\OPERATOR\PycharmProjects\0!n\.venv\Scripts\python.exe' -B .\APPLY_R16_9_24.py
```

Instalacja:

```powershell
& 'C:\Users\OPERATOR\PycharmProjects\0!n\.venv\Scripts\python.exe' -B .\APPLY_R16_9_24.py -Apply
```

Pliku `.py` nie uruchamia się przez `powershell.exe -File`. Nie ma potrzeby zmiany ExecutionPolicy ani zabezpieczeń antywirusowych.

Uruchom Studio jak dotąd. W panelu rozwoju wybierz **Pętla Tygrysa**; przygotowanie oraz uruchomienie programu to osobne przyciski. **Dotychczasowe misje** zachowują poprzedni widok i historię. Nowe zadanie może wskazać poprzedni przebieg jako doświadczenie; nie traktuje go jako bieżącego dowodu.

Instalator sprawdza bazę, integralność paczki i wszystkie zarządzane źródła, zapisuje backup oraz zapisuje MANIFEST na końcu. Nie nadpisuje nieznanych zmian. Jedyny stale wyłączony historyczny fixture jest wykluczany przed dostępem do pliku i nie jest częścią paczki.

Cofnięcie używa dokładnej ścieżki `backup` zwróconej przez instalator:

```powershell
& 'C:\Users\OPERATOR\PycharmProjects\0!n\.venv\Scripts\python.exe' -B .\APPLY_R16_9_24.py -RollbackBackup 'SCIEZKA_BACKUPU_Z_WYNIKU' -Apply
```

Sprawdź `WYNIK_TESTOW.json` w paczce oraz raport QA obok ZIP. Rozróżniają kontrolowane modele, rzeczywistą inferencję LOCAL i aktualny stan próby SaaS. Nie deklarujemy potwierdzenia każdej funkcji aplikacji ani rozwiązania każdego problemu.
