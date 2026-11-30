# R16.9.6 — zarys zmiany kodu i dokładna przyczyna zatrzymania

W przykładach historycznych `OPERATOR` oznacza konto właściciela instalacji. Przed użyciem polecenia wstaw właściwą nazwę konta i ścieżkę profilu.

Baza: R16.9.5 (`0.16.9.post5`). Nowa wersja: `0.16.9.post6`, panel `16.9.6-rc1`.

Zatrzymaj Studio przyciskiem Stop w PyCharm i broker tego projektu. Rozpakuj `LION_FIX_R16_9_6.zip` do Downloads, poza projektem. W folderze zawierającym `APPLY_R16_9_6.py` wykonaj:

```powershell
& 'C:\Users\OPERATOR\PycharmProjects\0!n\.venv\Scripts\python.exe' -B .\APPLY_R16_9_6.py -Apply
```

Bez `-Apply` skrypt wyświetla wyłącznie plan. Uruchamiaj go przez Python, nie przez `powershell -File`.

Instalator wymaga zgodnej bazy R16.9.5, sprawdza integralność plików, tworzy kopię i zapisuje manifest na końcu. Przy konflikcie nie nadpisuje nieznanych zmian. Zachowuje workspace, bazy, wcześniejsze misje, wersjonowane trasy, własne bindy, sesje, cookies i ustawienia połączeń z modelami. Nie zatrzymuje procesów samodzielnie. Wykluczony historyczny fixture HTML nie jest czytany ani umieszczany w paczce. Nie są wymagane wyjątki antywirusowe.

Po instalacji uruchom Studio, odśwież panel przez Ctrl+F5 i sprawdź wersję `16.9.6-rc1`. Przygotuj nową misję z poleceniem „Dodaj podsumowanie wykonania programu.” dla wybranego pliku. Najpierw uruchom zarys lokalny, następnie — po sprawdzeniu zarysu i diagnostyki — jawnie uruchom flotę. Polecenie dotyczy zmiany zachowania programu, a ograniczenia długości zarysu nie ograniczają treści przyszłego raportu programu.

Ta wersja rozdziela poprawność formatu i powiązania odpowiedzi od semantycznych uwag do szkicu. Zarys LOCAL pozostaje propozycją dla niezależnego planu SaaS. Niespójnie sklasyfikowane potrzeby są zachowywane wraz z diagnozą; nie nadają uprawnień ani nie zastępują kontroli wykonywalnego planu. Jeżeli odpowiedź rzeczywiście wymaga dozwolonej korekty, model otrzymuje dokładną przyczynę i poprzedni tekst końcowy. Panel pokazuje konkretny powód zatrzymania.

Nie zwiększono liczby prób, tokenów ani wspólnego terminu. Niepewne wywołanie nadal wymaga dokładnego odczytu, bez automatycznej powtórki. Instalacja nie uruchamia wcześniejszych misji, nie odtwarza wysyłek i nie stosuje zmian źródeł. Do próby po aktualizacji użyj nowej misji; poprzednie wyniki pozostają historią.

Cofnięcie plików: uruchom ten sam instalator z `-RollbackBackup` i pełną ścieżką kopii podaną po instalacji. Bez `-Apply` zobaczysz plan, z `-Apply` przywrócisz pliki. Przed cofnięciem zatrzymaj Studio i broker. Cofnięcie kodu nie usuwa historii baz i nie cofa zmian źródeł wykonanych przez odrębne misje.

Zakres potwierdzenia i ograniczenia zawiera `reports/r16_9_6/validation.json` w zatwierdzonej paczce. Próba z kontrolowanymi odpowiedziami nie potwierdza nowego obiegu z żywym modelem SaaS. Wynik takiej próby należy odnotować osobno po instalacji.
