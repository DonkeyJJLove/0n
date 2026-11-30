# R13 — odbiór operatora

W przykładach historycznych `OPERATOR` oznacza konto właściciela instalacji. Przed użyciem polecenia wstaw właściwą nazwę konta i ścieżkę profilu.

Instrukcja instalacji i cofania: [R13_INSTALL_PL.md](R13_INSTALL_PL.md).
Wyniki automatyczne opisuje raport R13. Testy z atrapą, natywne UI i rzeczywisty
SaaS mają osobne kwalifikacje.

1. Po instalacji uruchom dotychczasowe Studio i odśwież Ctrl+F5. Odczytaj
   `/api/health`: oczekiwany identyfikator `13.0-rc1`. Otwórz istniejący projekt
   i sprawdź jego historię oraz referencje.
2. Przy nagłówku Drzewa wybierz ◇ (Pokaż na scenie). Sprawdź definicję, źródła,
   instancję i drogę powrotu. Powtórz dziesięć razy; projekt operatora i jego
   niezapisany formularz mają pozostać te same. Powtórz dla sekcji Backend.
3. Wybierz ? (Help), następnie ↔ (Relacje). Odczyt ma od razu pokazać strukturę
   i podstawę wiedzy. Nie powinien wysyłać wiadomości. Z artefaktu UI wybierz
   lokalizację jego instancji. Zamknięty dialog ma pozostać niedostępny jako
   bieżąca instancja, jeśli nie został jawnie otwarty.
4. Na scenie zaznacz A, kliknij prawym B i wybierz Help. Przedmiotem jest B.
   Na pustej scenie wybierz Help sceny. Sprawdź Shift+F10, Escape i powrót
   fokusu; pole tekstowe zachowuje własne menu.
5. W Eksploratorze źródeł otwórz menu pliku lub katalogu `data` i jego Help.
   Porównaj przedmiot i przypięte źródła z Help samej sekcji eksploratora.
6. W Pokładzie zmieniaj wysokość od góry. Dół ma pozostać zakotwiczony. Sprawdź
   przewijanie, małe okno i powiększenie 100%, 125%, 150%.

## Osobny niezakończony odbiór rzeczywistego SaaS

Nowy R13 nie został wdrożony do produkcyjnego procesu operatora podczas budowy
paczki. Natywny test UI używa odizolowanego workspace i nie ma konta SaaS.
Kontraktowe testy odpowiedzi używają jawnych atrap. Obecność dotychczasowego
brokera i historycznego dostarczenia nie potwierdza tego scenariusza R13.

Po Apply, we własnej sesji OPERATOR z działającym natywnym brokerem:

1. Otwórz Help konkretnej sekcji, np. Drzewo. Ustaw limit dwóch prób i 300 s.
   Wybierz **Przygotuj analizę i preflight**. Odczytaj przypięte source/context
   digests, kryteria i funkcję `function-source-help`. Sam PREPARED nie oznacza
   aktywacji ani wysłania.
2. Wybierz jawne generowanie jeden raz. Zachowaj identyfikatory generacji,
   logical mission_id, execution_id, request/message, correlation/causation,
   session/conversation, binding_epoch, lane i hash wysłanych bajtów. Sprawdź
   w natywnym brokerze dokładnie ten wątek i dokładną odpowiedź, następnie
   odczytaj istniejącą próbę w UI. Nie zastępuj braku wyniku kolejnym wysłaniem.
3. Wykonaj **Konfrontuj**. Sprawdź cytowania do rzeczywiście wysłanych wycinków.
   Kontrolny kandydat OBSERVED oparty tylko na deskryptorze ma zostać odrzucony
   z kontrprzykładem, bez publikacji. Przy niezmienionym kontekście i dostępnym
   budżecie przygotuj poprawioną generację w tej samej misji; conversation i
   binding pozostają te same, driver execution_id ma być nowy.
4. Po ACCEPTED jawnie opublikuj z oczekiwaną rewizją. Otwórz Help ponownie,
   sprawdź nową wersję w historii i powiązanie w Bazie Artefaktów. Dokładny
   odczyt odpowiedzi, publikacja i odczyt opisu są oddzielnymi dowodami.
5. Zmień istotne źródło/konsumenta w bezpiecznej kopii projektu. Ponowny odczyt
   ma oznaczyć wcześniejszy opis jako nieaktualny. Przesunięcie bryły nie ma
   unieważniać opisu funkcji. Spóźniona generacja nie może go nadpisać.
6. Sprawdź **Historia / wycofanie**, wskazując poprzednią rewizję. Późniejsza
   edycja ma wywołać konflikt. Po wycofaniu stara odpowiedź nie publikuje się
   w nowej epoce. Wiadomość SaaS pozostaje w historii rozmowy.

W razie OUTCOME_UNKNOWN zachowaj żądanie i użyj odczytu/rekonsyliacji tego
samego przebiegu. Nie uruchamiaj konsumenta całej kolejki. Brak rzeczywistego
odpowiadającego turnu oznacza nieukończony odbiór, a nie PASS.
