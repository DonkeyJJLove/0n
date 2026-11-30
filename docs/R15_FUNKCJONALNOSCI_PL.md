# R15 — praca z funkcjonalnością artefaktu

Analiza zaczyna się od wskazanego obiektu. Katalog, scena, edytor i Backend używają jego kanonicznej tożsamości; źródło pliku jest rozwiązywane przez pełną ścieżkę i korzeń, a nie nazwę pliku. Widok historyczny zachowuje treść migawki.

## Pierwszy przebieg

1. Zaznacz artefakt na scenie. Otwórz **Backend · komunikacja**. Karta **Funkcje** pokazuje nazwę i wersję zaznaczenia oraz lokalne akcje analizy. Przełączanie kart zachowuje ten kontekst. Przejście na inny obiekt na scenie wymaga użycia opcji aktualizacji kontekstu w panelu.
2. Otwórz analizę artefaktu. Przejrzyj jego źródła, opis, bezpośrednie relacje i luki. Zależności znalezione statycznie są kandydatami. Obecność pliku testu nie dowodzi wykonania testu.
3. Uzupełnij stan obecny, odpowiedzialności i cel. W widoku przyszłości zapisz oczekiwane zachowanie. Dla generacji wskaż numer, poprzednika, cel i kryteria odbioru. Opis jest wersjonowaną adnotacją przy artefakcie; nie podmienia jego kodu ani tożsamości.
4. W katalogu wyszukaj kolejny artefakt i uruchom jego analizę. Filtr opisów pozwala znaleźć elementy wymagające dokumentacji. Niezapisany szkic sceny jest analizowany jako szkic; zapis opisu wymaga trwałej tożsamości.

## Reguły i zadania po zmianie

Zakres definiuje zbiór elementów, po których relacjach analizujemy zmianę. Migawka **BASELINE** utrwala bazę zgodności. Kolejny checkpoint nie zastępuje jawnie wybranej bazy; nową bazę ustawiasz osobnym utrwaleniem.

Reguła wskazuje konkretne artefakty, ścieżki plików albo rodzaje relacji, zdarzenia oraz szablony wymaganych zadań. Przykład: zmiana kodu brokera wymaga sprawdzenia testu, dokumentacji kontraktu i bindów. Zadanie ma cel, typ, źródło wyzwolenia oraz stan. Wielokrotne sprawdzenie tych samych bajtów nie powiela zadania.

Zapis przez **PLAN ZMIANY** i wykonanie pakietu zmian wywołują sprawdzenie reguł po pokwitowaniu właściciela zapisu. Informacja o zadaniach jest dołączona do wyniku. Błąd tego sprawdzenia jest jawny i można go ponowić; zachowuje się pokwitowanie już wykonanego zapisu.

Zmiany plików poza Studio wykrywa **sprawdzenie zmian**. Ta wersja nie uruchamia dodatkowego procesu obserwującego dysk. Brak dopasowanej reguły jest pokazywany jako niepokryta zmiana, a nie potwierdzenie zgodności.

Zakończenie zadania wymaga jawnego dowodu lub uzasadnionego odstąpienia. Załączony wynik pozostaje informacją zgłoszoną przez operatora. Zadanie nie uruchamia dowolnego polecenia. Ponowna zmiana pliku lub reguły unieważnia aktualność starego dowodu. Zadania modelu przyszłego i generacji są rozróżnione od zmian zaobserwowanych.

## Scena i nawigator

Wybierz relację na liście Nawigatora: jej linia oraz końce **OD/DO** otrzymują wyróżnienie. Relacja pozostaje widoczna także przy ukryciu pozostałych linii. Izolacja relacji obejmuje jej rzeczywiste końce. Kliknięcie blisko kilku linii wybiera najbliższą widoczną linię.

Przesunięcie używa strzałek osi, obrót pierścieni, skala pojedynczego uchwytu. Podgląd nie zapisuje zmian przed zakończeniem przeciągnięcia. Esc anuluje. Oś prostopadła do ekranu wymaga zmiany kamery, aby ruch miał jednoznaczną interpretację.

## Zakres odbioru wydania

Raport `reports/r15/validation.json` rozdziela testy rzeczywistego backendu HTTP i plików, geometrię sceny oraz testy DOM. Testy DOM nie potwierdzają wyglądu w natywnej przeglądarce Windows. Odbiór lokalny nie tworzył zewnętrznych wątków SaaS i nie potwierdza ich dostępności na koncie operatora.
