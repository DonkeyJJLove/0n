# 0!n · LION Polyhedral Studio

0!n pozwala modelować projekt na scenie 3D, badać relacje między artefaktami i przygotowywać zadania dla agentów. Na scenie wybierasz obiekt, a w jego widoku możesz odczytać źródła, historię i wyniki operacji. Broker służy do rozmów z modelami. Program rozwojowy określa, co agent ma zrobić z wybranym artefaktem i po czym operator pozna wynik.

![Scena Studio z przykładowym projektem](docs/podrecznik/obrazy/scena.png)

## Metastruktura i predykcyjna obserwowalność

Wspólną podstawę analizy i rozwoju opisuje [metodologia predykcyjnej obserwowalności](https://github.com/DonkeyJJLove/writeups/tree/master/badania/predictive-observability). [Pełna metoda](https://github.com/DonkeyJJLove/writeups/blob/master/badania/predictive-observability/METODOLOGIA.md), [warsztat](https://github.com/DonkeyJJLove/writeups/blob/master/badania/predictive-observability/WARSZTAT.md) i [protokół kwalifikacji](https://github.com/DonkeyJJLove/writeups/blob/master/badania/predictive-observability/KWALIFIKACJA.md) określają, jak dobierać rozstrzygające obserwacje, budować reprezentację relacji oraz mierzyć koszt i skuteczność całego układu.

Rolą 0!n w tej pracy jest modelowanie artefaktów, ich granic, wersji i połączeń oraz oglądanie ich projekcji na scenie. [Model referencyjny](specs/FOUNDATION.md) oddziela semantykę i topologię od geometrii widoku, a [model dokumentacji](docs/model/README.md) wiąże opisy z konkretnymi źródłami i rewizjami. Przy projektowaniu obserwatora te powiązania pomagają wskazać, jakiego faktu brakuje, gdzie powinien powstać i które rozstrzygnięcie ma wspierać.

Status tego powiązania jest metodologiczny. Podłączenie strumienia obserwacji, wdrożenie cyklometru w danym procesie i kwalifikacja przewagi wymagają własnej implementacji oraz wersjonowanych wyników. Reprezentacja na scenie, deklaracja relacji i wynik symulacji zachowują odrębny status od odczytu rzeczywistego wykonania.

**Ćwiczenie z projekcji grafu.** W [MOON ŁOŚ 16.0.3 DEV](https://github.com/DonkeyJJLove/writeups/blob/6aa64144911dbd9f4137e67bf0a5edaaf8ccc875/badania/predictive-observability/MOON-LOS-16.0.3-DEV.md) jeden pomiar może zasilać dwa wskazania. Narysuj wspólny węzeł pomiaru i osobne krawędzie do reguły skoku oraz reguły współwystępowania. Przesunięcie węzłów na scenie powinno zachować ich tożsamość i połączenia. Zmiana licznika ze 120 na 119 przy tej samej historii powinna zmienić wynik tylko pierwszej reguły. To przykład do modelowania w 0!n. Nie wymaga połączenia z działającą instalacją ŁOSIA.

W [MOON ŁOŚ 16.0.10 DEV](https://github.com/DonkeyJJLove/moon-los/blob/0dcddd6aef9314f5cd8d6b7719ba2f0c307c00c5/R27-RELEASE-16.0.10-DEV.md) dostępne są dwa rankingi tej samej luki. Na grafie zachowaj wspólne węzły dowodów i dwa wyniki oceny. Po zmianie generacji wcześniejsza ramka traci ważność.

## Pierwsze uruchomienie

Wymagany jest Python 3.11 lub nowszy. Poniższe polecenia dla PowerShella uruchamiają edytor z katalogiem danych `workspace` w sklonowanym projekcie. Ten wariant działa lokalnie i nadaje się do obejrzenia sceny przed skonfigurowaniem modeli.

```powershell
git clone https://github.com/DonkeyJJLove/0n.git
Set-Location -LiteralPath '0n'
py -3 -m venv .venv
.\.venv\Scripts\python.exe .\run_studio.py --no-runtime --no-native-browser
```

Domyślny adres to `http://127.0.0.1:18765/`. Na skonfigurowanym stanowisku uruchom `run_studio.py` bez parametrów z katalogu projektu lub z PyCharma. Przy ponownym starcie program sprawdza tożsamość działającego Studio i otwiera jego interfejs. Komunikacja z modelami i wykonywanie misji wymagają odpowiednich usług oraz profilu stanowiska.

## Dokumentacja

[Mapa dokumentacji](docs/README.md) prowadzi do podręcznika, modelu dokumentacji dla Studio i materiałów poszczególnych wydań.

| Chcę… | Gdzie zacząć |
| --- | --- |
| Zainstalować Studio, otworzyć scenę lub dobrać parametry startu | [Uruchomienie](docs/podrecznik/START.md) |
| Dodać artefakt, wykonać symulację, rozmawiać z modelem lub uruchomić misję | [Podręcznik operatora](docs/podrecznik/OBSLUGA.md) |
| Otworzyć, uruchomić lub zatrzymać Studio z ikony obok zegara | [Zasobnik Windows](docs/podrecznik/ZASOBNIK-WINDOWS.md) |
| Przydzielić rolę i model, uruchomić misję, odczytać odmowę lub wznowić zadanie | [Praca z agentami](docs/podrecznik/AGENTY.md) · [Parytet agentów](docs/podrecznik/PARYTET-AGENTOW.md) |
| Sprawdzić wynik rozruchu, przyczynę blokady lub analizę LOCAL | [Nadzór i test startowy](docs/podrecznik/NADZOR.md) |
| Rozpoznać stan usług, zbadać nieudaną operację albo wykonać kopię danych | [Utrzymanie i diagnostyka](docs/podrecznik/UTRZYMANIE.md) |
| Sprawdzić lub zatwierdzić konkretną zmianę plików Studio | [META-SBOM](docs/podrecznik/META-SBOM.md) · [Powiązanie publikacji z aktualną misją](docs/podrecznik/META-SBOM.md#powiązanie-publikacji-z-aktualną-misją) |
| Zrozumieć podział odpowiedzialności i zależności wykonawcze | [Architektura](docs/podrecznik/architektura.md) |
| Prześledzić żądanie HTTP, zapis SQLite lub znaleźć kod operacji | [API i dane](docs/podrecznik/api-i-dane.md) · [Indeks źródeł i tras](docs/podrecznik/indeks-zrodel-api.json) |
| Zmienić kod, wykonać testy lub zbudować paczkę Pythona | [Rozwój i testy](docs/podrecznik/ROZWOJ-I-TESTY.md) |
| Ustalić przeznaczenie pliku lub odtworzyć pełny spis danej rewizji | [Inwentaryzacja repozytorium](docs/podrecznik/ROZWOJ-I-TESTY.md#inwentaryzacja-repozytorium) |
| Prześledzić drogę od symulacji i propozycji zmiany do potwierdzonego zapisu | [Model ewolucji i dowody wykonania](docs/model/ewolucja.md) |
| Sprawdzić pochodzenie komponentów, licencje i zakres migracji | [Pochodzenie i granice systemu](docs/podrecznik/POCHODZENIE-I-GRANICE.md) |

Lokalny moduł rozmów R24 zachowuje wiadomości, powiązania i historię zdarzeń w SQLite. Operator może osobno sprawdzić dostarczenie odpowiedzi od modelu. META-SBOM R1 wiąże decyzję operatora z zapisem lub odtworzeniem konkretnego planu przez wykonawcę zmian źródeł. Pełna migracja wykonawców z `ai_platform` pozostaje otwartym etapem projektu.

## Obserwowalność kontrolowana przez człowieka

Trzy lustra mogą roboczo zestawiać model i niezmienniki, faktyczne obserwacje z nierozstrzygniętymi hipotezami oraz rzeczywisty skutek z jego potwierdzeniem. To propozycja mapowania do eksperymentów, nie dowód z pomiaru produkcyjnego ani wynik R20. Warstwę semantyczną należy oceniać równolegle pod kątem kosztu, poprawności epistemicznej i zdolności człowieka do zrozumienia niepewności oraz kontroli działania. [Wyniki R20 i koncepcja kontroli człowieka](https://github.com/DonkeyJJLove/writeups/blob/master/badania/predictive-observability/R20-wyniki-i-koncepcja-kontroli-czlowieka.md).
