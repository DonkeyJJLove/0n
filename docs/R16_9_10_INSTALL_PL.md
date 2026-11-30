# R16.9.10 — odczyt planu SaaS i rozdzielenie hipotez LOCAL

W przykładach historycznych `OPERATOR` oznacza konto właściciela instalacji. Przed użyciem polecenia wstaw właściwą nazwę konta i ścieżkę profilu.

Baza: R16.9.9 (`0.16.9.post9`). Nowa wersja: `0.16.9.post10`, panel `16.9.10-rc1`.

Zatrzymaj Studio przyciskiem Stop w PyCharm i zamknij broker tego projektu. Rozpakuj `LION_FIX_R16_9_10.zip` do Downloads, poza projektem. W folderze zawierającym `APPLY_R16_9_10.py` wykonaj:

```powershell
& 'C:\Users\OPERATOR\PycharmProjects\0!n\.venv\Scripts\python.exe' -B .\APPLY_R16_9_10.py -Apply
```

Bez `-Apply` otrzymasz plan aktualizacji. Plik `.py` uruchamiaj przez Python. Instalator sprawdza aktywne procesy projektu; samo zamknięcie karty przeglądarki nie zatrzymuje backendu. Przy aktywnych procesach podaje ich PID i kończy pracę przed zapisem. Nie zatrzymuje procesów samodzielnie.

Instalator wymaga zgodnego manifestu R16.9.9 i zachowanych plików zarządzanych. Sprawdza integralność, tworzy kopię i zapisuje nowy manifest na końcu. Nieznane lokalne zmiany blokują nadpisanie. Workspace, bazy, misje, bindy, sesje, cookies oraz konfiguracja modeli pozostają w projekcie. Historyczny fixture HTML jest pomijany przed odczytem bazy i wykluczony ze źródeł paczki. Instalacja nie wymaga wyłączania ochrony antywirusowej.

Po instalacji uruchom `run_studio.py`, odśwież panel przez Ctrl+F5 i sprawdź wersję `16.9.10-rc1`. Wybierz artefakt oraz przygotuj nową misję rozwoju z opisem zadania. Sprawdź podgląd programu i uruchom go jawnie. Po uzyskaniu zarysu LOCAL jawnie uruchom planowanie floty. Nowe reguły odczytu planu są częścią nowego programu; instalacja nie zmienia ani nie uruchamia wcześniej dopuszczonych misji.

W odczytanej awarii odpowiedź SaaS dotarła, ale umieściła `source_requirements` wewnątrz `order`, zamiast obok niego. Dodatkowo zakres `run_studio.py:8..12` obejmował pustą linię edytora po końcowym LF, podczas gdy plik miał 11 fizycznych linii. Nowy program dopuszcza dwa dokładnie określone zapisy wejściowe i zachowuje dowód ich odczytu. Nie usuwa pozostałych pól, nie dopasowuje źródeł przybliżeniem i nie rozszerza zakresu plików.

Lista zarysu LOCAL jest prezentowana jako hipoteza. W odczytanej misji propozycja `studio_launch.log` pochodziła z zarysu LOCAL; SaaS wybrał później rezultat na STDOUT. Samo pojawienie się pliku w hipotezie nie tworzy uprawnienia do jego zapisania. Plan musi przejść własny kontrakt, kontrolę źródeł i możliwości wykonawcy, a kandydat — sprawdzenia, recenzję i dopuszczenie zapisu.

Stare misje i ich surowe wyniki pozostają dostępne do odczytu. Wynik nieustalony wymaga odczytu dokładnej istniejącej próby, a nie ponownej wysyłki. Ta aktualizacja nie odtwarza poprzedniej misji ani nie wydłuża jej budżetu. Szczegóły kontraktu i granice potwierdzenia opisuje `docs/R16_9_10_PLAN_CODEC_PL.md`.

Cofnięcie plików: uruchom ten sam instalator z `-RollbackBackup` i pełną ścieżką kopii podaną po instalacji. Bez `-Apply` zobaczysz plan; z `-Apply` przywrócisz pliki. Przed cofnięciem zatrzymaj Studio i broker. Cofnięcie kodu zachowuje historię baz i zmiany zapisane przez odrębne misje.

Wyniki i zakres testów zawiera `reports/r16_9_10/validation.json` w zatwierdzonej paczce. Testy z kontrolowanymi odpowiedziami i odczyt istniejącej misji nie potwierdzają nowego obiegu z żywym SaaS ani ukończenia dowolnego zadania.
