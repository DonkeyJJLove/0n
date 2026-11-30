# Instalacja LION / 0!n R16.8

W przykładach historycznych `OPERATOR` oznacza konto właściciela instalacji. Przed użyciem polecenia wstaw właściwą nazwę konta i ścieżkę profilu.

Wymagana jest kompletna instalacja R16.7.9. Rozpakuj `LION_UPGRADE_R16_8.zip`
w Downloads, poza katalogiem projektu. Otwórz PowerShell w folderze zawierającym
`APPLY_R16_8.py`.

Zatrzymaj Studio i broker tego projektu przyciskiem Stop w PyCharm oraz zamknij
natywne okno brokera. Zamknięcie karty przeglądarki nie zatrzymuje backendu.
Instalator wskaże pozostające procesy; nie kończy ich sam. Serwer modelu nie jest
przekonfigurowywany ani restartowany przez tę aktualizację.

Plan bez zapisu:

```powershell
& 'C:\Users\OPERATOR\PycharmProjects\0!n\.venv\Scripts\python.exe' -B .\APPLY_R16_8.py
```

Instalacja:

```powershell
& 'C:\Users\OPERATOR\PycharmProjects\0!n\.venv\Scripts\python.exe' -B .\APPLY_R16_8.py -Apply
```

Uruchamiaj `.py` interpreterem Python, jak powyżej. Nieznany manifest, zmieniony
plik lub aktywny proces przerywa instalację. Nie nadpisuj wtedy ręcznie projektu.
Instalator zachowuje workspace, historię, `.venv` i nieobjęte pakietem pliki,
tworzy kopię i zapisuje manifest na końcu. Poprawna ponowna instalacja jest bez
zmian. Wynik podaje katalog kopii do cofnięcia tej konkretnej aktualizacji.

Cofnięcie przy zatrzymanym Studio:

```powershell
& 'C:\Users\OPERATOR\PycharmProjects\0!n\.venv\Scripts\python.exe' -B .\APPLY_R16_8.py -RollbackBackup 'PEŁNA_ŚCIEŻKA_KOPII' -Apply
```

Uruchom `run_studio.py`, odśwież UI przez Ctrl+F5 i sprawdź wersję `16.8-rc1`.
W Backend / komunikacja otwórz rozwój zaznaczonego artefaktu i utwórz nową misję.
Podgląd pokazuje zakres, możliwości wykonawcze i kontrakt wejścia LOCAL. Dopiero
jawne uruchomienie wysyła zapytanie. Historyczne misje pozostają zachowane.

Gdy SaaS wskaże brak fragmentu istniejącego pliku, użyj kontynuacji odczytu
zakresów. Nowe przygotowanie zachowa przypięcia i pochodzenie. Przejrzyj podgląd
i uruchom nowy program. Brak wykonawcy, testu lub decyzji ma osobny status
i następny krok; dodawanie plików nie zamyka tych braków. Gdy wymagany zakres
nie mieści się w wejściu LOCAL, wybierz „Przeplanuj mniejsze zadania”. Powstaje
nowy podgląd strategii podziału z zachowaniem celu i pomiarów poprzedniej próby;
przejrzyj go i osobno uruchom. Powtórzenie niezmienionego planu jest odraczane.

Wyniki w paczce określają rzeczywiście sprawdzone ścieżki. Nowy pełny obieg
SaaS → LOCAL → zapis w Twoim projekcie wymaga uruchomienia nowej misji po
instalacji; instalator nie wykonuje takiego zadania sam.
