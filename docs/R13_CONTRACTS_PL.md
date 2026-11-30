# R13 — rdzeń semantyczny i Help

R13 rozszerza istniejący model artefaktów. Katalog `data/ui_components.json`
jest jedną deklaracją komponentów UI i ich lokalizatorów. Registry przechowuje
pochodne, wersjonowane artefakty definicji i źródeł; KnowledgeStore przechowuje
opisy. Cache zgłoszeń DOM nie jest drugim modelem aplikacji ani atestacją backendu.

## Wspólny rdzeń

| Właściwość | Istniejący konsument / rozszerzenie R13 |
| --- | --- |
| Tożsamość, rewizja, rodzaj, nazwa | model artefaktów i ArtifactRegistry; `lion.self-subject/v1` |
| Funkcja, role, granica, kompozycja, wejścia/wyjścia | typowany `core` przedmiotu; jawna definicja UI lub właściwości rzeczywistego rekordu |
| Źródła i implementacja | ograniczony odczyt plików, SHA-256 oryginalnych bajtów, wycinki z numerami linii i ograniczeniami |
| Relacje | istniejące rodzaje relacji; `related_to` z rolą semantyczną dla powiązań definicja/źródło/instancja/reprezentacja |
| Aktualność i dowody | osobne source/context/projection digests, przypięcia zależności; SOURCE_DECLARATION lub CLIENT_REPORTED bez promocji do wykonania |
| Materializacja, wykonanie, widoczność | niezależne pola; UNKNOWN jest prawidłowym wynikiem |
| Help i historia | `lion.context-help/v1`, KnowledgeStore, wersje i projekcja w ArtifactRegistry |
| Misja i wykonanie | istniejący kanoniczny execution_driver; osobne logical mission_id i execution_id generacji |

Definicja `ui:…` ma stabilną logiczną tożsamość. Jej artefakt Registry ma
odrębny ID; źródło, instancja i reprezentacja nie przejmują tego ID. Instancja
wiąże komponent, projekt, sesję, mount_id i mount_epoch. Selektor CSS jedynie
lokalizuje DOM. Zmiana etykiety czy kolejności listy nie tworzy definicji.
Zgłoszenie klienta ma wygasającą dzierżawę; heartbeat odświeża widoczną stronę.
Brak aktualnego zgłoszenia oznacza brak potwierdzonej instancji, nie dowód
niedziałania backendu. Rekord wyświetlany przez edytor ma własne record_ref.

## Scena i nawigacja

Pokaż tworzy ograniczoną, przejściową projekcję tych samych tożsamości, z
kontrolą odwiedzonych węzłów. Nie zapisuje projektu operatora. Powrót zachowuje
zaznaczenie, historię, kamerę i oryginalne formularze. Z artefaktu można wskazać
dokładną żywą instancję; brak takiej instancji jest jawny. Nawigacja panelu nie
uruchamia jego funkcji wykonawczych. Prawy przycisk wybiera obiekt pod wskaźnikiem;
dla pustej sceny Help dotyczy sceny. Help dla wskazanego elementu wielokrotnego
zaznaczenia dotyczy tego elementu, nie niewidocznego zbioru.

## Help i przepływ komunikacji

Odczyt pokazuje od razu rozpoznaną strukturę, źródła i aktualność opisu. Nie
wysyła pytania. Przygotowanie przypina kontekst, kryteria, źródła, funkcję,
kontrakt, bind, urządzenie i budżet. Jawne generowanie korzysta z istniejącej
funkcji `function-source-help` i natywnego urządzenia SaaS. Nie używa nowego API.
Źródła są danymi promptu; ścieżka pliku nie zastępuje wysłania jego wycinka.

Kandydat zawiera summary, purpose, typowane claims, contradictions i unknowns.
Twierdzenie SOURCE_BOUND wymaga zgodnego cytatu z rzeczywiście wysłanego
wycinka i poprawnego source_id. OBSERVED wymaga odrębnego dowodu wykonania;
deskryptor, DOM czy zgodny JSON tego nie dowodzą. Pozostałe podstawy pozostają
jawnie oznaczone. Konfrontacja nie jest dowodem pełnej prawdziwości wyjaśnienia.
Wyniki negatywne i poprawiona generacja zachowują lineage oraz kontrprzykład.

Generacje tej samej misji współdzielą pierwotny deadline i limit prób. Przy
niezmienionym kontekście, kryteriach i routingu kontynuacja zachowuje misję,
sesję oraz conversation/binding; otrzymuje osobny driver execution_id. Nieznany
wynik wysłania blokuje ponowienie do czasu odczytu/rekonsyliacji. Zmiana zakresu
wymaga nowego jawnego przygotowania i aktywacji. Limit tokenów jest instrukcją
dla natywnego providera; istniejący transport nie daje twardego rozliczenia
tokenów. Limity bajtów, czasu i prób są sprawdzane lokalnie.

Publikacja ponownie porównuje źródła, konsumentów, relacje, routing, epokę i
oczekiwaną rewizję opisu. Atomowy zapis KnowledgeStore i epoki procesu oraz
outbox Registry zapobiegają publikacji starej odpowiedzi jako nowej. CAS wersji
zapisu chroni także przed spóźnionym callbackiem innej instancji procesu.
Przesunięcie bryły nie unieważnia opisu funkcji; zmiana konsumenta może go
unieważnić bez zmiany bajtów samego przedmiotu. Błąd projekcji Registry można
naprawić odczytem bez ponownego wysłania wiadomości.

## Ochrona danych i cofanie

Pakiet źródeł jest ograniczony. Sekrety, profile, workspace, linki i ścieżki
poza root są odrzucane; literały sekretów są redagowane. SHA identyfikuje
oryginalne bajty, a opis wycinka informuje o ograniczeniu/redakcji. Pokrycie
grafu i źródeł jest jawnie częściowe, gdy osiągnięto limit.

Rollback opisu tworzy nową rewizję poprzedniej treści przy sprawdzeniu obecnego
obiektu i oczekiwanej głowy. Wycofana epoka nie przyjmuje starej odpowiedzi.
Konfiguracje zachowują istniejącą historię CommunicationDevices i ich własne
mechanizmy cofnięcia. Rollback kodu przez APPLY_R13 przywraca dokładne bajty i
chroni późniejsze edycje; nie cofa workspace ani wysłanych wiadomości. Nowe
tabele Help są dodatkiem i pozostają niewykorzystywane przez starszy kod.
