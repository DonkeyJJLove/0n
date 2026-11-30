# R9.2 — kontrakt transportu przed walidacją treści

Rozpoznany błąd występował przed `submit_chat`: klient dodawał do JSON pole `studio_saas_transport`, ale handler HTTP walidował treść według zamkniętego schematu oryginalnego `/api/conversations/{id}/chat`. Schemat odrzucał dodatkowe pole HTTP 400, więc kod adaptera znajdujący się głębiej nie miał sposobności wybrać transportu. Test bezpośredniego wywołania funkcji Python nie odtwarzał tej granicy.

R9.2 zachowuje kanoniczną treść żądania i przekazuje jawny wybór poprzez `X-LION-Studio-SaaS-Transport: CHATGPT_SENTINELX_MCP`. Adapter dopuszcza ten nagłówek wyłącznie na dokładnej ścieżce kanonicznego czatu. Ustawia kontekst jednego żądania, deleguje uwierzytelnianie i ścisłą walidację treści do oryginalnego handlera, a następnie czyści kontekst także po błędzie. Własność `ContextVar` izoluje jednoczesne żądania; nie zmienia globalnego gatewaya ani kolejki.

## Kontrakty i granice

| Element | R9.2 |
|---|---|
| Treść HTTP | Oryginalny kontrakt kanonicznej wiadomości bez dodatkowego pola wyboru transportu |
| Wybór transportu | Dokładny nagłówek `X-LION-Studio-SaaS-Transport` o zamkniętej wartości |
| Zakres | Jawne żądanie SAAS lub DUAL na kanonicznym endpointcie rozmowy |
| Izolacja | Kontekst pojedynczego żądania i widok providera bez zmiany wspólnej instancji |
| Health gatewaya | Rewizja `CANONICAL_HTTP_HEADER_V2`, nazwa nagłówka i dotychczasowe przypięcia upstream |
| Aktywacja | Nowy proces po świadomym uruchomieniu Studio; stare HTTP 200 nie kwalifikuje adaptera |
| Globalna kolejka | Automatyczne wznowienie pozostaje wyłączone |

Rozpoznanie rewizji adaptera nie jest atestacją sesji ChatGPT. Kanoniczne identyfikatory, odpowiedź, jej digest i pochodzenie nadal muszą zostać odczytane osobno. Wygenerowany LPCL pozostaje propozycją do dalszej walidacji, a odpowiedź poznawcza nie wykonuje zmian kodu.

## Wersja i instalacja

Pakiet ma wersję `0.9.2`. Baza aktualizacji to dokładne opublikowane R9.1, SHA-256 `1f80e63d58995b0297d031db2dbc13eb1bb90ae54a99c52b392134e5a715b64d`, z zachowaniem wcześniejszych znanych hashy. Nowy profil `configs/runtime-services.moon-r9_2.json` przypina zmieniony wrapper i bootstrap. Zasady migracji rozpoznają wyłącznie dokładne znane konfiguracje poprzedników i zachowują ich bajty w odrębnej kopii. Pliki browser buildera i launchera pozostają niezmienione.

Osobny gateway żyje dłużej niż Run Studio. Instalator po wszystkich planach może zakończyć wyłącznie zweryfikowany proces projektu: zgodność SID, interpretera, skryptu, pełnych argumentów i czasu utworzenia, znane bajty źródłowego entrypointu oraz ponowny odczyt tuż przed efektem. W zaobserwowanym środowisku uv launcher `.venv` tworzy bezpośrednie dziecko bazowego Pythona, które jest właściwym serwerem. Ten wyjątek jest przypięty do dokładnych bajtów `pyvenv.cfg`, obu interpreterów, właściciela oraz konkretnego powiązania katalogowego uv. Dziecko wymaga zgodnego, nadal istniejącego rodzica, właściwej kolejności utworzenia i tego samego kontraktu argumentów; inne potomki nie kwalifikują się.

Windows podaje inną postać ścieżki launchera uv w CIM i inną, kanoniczną, w zapytaniu o obraz procesu. Obie postacie są wiązane przez zweryfikowany cel powiązania i identyczne hashe. Systemowy uchwyt wiąże kończenie z tym samym procesem; zmiana PID, czasu lub obrazu blokuje działanie. Dokładne dziecko jest kończone przed redirectorem, który może zakończyć się naturalnie. Proces wybrany wyłącznie z portu nie może zostać zakończony. Instalator zapisuje raport tej operacji i sam nie uruchamia usług.

Testowanie handlera HTTP, kontraktów klienta, izolacji kontekstu i kwalifikacji nowego health obejmuje przyczynę tego błędu. Testy instalatora obejmują zapis, kopie i odzyskiwanie kodu. Każdy z tych zakresów należy raportować oddzielnie od rzeczywistego transportu i odpowiedzi SaaS. Wydanie nie uznaje historycznego PASS poprzednich wersji za dowód nowej zewnętrznej inferencji.
