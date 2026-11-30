# Studio w zasobniku Windows

Kliknij prawym przyciskiem ikonę **Studio 0!n** obok zegara. Jeśli Windows ukrył ikonę, rozwiń dodatkowe ikony zasobnika. Pierwszy wiersz menu pokazuje stan Studio, drugi port oraz, gdy są znane, sposób uruchomienia i PID. Trzeci pozwala odczytać gotowość LOCAL i SaaS.

![Menu zasobnika Windows w stanie „Studio zatrzymane”, z dostępnym poleceniem „Uruchom Studio”](obrazy/zasobnik-windows.png)

*Rzeczywiste menu w odizolowanej konfiguracji testowej Windows. Numer portu należy do przykładu.*

| Co chcesz zrobić | Polecenie w menu | Jak sprawdzić wynik |
| --- | --- | --- |
| Wejść do działającego Studio | **Otwórz Studio** lub dwuklik ikony | Po ponownym sprawdzeniu instancji przeglądarka otworzy adres `http://127.0.0.1:<port>/`. |
| Uruchomić serwer | **Uruchom Studio** | Poczekaj na **Studio działa**. W drugim wierszu zobaczysz **Harmonogram zadań** lub **uruchomienie bezpośrednie**. |
| Zakończyć pracę serwera | **Zatrzymaj Studio** | Zapisz bieżącą pracę przed kliknięciem. Po zamknięciu serwera menu pokaże **Studio zatrzymane** i ponownie udostępni **Uruchom Studio**. |
| Ponowić odczyt po zmianie lub odmowie | **Odśwież stan** | Sprawdź stan, port i właściciela. Przy działającej instancji odświeżany jest również wiersz LOCAL i SaaS. |
| Wyłączyć monitor do końca sesji | **Zamknij tylko ikonę** | Ikona znika. Działające Studio nadal obsługuje swój port. Aby przywrócić ikonę od razu, otwórz skrót instalatora. |

**Studio działa** potwierdza działanie serwera. Jeśli obok **SaaS** widzisz **wymaga logowania**, otwórz Studio i przejdź do panelu **Połączenie SaaS / LOCAL**. Gdy pojawia się **nieodczytany**, monitor nie otrzymał rozpoznawalnego wyniku dla tej usługi. Bieżące połączenie i wynik konkretnej misji sprawdzisz osobno. [Praca z agentami](AGENTY.md)

## Współpraca z PyCharmem i Harmonogramem zadań

Standardowy **Run** pliku `run_studio.py` bez argumentów potrafi otworzyć istniejące Studio na domyślnym porcie, jeśli zgadzają się katalog projektu i baza danych. Jeśli PyCharm uruchomi serwer z obsługą zasobnika, **Zatrzymaj Studio** zamknie tę instancję, a IDE będzie działać dalej. Jeśli klikniesz **Zatrzymaj Studio** w trakcie odświeżania menu, zasobnik zapamięta wybraną instancję. Po odświeżeniu wyśle jej jedno żądanie zamknięcia. Jeśli w międzyczasie Studio uruchomi się ponownie, menu poprosi Cię o sprawdzenie bieżącego stanu. Możesz wtedy zdecydować o zamknięciu nowej instancji.

Jeśli za Studio odpowiada skonfigurowane zadanie Windows, monitor kieruje start do tego zadania. Zatrzymać można instancję, której proces serwera zarejestrował obsługę zamknięcia. Jeśli menu pokazuje **Zatrzymywanie z ikony wymaga jednorazowego restartu Studio**, na dysku może już być nowe wydanie, a port nadal obsługuje poprzedni proces. Zapisz pracę i niewysłany tekst w oknie SaaS przed przełączeniem. Zamknij starą instancję przez jej dotychczasowego właściciela, a następnie wybierz **Uruchom Studio**. Po pojawieniu się **Studio działa** polecenie **Zatrzymaj Studio** będzie dostępne dla wersji z obsługą zamknięcia. Gdy zobaczysz **Port zajmuje inny proces** albo **Nie potwierdzono właściciela Studio**, sprawdź port, katalog projektu i katalog danych wybrane przy instalacji. [Diagnostyka działającego Studio](UTRZYMANIE.md)

## Instalacja w swoim koncie Windows

Otwórz PowerShell w katalogu projektu z gotowymi `.venv\Scripts\python.exe` i `studio_control.py`. Instalator kompiluje program Windows Forms przy użyciu kompilatora C# z .NET Framework 4.x. Tworzy skrót ręczny, domyślnie dodaje również skrót do autostartu bieżącego użytkownika i uruchamia monitor.

```powershell
$instalacja = & '.\windows\tray\Install-StudioTray.ps1'
$instalacja | Select-Object Shortcut, StartupShortcut, Port
```

Domyślny port to `18765`, a katalog danych to `workspace` w obrębie projektu. Przy innym układzie podaj `-Root`, `-Workspace` i `-Port`. Aby uruchomić monitor ręcznie, otwórz plik wskazany przez `Shortcut`. Opcja `-NoStartup` pomija tworzenie skrótu autostartu w danym wywołaniu. Opcja `-NoLaunch` pozostawia uruchomienie monitora operatorowi. Autostart uruchamia ikonę po zalogowaniu do Windows.

Ten sam stan instancji odczytasz z katalogu projektu w PowerShellu. Podaj katalog danych i port zgodne ze skrótem.

```powershell
$root = (Get-Location).Path
$stan = & '.\.venv\Scripts\python.exe' -I -B '.\studio_control.py' --root $root --workspace (Join-Path $root 'workspace') --port 18765 status | ConvertFrom-Json
$stan | Select-Object state, owner, pid, can_open, can_start, can_stop, reason
```

Pole `reason` objaśnia wynik. Na przykład `LISTENER_WITHOUT_VERIFIED_REGISTRATION` oznacza, że kontroler znalazł proces nasłuchujący na porcie, lecz nie potwierdził jego rejestracji. Zatrzymanie przez kontroler wymaga bieżącego `instance_ref` odczytanego dla tego uruchomienia. Menu przekazuje je automatycznie.
