# Nadzór nad rozruchem i pracą Studio

W **Projekt i pliki** otwórz wskaźnik komponentu. Odczytaj stan całego przebiegu, wynik wybranej sondy, czas pomiaru i pola dowodowe. Określenie „działa” dotyczy operacji wymienionej w wyniku. Na przykład nasłuchujący port modelu pozwala rozpocząć połączenie, a poprawny wynik inferencji wymaga jeszcze nowego żądania i odpowiedzi. Każdy start procesu Studio rozpoczyna własny przebieg. Ponowne otwarcie karty tego samego serwera pokazuje aktualny przebieg.

## Jak odblokować pracę

1. Poczekaj na zakończenie testu. `PENDING` wskazuje sondę w kolejce, a `RUNNING` sondę wykonującą swój pomiar. W stanie `TESTING` Studio udostępnia diagnostykę. Próba wykonania zablokowanej operacji przez API otrzymuje HTTP 503 z kodem `STUDIO_SUPERVISION_FROZEN`.
2. Przy `BLOCKED` otwórz element z `FAIL` lub `UNKNOWN`. Pierwszy stan oznacza negatywny wynik sprawdzenia, drugi brak dostatecznego dowodu. Przy błędzie dziennika odczytaj pole `error_code` całego przebiegu i sprawdź zapis w katalogu danych Studio.
3. Usuń przyczynę wskazaną przez obserwację. Jeżeli problem dotyczy modelu, sprawdź profil i proces LOCAL. Przy problemie po stronie SaaS sprawdź bramkę, most i sesję dostawcy. Osobna próba SaaS E2E może wysłać syntetyczne żądanie przez skonfigurowane połączenie. Uruchom ją z panelu diagnostycznego, jeśli chcesz wykonać tę wysyłkę.
4. Powtórz test po przywróceniu usługi. Sprawdź bieżący `run_id` oraz wynik wszystkich elementów. `READY` dopuszcza zwykłe działania Studio. Misja nadal wymaga własnego recenzenta, dowodów wykonania i mandatu, jeśli obejmuje zapis chronionych źródeł. [Meta-SBOM](META-SBOM.md)


### Jak odczytać 9/10 po restarcie

Wskaźnik komponentu podaje wynik sondy w bieżącym przebiegu. Zdarzenie HTTP ma osobny czas, operację i ślad. Przy rozłączeniu w czasie restartu porównaj godzinę zdarzenia z początkiem aktualnej próby. Sonda Studio sprawdza jego tożsamość przez HTTP. Stan żądania do innej trasy można sprawdzić w **Śladach aplikacji**. Po wysłaniu jednorazowego testu SaaS otwórz **SaaS E2E** i poczekaj na dopasowaną odpowiedź. Praca odblokuje się po zatwierdzeniu wyniku całego przebiegu, łącznie z analizą LOCAL. Nie trzeba ponownie wysyłać wiadomości.

## Co pokazuje panel podczas uruchamiania

W czasie startu panel **Projekt i pliki** pozostaje czytelny. Wskaźnik postępu informuje, czy Studio czeka na wynik sondy, analizę LOCAL lub wczytanie projektu. Przy blokadzie otwórz szczegóły wskazanego komponentu. Reszta interfejsu jest wyszarzona do chwili, gdy testy zezwolą na pracę i zostanie wczytany widok projektu.

Aby po uruchomieniu sprawdzić aktualność modelu plików, otwórz **Na żywo** przy wyborze projektu. Odczytaj generację, liczbę porównanych ścieżek i liczbę plików, których treści udało się potwierdzić. Otwarty projekt z zarejestrowanym katalogiem reaguje na zmiany plików. **Historia** zachowuje wybrany stan. Wyniki sond **LOCAL** i **SaaS E2E** opisują odpowiedź usług w danym przebiegu.

## Czy LOCAL analizował stan źródeł?

Otwórz diagnostykę elementu i rozwiń **Analiza modelu LOCAL**. Przy kwalifikacji serwera kolektor pobiera opublikowaną obserwację **własnego projektu Studio**. Karta operatora może pokazywać inny projekt. W polu `project_observation` sprawdź generację, skrót zakresu, kompletność i liczniki zmian. Status `CHECKING` oznacza trwającą pracę, `PARTIAL` częściowe pokrycie, a `UNAVAILABLE` brak wystarczającego odczytu. Lista dodanych czy zmodyfikowanych plików może zmienić się przy całkowicie sprawnym systemie.

