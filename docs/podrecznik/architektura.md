# Architektura 0!n

Studio łączy edytor sceny 3D, wersjonowany magazyn artefaktów oraz panel pracy z modelami. Wybrany na scenie obiekt wskazuje przedmiot operacji. Operator może obejrzeć jego źródło, poprosić o objaśnienie, przygotować program rozwoju albo sprawdzić wynik wcześniejszego wykonania. Rozmowę z modelem, zapis artefaktu i zmianę pliku obsługują odrębne moduły. Dowód ukończenia trzeba odczytać u właściciela konkretnej operacji.

## Od uruchomienia do otwarcia projektu

Wejście katalogu projektu to [run_studio.py](../../run_studio.py). Zwykły start z PyCharma sprawdza działającą instancję na porcie 18765. Uznaje ją za właściwą po odpowiedzi zdrowia, korzeniu źródłowym i ścieżce domyślnej bazy. Wtedy otwiera jej adres. Przy jawnym wyborze parametrów przekazuje argumenty do serwera.

[StudioHTTPServer](../../src/lion_studio/server.py) tworzy usługę na interfejsie zwrotnym, inicjalizuje magazyn i diagnostykę, wiąże katalog źródłowy ze swoim modelem oraz sprawdza zapisane projekty. Dalsze usługi, m.in. rejestr i urządzenia komunikacyjne, tworzy za pośrednictwem właściwości przy pierwszym użyciu. Ustawieniami domyślnymi sterują `server.main`, profil w katalogu roboczym i flagi uruchomieniowe. Kod interfejsu ładuje się z [web](../../src/lion_studio/web). [pyproject.toml](../../pyproject.toml) określa dystrybucję Pythona, a odpowiedź `GET /api/health` identyfikuje aktywny proces Studio. Wydania historyczne i aktualizacje fragmentów kodu mają własne oznaczenia.

## Gdzie szukać implementacji

