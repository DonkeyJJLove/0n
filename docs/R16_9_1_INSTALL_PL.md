# LION / 0!n R16.9.1 — odczyt poprzedniej wysyłki

W przykładach historycznych `OPERATOR` oznacza konto właściciela instalacji. Przed użyciem polecenia wstaw właściwą nazwę konta i ścieżkę profilu.

Aktualizacja dla R16.9. Rozpakuj `LION_FIX_R16_9_1.zip` w Downloads,
poza projektem. Otwórz PowerShell w folderze z `APPLY_R16_9_1.py`.
Zatrzymaj `run_studio.py` oraz broker tego projektu w PyCharm.
Zamknięcie samej karty przeglądarki nie zatrzymuje backendu.

```powershell
& 'C:\Users\OPERATOR\PycharmProjects\0!n\.venv\Scripts\python.exe' -B .\APPLY_R16_9_1.py -Apply
```

Bez `-Apply` instalator pokazuje plan i niczego nie zapisuje. Sprawdza znany
manifest i integralność plików. Tworzy kopię zmian, a manifest zapisuje na
końcu. Nieznane zmiany oraz działające procesy projektu zatrzymują instalację.
Aktualizacja zachowuje misje, historię, sesję przeglądarki i konfigurację modelu.
Nie wysyła zadań, nie tworzy odpowiedzi i nie kończy istniejących oczekiwań.

## Co było zablokowane

Odczyt wykonany 21 października 2026 o 14:15–14:17 czasu polskiego potwierdził
gotowy zarys LOCAL nowej misji i jedną starszą wysyłkę, która nadal zajmowała
transport SaaS. Turn starego pakietu miał stan `PENDING`, bez odpowiedzi,
zarówno w odczycie przez Windows, jak i w bezpośrednim odczycie Linux.
`FINISHED` w rejestrze wysyłki oznaczało ukończenie próby wysłania, a nie
ukończenie odpowiedzi modelu. Nowa misja nie wysłała swojego planu do SaaS.

Dotychczasowy przycisk odczytu odświeżał listę blokad. Nie odczytywał wyniku
konkretnego turnu przez cały łańcuch właścicieli odpowiedzi. Sekcja odzyskiwania
była ponadto zwinięta, a brak dopasowanych rekordów mógł wyglądać jak brak blokad.

## Jak odzyskać przepływ

Po uruchomieniu Studio wykonaj Ctrl+F5. Przy komunikacie blokady wybierz
„Odczytaj poprzednią wysyłkę”. Otworzy się odzyskiwanie konkretnej starszej
misji. Przycisk „Odczytaj wynik” sprawdza dokładnie jej turn i właścicielski
wynik. Nie wysyła pytania ponownie i nie uruchamia starej misji.

Jeżeli odpowiedź już istnieje, system uzgadnia ją z pierwotnym żądaniem
i zachowuje w jego historii. Nie przypisuje jej do nowego zadania. Jeśli turn
nadal oczekuje i poprzednia misja jest zakończona, wybierz przy niej
„Zakończ oczekiwanie”. System musi otrzymać zgodny wynik właściciela
i potwierdzenie terminalnego stanu przed zwolnieniem blokady.

Zakończenie oczekiwania nie jest odpowiedzią, usunięciem misji ani gwarancją
zatrzymania generowania po stronie SaaS. Historia wysyłki pozostaje zachowana.
Spóźniony wynik starego żądania nie uruchamia pracy nowej misji.

Po uzgodnieniu blokady przejdź do właściwej misji i osobno wybierz „Uruchom
flotę”. Żadna akcja odzyskiwania nie uruchamia tej operacji automatycznie.
Jeżeli po zmianie wersji profil lub źródła nie pasują już do zapisanej misji,
przygotuj nową misję z tym samym opisem i wykonaj „Rozpisz lokalnie”.

Gdy właściciel wyniku jest niedostępny, tożsamości nie pasują albo odczyt
jest niepełny, panel podaje konkretną przyczynę i zachowuje blokadę.
Brak dopasowania do historii nie jest komunikatem o wolnym transporcie.

## Zakres sprawdzenia

Paczka zawiera `WYNIK_TESTOW.json`. Dodatkowy raport QA identyfikuje dokładny ZIP,
testy odczytu i zakończenia oczekiwania, sprawdzenia UI oraz instalacji na kopii.
Kontrolowane odpowiedzi w testach nie są nową rzeczywistą inferencją SaaS.
Audyt zastanego stanu nie dostarczył brakującej odpowiedzi starego modelu.

Przy zatrzymanym Studio można cofnąć aktualizację:

```powershell
& 'C:\Users\OPERATOR\PycharmProjects\0!n\.venv\Scripts\python.exe' -B .\APPLY_R16_9_1.py -RollbackBackup 'PEŁNA_ŚCIEŻKA_KOPII' -Apply
```
