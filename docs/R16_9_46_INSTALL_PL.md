# LION 0!n · R16.9.46 · instalacja z Downloads

W przykładach historycznych `OPERATOR` oznacza konto właściciela instalacji. Przed użyciem polecenia wstaw właściwą nazwę konta i ścieżkę profilu.

Paczka aktualizuje dokładnie zweryfikowaną instalację R16.9.45. Rozpakuj ją w Downloads, poza katalogiem projektu. Zatrzymaj `run_studio.py` przyciskiem Stop w PyCharm i zamknij natywne okno brokera tego projektu.

W PowerShell, w katalogu `LION_UPGRADE_R16_9_46_TEST`, wykonaj:

```powershell
& 'C:\Users\OPERATOR\PycharmProjects\0!n\.venv\Scripts\python.exe' -B .\APPLY_R16_9_46.py -Apply
```

Bez `-Apply` skrypt wykonuje tylko plan. Uruchom ponownie Studio w PyCharm, odśwież interfejs przez Ctrl+F5 i utwórz nową misję. Przy włączonym autostarcie runtime Studio rozpoczyna ładowanie lokalnego modelu w tle. Start misji LOCAL korzysta z tej samej usługi; nie trzeba osobno uruchamiać serwera modelu.

Konfiguracja startu używa istniejących plików `gpt-oss-20b-MXFP4.gguf` i `llama-server.exe` na MOON, ich przypiętych hashy i rzeczywistej nazwy RTX 5090. Paczka nie pobiera modelu i nie zawiera plików wykonywalnych. Nie zmienia ustawień ani kolejki transportu SaaS. Obsługę LOCAL włącza tylko dla istniejącego profilu właściciela z usługą `local_model` bez własnej konfiguracji startu i z pasującym adresem loopback. Własna konfiguracja startu operatora oraz wyłączony runtime są zachowane.

Instalator zachowuje dane w `workspace`, sesje, misje, dotychczasowy `runtime-services.json`, środowisko `.venv`, lokalny `run_studio.py` i pliki spoza pakietu. Tworzy dokładną kopię zmienianych plików i zapisuje manifest na końcu. Przy konflikcie lub nadal działającym procesie przerywa zapis. Cofnięcie jest dostępne przez `--rollback` ze ścieżką kopii wypisaną przez instalator oraz `-Apply`.

Stan i logi własnego modelu znajdują się w `workspace/runtime/local_model`: `state.json`, `server.stdout.log` i `server.stderr.log`. Uruchomienie procesu i zdrowy endpoint są obserwacjami dostępności; rzeczywista inferencja i wykonanie zadania mają osobne potwierdzenia. Dokładne wyniki testów i ich ograniczenia zawiera `WYNIK_TESTOW.json`.