| Obszar | Główne wejście i wynik |
| --- | --- |
| Geometria i symulacja | [lion_polyhedral](../../src/lion_polyhedral) zawiera model, protokół, ewolucję i demonstrację. [model.py](../../src/lion_studio/model.py) normalizuje i waliduje dokument Studio. [structural_geometry.py](../../src/lion_studio/structural_geometry.py) analizuje układ i relacje. Widok rysuje [renderer.js](../../src/lion_studio/web/renderer.js). |
| Projekty i samomodelowanie | [store.py](../../src/lion_studio/store.py) zapisuje dokument, rewizję i zdarzenie. [self_workspace.py](../../src/lion_studio/self_workspace.py) wiąże źródła z projektem początkowym, a [self_model.py](../../src/lion_studio/self_model.py) odczytuje podmiot i jego kontekst. |
| Katalog i rejestr artefaktów | [catalog_store.py](../../src/lion_studio/catalog_store.py) przechowuje rewizje katalogów. [artifact_registry.py](../../src/lion_studio/artifact_registry.py) odpowiada za tożsamość, historię i relacje artefaktów. [artifact_analysis.py](../../src/lion_studio/artifact_analysis.py) udostępnia raporty i materiał dowodowy. |
| Źródła i dokumentacja | [source_workspace.py](../../src/lion_studio/source_workspace.py) obsługuje operacje na skonfigurowanym drzewie źródeł. [source_model.py](../../src/lion_studio/source_model.py) tworzy reprezentację odczytanego kodu. [documentation_model.py](../../src/lion_studio/documentation_model.py) wiąże dokumenty ze źródłami. Przy analizie trzeba uwzględnić limity katalogu i listę pominiętych plików. |
| Symulacja wybranego źródła | Serwer wiąże zaznaczenie z projektem, ścieżką i skrótem źródła. Scenariusz modeluje jedną drogę przez kod z uwzględnieniem wybranych warunków. Lokalny katalog przechowuje dziennik przebiegu, a odtwarzacz wiąże krok i wiersz źródła z parą punktów w widoku 3D. Kamera kadruje tę parę. Punkty wywołania spoza modelowanego pliku należą do prezentacji przebiegu. [Powiązanie pliku](../../src/lion_studio/source_process.py) · [Scenariusz](../../src/lion_studio/source_process_scenario.py) · [Odtwarzacz](../../src/lion_studio/web/simulation-playback.js) |
| Ewolucja projektu | [evolution.py](../../src/lion_studio/evolution.py) symuluje przebieg kolejnych generacji. [artifact_evolution.py](../../src/lion_studio/artifact_evolution.py) porównuje kandydatów i odczyty skutków. [Model ewolucji](../model/ewolucja.md) wskazuje wynik i test każdej operacji oraz drogę kandydata do rzeczywistej publikacji. |
| LPCL i sterowanie | [lpcl.py](../../src/lion_studio/lpcl.py) korzysta z przypiętego kompilatora w [_vendor/lion_canonical](../../src/lion_studio/_vendor/lion_canonical). Wynikiem kompilacji jest reprezentacja programu i wynik kontroli wstępnej. [control_plane.py](../../src/lion_studio/control_plane.py) kieruje późniejszą dyspozycję do zarejestrowanej operacji. |
| Przygotowanie i wykonanie misji | [branch_development.py](../../src/lion_studio/branch_development.py) składa usługi modelu, urządzeń, rejestru i źródeł. [problem_solving.py](../../src/lion_studio/problem_solving.py) prowadzi stan problemu i rozlicza warunki zakończenia. [problem_control.py](../../src/lion_studio/problem_control.py) obsługuje decyzje dotyczące kontynuacji. [help_mission.py](../../src/lion_studio/help_mission.py) obsługuje fazy programu. |
| Help | [help_service.py](../../src/lion_studio/help_service.py) wiąże generację objaśnienia z podmiotem i epoką, przechowuje obserwacje oraz publikuje opis. |
| Nadzór nad pracą Studio | [Supervisor](../../src/lion_studio/supervision.py) prowadzi próby startowe i utrwala wynik. [Sondy](../../src/lion_studio/supervision_probes.py) sprawdzają elementy środowiska, a [agent LOCAL](../../src/lion_studio/supervision_agent.py) interpretuje obserwacje. Regułę dopuszczenia i kontrakt nowych sond opisuje [Nadzór](NADZOR.md). |
| Komunikacja i wykonawcy | [communication_devices.py](../../src/lion_studio/communication_devices.py) wersjonuje urządzenia, kontrakty, powiązania i funkcje. [holomosaic.py](../../src/lion_studio/holomosaic.py) prowadzi stan konkretnej wymiany, a [canonical_saas.py](../../src/lion_studio/canonical_saas.py) adaptuje ścieżkę SaaS. [runtime_bridge.py](../../src/lion_studio/runtime_bridge.py) komunikuje się m.in. z bramką i Mission Control. |
| Rozmowy R24 | [r24_conversations.py](../../r24_conversations.py) udostępnia odczyt rozmowy SQLite i zapis w dedykowanej bazie lokalnej. [SOURCE.json](../../src/lion_studio/r24_ledger/SOURCE.json) wskazuje pochodzenie plików i rewizje. Zdarzenie `PERSISTED` potwierdza lokalne utrwalenie. |

## Model projektu i źródła

