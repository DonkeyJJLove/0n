# R16.9.24 — adaptacyjna pętla problemu

Nowa ścieżka w istniejącym panelu rozwoju wiąże cel, kontekst, warunki odbioru i budżet w jednym programie LPCL 1.2. Modele wybierają następne działanie na podstawie obserwacji. Nie ma osobnego przepisu dla komentarza, CSS, raportu czy obliczenia. Dotychczasowe misje zachowują własne programy, wyniki i widok.

## Współpraca

`ProblemSolving` jest adapterem aplikacji nad istniejącym `HelpMission`, kanonicznym sterownikiem misji, brokerem SaaS, `RuntimeBridge`, rejestrem artefaktów i `SourceWorkspace`. Nie wprowadza drugiego globalnego schedulera, brokera ani źródła uprawnień. Jedna operacja jest wykonywana naraz; agenda może zawierać wiele podproblemów i artefaktów. To nie jest deklaracja uruchomienia równoległych procesów dla każdej roli na diagramie.

Pierwszego koordynatora wybiera operator. Po znanej stagnacji reprezentacji lub obserwacji aplikacja może raz przekazać koordynację drugiej lokalizacji w ramach tego samego programu i niezmienionego budżetu. Nie robi tego dla nieznanego wyniku transportu ani po wyczerpaniu budżetu. Następnie `cognition.delegate` pozwala wybrać LOCAL lub SAAS dla dowolnej roli poznawczej. Odpowiedź delegata wraca jako INFER. Działanie deterministyczne jest wybierane z wersjonowanego katalogu; model nie może dostarczyć wykonywalnego callbacku ani polecenia powłoki.

## Wykonywalne znaczenie geometrii Tygrysa

| Element | Implementacja | Ograniczenie |
|---|---|---|
| Rama odniesienia | Cel, kontekst, kryteria, związanie runtime, źródeł i adapterów | Zmiana związania wymaga nowego dopuszczenia |
| TigerCore | Aktor, relacja, obiekt, porządek, próg/brak, niewiadoma | To jawny brief decyzji, nie prywatny tok rozumowania |
| Hipoteza i kontrhipoteza | Odrębne pola i falsyfikator dla kolejnego działania | Tekst modelu pozostaje INFER |
| Próba rozstrzygająca | Opcjonalne predykaty experiment na rzeczywistym wyniku operacji | Wynik dotyczy zakresu testu, nie ogólnej prawdy |
| Peryferia | Drzewo podproblemów, indeks źródeł, zachowane obserwacje i kandydaci | Bez obowiązku wysyłania całego projektu |
| Zmiana strategii | Wynik błędu lub kontrprzykład wraca do tej samej agendy | Brak postępu i globalny budżet kończą pętlę jawnym odroczeniem |
| Pochodzenie | OBS/ANCH/INFER/SIM oraz kontekst wspólnego pochodzenia | Zgoda dwóch ról nie tworzy dwóch niezależnych dowodów |
| Rytm | Zmierzone czasy według lokalizacji i celu wywołania | Średnia nie wydłuża limitu ani nie jest prognozą skalibrowaną |

Podstawą jest dokument `Geometria_Tygrysa_wykladnia_formalna_skorygowana.pdf`, SHA256 `33f2fcb35cdc401f25dae114508890803bc730945867384ccb82476103b647d5`, oraz kanoniczny scaffold ai_platform. Jest to implementacja wybranych reguł architektonicznych; nie dowód ogólnej inteligencji, zupełności ani rozwiązania każdego zadania.

## Kontrakty i komunikacja

Dodatkowe opisy modelu są archiwizowane. Nie powodują `PORT_EXTRA` w warstwie semantycznej i nie stają się argumentami wykonania. Operacja, jej argumenty i katalog pozostają typowane. Duplikaty kluczy JSON, niepełny JSON, niedopuszczony port i niejednoznaczne polecenie są odrzucane z informacją zwrotną.

LOCAL używa istniejącego dziennika dokładnych inferencji, profilu `TIGER_NEXT_ACTION_V1`, gramatyki odpowiedzi generowanej z katalogu API oraz pomiaru tokenów tym samym szablonem i tokenizerem. Zarys, cała zmiana pliku i wszystkie role nie muszą mieścić się w jednej odpowiedzi. `source.edit` przenosi mały fragment, a właściciel składa pełny plik.

