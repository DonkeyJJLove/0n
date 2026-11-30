# R16.9.7 — weryfikacja zachowanego kandydata

W przykładach historycznych `OPERATOR` oznacza konto właściciela instalacji. Przed użyciem polecenia wstaw właściwą nazwę konta i ścieżkę profilu.

Baza: R16.9.6 (`0.16.9.post6`). Nowa wersja: `0.16.9.post7`, panel `16.9.7-rc1`.

Zatrzymaj Studio przyciskiem Stop w PyCharm i zamknij broker tego projektu. Rozpakuj `LION_FIX_R16_9_7.zip` do Downloads, poza projektem. W folderze zawierającym `APPLY_R16_9_7.py` wykonaj:

```powershell
& 'C:\Users\OPERATOR\PycharmProjects\0!n\.venv\Scripts\python.exe' -B .\APPLY_R16_9_7.py -Apply
```

Bez `-Apply` otrzymasz wyłącznie plan. Plik `.py` uruchamiaj przez Python, nie przez `powershell -File`. Instalator sprawdza zatrzymanie procesów tego projektu; zamknięcie karty przeglądarki nie zatrzymuje backendu.

Instalator wymaga zgodnej bazy R16.9.6. Sprawdza integralność zarządzanych plików, tworzy kopię i zapisuje manifest na końcu. Nieznane lokalne zmiany blokują nadpisanie. Workspace, bazy, misje, bindy, sesje, cookies i konfiguracja modeli pozostają w projekcie. Wykluczony historyczny fixture HTML nie jest czytany ani dołączany do paczki. Paczka zawiera źródła UTF-8; nie wymaga wyłączania ochrony antywirusowej.

Po instalacji uruchom Studio, odśwież panel przez Ctrl+F5 i sprawdź wersję `16.9.7-rc1`. Otwórz zachowaną misję ze statusem `NEEDS_VERIFICATION`. Panel pokaże wymagania dowodowe i dostępne działania backendu. Opcja „Sprawdź zachowanego kandydata” przygotowuje osobny program kontynuacji. Sprawdź jego podgląd i jawnie uruchom nowy program. Samo przygotowanie nie wykonuje testów ani nie wysyła promptu.

Kontynuacja wiąże zachowanego kandydata z jego planem i bieżącymi źródłami. Wykonuje dostępne, zarejestrowane sprawdzenia, przekazuje nowy wynik do świeżej oceny SaaS, a następnie korzysta z istniejącej ścieżki zatwierdzonego zapisu i odczytu. Nie uruchamia ponownie zarysu, planowania ani workerów poprzedniej misji. Misja rodzic pozostaje historią.

Przy nowym zadaniu typowane wymaganie `VERIFICATION` może wskazać zarejestrowaną zdolność sprawdzającą również bez opcjonalnego `verification_profile`. O wyniku decyduje rzeczywisty dowód dla konkretnego kandydata. Brak obsługi wymaganego sprawdzenia pozostaje jawną przeszkodą. Zakres wykonawców i interpretację wyników opisuje `docs/R16_9_7_VERIFICATION_PL.md`.

Instalacja nie uruchamia misji, nie odtwarza wysyłek i nie stosuje propozycji zmian kodu. Cofnięcie plików: uruchom ten sam instalator z `-RollbackBackup` i pełną ścieżką kopii podaną po instalacji. Bez `-Apply` zobaczysz plan; z `-Apply` przywrócisz pliki. Przed cofnięciem zatrzymaj Studio i broker. Cofnięcie kodu nie usuwa historii baz ani nie cofa zmian źródeł zapisanych przez odrębne misje.

Wyniki i granice potwierdzenia zawiera `reports/r16_9_7/validation.json` w zatwierdzonej paczce. Testy z kontrolowanymi odpowiedziami i lokalne sprawdzenie kandydata nie potwierdzają nowego obiegu z żywym SaaS. Taki wynik należy odnotować osobno po instalacji.
