# R15.2 — warsztat źródeł

Przycisk **Edytor źródeł** na pasku narzędzi otwiera warsztat bez używania prawego przycisku. Dla wskazanego artefaktu ze źródłem zachowuje jego ścieżkę i przypięcie. Bez takiego wskazania można wybrać plik w przeglądarce katalogów. Ponowne otwarcie aktywnego szkicu zachowuje niezapisany tekst. Menu obiektu nadal prowadzi do tego samego narzędzia.

**Kod i mapa** udostępnia duży obszar kodu oraz boczną mapę struktury. Szczegóły formatu, źródła i SHA są zwinięte. Zakładka **Plan i wynik** oddziela pracę w tekście od podglądu różnic i wykonania operacji.

Numery wierszy korzystają z metryk obszaru kodu i jego przewinięcia. Kod nie zawija długich wierszy. Pasek rozdziela pozycję kursora (**Wiersz…, kolumna…**) od widocznego zakresu (**Widok…**). Odczyt pliku rozpoczyna się od pierwszego wiersza, chyba że otwarcie wskazuje konkretny symbol. Szybkie przewijanie, zmiana rozmiaru i przejście do symbolu odświeżają numerację.

Mapa pokazuje odczytane zakresy symboli i sekcji, widoczny fragment pliku oraz kursor. Kliknięcie zakresu lub wpisu w filtrowanym indeksie prowadzi do kodu; kursor wskazuje najmniejszy zawierający go symbol. Importy i wywołania prowadzą do wierszy ich deklaracji. Pozostają kandydatami statycznymi, a relacje dołączone z przestrzeni funkcjonalności zachowują własne identyfikatory i dowody. Nie jest to graf wykonania programu. Mapa opisuje odczyt przypięty SHA; po zmianie szkicu jej stare kotwice nie służą do nawigacji lub zmiany definicji.

Narzędzia tekstu obejmują wyszukiwanie, zamianę pojedynczego wystąpienia lub wszystkich, rozróżnianie wielkości liter, cofanie i ponawianie szkicu oraz wcięcia zaznaczonych wierszy. Skróty działają wewnątrz edytora:

| Skrót | Działanie |
| --- | --- |
| Ctrl+F | Szukaj |
| Ctrl+H | Zamień |
| Ctrl+G | Przejdź do wiersza |
| Ctrl+Z / Ctrl+Y | Cofnij / ponów zmianę szkicu |
| Tab / Shift+Tab | Wcięcie / cofnięcie wcięcia w edytowanym tekście |
| Ctrl+S | Przygotuj plan zapisu |

Plan jest związany z konkretnym szkicem i widokiem. Odpowiedź otrzymana po zmianie tego kontekstu zostaje odrzucona. Podczas żądania zapisującego edycja i zamknięcie są blokowane; nieudane żądanie zachowuje szkic i plan.

Najpierw użyj **Edytuj tekst**, następnie **Przygotuj zapis** i sprawdź różnice. Dopiero osobne zastosowanie planu zapisuje plik. Ten sam właściciel SourceWorkspace sprawdza SHA, przechowuje kopię, rejestruje operację i pozwala ją przywrócić. Format UTF-8, BOM i końce wierszy są zachowywane; mieszane końce wierszy wymagają jawnego wyboru formatu zapisu. Migawki historyczne pozostają tylko do odczytu. Po operacji ekran zachowuje historyczny odczyt zgodny z jego SHA; aktualną treść otwiera osobna akcja.

Do odbioru w Windows sprawdź długi plik przy skalowaniu 100%, 125% i 150%: początek, środek i koniec, przewijanie poziome, przejście do symbolu, zmianę wielkości okna i panelu mapy, wyszukiwanie, cofanie szkicu oraz zapis i przywrócenie pliku testowego. Numer przy każdej widocznej linii musi pozostać przy odpowiadającym jej kodzie. Raport wydania odróżnia testy logiki i rzeczywistego HTTP od renderowania natywnego, którego nie wykonano w tym środowisku.
