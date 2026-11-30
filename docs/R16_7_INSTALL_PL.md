# R16.7 — instalacja wersji do testów

W przykładach historycznych `OPERATOR` oznacza konto właściciela instalacji. Przed użyciem polecenia wstaw właściwą nazwę konta i ścieżkę profilu.

Paczka aktualizuje zainstalowane R16.6.5. Zachowuje projekt, workspace, archiwum misji oraz profil logowania SaaS.

1. Zatrzymaj `run_studio.py` przyciskiem Stop w PyCharm i poczekaj na zakończenie jego usług.
2. Rozpakuj ZIP w Downloads, poza projektem. Otwórz PowerShell w folderze z `APPLY_R16_7.py`.
3. Wykonaj:

```powershell
& 'C:\Users\OPERATOR\PycharmProjects\0!n\.venv\Scripts\python.exe' -B .\APPLY_R16_7.py -Apply
```

4. Uruchom dotychczasowy `run_studio.py`, odśwież UI przez Ctrl+F5. Dokładny znany profil usług migruje do `moon-pr456-r16_7` z kopią poprzedniej konfiguracji. Renderer Node i profil zalogowania nie wymagają zmiany.
5. Wybierz bieżący plik lub małą gałąź źródeł → Backend / Komunikacja → Funkcje → Rozwój gałęzi. Wybierz tryb **Flota: plan SaaS → zadania LOCAL → ocena → zapis**.
6. W **Budżet i wielkość floty** wybierz czas, liczbę konstruktorów i równoległość. Wpisz cel, sprawdź podgląd i wybierz **Wykonaj w tle**. Drony powinny być widoczne przed odpowiedzią SaaS. Kliknięcie drona lub zadania pokazuje jego dane i potwierdzenia.
7. Dla wcześniejszej misji z błędem limitu użyj odczytu archiwum. Nowy kontrakt wymaga nowej misji; nie zmienia zakresu ani terminu już dopuszczonej misji.

Bez `-Apply` skrypt wykonuje wyłącznie plan. Plik `.py` uruchamia się Pythonem. Instalator odmawia nadpisania nieznanych zmian i zapisuje kopię. Nie wyłącza obcych procesów, nie wysyła SaaS i nie uruchamia workerów. Wymaga konta właściciela projektu; SYSTEM go nie zastępuje.

Po instalacji testuj prosty komentarz, następnie cel obejmujący kilka zadań. Sprawdź oddzielnie: plan SaaS, potwierdzenia inferencji LOCAL, ocenę SaaS i odczyt zmienionych plików. `READY` połączenia ani animacja nie potwierdzają ukończenia. Testy zachowania pozostają `NOT_RUN`, dopóki aplikacja nie ma dowodu ich wykonania; odmowa lub `NEEDS_EVIDENCE` zatrzymuje zapis.

Rollback kodu po zatrzymaniu Studio:

```powershell
& 'C:\Users\OPERATOR\PycharmProjects\0!n\.venv\Scripts\python.exe' -B .\APPLY_R16_7.py -RollbackBackup 'dokładna ścieżka kopii zwrócona przez instalator' -Apply
```

Rollback kodu nie przywraca automatycznie konfiguracji runtime ani danych misji. Ich właściciel zachowuje osobne kopie i historię.
