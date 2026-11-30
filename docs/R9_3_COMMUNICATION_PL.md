# R9.3 — żądanie kanoniczne a turn transportu

Gateway, kanoniczna rozmowa i przeglądarka nie są jedną operacją. `SAAS_QUEUED` poświadcza przyjęcie wiadomości przez właściciela rozmowy. Przeglądarkowy transport musi następnie odnaleźć dokładny turn, zweryfikować powiązania i dopuścić jedną próbę. Jeśli etap odszukania kończy się `WAITING_TURN_READY`, pytanie nie trafia do ChatGPT nawet przy działającym gatewayu.

W poprzedniej kompozycji brakowało zapewnienia producenta tury i powrotnego przekazania jej wyniku do Mission Control. Sam konsument przeglądarki nie wykonuje tych przejść. R9.3 zapewnia je wyłącznie dla jawnie dopuszczonego żądania, zachowując wyłączoną globalną konsumpcję. Hipoteza pierwszej strony zdarzeń nie została potwierdzona: sprawdzony serwer kompatybilności zwraca wszystkie późniejsze zdarzenia.

## Własności odczytu

| Element | Odpowiedzialność |
|---|---|
| Kanoniczna rozmowa | Tożsamość wiadomości, przyjęcie do kolejki, transkrypcja i zdarzenia |
| Przygotowanie turnu | Sprawdzenie projekcji, ograniczony odczyt i trwały zamiar utworzenia dokładnej tury |
| Dopuszczenie transportu | Jedna jawna próba z zachowaniem identyfikatorów oraz powiązań |
| Przeglądarka | Własna sesja operatora, wysłanie pytania i odczyt odpowiedzi w swoim zakresie |
| Przekazanie wyniku | Zweryfikowana ukończona tura i native dispatch evidence, świeży claim/respond, odczyt receiptu |
| Domknięcie kanoniczne | Rzeczywisty `deliver_saas_once`, ASSISTANT, DELIVERED i zamknięcie gałęzi |

Brak turnu w ograniczonym odczycie nie może zostać zamieniony w sukces ani w potwierdzenie odpowiedzi. Nie uprawnia również do automatycznego utworzenia drugiego żądania. Dopóki żadna próba nie została dopuszczona, broker może udostępnić jawne ponowienie etapu transportu dla tej samej tożsamości. Po przyjęciu lub niepewnym wyniku potrzebne jest uzgodnienie istniejącej próby, a nie ślepe wysłanie.

## Powiązanie wersji

Pakiet ma wersję `0.9.3`. Dokładnym poprzednikiem jest R9.2, SHA-256 `618aad9fd0008bb0e2bd89c6473c9d5f03733d6995a37ab13b7c115859d5f4a9`. Pakowanie zachowuje wcześniejsze znane hashe i odmawia nieznanych lokalnych zmian. Nowa funkcja odczytu zmienia przypiętą kopię browser bridge, jej deskryptor, połączenie backendu i profil `configs/runtime-services.moon-r9_3.json`. Te przypięcia muszą wskazywać tę samą przygotowaną wersję.

Migracja rozpoznaje dokładne znane profile i zachowuje ich bajty w kopiach. Istniejąca konfiguracja R9.2 używała tego samego profilu przeglądarkowego co R9, ale miała odrębny profil runtime. Zgodność starego profilu browser bridge nie jest zgodnością nowej rewizji odczytu turnów. Własny plik backendu lub zmieniona przygotowana kopia pozostaje konfliktem; instalator nie rozszerza tej reguły na dowolne podobne konfiguracje.

APPLY wykonuje wszystkie plany przed pierwszym efektem. Zachowuje z R9.2 ograniczony mechanizm zakończenia dokładnego gatewaya i łańcucha uv. Przygotowanie nowej kopii przeglądarki, aktualizacja konfiguracji oraz runtime następują dopiero po zweryfikowanym zapisie kodu. Sam Apply nie uruchamia usług, nie wysyła promptu i nie dopuszcza przetwarzania całej kolejki.

## Rozliczenie dowodów

Odbiór rozdziela test tworzenia i odczytu rzeczywistego ingress, test oryginalnej klasy konsumenta, natywny obieg rzeczywistej domeny i bazy, migracje oraz interfejs. Testy obejmują brak ponownego wysłania, niepewność po przerwaniu, właściwy kontekst bridge’a i odebranie wyniku po długiej pracy modelu. Są to dowody działania kontraktów. Rzeczywisty dialog SaaS wymaga dodatkowo udokumentowanej odpowiedzi przypisanej do dokładnej próby. Wyniki R9.2 i sama liczba testów nie dowodzą odpowiedzi w R9.3.

Szczegółową diagnozę oraz granice dowodów zawiera [R9_3_DIAGNOSIS_PL.md](R9_3_DIAGNOSIS_PL.md). Backendowy kanał poświadczenia odczytuje istniejący DPAPI wyłącznie w procesie właściciela. `response_token` claimu nie jest zapisywany w ledgerze. Odczyt HTTP statusu nie pobiera claimów; ograniczony completion pump obsługuje tylko trwałe wpisy własnego wcześniejszego dopuszczenia.
