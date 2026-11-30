# R16.9.18 — zdolności według etapów i wykonalne wejście workera

W przykładach historycznych `OPERATOR` oznacza konto właściciela instalacji. Przed użyciem polecenia wstaw właściwą nazwę konta i ścieżkę profilu.

Aktualizacja zweryfikowanej wersji R16.9.17. Zachowuje misje, odpowiedzi, workspace, konfigurację modeli oraz lokalny wynik w `run_studio.py`.

1. Zatrzymaj `run_studio.py` przyciskiem Stop w PyCharm i zamknij działające natywne okno brokera.
2. Rozpakuj ZIP w Downloads. Otwórz PowerShell w katalogu z `APPLY_R16_9_18.py`.
3. Uruchom:

```powershell
& 'C:\Users\OPERATOR\PycharmProjects\0!n\.venv\Scripts\python.exe' -B .\APPLY_R16_9_18.py -Apply
```

Bez `-Apply` powstaje plan. Instalator sprawdza zarządzane pliki, zachowuje backup i zapisuje manifest na końcu. Nie nadpisuje nieznanych lokalnych zmian. Błąd kopiowania uruchamia kompensację. `-RollbackBackup <backup> -Apply` obsługuje przywrócenie; pełna składnia jest pod `-h`.

Po ponownym uruchomieniu odśwież UI przez Ctrl+F5. W aktualnej misji zatrzymanej na `NEEDS_CAPABILITY` wybierz **Przygotuj program według zdolności**, następnie **Rozpisz lokalnie**, a po zarysie **Uruchom flotę**. Przygotowanie zachowuje oryginalny cel, źródła i stary plan w historii. Nowy program otrzymuje kontrakt faz i informację o wejściu modeli. Samo przygotowanie nie uruchamia inferencji.

## Co zmienia aktualizacja

Brak zdolności wykonania testów nie zatrzymuje już samego przygotowania kandydata przez dostępny worker. Taka potrzeba pozostaje obowiązkiem przed zapisem. Nieznany lub rzeczywiście brakujący wykonawca nadal zatrzymuje zależną pracę przed workerem. Brakujący dowód nie zostaje zastąpiony deklaracją modelu ani samym sprawdzeniem składni.

Planista otrzymuje pomiar minimalnego pełnego wejścia każdego pliku. Gdy pełny plik nie mieści się, powinien zaplanować kwalifikowane zakresy `READ_RANGE`, symbole albo mniejsze zależne zadania. Oryginalne źródło jest nadal w całości przypięte u ownera. Rzeczywisty prompt i tokeny podlegają dalszej kontroli przed inferencją.

Sekcja **Zdolności i etapy wykonania** pokazuje wymaganie, etap, znaleziony checker lub brak oraz plan uzupełnienia. **Przygotuj zadanie budowy adaptera** tworzy osobny, jeszcze nieuruchomiony program rozwoju istniejącego weryfikatora i katalogu zdolności. Źródła pierwotnego celu są w nim kontekstem tylko do odczytu. Nowy program nie dziedziczy startu ani uprawnień poprzedniej misji. Faktyczna budowa, kwalifikacja, rejestracja i aktywacja adaptera wymagają własnych wyników.

Pakiety kontekstu są mierzone po zastosowaniu rzeczywistej projekcji canonical i kompilacji Hub. Limit SaaS pozostaje 7000 znaków końcowego komunikatu. Algorytm dobiera wielkość fragmentów bez ucinania DATA. W pomiarze tego samego nowego kontekstu liczba pakietów spadła z 19 do 15; największy końcowy komunikat miał 6732 znaki. Jest to pomiar przygotowania, a nie gwarancja czasu odpowiedzi SaaS.

Nowy kontrakt obowiązuje nowe programy. Historyczne programy zachowują dawne reguły; ich wyniki nie są odtwarzane automatycznie. W szczególności nie jest ponawiana wysyłka o nieznanym wyniku.

Szczegółowy opis: `docs/R16_9_18_CAPABILITY_PHASES_PL.md`. Wyniki: `WYNIK_TESTOW.json`. Testy używają kontrolowanych odpowiedzi providerów. Nowy pełny obieg na koncie SaaS i nowa inferencja na lokalnym modelu nie zostały wykonane. Aktualizacja mechanizmu przygotowania zadań nie jest potwierdzeniem realizacji całego polecenia dotyczącego manipulatora.