Wynik `inference_observed: true` wymaga powiązanego pokwitowania rzeczywistej odpowiedzi LOCAL. Po inferencji kolektor pobiera stan obserwacji po raz drugi. Pole `project_readback.matched` potwierdza zgodność tych dwóch odczytów opublikowanego stanu. Jeśli generacja lub jej kwalifikacja zmieniła się w międzyczasie, wynik analizy to `UNKNOWN`. W panelu zgodności projektu można rozpocząć ponowny pomiar dysku. Przebieg nadzoru zachowuje wybrany stan i hipotezę. Numer generacji, rozpoznane kategorie i liczniki wystarczają do analizy LOCAL; ścieżki, tekst źródeł i treść wyjątków pozostają poza tym wywołaniem.

Przy braku LOCAL sprawdź `inference_observed`, opis wyniku i sondę modelu. Zebrane fakty projektu pozostają dostępne. Wskazanie `project_sources` w wynikach LOCAL prowadzi operatora do diagnostyki odczytu źródeł. O gotowości procesu decydują sondy rozruchowe, o aktualności plików pomiar projektu, a o publikacji chronionej zmiany decyzja przypisana do konkretnego wniosku.

## Co rozstrzyga wynik

| Właściciel | Operacja i odpowiedzialność |
| --- | --- |
| Serwer Studio | Uruchamia test przy starcie i sprawdza jego stan przy dopuszczaniu pracy. Klient przeglądarkowy odczytuje tę samą decyzję. |
| Sondy komponentów | Każda wykonuje ograniczone sprawdzenie własnego komponentu i zwraca wynik z obserwacją. Dokładną implementację zawiera [rejestr sond](../../src/lion_studio/supervision_probes.py). |
| Supervisor | Nadaje identyfikator przebiegu, mierzy czas, przechowuje stan sond i zapisuje lokalne zdarzenia. Wymaga kompletu wyników `PASS` oraz zapisu wyniku końcowego. [Implementacja](../../src/lion_studio/supervision.py) |
| Agent diagnostyczny LOCAL | Kolektor wybiera identyfikatory elementów, statusy, czas pomiaru i kody zarejestrowanych incydentów. Model porządkuje do trzech problemów oraz wybiera komponent do sprawdzenia w pierwszej kolejności. Recenzent weryfikuje powiązanie odpowiedzi z żądaniem i dozwolony zakres wskazówek. [Implementacja](../../src/lion_studio/supervision_agent.py) |
| Operator | Ogląda punkty wspólne błędów, wykonuje czynność naprawczą i powtarza pomiar. Może porównać hipotezę LOCAL ze zdarzeniami tego samego przebiegu. |

Przy niedostępnym LOCAL dziennik zachowuje pomiary pozostałych elementów. Wynik sondy LOCAL uczestniczy w decyzji o gotowości. Dodatkowa interpretacja modelu ma charakter doradczy. Sugestia modelu nie zmieni wyniku sondy ani nie uruchomi naprawy. Zależność dwóch błędów wskazuje, od którego elementu zacząć badanie. Ustalenie przyczyny wymaga ponownego pomiaru po usunięciu usterki.

## Zakres prób na skonfigurowanym stanowisku

