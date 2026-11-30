# Studio R3.1: wnętrza artefaktów i dwie współrzędne architektury

Wejście do artefaktu pobiera teraz jego bezpośrednie podobiekty z pełnego katalogu architektury. Dwuklik bryły, przycisk wejścia w inspektorze, strzałka drzewa, okruszki ścieżki i przejście poziom wyżej korzystają z tego samego mechanizmu. Następny poziom nie zależy od głębokości pierwszej sceny 3D. W ręcznych projektach bez powiązania z katalogiem działa dotychczasowe zawieranie lokalne.

## Przejście przez rzeczywisty model

1. Uruchom `run_studio.py` w PyCharm i otwórz Studio. W części **Architektura / Git** wybierz katalog ai_platform, a następnie jego widok 3D.
2. Wejdź w `ai_platform`, następnie w **Źródła repozytorium**, `cyber_lion`, `architecture_projection` i `architecture_compiler.py`. Nazwa „Źródła repozytorium” oznacza kartę korzenia źródeł w dostarczonym atlasie; jej ścieżka to `.`.
3. Wnętrze pliku pokazuje deklaracje dostępne w katalogu: klasy i funkcje, a wnętrze klasy — jej metody. Liść otrzymuje komunikat o braku bezpośrednich dzieci. Brak dzieci nie jest obietnicą, że plik albo obiekt niczego nie robi.
4. Użyj ścieżki nad sceną, aby wrócić do wskazanego przodka. Przycisk poziomu wyżej otwiera rodzica w aktualnie wybranej topologii. **Katalog** prowadzi do korzenia katalogu architektury, który może obejmować kilka repozytoriów.
5. Jeżeli zakres ma więcej dzieci niż jedna strona, użyj **Następne** i **Poprzednie**. Domyślna strona mieści 36 dzieci. Licznik pokazuje rozmiar pełnego zakresu oraz widoczny przedział. Stronicowanie ogranicza scenę, a nie kasuje podobiektów.

Artefakty bez własnego zapisanego położenia otrzymują rozłożenie na siatce w przestrzeni XZ. Ręczne pozycje pozostają zachowane. **Dopasuj** obejmuje bieżące wnętrze, a klawisz **F** w scenie centruje zaznaczony obiekt.

Pole **Linie relacji** przełącza wszystkie połączenia, połączenia zaznaczonego obiektu albo ukrycie linii. Gdy zakres ma ponad 120 linii, początkowo pokazuje połączenia zaznaczenia. Kliknij artefakt lub wybierz go z drzewa. Licznik sceny podaje liczbę widocznych i dostępnych linii; lista i pełne dane relacji pozostają zachowane.

**Kontekst zewnętrzny** ogranicza liczbę odnośników spoza wnętrza: domyślnie 12, opcjonalnie 32 lub 64. Dzięki temu zewnętrzne końce relacji nie wymuszają nadmiernego oddalenia kamery. Liczba relacji pominiętych z powodu tego limitu jest jawna; pełny katalog pozostaje dostępny. Zmiana limitu ponownie pobiera ten sam zakres i zachowuje szkic edycji.

Podgląd źródła zachowuje repozytorium, przypięty ref/commit, ścieżkę i zakres linii, o ile wejściowy katalog je ustalił. Dla katalogów i symboli ta sama ścieżka może oznaczać inny poziom zawierania. Lokalna ścieżka jest odwołaniem; jej wyświetlenie nie potwierdza istnienia ani aktualnych bajtów pliku na komputerze.

## Model projektu i drzewo Git

| Tryb | Rodzic artefaktu | Znaczenie edycji |
|---|---|---|
| **Model projektu** | `node.design.parent_id`, jeśli określony; w pozostałych przypadkach `node.parent_id` | Projektowana kompozycja. Można opisać inną organizację niż źródłowa. |
| **Drzewo Git** | Źródłowy `node.parent_id` | Przypięta struktura katalogu. Edycja nazwy lub roli nie przepisuje projektowanego rodzica po przełączeniu trybu. |

