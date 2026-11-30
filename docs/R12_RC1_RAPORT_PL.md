# R12 RC1 — przegląd i wersja do dalszych testów

W przykładach historycznych `OPERATOR` oznacza konto właściciela instalacji. Przed użyciem polecenia wstaw właściwą nazwę konta i ścieżkę profilu.

Data: 19 października 2026. Wersja Python: `0.12.0rc1`; HTTP: `12.0-rc1`.
To aktualizacja istniejącego projektu R11/R11.1 na komputerze MOON.
Nie jest nowym instalatorem całej federacji ani przenośnym środowiskiem SaaS.
Projekt produkcyjny nie został zmieniony podczas przygotowania tej wersji.

## Podstawa i zakres

Podstawą są rzeczywiste pliki z przekazanego `0!n(1).zip`, a nie wyłącznie
stary manifest wydania. SHA-256 archiwum wejściowego:
`dd4191b90f6ab525bea3447842bf1f93030934b9f807541feaa989d3e796b54c`.
Uwzględniono wcześniejszą poprawkę historii źródeł w dwóch plikach, kontekst
RAG 1.5 i oba przekazane opisy docelowej konstrukcji. Kontekst federacji
traktowano jako wiedzę projektową; nie stanowi bieżącej telemetrii usług.

Przegląd obejmował model artefaktów i geometrię, lokalne/Git projekcje źródeł,
historię i przywracanie zmian, rejestr i ewolucję, kontrakty komunikacji,
broker, HTTP, współbieżność, osadzony UI, start/zamknięcie oraz aktualizację.
Osobne przeglądy porównały poprawki komunikacji i ewolucji z ich kontraktami.
Testy przeszły na odizolowanych danych. Nie wykonywano kodu z importowanych
repozytoriów ani instrukcji zapisanych w dokumentach kontekstowych.

## Zmiany

| Obszar | Poprawione zachowanie |
|---|---|
| Broker i recovery | Jedno przejęcie próby, bez równoległego wysłania; przerwana operacja LOCAL ma nieznany wynik i nie jest odtwarzana jako SaaS. Wynik lokalny ma walidację dopuszczenia i idempotencję. |
| Kontrakty i misje | Błędne typy konfiguracji, mapowania, RAG i adresata są odrzucane przed transportem. Zamrożona przestrzeń jest ponownie wiązana skrótem z sesją; plan powstaje w tej samej transakcji co odczyt kontekstu. |
| Chat w Pokładzie | Spóźnione odświeżenie nie podmienia bieżącej rozmowy. Nowy wątek czyści łańcuch i adresowanie. Zmiana danych unieważnia plan; pierwszy podgląd zachowuje wpisany tekst. Wynik null jest widoczny. |
| Historia źródeł | Usunięcie jedynej definicji z if/try/except/match zachowuje poprawną składnię przez pass. Match/case jest indeksowane. Przywrócenie zachowuje dokładne bajty, także CRLF. Wcześniejsza poprawka historii ścieżki pozostaje. |
| Projekcja dokumentacji | Ogrodzenia Markdown respektują rodzaj i długość znacznika; przykłady kodu nie tworzą sekcji ani linków dokumentu. Limit węzłów daje PARTIAL. |
| Ewolucja i geometria | Zagnieżdżone true i 1 są różne. Identyczny przypięty odczyt jest idempotentny. Metadane wejściowe nie podnoszą deklaracji geometrii do VERIFIED. Zbyt duża współrzędna daje kontrolowany błąd. |
| Życie procesu | Uruchomienie i zamknięcie własnego brokera są serializowane. Zamknięty serwer nie inicjuje go ponownie. Flagi --no-runtime i --no-native-browser umożliwiają oddzielne testy lokalne. |
| Regresje | run_checks.py przekazuje ścieżkę importu procesom potomnym; naprawiono rzeczywisty błąd uruchamiania testu współdzielonej bazy poza zainstalowanym pakietem. |
| Aktualizacja | Python obsługuje plan, apply i rollback. Przed zmianą sprawdza właściciela, aktywną aplikację, kompletność R11 i hashe. Nie kończy procesów automatycznie. Zachowuje dokładne kopie i odmawia nadpisania nieznanych lokalnych zmian. |

Backend nadal jest dialogiem wewnątrz Studio. Pokład korzysta z tych samych
rekordów komunikacyjnych i pokazuje chat. Oddzielny adres techniczny brokera
nie zastępuje tych widoków.

## Dowody testów

