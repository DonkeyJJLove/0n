# LION R16.9.13 — instalacja

W przykładach historycznych `OPERATOR` oznacza konto właściciela instalacji. Przed użyciem polecenia wstaw właściwą nazwę konta i ścieżkę profilu.

Wymagana baza: kompletna R16.9.12. Instalator sprawdza manifest i każdy zarządzany plik poza wykluczonym historycznym fixture HTML. Nie zastępuje nieznanych lokalnych zmian.

1. Zatrzymaj `run_studio.py` w PyCharm przyciskiem Stop i zamknij natywne okno brokera. Zamknięcie samej karty nie zatrzymuje serwera.
2. Rozpakuj ZIP w Downloads, poza projektem `0!n`. Otwórz PowerShell w katalogu zawierającym `APPLY_R16_9_13.py`.
3. Uruchom:

```powershell
& 'C:\Users\OPERATOR\PycharmProjects\0!n\.venv\Scripts\python.exe' -B .\APPLY_R16_9_13.py -Apply
```

Bez `-Apply` powstaje jedynie plan. Plik `.py` uruchamia Python; nie używaj `powershell.exe -File` do tego pliku.

4. Uruchom `run_studio.py`, odśwież Studio przez Ctrl+F5 i sprawdź wersję `16.9.13-rc1`.
5. Utwórz nowy opis zadania, wykonaj zarys LOCAL, a następnie jawnie uruchom nowy program floty. To ten program wiąże nowy kontrakt. Historia wcześniejszych misji pozostaje dostępna; stare programy nie zmieniają semantyki po aktualizacji.

## Co naprawiono

Przechwycony plan miał trzy poprawne znaczeniowo informacje, których aplikacja nie umiała spójnie obsłużyć: cały plik jako `INPUT_FILE`, cel zapisany jako `run_studio.py` oraz już dostępną operację `replace_existing` wymienioną w wymaganiach.

Nowy port rozróżnia cały plik i fragment, kontroluje hash oryginału, wiąże skrócone odwołanie z dokładnym celem oraz potwierdza dostępność nazwanej zdolności w katalogu właściciela. Dostępność nie stanowi dopuszczenia zapisu. Zakres źródeł, zależności, testy, recenzja i zapis pozostają sprawdzane przez aplikację.

Instrukcja SaaS zawiera pełną kartę typów generowaną z rzeczywistego schematu walidatora: nazwy, zagnieżdżenie, wymagane pola, typy, limity i wartości enum. Kontrakt transportowy może zostać zastąpiony referencją tylko wtedy, gdy kompletna karta i reguły semantyczne są w instrukcji LPCL.

## Wyniki i zakres testów

`WYNIK_TESTOW.json` zawiera wyniki zamrożonego zestawu testów na Linuxie i Windowsie. Osobny plik QA potwierdza dokładny ZIP, plan na rzeczywistej instalacji oraz instalację i rollback na odizolowanej kopii. Przebiegi modeli w regresji używają kontrolowanych dostawców HTTP i rzeczywistych modułów aplikacji; nie stanowią nowej próby na koncie SaaS.

## Wycofanie

Instalator podaje ścieżkę utworzonej kopii. Po zatrzymaniu Studio:

```powershell
& 'C:\Users\OPERATOR\PycharmProjects\0!n\.venv\Scripts\python.exe' -B .\APPLY_R16_9_13.py -RollbackBackup 'pełna ścieżka kopii podana przez instalator' -Apply
```

Pliki użytkownika, workspace, historia misji i konfiguracja sesji nie są usuwane. Manifest aktualizacji jest zapisywany jako ostatni. Przerwana operacja instalacji cofa wykonane zapisy.