Zmiana trybu zachowuje tożsamość wybranego obiektu i otwiera jego zakres w drugiej topologii. Okruszki ścieżki pokazują rodziców właściwych dla tego trybu. Ścieżka źródłowa pozostaje związana ze źródłem także wtedy, gdy artefakt otrzymał inną nazwę lub rodzica w modelu projektu.

Scalanie przenosi pola faktycznie zmienione przez użytkownika. Edycja samej nazwy relacji w trybie Git zachowuje jej odmienny projektowany kierunek, rodzaj i adresy interfejsów. Samo wyświetlenie źródłowego końca relacji lub wygenerowanego układu nie jest poleceniem zastąpienia nakładki projektu.

„Drzewo Git” obejmuje strukturę zapisanej obserwacji katalogu. Wbudowany atlas zawiera również pozycje `LOCAL_SNAPSHOT_UNVERIFIED` i deskryptory bez ustalonego pokrycia. Nie stają się one obiektami Git przez samo wybranie tego trybu. Dla nowego indeksu wskazanego ref źródłem są odczytane obiekty przypiętego commita; bieżący working tree jest odrębną powierzchnią.

Zawieranie, poziom abstrakcji, warstwa semantyczna, własność i połączenie między interfejsami pozostają odrębnymi osiami opisu. Wejście do katalogu nie nadaje mu automatycznie nadrzędnej władzy semantycznej. Profil ośmiościanu ściętego z 14 ścianami nadal opisuje reprezentację artefaktu i jego role interfejsowe.

## Dlaczego widać zależność między gałęziami

Relacja źródłowa może łączyć pliki schowane głębiej w dwóch katalogach. Na poziomie tych katalogów Studio przedstawia podsumowanie łączące odpowiednie gałęzie. Nazwa i licznik grupy odnoszą się do źródłowych relacji, a inspektor zachowuje ich identyfikatory, kwalifikacje i przykłady. Po wejściu głębiej ta sama zależność może otrzymać dokładniejsze końce.

| Element sceny | Znaczenie |
|---|---|
| Dokładna relacja | Oba końce są bezpośrednio widocznymi obiektami. Zachowuje identyfikator katalogowej relacji. |
| Agregacja | Jedna linia podsumowuje źródłowe krawędzie między widocznymi gałęziami. Nie tworzy nowego połączenia wykonawczego. |
| Odnośnik granicy `↗` | Drugi koniec leży poza aktualnym wnętrzem lub stroną. Wejście otwiera właściwy obiekt, nie kopię źródła. |
| Licznik relacji wewnętrznych | Zależności pozostają wewnątrz pojedynczej widocznej gałęzi. Stają się czytelniejsze po wejściu do niej. |

Krawędzie zawierania nie są przedstawiane jako przepływ danych. Agregacje i odnośniki granic nie trafiają do katalogu jako nowe ręczne artefakty lub kontrakty. Zależność AST, import albo odwołanie do ścieżki pozostaje statycznym twierdzeniem o określonym zakresie, a nie obserwacją uruchomionego procesu.

Scena ma ograniczenia liczby dzieci, kontekstów, przodków i grup relacji. Metadane nawigacji podają pominięcia. Widok nie poświadcza pełnego domknięcia zależności dynamicznych; dla szczegółów otwórz kartę elementu lub pełny eksport katalogu.

## Edycja w wielu wnętrzach i zapis

Przejście do innego wnętrza zbiera zmiany bieżącej sceny do szkicu `lion.navigation-draft/v1`. Szkic obejmuje edycje z poprzednich poziomów i nowo utworzone ręczne podobiekty z ich relacjami. Powrót odtwarza te nakładki. Samo przechodzenie między poziomami nie tworzy nowych rewizji katalogu i nie zmienia źródłowego commita.

Operacja **Powiąż bieżące rewizje** zapisuje także samą zmianę przypięć końców relacji. Po powrocie do tego wnętrza relacja zachowuje wybrane numery rewizji artefaktów. Przypięcie wersji nie potwierdza zgodności kontraktu ani jego wykonania.

