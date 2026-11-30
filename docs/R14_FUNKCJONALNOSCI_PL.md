# R14: praca na przestrzeni funkcjonalności

R14 implementuje wspólny zakres funkcjonalności w istniejącej aplikacji. Definicje, zakresy, migawki, zamrożone wersje źródeł i pakiety zmian są artefaktami obecnego rejestru. Nie powstaje osobna baza tożsamości ani scheduler.

## Definicja, zakres i migawka

Funkcjonalność opisuje odpowiedzialność systemu. Może mieć kilka zakresów, np. implementacji, analizy lub naprawy. Zakres wskazuje artefakty początkowe, kierunki i typy relacji, wykluczenia oraz limity. Ten sam artefakt może należeć do kilku zakresów i nie jest przy tym kopiowany.

W **Definicja i zakres** utwórz funkcjonalność i zapisz ją. Następnie utwórz jej zakres. Artefakty początkowe można znaleźć w Bazie Artefaktów, wybrać ze sceny albo zaindeksować, podając względne ścieżki kodu, dokumentacji i testów. Odczyt pozostaje ograniczony do skonfigurowanego katalogu źródeł. Nazwa pliku ani identyczny SHA nie scalają plików z różnych katalogów źródeł.

Zapis kontroluje oczekiwaną rewizję. Konflikt z równoległą zmianą pozostawia szkic w formularzu. **Podgląd** nie zapisuje migawki. **Utrwal migawkę** zamraża skład, wersje, piny, powody, relacje, granice i ograniczenia. Kolejne migawki zachowują starsze dane.

Migawka ma osobne role BASELINE/CHECKPOINT/HISTORY/REFERENCE oraz niezależną intencję AS_IS/CANDIDATE/TARGET i cykl życia. Kandydaci i relacje proponowane nie stają się dowodem działania i nie rozszerzają automatycznie zaakceptowanego zakresu.

Limity są jawne: do 300 członków zakresu, 1800 przyjętych relacji i 4 MiB łącznie przechowanych źródeł. Pozostałe granice, kandydaci i propozycje mają osobne limity projekcji. Pominięcia trafiają do coverage. Kompletność dotyczy danego indeksu i profilu, a nie całej aplikacji lub runtime.

## Scena, Help i edytor

**Otwórz na scenie** pokazuje dokładną migawkę. Semantyczne edycje oraz zapis projektu migawki są zablokowane; lokalna geometria pozostaje stanem perspektywy. Pasek nawigacji pozwala wrócić do poprzedniego widoku i projektu operatora.

Help wskazanego członka korzysta z kanonicznej tożsamości i przypiętej migawki. Źródła Help są odczytywane z zamrożonych wersji, a nie zastępowane nowszym plikiem. Rzeczywista instancja UI, definicja komponentu oraz jej implementacja nadal pozostają odrębnymi przedmiotami.

**PLIK · STRUKTURA · PLAN ZMIANY** otwiera dokładne historyczne bajty. Edytor ma numery logicznych wierszy od 1, stały gutter, brak zawijania, pozycję wiersz/kolumna oraz przejście do wiersza przez Ctrl+G. Numery nie trafiają do kopiowanego kodu. SHA, BOM i końce wierszy są widoczne. CRLF i BOM są zachowywane; mieszane końce wierszy wymagają jawnego wyboru normalizacji.

Historyczna treść jest tylko do odczytu. **Odczytaj bieżący plik** jest osobną akcją i nie zmienia migawki. Dostępność tej akcji zależy od zgodności katalogu źródeł. Plany i wykonanie ponownie sprawdzają SHA oraz warunki właściciela. Dla Python i Markdown istnieje analiza struktury; pozostałe języki pozostają odczytem tekstu bez deklaracji kompletnego callgraphu.

## Różnicowanie i kompendium