SaaS używa istniejącego ukrytego transportu Node/Electron przez broker kanoniczny. Nie dodano otwierania okna logowania. Preflight mierzy dokładny komunikat po opakowaniu przez Hub. Indeksy zastępują kopie dużych obserwacji; ich pełna treść jest dostępna przez referencję. Nie podniesiono globalnego limitu transportu SaaS i nie usunięto pomiaru tokenów LOCAL.

`CommunicationEnvelope → MissionIntent → QueryPlan → RagContextEnvelope → SemanticScaffoldIR` używa czterech niezmienionych typów z ai_platform. Ta reprezentacja jest konsumowana przez kontrolę aktualności i projekcję wejścia modelu. Jest lokalną projekcją kontraktów kanonicznych, nie dowodem wdrożenia federacji ani bieżącej prawdziwości źródeł. Pochodzenie plików: `src/lion_studio/data/problem_semantics_origin.json`.

## Źródła, zdolności i dowody

`source.discover` wyszukuje w dopuszczonym projekcie; `source.read` odczytuje konkretny zakres i przypina hash całego pliku. Nowy wynik jest kandydatem CREATE, a nie żądaniem odczytu nieistniejącego wejścia. Odświeżenie zmienionego źródła wymaga jawnego `refresh`; stary kandydat nie jest automatycznie przebazowany.

`capability.discover` udostępnia dokładne schematy. `capability.compose` tworzy ograniczony przepis z istniejących czystych operacji danych i tekstu. Brak wykonawcy może stać się podproblemem budowy źródeł adaptera. Nowy kod nie jest automatycznie ładowany jako uprzywilejowane narzędzie w tej samej misji.

`verification.discover` wiąże istniejących dostawców sprawdzeń zachowania. `source.check` weryfikuje przypięcia, składnię i wybranego dostawcę. Statyczny PASS nie jest dowodem zachowania. Negatywny wynik dla aktualnego kandydata blokuje jego zakończenie; dodanie innego artefaktu nie usuwa tego wyniku. Istniejące checkery CAD i launchera zachowują własne wąskie zakresy.

Jawne warunki odbioru muszą mieć dokładny dowód `evidence.check`. Kryterium jest dopasowywane po predykacie, a nie po tym, czy model powtórzył etykietę. Bez kryteriów można zachować użyteczną propozycję, z `goal_verified=false`. Oddzielna recenzja poznawcza źródeł nie jest uniwersalnym checkerem zachowania.

Zapis kodu wymaga aktualnego kandydata, sprawdzeń i odrębnego wywołania recenzenta. Wszystkie plany właściciela powstają przed pierwszym zapisem. Nowe pliki we wspólnym nowym poddrzewie są publikowane jednym planem. Znane niepowodzenie uruchamia kompensację; utrata potwierdzenia wymaga dokładnego odczytu istniejących planów i receiptów. Odczyt nie wykonuje ponownie callbacku. Niejednoznaczny lub częściowy efekt nie staje się sukcesem.

## Obsługa

Otwórz dotychczasowy panel rozwoju dla projektu albo zaznaczonego artefaktu i wybierz **Pętla Tygrysa**. Opisz rezultat, wybierz początkową lokalizację i budżet, użyj **Przygotuj program**, następnie **Uruchom w tle**. Samo otwarcie panelu, historii lub statusu nie wykonuje inferencji.

Scena korzysta z brył modelera. Pokazuje przypięte źródła, kandydatów, rzeczywiście wywołane role i bieżący adapter. Krawędzie wynikają z referencji, a nie z pełnego połączenia wszystkich ikon. Rola logiczna nie oznacza osobnego procesu. Dziennik dopisuje działania; rozwinięty JSON nie jest zastępowany podczas odświeżania. Przycisk na bryle udostępnia jej dokładny stan.

**Odczytaj wywołanie** obserwuje ten sam identyfikator. Nie tworzy nowej wysyłki. Przy niedostępnym runtime należy uruchomić istniejący backend i odczytać zachowane żądanie zgodnie z jego dowodami. Stan nieznany nie uprawnia do wysłania duplikatu. Spóźniony wynik po wygaśnięciu lub anulowaniu jest archiwizowany jako historia; nie uruchamia operacji ani zapisu. Po zamknięciu Studio historia i wywołania pozostają zapisane; samo ponowne otwarcie widoku nie wznawia wysyłki.

Skończona liczba adapterów i możliwości modeli ogranicza zakres wykonywalnych zadań. Wynik odroczony zawiera konkretne brakujące wejście, zdolność albo dowód oraz zachowanych kandydatów. Pakiet jest wersją do dalszych testów szerokiego mechanizmu współpracy.
