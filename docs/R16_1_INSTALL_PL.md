# R16.1 — poprawka połączenia z kanonicznym brokerem Node.js

W przykładach historycznych `OPERATOR` oznacza konto właściciela instalacji. Przed użyciem polecenia wstaw właściwą nazwę konta i ścieżkę profilu.

Ta paczka aktualizuje **wyłącznie rozpoznaną instalację R16**. Obsługuje 64 dokładne warianty jej manifestu, pochodzące z opublikowanego `LION_BACKGROUND_MISSIONS_R16.zip`. Nie zastępuje nieznanych zmian użytkownika.

Poprawka kieruje połączenie do istniejącego transportu `ai_platform`: kanonicznych rozmów i wiadomości, brokera Node/Electron, ingress oraz powrotu odpowiedzi przez MCP. Test lokalny nie jest poświadczeniem działania konta ChatGPT; wynik rzeczywistego odbioru musi wskazywać dokładną rozmowę i odpowiedź.

Rozpakuj archiwum w Downloads, **poza projektem**. Otwórz katalog `LION_CANONICAL_NODE_FIX_R16_1`, zawierający `APPLY_R16_1.py`. Zatrzymaj Studio w PyCharm oraz okno brokera tego projektu.

Plan bez zapisu:

```powershell
& 'C:\Users\OPERATOR\PycharmProjects\0!n\.venv\Scripts\python.exe' -B .\APPLY_R16_1.py
```

Zastosowanie poprawki:

```powershell
& 'C:\Users\OPERATOR\PycharmProjects\0!n\.venv\Scripts\python.exe' -B .\APPLY_R16_1.py -Apply
```

Domyślny cel to `C:\Users\OPERATOR\PycharmProjects\0!n`. `-Target 'pełna ścieżka'` wskazuje inny katalog. Plik `.py` wykonuje Python; nie używaj `powershell.exe -File` do pliku Pythona. Konflikt plików albo aktywny proces zatrzymuje instalację przed nadpisaniem.

Instalator nie zmienia danych `workspace`, konfiguracji połączenia, profilu logowania, `.git`, `.venv` ani wyników użytkownika. Zachowuje kopie zmienianych plików w `.lion-upgrade-backups`. Samo `-Apply` nie wysyła pytania do SaaS ani nie uruchamia usług.

Po instalacji uruchom aplikację:

```powershell
Set-Location -LiteralPath 'C:\Users\OPERATOR\PycharmProjects\0!n'
& '.\.venv\Scripts\python.exe' -B '.\run_studio.py'
```

Pozostaw terminal otwarty, otwórz `http://127.0.0.1:18765/` i odśwież przez **Ctrl+F5**. Konfigurację, wymagane usługi i sposób sprawdzenia właściwej ścieżki opisuje [R16_1_KOMUNIKACJA_PL.md](R16_1_KOMUNIKACJA_PL.md). Brak usługi lub sesji ma pozostać jawną przyczyną zatrzymania; lokalna kolejka nie oznacza utworzenia wątku na koncie.

## Przywrócenie poprzedniego kodu

Po zatrzymaniu Studio użyj dokładnej ścieżki kopii podanej przez instalator:

```powershell
& 'C:\Users\OPERATOR\PycharmProjects\0!n\.venv\Scripts\python.exe' -B .\APPLY_R16_1.py -RollbackBackup 'ścieżka kopii podana przez instalator' -Apply
```

Bez `-Apply` polecenie tylko pokazuje plan. Późniejsze własne zmiany plików blokują ich automatyczne nadpisanie. Przywrócenie kodu zachowuje historię i dane workspace; nie cofa wiadomości wysłanych do zewnętrznego SaaS.
