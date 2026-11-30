# R16.6.1 — zamykanie procesów należących do Studio

W przykładach historycznych `OPERATOR` oznacza konto właściciela instalacji. Przed użyciem polecenia wstaw właściwą nazwę konta i ścieżkę profilu.

Ta mała aktualizacja jest przeznaczona dla R16.6. Jeśli właśnie instalujesz R16.6, nałóż R16.6.1 przed ponownym uruchomieniem Studio.

1. Zatrzymaj Studio w PyCharm. Rozpakuj paczkę w Downloads, poza katalogiem projektu. Otwórz PowerShell w katalogu z APPLY_R16_6_1.py.
2. Uruchom:

```powershell
& 'C:\Users\OPERATOR\PycharmProjects\0!n\.venv\Scripts\python.exe' -B .\APPLY_R16_6_1.py -Apply
```

Bez `-Apply` otrzymasz plan. Instalator zachowuje workspace, sesję logowania i pliki użytkownika. Nie uruchamia usług, nie kończy procesów i zatrzymuje się przy nieznanych zmianach. Jeżeli uruchomiłeś już starsze Studio, jego pozostawione procesy mogą jeszcze wymagać zakończenia; poprawka zaczyna nadzorować procesy utworzone przy następnym uruchomieniu.

3. Uruchom run_studio.py i odśwież stronę Ctrl+F5. Wersja HTTP: 16.6.1-rc1. Profil transportu pozostaje moon-pr456-r16_6.
4. Sprawdź połączenie jak wcześniej, następnie zatrzymaj run_studio.py przyciskiem Stop w PyCharm. W ciągu kilku sekund gateway i broker uruchomione przez tę instancję powinny zakończyć pracę. Ponowne uruchomienie korzysta z istniejącego profilu logowania.

Zamknięcie samej karty interfejsu nadal nie zatrzymuje serwera. Okno logowania SaaS można ukrywać bez kończenia Studio. Zatrzymanie Studio kończy jego własne procesy komunikacyjne również przy wymuszonym zakończeniu, gdy Python nie wykona `finally`. Nie oznacza to anulowania zapytania już wysłanego do SaaS; po restarcie odczytaj istniejącą misję przed ponawianiem.

Na Windows osobny Job Object obejmuje proces nadzorujący i potomków przed uruchomieniem gatewaya lub brokera. Zamknięcie należącego do Studio kanału wejściowego, śmierć Studio albo śmierć procesu nadzorującego zamyka to drzewo. Mechanizm nie wyszukuje procesów do zabicia po nazwie, porcie ani historycznym PID. Nie przejmuje zdrowych usług uruchomionych przez inne aplikacje. Lokalne modele i istniejące jednostki WSL pozostają przy swoich właścicielach; Studio zwalnia jedynie własne połączenia do WSL.

Potwierdzono trzy scenariusze na rzeczywistym Windows z przekierowaniem interpretera z .venv: EOF, wymuszone zakończenie Studio i wymuszone zakończenie nadzorcy. Próby używały tymczasowych procesów testowych, bez uruchamiania produkcyjnego Electron ani SaaS. Testy procesów i warstwy kontrolnej są w reports/r16_6_1. Pełny test zalogowanego brokera pod nowym nadzorem pozostaje do wykonania w sesji użytkownika.

Wycofanie z kopii wypisanej przez instalator:

```powershell
& 'C:\Users\OPERATOR\PycharmProjects\0!n\.venv\Scripts\python.exe' -B .\APPLY_R16_6_1.py -RollbackBackup 'DOKLADNA_SCIEZKA_KOPII' -Apply
```