**Zapisz** zapisuje projekt Studio wraz ze szkicem w `metadata.navigation_draft`. Eksport projektu JSON zachowuje ten sam szkic; do dalszej nawigacji potrzebna jest odpowiadająca mu rewizja katalogu. Zapis projektu i zapis katalogu mają odrębne rewizje.

Jawne **scalenie widoku** w części **Architektura / Git** przenosi zgromadzone nakładki ze wszystkich odwiedzonych zakresów do katalogu. Operacja oczekuje przypiętej rewizji. Jeżeli katalog został w międzyczasie zapisany przez inną edycję, konflikt nie jest automatycznie rozstrzygany przez zmianę źródła na nowsze. Wcześniejsze rewizje pozostają dostępne w historii katalogu.

Szkic przechowuje projekt, nie rozkaz wykonania refaktoryzacji. Ręcznie utworzony podobiekt otrzymuje kwalifikację deklaracji użytkownika i nie dostaje fikcyjnego commita lub bloba. Usunięcie elementu z ograniczonej sceny nie oznacza usunięcia rekordu z pełnego katalogu; mechanizm scalania jest dopisywaniem i zmianą nakładek, bez propagowania usunięć.

## Format i API

Schemat deklaratywny: `specs/navigation-draft.schema.json`. Przykład minimalnej nakładki istniejącego węzła:

```json
{
  "schema": "lion.navigation-draft/v1",
  "catalog_id": "architecture:example",
  "revision": 3,
  "nodes": [
    {
      "id": "source:file-id",
      "design": {
        "name": "Materializator",
        "description": "Projektowana odpowiedzialność modułu",
        "parent_id": "source:factory-id"
      }
    }
  ],
  "relations": []
}
```

Istniejący rekord przyjmuje wyłącznie nakładkę `design`. Pełny istniejący rekord może być przeniesiony pod warunkiem niezmienności pozostałych pól. Nowy rekord zawiera pełną deklarację węzła lub relacji zgodną z katalogiem architektury. `apply_draft` sprawdza tożsamość i rewizję katalogu, końce relacji oraz acykliczność zarówno źródłowego, jak i projektowanego zawierania. Schemat JSON opisuje kształt dokumentu; te reguły wymagają walidacji względem całego katalogu.

`POST /api/architecture/navigate` przyjmuje `catalog_id`, `revision`, `node_id` (lub `null` dla korzenia), `mode` (`design` albo `git`), `offset`, `limit`, opcjonalny `context_limit` (1–64, domyślnie 12) oraz opcjonalnie bieżący `project` i `prior_draft`. Zwraca `project` nowego zakresu i skumulowany `draft`. Odczytuje przypiętą rewizję, nie zapisuje katalogu. `metadata.navigation` opisuje zakres, źródło, okruszki ścieżki, liczby dzieci, stronicowanie i podsumowania relacji.

`POST /api/architecture/merge-view` scala projekt i jego zapisany szkic z kontrolą `expected_revision`. Nie promuje elementów kontekstu lub agregacji do katalogu. Token i reguły lokalnego origin pozostają takie jak dla pozostałych operacji zapisu Studio.

## Zakres źródeł

Wbudowany model nadal opiera się na dostarczonym historycznym atlasie: 20 760 węzłów i 15 470 relacji. Nawigacja R3.1 otwiera te rekordy rekurencyjnie, lecz nie wykonuje nowego audytu całej federacji. Brakujące repozytorium, nieustalone źródło i niezweryfikowana semantyka zachowują swoje kwalifikacje. Aby zbudować model innego commita, użyj indeksowania repozytorium w części **Architektura / Git**.

Opis całego katalogu, repozytoriów i symulatora: `docs/ARCHITECTURE_WORKBENCH_R3.md`. Format procesów i ich symulacja pozostają oddzielne od topologii nawigacji. Przejście do wnętrza artefaktu nie uruchamia jego kodu, brokerów ani procesu generacji.