Pełny przebieg: **978 testów PASS, 0 failures, 0 errors**, 542.940 s.
Kontrola geometrii: 24 wierzchołki, 36 krawędzi, 14 ścian, Euler = 2.
Końcowy wynik pełnego przebiegu zapisano w `reports/r12/validation.json`
i `reports/r12/full-suite.txt`. Szczegóły przeglądów są w sześciu raportach
JSON obok. Wcześniejsze nieudane przebiegi służyły wykryciu i naprawieniu
błędów; nie są zaliczone jako końcowy PASS.

Rzeczywisty Electron na MOON, z przypiętymi bajtami programu, sprawdził
97 plików źródeł kandydata i lokalny serwer z jednorazowym workspace.
Scena Canvas 2D renderująca model 3D miała niepusty obraz. Cztery kategorie
Backend otwierały edytor bez opuszczenia głównego adresu. Podgląd funkcji
SaaS pozostał PLANNED z zerem wykonań. Bind JSON_MAP uruchomiony przez
Pokład przeszedł jeden raz do COMPLETED z `{"result":23}`. Nie wystąpiły
błędy konsoli. Nie używano profilu ani cookies konta użytkownika.

Próba ta dotyczy osadzonego UI. Opcjonalny samodzielny `broker.html` nie był
obecny w odizolowanym starym katalogu testowym i nie został nią sprawdzony.
Zrzut końcowego widoku jest wyłącznie diagnostyczny: kompozytor w tle
nie odświeżył klatki mimo gotowego DOM. Dowód funkcjonalny to DOM i HTTP.
W całym odbiorze R12 nie wysłano nowej wiadomości do żywego SaaS.
PLANNED, QUEUED i obecność sesji nie są dowodem utworzenia zewnętrznego wątku.
Test nr 9 w instrukcji operatora jest nadal obowiązującym testem odbiorowym.

Instalacja, powtórny apply i rollback są sprawdzane na kopiach znanych baz.
Końcowy ZIP podlega osobnemu skanowi Defenderem; wynik dotyczy dokładnych
bajtów archiwum i jest podawany przy przekazaniu paczki. Dawne wykrycie
MalUri.A!cl pozostaje historycznym wykryciem, bez przypisywania mu etykiety
fałszywego alarmu. Nie wyłączano ochrony i nie dodawano wykluczeń.

## Granice tej wersji

Transport SaaS zachowuje istniejące przypięcie do właściciela Windows,
projektu, Electron i profilu. R12 nie przenosi tego środowiska na inne konto.
Brak potwierdzonego zewnętrznego wyniku pozostaje widoczny jako niepewność;
recovery nie jest zgodą na automatyczne ponowienie wysłania.

Urządzenia i broker używają osobnych baz SQLite. Awaria między ich
transakcjami może pozostawić nieaktywny osierocony plan lub rozmowę.
Nie ma tu rozproszonej transakcji ani automatycznego odtworzenia wysyłki.
JSONL EvidenceArchive z rdzenia wielościanowego pozostaje konstrukcją
jednoprocesową; nie otrzymuje przez ten przegląd atestacji autentyczności
ani trwałości zapisu po utracie zasilania.

Pełna materializacja Semantic Cloud/Bean/LPCL, samodzielna ewolucja z
aktywacją usług i działanie całej federacji wymagają własnych integracji
i odbioru. Symulacja generacji i deklaracja kontraktu pozostają oddzielone
od wykonanego efektu. Te granice nie są ukrywane pod statusem lokalnych testów.

## Sposób dystrybucji i następny krok

ZIP zawiera tylko zmienione lub nowe zarządzane pliki, aktualne testy,
raporty, instrukcję i trzy manifesty. Pełny MANIFEST opisuje stan po
aktualizacji; payload_files wskazuje faktycznie dostarczone pliki.
REQUIRES_R11 sprawdza również istniejące pliki pominięte w delcie.
Nie dołączono baz, profili, ciasteczek, środowiska Python, Git, kopii
zapasowych, wykonywalnych binariów ani poprzednich skryptów PowerShell.
Pominięte pliki historyczne i pliki użytkownika pozostają w projekcie.

Rozpakuj paczkę poza projektem. Uruchom plan przez Python, zatrzymaj Studio
w PyCharm i jego natywny broker, a potem użyj tego samego polecenia z -Apply
jako OPERATOR. Dokładne polecenia, cofnięcie i tryb izolowany są w README.
Przeprowadź testy z `docs/R12_RC1_TESTY_PL.md`, zapisując konkretne ID i etap
ewentualnego błędu. Kod można cofnąć z kopii; zmiany danych workspace
zrobione podczas testów wymagają własnej spójnej kopii.
