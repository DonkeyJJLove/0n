# Testy operatora — 0!n Studio R12 RC1

W przykładach historycznych `OPERATOR` oznacza konto właściciela instalacji. Przed użyciem polecenia wstaw właściwą nazwę konta i ścieżkę profilu.

Po aktualizacji i ponownym starcie `/api/health` powinno podawać `12.0-rc1`.
Najpierw odśwież UI przez Ctrl+F5. Zapisz wersję, request/session ID, etap,
odpowiedź HTTP i komunikat terminala, jeżeli próba zakończy się błędem.
Zachowaj istniejący plan i receipt; nie dołączaj cookies ani tokenów.

1. Otwórz Backend / komunikacja. Przejdź przez urządzenia, kontrakty, bindy,
   funkcje i zmienne. Widoki pozostają w dialogu Studio. Wróć do sceny
   i otwórz Broker w Pokładzie; główny adres aplikacji pozostaje ten sam.

2. W domyślnej funkcji rozmowy z projektem wpisz pytanie i kliknij Podgląd.
   Tekst pozostaje w polu. Zmiana wejścia, funkcji lub adresata unieważnia
   pokazany plan. Podgląd zapisuje plan, bez wysyłania pytania do SaaS.

3. Skonfiguruj JSON_MAP, kontrakt wejścia `{value: integer}` i wyjścia
   `{result: integer}`, bind z transformacją `{"result":"/input/value"}`
   oraz funkcję widoczną w Pokładzie. Podgląd z `value=23`, a potem Wykonaj,
   powinien dać COMPLETED i `{"result":23}`. Zapisz wynik jako zmienną
   i przekaż go następnej funkcji przez jawne mapowanie. Błędny typ ma
   zatrzymać plan przed wykonaniem.

4. Przełączaj rozmowy podczas odświeżania historii. Spóźniony odczyt nie może
   podmienić bieżącej rozmowy. Nowy wątek nie dziedziczy ukrytego mapowania
   wyników poprzedniego łańcucha. Poprawna odpowiedź null też jest widoczna.

5. Dla misji wskaż źródło, rewizję i korzeń poddrzewa. Podgląd zawiera
   potomków oraz osobno relacje graniczne. Zmiana przypiętego źródła lub
   potomka wymaga ponownego uzgodnienia. Dron spoza bindu jest odrzucany
   przed transportem.

6. Na kopii pliku Python otwórz historię, zaplanuj drobną zmianę, wykonaj
   i przywróć. Historia dotyczy wybranej ścieżki. Definicja będąca jedynym
   elementem if/try/except/match powinna przy usunięciu jawnie pozostawić
   pass, aby zachować poprawną składnię. Przywrócenie odtwarza dokładne bajty.

7. Indeksuj Markdown z nagłówkami i linkami wewnątrz bloku kodu. Przykłady
   wewnątrz fence nie tworzą sekcji ani relacji dokumentu. Ucięte przez limit
   indeksowanie otrzymuje PARTIAL.

8. W ewolucji porównaj typy logiczne i liczbowe w tablicach i obiektach:
   true nie jest liczbą 1. Identyczny przypięty odczyt nie tworzy fałszywego
   STALE. Deklaracja geometrii pozostaje DECLARED także wtedy, gdy metadata
   próbują wpisać VERIFIED.

9. Osobny odbiór SaaS: uruchom Studio jako OPERATOR, sprawdź sesję transportu
   i funkcję projektu. Wyślij jedno pytanie testowe. Odbiór wymaga wątku na
   koncie, zgodnego ID, odpowiedzi w Studio i dowodu odczytu po ponownym
   otwarciu wątku. Kontynuacja trafia do tego samego wątku. Zapisz request ID
   i native URL. PLANNED lub QUEUED nie zalicza tej próby.

10. Recovery sprawdzaj na osobnych danych. Nieznany wynik LOCAL/WORKER
    pozostaje jawnie niepewny; URL ChatGPT dotyczy wyłącznie SaaS. Nie ponawiaj
    automatycznie wysłania po utracie odpowiedzi. Po Ctrl+C sprawdź zakończenie
    brokera należącego do zamykanego Studio.

Pełne regresje: `python -B run_checks.py` z katalogu projektu. Testy UI
wymagają Node; brak Node i pominięte próby raportuj osobno. Zwykłe Studio
używa Pythona 3.11+ bez dodatkowych bibliotek Python. Sprawne testy lokalne
nie zastępują próby rzeczywistego SaaS ani obserwacji całej federacji.
