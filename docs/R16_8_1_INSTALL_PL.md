# Instalacja LION / 0!n R16.8.1

W przykładach historycznych `OPERATOR` oznacza konto właściciela instalacji. Przed użyciem polecenia wstaw właściwą nazwę konta i ścieżkę profilu.

Poprawka jest przeznaczona dla kompletnej instalacji R16.8. Rozpakuj
`LION_FIX_R16_8_1.zip` w Downloads, poza katalogiem projektu. Otwórz PowerShell
w folderze zawierającym `APPLY_R16_8_1.py`.

Plan bez zapisu możesz sprawdzić przy działającej aplikacji:

```powershell
& 'C:\Users\OPERATOR\PycharmProjects\0!n\.venv\Scripts\python.exe' -B .\APPLY_R16_8_1.py
```

Przed instalacją zatrzymaj Studio i broker tego projektu przyciskiem Stop
w PyCharm oraz zamknij natywne okno brokera. Zamknięcie karty przeglądarki
nie zatrzymuje backendu. Instalator wskaże pozostające procesy i przerwie zapis;
nie kończy procesów samodzielnie.

Instalacja:

```powershell
& 'C:\Users\OPERATOR\PycharmProjects\0!n\.venv\Scripts\python.exe' -B .\APPLY_R16_8_1.py -Apply
```

Uruchamiaj plik `.py` interpreterem Python. Nieznany manifest lub lokalnie
zmienione pliki zatrzymują instalację przed zapisem. Instalator zachowuje
workspace, historię misji, `.venv` i pliki nieobjęte pakietem. Tworzy kopię,
weryfikuje zapis i zapisuje manifest na końcu. Poprawne ponowne uruchomienie
tej samej aktualizacji nie zapisuje plików ponownie.

Cofnięcie tej aktualizacji, przy zatrzymanym Studio:

```powershell
& 'C:\Users\OPERATOR\PycharmProjects\0!n\.venv\Scripts\python.exe' -B .\APPLY_R16_8_1.py -RollbackBackup 'PEŁNA_ŚCIEŻKA_KOPII' -Apply
```

Po instalacji uruchom `run_studio.py`, odśwież UI przez Ctrl+F5 i przygotuj nową
misję. Przejrzyj zakres i prompt przed jawnym uruchomieniem. Historyczne misje
pozostają zachowane; instalator nie wznawia ich ani nie wysyła zapytań do modeli.

## Zakres poprawki i wynik badania

Badanie poprzedniej próby potwierdziło nadmierne rozszerzenie prostego zadania
z literalnym `print`: wybrany launcher miał 420 B, a kontekst objął 7 plików
o łącznej wielkości 194587 B i wymagał 26 pakietów ACK. Poprawka zawęża taki
jednoznaczny przypadek do potrzebnego źródła i zwartej projekcji kontekstu.
Szersze zadania nadal wymagają odpowiedniego zakresu funkcjonalności.

W zbadanej próbie pakiet 13 miał stan `SEND_COMMITTED`, podczas gdy ingress
pozostawał `PENDING` i nie było zaobserwowanej odpowiedzi końcowej. Potwierdzenie
wysłania nie potwierdza completion. Poprawka obejmuje dokładniejsze rozpoznanie
tego braku i raportowanie rzeczywistego stanu odpowiedzi. Sam ten zapis nie
rozstrzyga, dlaczego zakończenie nie wróciło przez transport ani czy odpowiedź
pojawiła się w samym SaaS. Późniejszy odczyt potwierdził dostępność żądania
przez linuxowy host zwrotny, a kolejna obserwacja wykazała `agent_offline`.
Nie jest to dowód niedostępności tego hosta w chwili pierwotnego timeoutu.

Odtworzenie tego polecenia w kontrolowanym przygotowaniu daje jeden plik oraz
3 pakiety kontekstu i właściwe zapytanie o plan. Przed startem UI pokazuje
zmierzoną liczbę tur. Jest to liczba wywołań planowania, a nie prognoza czasu
ani potwierdzenie dostarczenia odpowiedzi. Pełne wymagane zakresy kodu, potrzeby
wykonawców i limity pozostają zachowane.

Aktualizacja nie zwiększa deadline, nie zmienia konfiguracji modelu ani profilu
przeglądarki. Nie usuwa misji. Dokładne wyniki testów kontrolowanych znajdziesz
w `WYNIK_TESTOW.json`. Nowy pełny obieg z rzeczywistą odpowiedzią SaaS po tej
poprawce ma status `NOT_VERIFIED`; wymaga osobnego uruchomienia nowej misji.
