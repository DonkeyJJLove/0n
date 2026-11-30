# R16.9.5 — aktualizacja tras floty z zachowaniem bazy

W przykładach historycznych `OPERATOR` oznacza konto właściciela instalacji. Przed użyciem polecenia wstaw właściwą nazwę konta i ścieżkę profilu.

Baza: R16.9.4 (`0.16.9.post4`). Wynik: `0.16.9.post5`, panel `16.9.5-rc1`.

Zatrzymaj Studio w PyCharm i broker tego projektu. Rozpakuj `LION_FIX_R16_9_5.zip` do Downloads, poza projektem. W folderze z `APPLY_R16_9_5.py` wykonaj:

```powershell
& 'C:\Users\OPERATOR\PycharmProjects\0!n\.venv\Scripts\python.exe' -B .\APPLY_R16_9_5.py -Apply
```

Bez `-Apply` skrypt pokazuje wyłącznie plan. Skrypt uruchamiaj przez Python, nie przez `powershell -File`.

Instalator sprawdza pliki bazy, wykonuje kopię oraz zapisuje nowy manifest na końcu. Nie usuwa ani nie nadpisuje workspace, baz, misji, własnych bindów, sesji, cookies czy konfiguracji modelu. Nie zatrzymuje procesów samodzielnie. Wykluczony historyczny fixture HTML nie jest odczytywany ani pakowany. Nie są wymagane wyjątki antywirusowe.

Po instalacji uruchom Studio i odśwież UI przez Ctrl+F5. Sprawdź wersję `16.9.5-rc1`. Utwórz nową misję, rozpisz lokalnie i uruchom flotę. Na przygotowanie nowej misji aplikacja tworzy spójny, wersjonowany łańcuch kontrakt–bind–funkcja zgodny z aktualnym schematem. Operacja ta nie jest wysyłką do SaaS ani aktywacją misji.

Wcześniejsze misje i ich trasy zachowują oryginalne tożsamości. Stare PREPARED/OUTLINE_READY nie zostaną uruchomione pod zmienionym programem: otrzymają `FLEET_PROGRAM_UPGRADE_REQUIRES_NEW_MISSION`. Historycznych misji nie trzeba kasować. Istniejące zapisane żądania pozostają dostępne do dokładnego odczytu; ta aktualizacja nie odtwarza ich wysyłek.

Cofnięcie plików: ten sam instalator z `-RollbackBackup` i pełną ścieżką kopii podaną po instalacji. Bez `-Apply` pokazuje plan, z `-Apply` przywraca pliki. Przed cofnięciem zatrzymaj Studio i broker. Nowe wersjonowane rekordy bazy pozostają historią; starsza wersja aplikacji nie ma wykonywać nowych programów misji. Cofnięcie kodu nie cofa wykonanych zmian źródeł z misji.

Raport: `reports/r16_9_5/validation.json`. Próby używają istniejących klas produkcyjnych, zachowanej konfiguracji trasy i kontrolowanych odpowiedzi modeli. Nowa próba z żywym SaaS pozostaje do wykonania po instalacji.