W **Migawki** wybierz wcześniejszy stan. W **Różnicowanie** wskaż dwa zapisy. Porównanie rozdziela członkostwo, treść i piny źródeł, relacje, kandydatów, propozycje, granice, dowody oraz aktualność i metadane. Ruch na scenie nie jest zmianą funkcjonalną. Usunięcie pliku z zakresu nie usuwa go z dysku.

**Kompendium** zestawia implementację, dokumentację, testy, kontrakty i UI wraz z pochodzeniem i ograniczeniami migawki. Obecność pliku testu nie oznacza jego uruchomienia. Opracowanie można czytać i eksportować z panelu; nie nadaje ono uprawnień wykonawczych.

## Pakiety zmian

Wybierz przypiętą migawkę i otwórz **Pakiety zmian**. Do szkicu można dodać treść wybranego źródła, zmodyfikować ją i przygotować do 16 zmian plików. Format listy:

```json
[
  {"artifact_id": "kanoniczne ID członka migawki", "content": "nowa treść pliku"}
]
```

**Przygotuj pakiet i pokaż różnice** tworzy rzeczywiste plany istniejącego SourceWorkspace. Samo przygotowanie nie zapisuje kodu. **Wykonaj dokładnie ten pakiet** sprawdza wszystkie preimage przed pierwszym krokiem i wykonuje kolejno przypięte plany. Receipty pozostają w historii właściciela oraz pakietu.

To koordynacja kolejnych planów, nie globalna atomowa transakcja. Przerwanie daje jawny status INTERRUPTED. **Uzgodnij potwierdzenia i stan** odtwarza wynik z dziennika SourceWorkspace; dopiero potem można wznowić nieukończone kroki. Utrata odpowiedzi po zapisie nie powoduje ponownego zapisu już potwierdzonego kroku.

**Przywróć zmienione pliki** używa istniejącego restore i kontroluje postimage. Obcy zapis blokuje nadpisanie. Częściowe przywrócenie można uzgodnić i wznowić; już przywrócone kroki są pomijane. Powrót widoku, restore źródła oraz rollback instalacji są oddzielnymi operacjami.

## Broker i kontekst komunikacji

**Utwórz bind z tej migawki** otwiera istniejący konfigurator komunikacji z wariantem FUNCTIONAL_SNAPSHOT. Bind przypina identyfikator i digest. Sesja zachowuje konkretny manifest, kontrakt i epokę; nowa migawka nie podmienia kontekstu już rozpoczętej rozmowy.

Komunikacyjna projekcja przekazuje manifest, relacje i piny, z jawną kwalifikacją pominiętych treści opisowych. Pełne pliki pozostają w archiwum migawek i edytorze; do modelu dołącza się je osobno przez RAG. Obowiązują istniejące limity kontekstu, transport i mechanizm dopuszczenia.

Testy R14 sprawdzają rzeczywistą kompozycję definicji, sesji i lokalnego urządzenia deterministycznego. Nie wykonano w tym wydaniu zewnętrznej wysyłki do konta SaaS. Utworzenie prawdziwego wątku, pierwsza odpowiedź i dalsza wymiana wymagają odbioru na działającej sesji konta po instalacji. Wydanie nie zastępuje ChatGPT SaaS produktem API.

## Odbiór po instalacji

Sprawdź przykład Broker, jego Help, scenę, powrót, historyczny odczyt i przejście do aktualnego pliku. Zmień testowy opis przez plan, utrwal kolejną migawkę i porównaj ją ze starą. W osobnym pliku testowym wykonaj i przywróć pakiet zmian. Zweryfikuj, że równoległy zapis daje konflikt, a nie nadpisanie.

Przetestuj numery wierszy podczas przewijania poziomego i pionowego, resize oraz skalowania systemu. Automatyczna walidacja UI w tej paczce używa ścisłego DOM i rzeczywistych modułów JS. Natywnej przeglądarki i Windows nie uruchamiano w tym przebiegu.
