Profil LOCAL R16.7.9

W przykładach historycznych `OPERATOR` oznacza konto właściciela instalacji. Przed użyciem polecenia wstaw właściwą nazwę konta i ścieżkę profilu.

Właścicielem startu modelu pozostaje istniejący skrypt
`C:\Users\OPERATOR\PycharmProjects\ai_platform\tools\lion_control_plane_supervisor_windows.ps1`.
Helper poprawia dokładnie odczytaną wersję tego pliku. Dodaje osobny tryb
`-ModelOnly`, kontekst 8192 tokenów, reasoning budget -1 oraz reasoning effort medium.
Maksymalną długość każdej odpowiedzi ogranicza żądanie aplikacji i jej termin;
domyślny parametr serwera `-n 384` pozostaje zachowany.

Plan bez zmian:

```powershell
python -B .\tools\r16_7_9_local_model\configure_local_worker.py
```

Jawne wykonanie przez OPERATOR, po zamknięciu Studio i supervisora:

```powershell
python -B .\tools\r16_7_9_local_model\configure_local_worker.py -Apply
```

Plan sprawdza SHA źródła, EXE, biblioteki implementacji i pliku GGUF. Przed
zatrzymaniem wymaga pustych slotów modelu, właściwego SID właściciela, dokładnych
argumentów procesu, PID i czasu jego utworzenia. Zatrzymanie używa uchwytu jądra
systemu, a po starcie skrypt `-ModelOnly` uzgadnia argumenty i `/v1/models`.
Ta ścieżka nie wywołuje `-Once`: nie uruchamia panelu, WSL ani floty workerów.

Źródło otrzymuje kopię i atomowy zapis pojedynczego pliku. Błąd po zapisie
przywraca jego stare bajty, o ile nikt nie zmienił go równolegle. Efekt runtime
wymaga odrębnego uzgodnienia: po nieudanym starcie helper nie uruchamia modelu
ponownie ani nie zastępuje nieznanego procesu. Kopia i wynik znajdują się pod
`.lion-upgrade-backups/local-model-r16_7_9-*` projektu 0!n.

Samo READY profilu nie jest dowodem poprawnej odpowiedzi modelu. Testy helpera
obejmują plan, piny, tożsamość, zapis i rollback; parsowanie zmienionego
supervisora sprawdzono natywnym parserem PowerShell. Właścicielski restart
produkcyjny pozostaje do weryfikacji po uruchomieniu przez użytkownika.