| Wskaźnik | Co rozstrzyga próba |
| --- | --- |
| Studio | Czy lokalny serwer HTTP zwraca oczekiwaną tożsamość usługi i wersję. |
| LOCAL | Czy rzeczywisty model odpowiada na nowe żądanie z treścią kontrolną i czy odpowiedź ma dowód inferencji powiązany z tym żądaniem. |
| Gateway | Czy bramka obsługuje wymagany kontrakt i odczyt listy rozmów. |
| Misje | Czy Mission Control obsługuje odczyt ostatnich misji. Sonda nie uruchamia zadania użytkownika. |
| Ingress | Czy właściciel usługi uzyskał HTTP 200 na skonfigurowanym adresie i potwierdził tożsamość Ingress oraz liczniki zdarzeń i tur. W profilu z uwierzytelnieniem właściciel dołącza nagłówek do tego samego żądania. |
| Broker | Czy uwierzytelniony odczyt brokera zwraca oczekiwany kontrakt. |
| Sesja | Czy właściciel sesji widzi gotową powierzchnię wprowadzania wiadomości. |
| Dziennik | Czy łańcuchy zdarzeń projektu przechodzą kontrolę oraz czy rejestrator potrafi zapisać i ponownie odczytać znacznik bieżącego testu. |
| Most SaaS | Czy właściciel mostu potwierdza gotowość transportu. |
| SaaS E2E | Czy syntetyczna wiadomość przeszła przez połączenie SaaS i została odczytana z odpowiedzią w prawidłowej rozmowie. |

Wynik u dołu panelu wymienia elementy, które blokują pracę. Jeśli przy SaaS E2E widzisz „oczekuje na zgodę”, możesz wysłać próbę bezpośrednio z panelu. Gdy widzisz „oczekuje na odpowiedź”, wybierz odczyt istniejącej próby. Panel otwiera katalog projektu po osiągnięciu `READY`. Rejestrator oznacza odmowę operacji podczas kwalifikacji kodem `STUDIO_SUPERVISION_FROZEN`.

Przy ustawieniach domyślnych pierwszy rozruch wymaga decyzji o wysłaniu diagnostycznej wiadomości do SaaS. Wybierz **Wyślij próbę do SaaS i powtórz testy**, aby dokończyć kwalifikację w nowym przebiegu. Jeśli kolejne starty mają w pełni samodzielnie sprawdzać połączenie, włącz **Testuj SaaS E2E przy każdym starcie**. Studio zapisuje tę zgodę w `supervision-preferences.json` w katalogu danych. Zgoda obejmuje syntetyczną próbę E2E. Wyłączenie opcji przywraca ręczne uruchamianie tej wysyłki. Studio czeka na odpowiedź do trzech minut. Gdy odpowiedź nadejdzie później, zwykłe ponowienie może jeszcze odczytać tę samą próbę w ciągu dziesięciu minut od wysłania. Szczegóły powrotu odpowiedzi odczytasz w wierszu SaaS E2E.

## Ślad testu i analiza po awarii

Supervisor zapisuje każdy przebieg w osobnym pliku `logs/supervision/<run_id>.jsonl` względem katalogu `--workspace`. Każdy wiersz ma numer sekwencyjny, identyfikator przebiegu, czas UTC i rodzaj zdarzenia. Odszukaj `COMPONENT_FINISHED` dla interesującego komponentu. W polu `component` znajdują się m.in. `status`, `summary`, `duration_ms` i `evidence`. `ANALYSIS_FINISHED` przechowuje wynik analizy, a `RUN_FINISHED` decyzję końcową. Po przerwaniu procesu historia rozpoznaje brak ukończonego przebiegu. Poprzedni pozytywny wynik pozostaje dostępny do porównania.

Po zamknięciu Studio można odczytać raport ostatniego przebiegu lokalnym interpreterem. Kod zakończenia 0 oznacza `READY`, 1 oznacza wynik zablokowany lub niekompletny, a 2 oznacza błąd odczytu lub argumentów. W instalacji ze źródeł, w PowerShellu w katalogu projektu, wykonaj poniższe polecenia. Opcja `--run` wybiera identyfikator odczytany w historii, a `--json` udostępnia raport do dalszej analizy. [Czytnik raportów](../../src/lion_studio/supervision_report.py)

```powershell
$env:PYTHONPATH = (Resolve-Path .\src).Path
& .\.venv\Scripts\python.exe -m lion_studio.supervision_report --workspace .\workspace
```

