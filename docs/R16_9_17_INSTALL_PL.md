# R16.9.17 — interpretacja zadania i dodatkowe opisy zarysu

W przykładach historycznych `OPERATOR` oznacza konto właściciela instalacji. Przed użyciem polecenia wstaw właściwą nazwę konta i ścieżkę profilu.

Aktualizacja zweryfikowanej wersji R16.9.16. Zachowuje misje, historię, workspace, konfigurację modeli i lokalny wynik w `run_studio.py`.

1. Zatrzymaj `run_studio.py` przyciskiem Stop w PyCharm oraz zamknij natywne okno brokera, jeżeli działa.
2. Rozpakuj ZIP w Downloads. Otwórz PowerShell w katalogu zawierającym `APPLY_R16_9_17.py`.
3. Uruchom:

```powershell
& 'C:\Users\OPERATOR\PycharmProjects\0!n\.venv\Scripts\python.exe' -B .\APPLY_R16_9_17.py -Apply
```

Bez `-Apply` powstaje wyłącznie plan. Instalator kontroluje zarządzane pliki, zachowuje backup i zapisuje manifest na końcu. Nie nadpisuje nieznanych zmian lokalnych. Niepowodzenie kopiowania uruchamia kompensację; `-RollbackBackup <backup> -Apply` przywraca poprzedni stan. Pełna składnia jest pod `-h`.

Po uruchomieniu Studio odśwież UI przez Ctrl+F5. W starej misji zatrzymanej na niepoprawnym zarysie lub pytaniu projektowym wybierz **Przygotuj ponowną interpretację**, następnie **Rozpisz lokalnie**. Po przygotowaniu zarysu wybierz osobno **Uruchom flotę**. Przygotowanie następcy zachowuje cel i przypięte źródła; nie rozpoczyna inferencji. Stary program i jego odpowiedzi pozostają w historii. Nie jest to trzecia próba starego programu.

Nowe zadanie można też przygotować od początku. Obowiązuje nowy kontrakt interpretacji. Programy wcześniej uruchomione zachowują swój kontrakt; poprawka nie ponawia nieznanej wysyłki i nie odtwarza automatycznie dawnych misji.

## Co poprawiono

- LOCAL, planista SaaS, worker i recenzent otrzymują znaczenie wybranego obiektu oraz niezmienioną instrukcję operatora. Dla manipulatora jest to element UI wraz z rolami przypiętych źródeł.
- Zwykły wybór szerokości lub układu ma być propozycją opisaną w krokach i założeniach. Istotny konflikt celu lub zakresu nadal wymaga decyzji. Jawna proporcja, kierunek i wymagane zachowanie mają pierwszeństwo przed propozycją modelu.
- Dodatkowe pola zarysu na poziomie głównym i w krokach są archiwizowane jako adnotacje. Nie stają się źródłami, potrzebami, zadaniami, uprawnieniami ani dowodem wykonania. Wymagany rdzeń oraz typowane potrzeby pozostają rygorystycznie walidowane.
- Odczyt wyniku ponownie oblicza przekształcenia na podstawie surowej odpowiedzi. Zmiana kontekstu, rdzenia lub adnotacji zostaje wykryta.
- UI pokazuje kontekst obiektu, założenia i zachowane adnotacje. Rozwinięcie JSON, przewijanie i fokus pozostają dostępne podczas aktualizacji stanu.

Przypadek „szerszy” został zrozumiany przez SaaS jako propozycja 280 px, lecz zwykłe pytanie projektowe zatrzymało plan. W przypadku „dwa razy szerszy” pierwszy szkic proponował błędne 50%, a poprawiony szkic 332 px został odrzucony przez dodatkowe główne `source_refs`. Poprawka rozdziela te problemy; poprawny format nadal nie oznacza poprawnej interpretacji lub wykonania zadania.

Pełny opis granic i dowodów: `docs/R16_9_17_TASK_INTERPRETATION_PL.md`. Wyniki testów: `WYNIK_TESTOW.json`. Testy wykorzystują kontrolowane odpowiedzi providerów; nowy pełny obieg przez konto SaaS i inferencja na lokalnym modelu nie zostały wykonane. Pomiar tokenizera jest pomiarem pojemności, a nie potwierdzeniem zrozumienia zadania.
