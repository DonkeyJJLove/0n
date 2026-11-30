# R16.6.5 — odbiór odpowiedzi i ocena pracy workera

W przykładach historycznych `OPERATOR` oznacza konto właściciela instalacji. Przed użyciem polecenia wstaw właściwą nazwę konta i ścieżkę profilu.

Paczka aktualizuje zweryfikowaną instalację R16.6.4. Nie zastępuje projektu ani danych workspace.

1. Zatrzymaj `run_studio.py` przyciskiem Stop w PyCharm. Poczekaj na zakończenie jego usług.
2. Rozpakuj ZIP w Downloads, poza katalogiem projektu. Otwórz PowerShell w folderze z `APPLY_R16_6_5.py`.
3. Uruchom:

```powershell
& 'C:\Users\OPERATOR\PycharmProjects\0!n\.venv\Scripts\python.exe' -B .\APPLY_R16_6_5.py -Apply
```

4. Uruchom ponownie Studio i odśwież widok przez Ctrl+F5.
5. Przy starej misji wybierz **Odczytaj stan**. Odpowiedź SaaS pozostaje dostępna także po przekroczeniu czasu; taka misja nie uruchamia już workera.
6. Do wykonania zmiany przygotuj nową misję i wybierz **Wykonaj w tle**. W trybie IMPLEMENT nowy kontrakt obejmuje zlecenie SaaS, worker LOCAL, kontrolę aplikacji, ocenę SaaS oraz zapis i odczyt plików.

Bez `-Apply` skrypt tylko pokazuje plan. Instalator weryfikuje pełny manifest poprzedniej wersji, zachowuje backup zmienianych plików i umożliwia rollback. Nie zatrzymuje obcych procesów i nie wysyła zapytań SaaS. Nie uruchamiaj pliku `.py` parametrem PowerShell `-File`.

Jeżeli instalator zgłasza aktywne procesy, zatrzymaj backend w PyCharm; samo zamknięcie karty przeglądarki nie kończy backendu. Jeżeli zgłasza konflikt plików, zachowaj raport; skrypt nie nadpisuje nieznanych zmian.

Ocena SaaS jest oceną kodu, nie dowodem wykonania testów. UI osobno pokazuje kontrole aplikacji i braki dowodów. Odmowa lub NEEDS_EVIDENCE zatrzymuje zapis. Nie ma automatycznej pętli napraw ani niejawnego ponawiania zapytań.
