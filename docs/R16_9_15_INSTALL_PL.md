# Aktualizacja R16.9.14 → R16.9.15

W przykładach historycznych `OPERATOR` oznacza konto właściciela instalacji. Przed użyciem polecenia wstaw właściwą nazwę konta i ścieżkę profilu.

Zatrzymaj `run_studio.py` przyciskiem Stop w PyCharm. Zamknięcie karty UI nie zatrzymuje serwera. Rozpakuj ZIP w Downloads, poza katalogiem projektu, i otwórz PowerShell w folderze zawierającym `APPLY_R16_9_15.py`.

```powershell
& 'C:\Users\OPERATOR\PycharmProjects\0!n\.venv\Scripts\python.exe' -B .\APPLY_R16_9_15.py -Apply
```

Bez `-Apply` instalator pokazuje plan. Kontroluje integralność paczki i całej zarządzanej bazy R16.9.14, zachowuje launcher, bazy, sesję, konfigurację modeli, misje i niezarządzane pliki. Nieznana zmiana zarządzanego pliku zatrzymuje instalację. Kopia sprzed zmiany powstaje przed zapisem, a manifest jest ostatnim zapisywanym plikiem.

Uruchom Studio ponownie i odśwież UI przez Ctrl+F5. Dla nowych misji pełny, przypięty plik wymieniony w `worker_tasks[].source_requirements` nie wymaga dodatkowej rundy kontekstu SaaS, jeżeli owner potwierdza jego bajty i zakres zadania. Przed wywołaniem workera pozostaje rzeczywista kontrola budżetu wejścia.

W zatrzymanej misji `NEEDS_SOURCE` wybierz **Odczytaj i uzupełnij źródła**. Aplikacja odczyta dokładnie wskazane pliki i zakresy. Jeśli wszystkie zostaną rozwiązane i piny nadal pasują, przygotuje nowy program, zachowując cel i poprzednika. Sprawdź przygotowanie i uruchom je przyciskiem startu. Odczyt ani przygotowanie nie wysyłają zapytania do modelu. Stara misja i jej odpowiedź pozostają w historii.

Brak pliku, zmieniony pin, niejednoznaczny symbol oraz przekroczenie zakresu są pokazane osobno. Nie są zastępowane przypadkowym podobnym plikiem. Potrzeba testu zachowania UI pozostaje wymaganiem weryfikacji; obecność CSS nie jest wynikiem testu.

Limit nowego zarysu LOCAL pozostaje 30 000 znaków. Budżet wejścia workera i fizyczny kontekst lokalnego modelu pozostają oddzielnymi, mierzonymi ograniczeniami. Pełny plan z badanego incydentu żąda obu całych plików JS i CSS dla jednego workera i przekracza jego obecny limit wejścia. W takiej sytuacji potrzebny jest podział zadania i minimalne kompletne zakresy; nie ponowne wyszukiwanie tych samych plików. Opcja **Przeplanuj mniejsze zadania** zachowuje cel i pomiary poprzedniej próby.

Instalator nie uruchamia misji ani nie wykonuje nowego zapytania SaaS. Testy paczki używają kontrolowanych odpowiedzi providerów; ich wynik nie jest potwierdzeniem nowego obiegu na koncie SaaS operatora.
