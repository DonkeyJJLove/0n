# Analiza artefaktów — kontrakt R58

## Właściciele i produkt

Rodzaj artefaktu nie wyznacza rodzaju rezultatu. Ocena README lub parsera jest raportem ANALYSIS; naprawa kodu jest SOURCE_CHANGE. AUTO stosuje jawne reguły WORK_PRODUCT_V1, pokazuje wybór przed przygotowaniem i dopuszcza zmianę przez operatora. Niejednoznaczne cele wymagają właściwego wyboru operatora; klasyfikator nie jest ogólnym rozumieniem języka. Misja zamraża rozstrzygnięty produkt, profil, wybór i budżety.

`ArtifactAnalysis` jest kompozycją, nie nową bazą ani niezależnym schedulerem. SelfModel/ArtifactRegistry odpowiadają za tożsamość, SourceWorkspace za granice źródeł, FunctionalCatalog i KnowledgeStore za opis autora, DocumentationModel za przypięte relacje dokumentacyjne, ReadingStore/ArtifactService zachowują dotychczasową reprezentację i odczyty strukturalne, ProblemSolving za wykonanie. Dotychczasowe analizy struktury, wpływu i pochodzenia nie stają się automatycznie semantycznym opisem roli.

Wspólny komponent `web/artifact-analysis.js` jest osadzony w Generacji i w Aktualnej roli i zależnościach Funkcjonalności. Profile role/dependencies/documentation/structure rozszerzają bazę w wersjonowanym `data/analysis_profiles.json`. Opcje perspektyw, aspektów oraz limitów są walidowane i przypinane; nie przyjmują callbacków ani poleceń wykonawczych.

## Poznanie i granice

Badanie obejmuje stały katalog projektu, wybrany artefakt oraz dostępne relacje. Spis i odczyty są ograniczone budżetem. Osobno mierzone są kompletność spisu, liczba kwalifikujących się plików, pliki i bajty przeczytane, braki, pokrycie źródła podstawowego i liczba dowodów. Ułamek przeczytane/ujęte w spisie nie oznacza pełnego projektu przy niepełnym spisie. Nie istnieje skalibrowany współczynnik prawdziwości semantycznej — jego wartość to null.

Obserwacje treści, sekcji i odwołań mają SHA i pozycje. Statyczny AST Python rozpoznaje ograniczony zbiór literalnych wyrażeń Path i miejsc read/write/open, bez wykonywania kodu. To kandydaci zależności; ścieżki względem CWD pozostają tak oznaczone. Zwykła wzmianka nie jest parserem ani dowodem uruchomienia. Dynamiczne ścieżki i kod innych języków wymagają dalszych adapterów/obserwacji. Łącza zewnętrzne są odnotowane, ich treści nie są pobierane. Nazwy chronione i wykluczony historyczny fixture są odrzucane przed zapytaniem o metadane.

Pełny rekord badania zachowuje piny odczytanych źródeł, fragmenty dowodowe oraz materiał właścicieli; nie jest pełną kopią repozytorium. Do modeli trafia jawnie ograniczony pakiet literalnych dowodów, lista dostarczonych identyfikatorów i liczba pominiętych w dostawie. Model nie może cytować niedostarczonego dowodu. Obszerne opisy autora pozostają oznaczone NOT_DELIVERED_OVERSIZE, a nie przedstawiane jako przeczytana wiedza. Brak materiału ma prowadzić do UNKNOWN lub kwalifikowanego ograniczenia.

## Misja i pamięć

ANALYSIS jest tylko do odczytu źródeł: `artifact.analyze` → interpretacja ANALYSIS_REPORT → `analysis.validate` → sprawdzenie zadeklarowanego związania → `problem.finish` → oddzielna recenzja REVIEW → zapis PUBLISH_RESULT. Nie uruchamia source.worker ani source.edit. Cztery operacje i dwie odpowiedzi to wynik kontrolowanego scenariusza pozytywnego, nie gwarantowany koszt każdej misji. Błędne raporty mają do trzech prób naprawy, wszystkie globalne budżety, anulowanie i czas nadal obowiązują.

Stały kontrakt raportu wyznacza wymagane pola i pochodzenie; nie udaje modelowego planu ani dowodu semantycznego. Walidator sprawdza dokładne wyprowadzenie raportu, tożsamości cytatów, wersję i aktualność wszystkich odczytanych źródeł. Recenzja jest odrębnym wnioskowaniem INFER; zgodność struktury nie dowodzi prawdziwości interpretacji ani realizacji celu poza sprawdzonym zakresem. `goal_verified` nie jest ustawiane przez samą poprawność JSON.

Rekordy `artifact_analysis_evidence` i `artifact_analysis_report` są wersjonowanymi artefaktami istniejącego ArtifactRegistry. Raport wiąże subject/selection/materialization, wektor źródeł, profil, dowody, cel i identyfikatory misji. Modality=HYPOTHESIS nie promuje interpretacji modelu do obserwacji. Historia raportów jest indeksowana tożsamością artefaktu w tym samym katalogu źródeł, pozostaje PINNED_HISTORY_NOT_REVALIDATED i nie zastępuje przyszłego aktualnego badania. Odtworzenie publikacji czyta zapisany wynik fazy, nie wykonuje jej ponownie.

Raport nie nadpisuje ręcznego opisu FunctionalCatalog ani KnowledgeStore. Może służyć jako przypięty materiał w kolejnej analizie; zaakceptowanie go jako zasady lub modelu przyszłości wymaga właściwego procesu właściciela. Raport dla migawki historycznej otwiera zachowane dane; próba nowego badania historycznej wersji bez zachowanych źródeł jest odrzucana, bez odwołania do bieżącego pliku.

## Interfejsy

GET `/api/development/analysis/profiles`, `/analysis/history?identity_ref=...`, `/analysis/report?id=...`, `/analysis/evidence?id=...` oraz POST `/analysis/intent` i `/analysis/capture` należą do istniejącego właściciela BranchDevelopment. capture wymaga expected_selection_digest, zapisuje dowody, nie wykonuje modelu ani zmiany źródeł. Misję przygotowuje i uruchamia istniejący `/problem/*`. Eksport Markdown i JSON zachowuje identyfikację oraz rejestr podstaw raportu.
