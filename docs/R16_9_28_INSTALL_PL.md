# R16.9.28 — instalacja i test

W przykładach historycznych `OPERATOR` oznacza konto właściciela instalacji. Przed użyciem polecenia wstaw właściwą nazwę konta i ścieżkę profilu.

Paczka przyjmuje zweryfikowane R16.9.26 lub R16.9.27, także wariant z zachowanym własnym run_studio.py. Nie trzeba najpierw instalować R16.9.27.

1. Zatrzymaj run_studio.py w PyCharm i zamknij broker tego projektu. Backend musi się zakończyć; zamknięcie karty przeglądarki go nie zatrzymuje.
2. Rozpakuj ZIP do osobnego katalogu w Downloads, poza projektem 0!n. Otwórz tam PowerShell.
3. Uruchom:

```powershell
& 'C:\Users\OPERATOR\PycharmProjects\0!n\.venv\Scripts\python.exe' -B .\APPLY_R16_9_28.py -Apply
```

Bez -Apply otrzymasz wyłącznie PLAN. Pliku .py nie uruchamia się przez powershell.exe -File. Opcjonalny -Target wskazuje inną zgodną instalację. Instalator sprawdza bazę, zapisuje kopię i MANIFEST jako ostatni plik. Nieznane lokalne zmiany zatrzymują zapis. Nie wyłącza procesów automatycznie.

4. Uruchom Studio, odśwież UI przez Ctrl+F5 i sprawdź wersję 16.9.28-rc1 w /api/health. Połącz istniejący broker SaaS w swojej sesji Windows, a następnie jawnie uruchom NOWE zadanie.

Stare misje, wyniki, workspace, konfiguracja modelu i własny launcher pozostają zachowane. Stara misja nie dostaje zmienionego kodu ani dodatkowego budżetu; aktualizacja nie ponawia jej wysyłek. Instalator nie odczytuje ani nie kopiuje wykluczonego historycznego fixture HTML.

## Zakres poprawek

- Jeden wspólny szkic z R16.9.27 oraz jawne CONTINUE/REVIEW; uwagi krytyka pozostają dostępne.
- Porównanie z przypiętym oryginałem, zamiast ponownego liczenia żądań względnych od kolejnego szkicu.
- Worker wskazuje identyfikatory fragmentów nadane przez aplikację i podaje sam zamiennik. Właściciel sprawdza dokładną bazę, zakres, nakładanie zmian i składnię. Wynik ucięty nie jest stosowany.
- Worker może wskazać konkretne brakujące wejście. Sam brak zmian nie oznacza wtedy gotowości do oceny całego celu.
- Po dwóch próbach implementacji następna decyzja otrzymuje drugą perspektywę LOCAL/SaaS. Budżety pozostają niezmienione.
- Mniejsze projekcje interfejsów i historii są sprawdzane na rzeczywiście skompilowanym komunikacie SaaS. Pełny cel i zamrożone predykaty odbioru pozostają w wejściu; indeksowane dane zachowują dokładne odnośniki odczytu.
- Wyłączona brama może zatrzymać NOWE żądanie przed dopuszczeniem do brokera. Niepewne wcześniejsze wysyłki nadal wymagają dokładnego odczytu; ich stan nie jest przepisywany na podstawie braku połączenia.
- Zarejestrowane testy regresji wybranego komponentu uruchamiają się przed oceną i zapisem. Porównują kandydat z przypiętą bazą; negatywnego wyniku nie może zastąpić pozytywna opinia modelu.
- Identyfikatory checkerów pochodzą z rejestru zdolności. LOCAL/SaaS to miejsca inferencji, nie checkery.

## Wynik kwalifikacji

Dokładne wyniki, ograniczenia i nieudane próby są w WYNIK_TESTOW.json oraz osobnym raporcie QA. Testy z kontrolowanymi decyzjami potwierdzają mechanikę. Recenzja modelu nie jest niezależnym testem zachowania UI. Próba na rzeczywistych źródłach manipulatora doszła do komunikatu SaaS 6482/7000 znaków, lecz brama była wyłączona i wynik transportu został zachowany jako niepewny; pełnego autonomicznego obiegu tego zadania nie potwierdzono.

Nie wyłączaj ochrony antywirusowej w celu instalacji. Paczka zawiera tekstowe źródła, dokumentację i instalator Python; nie zawiera binariów ani poleceń zmieniających ustawienia ochrony.
