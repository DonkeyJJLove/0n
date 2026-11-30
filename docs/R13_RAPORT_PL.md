# R13 RC1 — samomodelowanie aplikacji i Help

W przykładach historycznych `OPERATOR` oznacza konto właściciela instalacji. Przed użyciem polecenia wstaw właściwą nazwę konta i ścieżkę profilu.

R13 dodaje działający mechanizm wspólnych działań przy sekcjach UI, przejściową
projekcję własnej aplikacji, kontekstowy Help, źródła i relacje oraz osobny
proces generowania wersjonowanego opisu przez istniejący broker SaaS.

## Stan bazowy i zakres zmiany

Na MOON odczytano projekt `C:\Users\OPERATOR\PycharmProjects\0!n`: R12 RC1 z
poprawką układu Pokładu, manifest `be5adc67…`, 522 pliki zarządzane bez
rozbieżności. HEAD wskazywał `refs/heads/master`, lecz nie znaleziono commitu w
luźnym ani spakowanym ref; nie deklarujemy pełnego audytu Git. Niezarządzane
pliki pozostają zachowane. Implementacja i odbiór odbywają się w izolacji.

Wybrane wydanie wiedzy `lion-rag30-v1.5-r1` zachowano mimo starszego wpisu R9
w bootstrapie. Sprawdzono rozmiary i SHA wszystkich 29 plików wymienionych w
manifeście RAG. Obowiązkowe wejścia przeczytano w całości; pozostałe zakresy
odczytu i NOT_READ/DISCOVERED rozliczają dołączone rejestry. Bieżące odczyty
upstream ai_platform wskazały commit `d367e47cf4f72e450cc212908b2cdfed14ceb805`,
tree `b92133d258b6fbf2c7f1d16d992e08d2a3609a0c`.

Katalog obejmuje 150 definicji. Jedna deklaracja wiąże definicję, implementację,
zgłoszoną instancję i reprezentację, zachowując odrębne tożsamości. Wspólny
konstruktor dodaje trzy działania, a audyt wykrywa również nową nazwaną sekcję
bez adnotacji artefaktowej. Zamknięte dialogi są definicjami, nie potwierdzeniem
bieżącego działania. Wybrane pliki i katalogi mają typowane przedmioty Help.
Źródła i statyczni kandydaci producentów/konsumentów mają jawne limity;
zależności dynamiczne pozostają nierozstrzygnięte.

UI zachowuje projekt i szkice przy pokazaniu komponentu. Help pod prawym
przyciskiem dotyczy wskazanego obiektu, pusta scena ma własny opis. Pojedyncze
funkcje Help są dostępne przez rzeczywisty RoutingBroker/CoreAPI i powierzchnię
HTTP. Duży niezapisany kontekst korzysta z ograniczonego body POST.

## Obieg wiedzy i wykonania

Przygotowanie przypina źródła, kryteria, budżet, funkcję, kontrakt, bind i
urządzenie. Sam odczyt, menu i projekcja niczego nie wysyłają. Generowanie jest
jawną aktywacją konkretnego programu istniejącego kanonicznego drivera LPCL.
Odpowiedź natywnego SaaS jest kandydatem; walidacja JSON nie zastępuje
konfrontacji twierdzeń. Publikacja do KnowledgeStore sprawdza bieżące źródła,
zależności, routing, epokę i oczekiwaną rewizję. Historia obejmuje wyniki
negatywne i skończoną poprawioną generację w tej samej misji/rozmowie.

Oba dialekty LPCL powstają z jednej specyfikacji faz i rzeczywiście przechodzą
kompilatory. Program budowy tej zdolności jest oddzielny od programu pojedynczego
Help. Program budowy pozostaje DECLARED_NOT_ACTIVATED. Lokalne testy adaptera
kanonicznego drivera nie są zdalnym wykonaniem globalnego schedulera ani
materializacją floty. Szczegóły i dokładne programy: [R13_LPCL_PL.md](R13_LPCL_PL.md).

## Odbiór

Dokładne końcowe wyniki, liczby testów, piny i kwalifikacje znajdują się w
`reports/r13/validation.json`. Osobno rozliczamy pełną regresję, kontrakty z
atrapą transportu, rzeczywisty Electron z izolowanym backendem, zastosowanie i
cofnięcie delty na zamrożonych bazach oraz odbiór rzeczywistego SaaS.

153 przygotowania Help — wszystkie 150 definicji UI, `server.py`, katalog
implementacyjnych danych i katalog danych projektu — mieszczą się w domyślnym
limicie 16 000 B. Maksimum wyniosło 13 003 B. Nie wysłano przy tym żadnego
pytania. Dla katalogu pakiet jawnie ogranicza wycinki do czterech po 200 znaków,
zachowując piny źródeł i digest pełnego lokalnego pokrycia.

Rzeczywisty przepływ SaaS R13 pozostaje osobnym niezakończonym scenariuszem po
Apply w sesji właściciela. Bieżąca obserwacja działającego R12 i jego historyczna
odpowiedź nie stanowią dowodu nowego Help. Nie zmieniano produkcyjnego projektu
ani nie wysyłano pytań w jego imieniu. Dokładne kroki: [R13_TESTY_PL.md](R13_TESTY_PL.md).

## Zastosowanie i wycofanie

Paczka zawiera aktualizację kodu do rozpakowania w Downloads i `APPLY_R13.py`.
Plan jest odczytowy, zapis wymaga zwykłej sesji właściciela oraz zatrzymanego
Studio i brokera. Dokładne kopie i kontrola postimage chronią lokalne zmiany
także przy rollbacku. Nie cofamy całego workspace. Nowe tabele są dodatkiem;
starszy kod może je pozostawić bez użycia. Opis, konfiguracja funkcji i kod
mają odrębne ścieżki cofnięcia. Instrukcja: [R13_INSTALL_PL.md](R13_INSTALL_PL.md).