Własność projektu jest rozdzielona według operacji. Drzewo robocze dostarcza bieżące bajty, Git przechowuje zatwierdzone źródła, a zapisany projekt utrzymuje decyzje autora o geometrii i relacjach. Obserwacja projektu wiąże pomiar z jego zakresem i generacją. Polecenia odświeżenia, zapis projektu, commit i push mają odrębne wyniki. W diagnozie należy porównywać obserwacje tego samego projektu i zakresu. [Kontrakt ewolucji](../model/ewolucja.md) · [Procedura operatora](OBSLUGA.md#scena-i-struktura)

### Ciągłość wyboru LIVE, symulacji i Manual

Rewizja zapisanego projektu nie jest generacją obserwacji ani identyfikatorem jej katalogu. Manual rozwiązuje wskazanie za pośrednictwem istniejącego właściciela [LiveWorkspace](../../src/lion_studio/live_workspace.py): sprawdza projekt, zakres, generację, katalog i rewizję względem publikacji serwera. Widok nawigacyjny jest odtwarzany z przypiętego katalogu. Wnętrze pliku zachowuje odniesienie do nadrzędnej generacji LIVE; plik i deklaracja są rozpoznawane według rodzaju, ścieżki, SHA-256, nazwy kwalifikowanej i pozycji symbolu, a nie podobieństwa nazw. Wewnętrzny fragment bez odpowiednika katalogowego zachowuje własną tożsamość związaną z plikiem.

[problem_selection.py](../../src/lion_studio/problem_selection.py) wiąże generację i przypięcie źródła z digestem wyboru, ponownie sprawdza aktualność przed przygotowaniem i wykonaniem oraz zachowuje format starszych zapisów misji. Odczyt historycznej projekcji nie dopuszcza nowej misji. Niepełna obserwacja pozwala rozpoznać węzeł, ale nie poświadcza nieodczytanych bajtów. Wybór, symulacja, uruchomienie programu oraz zgoda META-SBOM pozostają oddzielnymi operacjami. Nie powstaje drugi rejestr ani dodatkowy obserwator.

## Droga wiadomości

Funkcja w Brokerze wskazuje wersję powiązania. Powiązanie wskazuje urządzenie i kontrakt danych. Utworzenie sesji przypina te odniesienia. Plan określa treść, kontekst, adresata, identyfikator żądania i skrót planu. Po poleceniu wykonania transport prowadzi wymianę pod tym samym identyfikatorem. Studio sprawdza zwróconą treść względem schematu wyjścia. Wynik można ponownie odczytać z historii tej sesji.

W przeprowadzonym teście funkcja **Rozmowa LOCAL** rozwiązała działanie 23 + 19. Po ponownym odczycie sesji historia zawierała wynik 42, stan aplikacyjny `COMPLETED` i stan transportu `DELIVERED`. Aby powtórzyć próbę, trzeba najpierw podłączyć model do własnego profilu. Odbiór misji rozwojowej wymaga dodatkowo sprawdzenia jej celu i skutku.

## Co działa w samym Studio, a co wymaga integracji

Po sklonowaniu kodu można uruchomić lokalny edytor, sprawdzić jego tożsamość, tworzyć projekty, obserwować rewizje i korzystać z kompilatora LPCL. Wbudowany katalog przedstawia sześć plików publicznego pakietu `src/lion_polyhedral`. Po wejściu w ten pakiet na scenie można prześledzić importy, klasy, metody i ich położenie w kodzie. Przykład daje się odtworzyć z [generatora atlasu](../../tools/build_public_atlas.py). Atlas własnego projektu powstaje po wskazaniu odpowiedniego źródła. Wydanie publiczne przechowuje kod adapterów. Dołączenie prawdziwego urządzenia, modelu lub sesji wymaga konfiguracji w środowisku operatora.

| Składnik | Rola | Jak sprawdzić w swojej instalacji |
| --- | --- | --- |
| Studio | Proces Pythona udostępnia interfejs i API na pętli zwrotnej, domyślnie na porcie 18765. | Odczytać zdrowie aplikacji i lokalizację jej bazy. |
| Model LOCAL | Osobny serwer inferencji rozwiązuje zadanie przesłane przez urządzenie lokalne. | Odczytać gotowość modelu, a następnie wynik nowej rozmowy LOCAL. |
| Bramka wykonawcza | Adapter łączy domenę rozmów i operacje runtime z przygotowanym wydaniem bramki. | Sprawdzić wersję źródła i gotowość usługi wybranej w profilu. |
| Most i połączenie SaaS | Osobny transport wymaga ważnej sesji providera. | Sprawdzić gotowość sesji, a po wysłaniu odczytać to samo żądanie. |
| Mission Control, ingress i MCP | Integracje środowiskowe obsługują przyjęcie dyspozycji, przekazanie oraz powrót odpowiedzi. | Sprawdzić właściciela każdej usługi w danym wdrożeniu i identyfikatory rzeczywistej operacji. |

[runtime_gateway.py](../../tools/runtime_gateway.py) sprawdza przypięte wydanie bramki przed jego załadowaniem. Oczekiwane wydanie oraz lokalizacja źródła zależą od profilu. Moduł R24 zapewnia lokalną obsługę rozmowy. Pełna integracja z bramką wymaga uruchomionego wykonawcy i właściwego powiązania. Przy przenoszeniu środowiska osobno rozlicza się kod Studio, dane robocze, wydanie bramki, proces modelu i sesje providerów.

## Kontrola zmian źródeł

W R1 wykonawca `SourceWorkspace` rejestruje wniosek dla chronionego korzenia i sprawdza zakres przed zapisem. Manifest łączy plan i jego kierunek z konkretnymi bajtami. Autonomy pokazuje decyzję, wykonanie i odczyt jako osobne etapy. [META-SBOM](META-SBOM.md)

Podczas publikacji misji Tiger zapisuje stan `WAITING_META_SBOM` z identyfikatorem kandydata i wynikiem sprawdzenia każdego planu. Zmiana tego stanu lub wyniku tworzy zdarzenie publikacji na osi czasu. Panel **Generacja** czyta stan bieżącej misji również wtedy, gdy operator ogląda jej wcześniejszą rewizję. Przejście do wniosku pobiera stan decyzji z księgi po pełnym SHA-256. Wznowienie korzysta z istniejącego planu i ponownie sprawdza warunki wykonania. Świadectwo zapisu i odczyt pliku potwierdzają skutek w źródłach.

### Powiadomienia o zmianie katalogu

W Windows operacje `ReadDirectoryChangesW` dla otwartego projektu mają jednego trwałego właściciela. Ten sam wątek otwiera uchwyt, zleca i ponawia odczyt oraz go zamyka. Zakończenie żądania HTTP pozwala nadal odbierać zmiany w katalogu. Po utracie powiadomień Studio wykonuje pełną kontrolę i ponawia połączenie z systemem plików. Powrót powiadomień uruchamia kolejne uzgodnienie, które obejmuje zmiany z przerwy. W diagnostyce generacji obiekt `metrics.notifier` pokazuje stan obserwatora i ostatni błąd, a `metrics.strategy` podaje, czy skanowano pełen zakres, czy zmienione ścieżki.

## Zakres indeksu źródeł

[Indeks źródeł i API](indeks-zrodel-api.json) jest wygenerowany z publicznego drzewa dystrybucji. Pola `scope`, `count`, `python` i `parse_errors` podają zakres i wyniki analizy. Wykaz obejmuje oba pakiety pod `src`, katalog `tools` oraz wybrane wejścia z katalogu głównego. Dla każdego pliku zapisano ścieżkę względną, rozmiar i SHA-256. Pola `classes` i `module_functions` obejmują publiczne definicje najwyższego poziomu w Pythonie. Prywatny katalog roboczy, treść rozmów oraz dane operatora znajdują się poza zakresem indeksu.

Indeks odtwarza [generuj_indeks.py](generuj_indeks.py). W kopii roboczej z Git generator wybiera śledzone pliki z wymienionego zakresu i analizuje ich bieżące bajty. Wyeksportowane drzewo bez `.git` służy do analizy przygotowanej dystrybucji. [Inwentaryzacja repozytorium](ROZWOJ-I-TESTY.md#inwentaryzacja-repozytorium) opisuje osobny spis wszystkich plików wskazanego commita, w tym testów, instrukcji i archiwalnych narzędzi.