Działający serwer udostępnia poniższe operacje dla panelu. Panel przekazuje token sesji Studio przy odczycie historii, zdarzeń, incydentów i preferencji oraz przy żądaniach zmieniających stan. Błędy powiązanej operacji można odtworzyć z rejestratora Studio w `diagnostics.sqlite3`, śledząc jej `trace_id`. W widoku incydentów sprawdź stan rejestratora, zakres czasu i ślady. Stan `PAUSED` oznacza wstrzymaną rejestrację, a `UNAVAILABLE` brak dostępu do danych. Przy SaaS E2E panel porównuje identyfikator żądania z potwierdzeniem próby. Incydent innej rozmowy pozostaje dostępny z jej identyfikatorem i czasem. Ponowny odczyt tego samego stanu wymiany nie tworzy nowego incydentu. Gdy stan to `OBSERVED`, incydent jest sygnałem do otwarcia śladu. Sam wpis nie zmienia decyzji startowej. Po naprawie ponów test, aby uzyskać nową decyzję. [Odczyt incydentów](../../src/lion_studio/supervision_activity.py)

| Wywołanie | Wynik lub skutek |
| --- | --- |
| `GET /api/supervision/session` | Token panelu nadzoru. Odczyt działa również przy uszkodzonym projekcie. |
| `GET /api/supervision` | Bieżący przebieg z wynikiem każdej sondy i analizą. |
| `GET /api/supervision/history` | Ostatnie przebiegi dla tego workspace. |
| `GET /api/supervision/events?run_id=…` | Zdarzenia żądanego przebiegu w kolejności zapisu. |
| `GET /api/supervision/activity` | Incydenty w tym workspace od startu procesu Studio, powiązane przez identyfikator śladu. |
| `POST /api/supervision/retest` | Nowy test. Kolejne wywołanie podczas jego wykonywania odczytuje trwający przebieg. |
| `GET /api/supervision/preferences`, `POST /api/supervision/preferences` | Odczyt lub zapis wyboru `auto_saas` dla testu przy starcie tego workspace. |
| `POST /api/supervision/saas-retest` | Osobne żądanie testu z próbą wysłania i odbioru wiadomości diagnostycznej SaaS. |

## Dodawanie nadzoru do kolejnego elementu

W `build_probes(app)` zarejestruj stały identyfikator i funkcję bezargumentową. Wybierz minimalną operację, która bada kontrakt aplikacyjny tego elementu. Dla producenta i odbiorcy powiąż oba odczyty identyfikatorem konkretnej próby. Ustal limit czasu samego transportu. Na końcu zwróć słownik z polami `status`, `summary` i `evidence`. W polu dowodowym zapisuj wybrane liczniki, identyfikatory lub skróty. Dane sesji, pełne komunikaty modelu i poświadczenia pozostają u swoich właścicieli.

W testach sprawdź co najmniej odpowiedź poprawną, sprzeczną z kontraktem oraz brak odpowiedzi. Dla efektu wymagającego jawnej decyzji przygotuj osobne wywołanie diagnostyczne. Sprawdź ponowienie podczas aktywnej próby i po przekroczeniu czasu. Sonda przekraczająca limit może nadal kończyć pracę u właściciela, dlatego spóźniony wynik nie rozstrzyga kolejnego przebiegu. Dodaj etykietę do widoku, zależności i wskazówkę diagnostyczną do agenta LOCAL oraz powiązanie w katalogu samomodelu, gdy powstaje nowy panel lub adapter.

Dla operacji roboczej oznacz jej właściciela i zachowaj jeden identyfikator śladu w wywołaniach potomnych. Użyj `diagnostics.span(recorder, component, operation)` do rejestrowania początku, czasu, wyjątku i końca. Przy przekazaniu pracy do wątku przekaż kontekst przez `diagnostics.background(fn)`. Jeśli operacja kończy się odmową bez wyjątku, zapisz zdarzenie ze stanem i kodem przyczyny. W `supervision_activity.COMPONENTS` przypisz źródłową nazwę komponentu do jego identyfikatora diagnostycznego. Test integracji powinien odnaleźć w historii tego samego śladu wejście, zaobserwowany wynik i właściciela błędu. [Rejestrator Studio](../../src/lion_studio/diagnostics.py)

Testy regresji systemu można uruchomić bez startu produkcyjnej instancji. Wynik regresji rozlicza implementację. Gotowość poszczególnych usług na stanowisku odczytuje się z bieżącego testu startowego.

```powershell
$env:PYTHONPATH = (Resolve-Path .\src).Path
& .\.venv\Scripts\python.exe -B -m unittest discover -s tests -p 'test_supervision*.py'
```
