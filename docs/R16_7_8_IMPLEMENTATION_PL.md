# R16.7.8 — skończona korekta propozycji

Diagnoza poprzednika: rzeczywista misja odebrała 17 tur SaaS i wykonała LOCAL inference.
Recenzent słusznie odrzucił launcher: zmienna outcome nie była ustawiana przy normalnym
powrocie, a SystemExit(None) błędnie oznaczał porażkę. Kontrola składni przeszła;
behavioral_tests=NOT_RUN. Odrzucenie było fazą FAIL, więc nie istniała droga korekty.

Nowy kontrakt FINITE_REVIEW_REPAIR_V1 dotyczy wyłącznie nowo przygotowanych programów.
Jego stały program zawiera LOCAL_REVISION, VERIFY_REVISION i SAAS_REVISION_REVIEW.
Odebranie odrzucenia kończy fazę obserwacji recenzji; samo zakończenie fazy nie udziela
zgody na zapis. APPLY_CHANGES nadal wymaga APPROVE, braku findings/unverified,
zgodności review_digest, dokładnego bundle i aktualnych source pins.

Maksymalnie dwie rundy kandydatów, jeden pierwotny budżet czasu. Brak ponawiania faz,
zmiany kanonicznego retry lub ukrytego zwiększania limitów. Każda korekta ma osobne
request_id i receipt, osobny digest, historię zadań, zmiany i recenzję. Pełny odrzucony
wynik jest archiwizowany; mały model dostaje jawnie ograniczoną projekcję uwag z hashem
pełnych danych i informacją o pominiętej objętości. Cel operatora pozostaje kompletny.
Zależności zadań i lokalny binding są zachowane. Korekta powstaje z oryginalnego baseline.

Pierwszy zatwierdzony kandydat spełnia późniejsze fazy korekty przez jawne, tylko
odczytowe przeniesienie istniejących dowodów. Nie powstaje fikcyjne wywołanie modelu.
NEEDS_EVIDENCE bez niezależnego dowodu kończy misję. Nie uruchamiamy testów ani komend
wygenerowanych przez model. Restart w trakcie inference wymaga odczytu i nie odtwarza pracy.

Zaufany, wąski weryfikator LAUNCHER_STATS_STUB_CASES_V1 waliduje ograniczone AST przed
wykonaniem sekcji main na stałych atrapach. Zabrania ogólnych importów, dostępu do plików,
komend, sieci, definicji, pętli i nieograniczonych wyrażeń. Sprawdza normalny powrót,
SystemExit(None/0/2), KeyboardInterrupt, Exception, przekazanie argumentów i format
statystyk. Niedostępne sprawdzenie jest jawne. Wynik jest związany z całym kandydatem;
FAIL blokuje zapis również przy błędnym APPROVE od modelu.

Pozostała luka: dowolne zadania wymagają odrębnych zaufanych adapterów testów; kontrola
składni i recenzja nie dają ogólnej gwarancji zachowania. Zły format odpowiedzi workera,
brak źródeł, transport, przekroczony czas lub nieznany wynik nadal kończą się swoim
jawnym stanem; nie są zamieniane w nieskończone automatyczne próby.

Podstawy: model kontraktów procesu LION (intencja, wykonanie, capability, efekt i completion
są oddzielne); VERIFY_BEFORE_REPAIR; doświadczenia odbioru odpowiedzi R16.7.7 zachowane.
Prompty do SaaS i LOCAL nadal powstają przez cognitive_prompt w LPCL 1.2.
