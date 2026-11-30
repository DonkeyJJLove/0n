# R16.9.19 — wykonalne wejście i korekta planu według pomiarów

W przykładach historycznych `OPERATOR` oznacza konto właściciela instalacji. Przed użyciem polecenia wstaw właściwą nazwę konta i ścieżkę profilu.

Aktualizacja instalacji R16.9.18. Zachowuje istniejące misje, konfigurację modelu, workspace i lokalny launcher.

Zatrzymaj Studio przyciskiem Stop w PyCharm i zamknij natywne okno brokera. Rozpakuj ZIP w Downloads. W PowerShell przejdź do katalogu zawierającego `APPLY_R16_9_19.py` i uruchom:

```powershell
& 'C:\Users\OPERATOR\PycharmProjects\0!n\.venv\Scripts\python.exe' -B .\APPLY_R16_9_19.py -Apply
```

Bez `-Apply` instalator pokazuje plan. Sprawdza wszystkie zarządzane pliki poza historycznym wykluczonym fixture, odmawia nadpisania nieznanych lokalnych zmian, tworzy backup i zapisuje manifest na końcu. Szczegóły wycofania: `-h` oraz `-RollbackBackup <backup> -Apply`. Zamknięcie karty przeglądarki nie zatrzymuje backendu.

Po ponownym uruchomieniu i Ctrl+F5 wybierz zatrzymaną misję z `FLEET_WORKER_INPUT_BUDGET`, a następnie **Przygotuj wykonalny program → Rozpisz lokalnie → Uruchom flotę**. Nowy program zachowuje cel i przypięcia. Historyczna misja pozostaje bez zmian. Nowy kontrakt nie jest dopisywany do już uruchomionych programów.

Limit początkowego promptu workera w nowych programach wynosi maksymalnie 12000 znaków, zgodnie z istniejącym transportem LOCAL. Dodatkowo istniejący runtime mierzy tokeny rzeczywistego szablonu i rezerwuje odpowiedź przed generacją. Nie zwiększono kontekstu modelu, maksymalnej odpowiedzi ani limitu transportu. Jawne wymagane zakresy pozostają kompletne.

Gdy realne wejście nadal się nie mieści, nowe programy dopuszczają jedną korektę planu SaaS w tym samym wątku. Wszystkie błędne zadania otrzymują pomiary. Do korekty trafia plan i diagnostyka; źródła nie są ponownie wysyłane. Każde nowe żądanie ma odrębną tożsamość. Zachowane są cel, przypięcia, limit zadań, deadline i obowiązki odbioru. Kolejne przekroczenie pozostaje jawnym zatrzymaniem z pomiarami. Nieznany wynik wysyłki wymaga odczytu i nie uruchamia korekty.

Testy kontrolowane obejmują korektę i pracę workera, zachowanie wymagań weryfikacji, wznowienie po restarcie i odmowę trzeciego planowania. Pomiary tokenizera rzeczywistego modelu potwierdzają wykonalność dwóch wejść z incydentu. Nie uruchamiano nowej generacji na koncie SaaS ani na lokalnym modelu; nie jest to dowód ukończenia pierwotnego zadania UI.

Szczegóły: `docs/R16_9_19_INPUT_NEGOTIATION_PL.md`. Wyniki są w `WYNIK_TESTOW.json`.
