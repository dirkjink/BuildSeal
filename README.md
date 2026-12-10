# BuildSeal

*Every binary has an identity.*

BuildSeal ist ein CMake-Modul für Build-Metadaten, SHA-256-Fingerprints und digitale Signaturen unter Linux, macOS und Windows.

`target_build_seal()` schreibt die ausgewählten Angaben direkt ins Programm. Du kannst Version, lokalen Build-Zähler, Git-Stand und eigene JSON-Felder auslesen, ohne das Programm zu starten. Für alle drei Systeme stehen zusätzlich SHA-256 und Ed25519 zur Verfügung. Die native Signatur lässt sich unabhängig davon einschalten.

| Zielsystem | Eingebettete Daten | Native Signatur |
| --- | --- | --- |
| Linux | ELF-Note `.note.package`, mit `readelf -n` lesbar | IMA-v2 mit RSA und SHA-256 |
| macOS | Mach-O-Sektion `__TEXT,__buildinfo` und Versionsangaben in `Info.plist` | `codesign`, optional Hardened Runtime, Entitlements und Apple-Notarisierung |
| Windows | PE-Ressource `RCDATA` 47001 und Dateieigenschaften über `VERSIONINFO` | Authenticode mit SignTool oder `osslsigncode` |

Für ein eigenes Projekt genügt der vollständige Ordner `cmake/` aus `cmake-buildseal`. Das mitgelieferte Beispiel baut ein Programm namens `MyApplication`. [Bestehende Projekte umstellen](#umstieg-auf-buildseal).

## Schnellstart ohne Schlüssel

Im entpackten Beispielverzeichnis funktionieren dieselben Befehle in Bash und PowerShell. Für diesen Test werden CMake ab 3.20, ein C++-Compiler, die unten genannte Toolchain und Python ab 3.9 benötigt.

```sh
cmake -S . -B build -DCMAKE_BUILD_TYPE=Release -DBUILDSEAL_FINGERPRINT_MODE=BOTH
cmake --build build --config Release
cmake --build build --config Release --target MyApplication_show_build_seal
cmake --build build --config Release --target MyApplication_verify
```

Die letzten beiden Befehle lesen den vorhandenen Stand. Sie lösen keinen neuen Linkvorgang aus. `MyApplication_verify` verlangt alle konfigurierten Nachweise. `MyApplication_show_integrity` zeigt Details und den vollständigen Datei-Hash.

## Build-Informationen und Zähler im CI

Für einen CI-Build mit eingebettetem und externem SHA-256-Fingerprint reichen diese Befehle. Das Beispiel lässt alle Build-Felder und den Zähler weg.

```sh
cmake -S . -B build-ci -DCMAKE_BUILD_TYPE=Release -DBUILDSEAL_ENABLE_BUILD_INFO=OFF -DBUILDSEAL_ENABLE_BUILD_COUNTER=OFF -DBUILDSEAL_FINGERPRINT_MODE=BOTH
cmake --build build-ci --config Release
cmake --build build-ci --config Release --target MyApplication_verify
```

Beide Schalter stehen standardmäßig auf `ON`. Sie gelten im Modul für `target_build_seal()` und die bisherigen Funktionsnamen. Setze sie in der Pipeline explizit. Die Umgebungsvariable `CI` hat darauf keinen Einfluss. CMake behält die Werte pro Build-Verzeichnis bei.

| `BUILDSEAL_ENABLE_BUILD_INFO` | `BUILDSEAL_ENABLE_BUILD_COUNTER` | Im Beispiel eingebettete Build-Daten |
| --- | --- | --- |
| `ON` | `ON` | Gewählte Standardfelder, eigene Felder und Build-Nummer |
| `ON` | `OFF` | Gewählte Standardfelder und eigene Felder ohne Build-Nummer |
| `OFF` | `ON` | Nur die Build-Nummer |
| `OFF` | `OFF` | Keine Build-Daten |

`BUILDSEAL_ENABLE_BUILD_INFO=OFF` unterdrückt alle `CUSTOM`-Werte und alle Standardfelder außer `BUILD_NUMBER`. Die Git-Abfragen entfallen. `BUILDSEAL_ENABLE_BUILD_COUNTER=ON` respektiert die Feldauswahl im eigenen Projekt. Hast du `BUILD_NUMBER` weggelassen, fügt der Schalter es nicht nachträglich ein.

`BUILDSEAL_ENABLE_BUILD_COUNTER=OFF` setzt auch `EVERY_BUILD` und den Beispielschalter `BUILDSEAL_COUNT_EVERY_BUILD` außer Kraft. Das Modul erzeugt keinen neuen Zählerstand, keinen Header `build_number.hpp` und erzwingt kein erneutes Linken. Falls dein C++-Code diesen Header nutzt, binde ihn nur bei aktivem `EVERY_BUILD` und aktiviertem Zähler ein. Ein vorhandener Zählerstand bleibt erhalten. Nach dem Wiedereinschalten folgt die nächste Nummer.

**Fingerprint und Signaturen bleiben in jeder Kombination unabhängig wählbar.** Behalte den Aufruf von `target_build_seal()` und die gewünschten Signaturblöcke bei. Im Beispielprojekt kannst du weiterhin `BUILDSEAL_FINGERPRINT_MODE`, `BUILDSEAL_SIGNATURE_MODE`, `BUILDSEAL_NATIVE_SIGNATURE` und `BUILDSEAL_IMA_MODE` setzen. Ein [signierter CI-Build](INTEGRITY.md#ci-build-ohne-build-daten) zeigt die gemeinsame Prüfung.

Bei ausgeschalteten Build-Daten enthält das eingebettete JSON nur die konfigurierten Integritätsangaben. Dann erzeugt das Modul keine Windows-Versionsressource und setzt keine macOS-Versionswerte. Eigene Ressourcen, Vorgaben der Bundle-Vorlage und Angaben der Toolchain bleiben bestehen. Sind auch alle Integritätsverfahren aus, entfällt der gesamte Metadatenblock samt Anzeige- und Prüfzielen.

## Voraussetzungen und Grenzen

- **Linux** benötigt einen Linker mit `--package-metadata`, etwa GNU ld ab 2.39. Zum Auslesen genügt GNU `readelf`. Für reine ELF-Metadaten wird kein Python benötigt.
- **macOS** benötigt für native Builds die Xcode Command Line Tools und für Signaturen Apples `codesign`. Das Modul unterstützt 64-Bit-Mach-O für Intel, Apple Silicon sowie Universal Binaries. Bei einem Konsolenprogramm steht die Plist in `__TEXT,__info_plist`. Für eine App setzt du `MACOSX_BUNDLE` vor dem Funktionsaufruf, im Beispiel mit `-DBUILDSEAL_BUILD_APP_BUNDLE=ON`. Die Felder `VERSION` und `BUILD_NUMBER` belegen `CFBundleShortVersionString` und `CFBundleVersion`.
- **Windows** benötigt einen Ressourcencompiler wie `rc.exe` aus dem Windows SDK, `llvm-rc` oder MinGW `windres`. Bei ausgewählter Version oder Build-Nummer erzeugt das Modul `VERSIONINFO` mit der ID 1. Die numerische Dateiversion besteht dann beispielsweise aus `1.2.3.42`, die Produktversion bleibt `1.2.3`. Jede Zahl muss zwischen 0 und 65535 liegen. Ein Überlauf stoppt den Build. Reserviere die verwendeten Ressourcen-IDs im Projekt.
- **Python** läuft auf dem Build- oder Prüfhost. PE und Mach-O benötigen Python ab 3.9 auch für reine Metadaten. Für Ed25519 und Linux IMA kommt das Paket `cryptography` hinzu. Das Programm selbst erhält keine zusätzliche Laufzeitabhängigkeit. Git ist optional.

## Modul einbinden

Kopiere den Ordner `cmake/` in dein Projekt. Wenn `MyApplication` bereits als Target existiert und dein Projekt eine Version hat, genügt dieser Aufruf für Build-Nummer, Version und SHA-256.

```cmake
include(cmake/BuildSeal.cmake)
target_build_seal(MyApplication
    INCLUDE VERSION BUILD_NUMBER
    FINGERPRINT ALGORITHM SHA256 MODE BOTH
)
```

Im Folgenden stehen alternative Aufrufe. Rufe die Funktion pro Target einmal auf. Die beiden Schalter `BUILDSEAL_ENABLE_BUILD_INFO` und `BUILDSEAL_ENABLE_BUILD_COUNTER` definiert das Modul. Die übrigen Beispieloptionen wie `BUILDSEAL_FINGERPRINT_MODE` übersetzt die mitgelieferte `CMakeLists.txt` in Funktionsargumente.

## Umstieg auf BuildSeal

| Bisher | BuildSeal |
| --- | --- |
| `cmake-elf-buildinfo` | `cmake-buildseal` |
| `BuildInfo.cmake` oder `ElfBuildInfo.cmake` | `BuildSeal.cmake` |
| `target_build_info()` oder `target_elf_build_info()` | `target_build_seal()` |
| `ENABLE_BUILD_INFO` und `ENABLE_BUILD_COUNTER` | `BUILDSEAL_ENABLE_BUILD_INFO` und `BUILDSEAL_ENABLE_BUILD_COUNTER` |
| `FINGERPRINT_MODE` und `SIGNATURE_MODE` | `BUILDSEAL_FINGERPRINT_MODE` und `BUILDSEAL_SIGNATURE_MODE` |
| `NATIVE_SIGNATURE` als CMake-Option | `BUILDSEAL_NATIVE_SIGNATURE` |
| `ReadBuildInfo.cmake` und `VerifyBuildInfo.cmake` | `ReadBuildSeal.cmake` und `VerifyBuildSeal.cmake` |
| `<Target>_show_build_info` | `<Target>_show_build_seal` |
| `elfIntegrity` oder `buildIntegrity` | `buildSeal` |

Kopiere das komplette Modulverzeichnis. Bei neuen Aufrufen verwendest du `include(cmake/BuildSeal.cmake)` und `target_build_seal(...)`. Schlüsselwörter innerhalb der Funktion wie `INCLUDE`, `CUSTOM`, `SIGNATURE` und `NATIVE_SIGNATURE` bleiben unverändert. Projekteigene CMake-Variablen kannst du weiterhin frei benennen.

Die bisherigen Modul- und Funktionsnamen bleiben verfügbar. Die alten Funktionen schreiben weiterhin das bisherige Integritätsformat. Die neuen Werkzeuge lesen und prüfen beide Formate. Aktualisiere zuerst die Prüfer, bevor du auf das neue Format wechselst. Vorhandene Zähler und Nachweise im bisherigen Build-Verzeichnis werden beim Wechsel berücksichtigt.

Bei neuen Aufrufen liegt der Integritätsblock auf allen Plattformen unter `buildSeal`. Die gewählten Build-Felder stehen weiterhin auf der obersten JSON-Ebene. Zum Beispiel ergibt `INCLUDE VERSION BUILD_NUMBER FINGERPRINT MODE DETACHED` für den ersten Build die folgende Struktur.

```json
{
  "version": "1.2.3",
  "build": 1,
  "buildSeal": {
    "format": 1,
    "fingerprint": {"algorithm": "SHA256", "mode": "DETACHED"}
  }
}
```

Ohne Integritätsverfahren entfällt `buildSeal`. Die bisherigen Namen der CMake-Schalter und Umgebungsvariablen bleiben als Aliase gültig. Bei einer doppelten Angabe hat der neue Name Vorrang, auch wenn sein Wert bereits im CMake-Cache steht. Verwende beim Wechsel der Schalternamen in einem bestehenden Build-Verzeichnis durchgehend die `BUILDSEAL_`-Varianten.

## Eine Konfiguration für alle drei Plattformen

Der folgende Aufruf setzt ein vorhandenes C++-Target mit Projektversion voraus. Füge ihn einmal nach `add_executable(MyApplication main.cpp)` ein. Die Variablen enthalten Dateipfade, die Apple-Identität oder die Kennung des Windows-Zertifikats. CMake wählt anhand von `CMAKE_SYSTEM_NAME` den passenden Abschnitt. Nur für das Zielsystem werden Anmeldedaten und Werkzeuge benötigt.

```cmake
include(cmake/BuildSeal.cmake)
target_build_seal(MyApplication
    INCLUDE VERSION BUILD_NUMBER BUILD_DATE GIT_COMMIT ARCHITECTURE
    CUSTOM product "MyProduct" edition "Community"
    FINGERPRINT ALGORITHM SHA256 MODE BOTH
    SIGNATURE ALGORITHM ED25519 MODE BOTH
        PRIVATE_KEY "${BUILDSEAL_SIGNING_KEY}" PUBLIC_KEY "${BUILDSEAL_PUBLIC_KEY}"
        KEY_ID "release-2026"
    NATIVE_SIGNATURE
        LINUX TYPE IMA MODE DETACHED
            PRIVATE_KEY "${BUILDSEAL_IMA_PRIVATE_KEY}" CERTIFICATE "${BUILDSEAL_IMA_CERTIFICATE}"
        MACOS TYPE CODESIGN
            IDENTITY "${BUILDSEAL_MACOS_IDENTITY}" HARDENED_RUNTIME ON NOTARIZE OFF
        WINDOWS TYPE AUTHENTICODE
            CERTIFICATE_THUMBPRINT "${BUILDSEAL_WINDOWS_CERTIFICATE_THUMBPRINT}"
            TIMESTAMP_URL "${BUILDSEAL_WINDOWS_TIMESTAMP_URL}"
)
```

Alle drei Blöcke `FINGERPRINT`, `SIGNATURE` und `NATIVE_SIGNATURE` sind optional. Für einen reinen Fingerprint kannst du die beiden Signaturblöcke weglassen. Bei aktiviertem `NATIVE_SIGNATURE` führt ein fehlender Abschnitt für das Zielsystem zum Fehler. Für Signaturen unter Windows ist `TIMESTAMP_URL` optional. Mit `NOTARIZE ON` und einem `KEYCHAIN_PROFILE` veranlasst du auf macOS ausdrücklich eine Übertragung an Apple.

Die Beispiele für [macOS](INTEGRITY.md#macos), [Windows](INTEGRITY.md#windows) und [Linux](INTEGRITY.md#linux-ima) erklären Schlüssel, Aufruf, externe Prüfung und Grenzen der Startkontrolle. Im Beispielprojekt bleiben die Signaturen standardmäßig ausgeschaltet. Die Schalter `-DBUILDSEAL_NATIVE_SIGNATURE=ON`, `-DBUILDSEAL_SIGNATURE_MODE=BOTH` und `-DBUILDSEAL_FINGERPRINT_MODE=BOTH` steuern die drei Blöcke getrennt.

### Einzelne Dateien abfragen

```sh
cmake -DBUILDSEAL_BINARY=build/MyApplication -DBUILDSEAL_FIELD=build -P cmake/ReadBuildSeal.cmake
cmake -DBUILDSEAL_BINARY=build/MyApplication.app/Contents/MacOS/MyApplication -DBUILDSEAL_FIELD=version -P cmake/ReadBuildSeal.cmake
cmake -DBUILDSEAL_BINARY=build/Release/MyApplication.exe -P cmake/ReadBuildSeal.cmake
```

Passe den Pfad an den Generator und die Konfiguration an. Bei Ninja mit einer Konfiguration liegt die EXE in `build/MyApplication.exe`. Ohne `BUILDSEAL_FIELD` erscheint das komplette JSON. Für eine bereits laufende Anwendung unter Linux ist auch `/proc/<PID>/exe` möglich. Die anderen Beispiele lesen die Datei am angegebenen Pfad. Ein zwischenzeitlicher Austausch der Datei kann dazu führen, dass der Prozess noch eine ältere Version nutzt.

## Beispiel mit eigenen Feldern

Kopiere den gesamten Ordner `cmake/` in dein Projekt. Rufe die Funktion in derselben `CMakeLists.txt` wie `add_executable()` auf, nachdem die Target-Eigenschaften feststehen. Es ist keine Änderung am C++-Quellcode nötig.

```cmake
cmake_minimum_required(VERSION 3.20)
project(MyApplication VERSION 1.2.3 LANGUAGES CXX)

add_executable(MyApplication main.cpp)
set_target_properties(MyApplication PROPERTIES CXX_STANDARD 17 CXX_STANDARD_REQUIRED YES)

include(cmake/BuildSeal.cmake)
target_build_seal(MyApplication
    INCLUDE
        VERSION BUILD_NUMBER BUILD_DATE
        GIT_COMMIT GIT_BRANCH GIT_DIRTY
        COMPILER CPP_STANDARD ARCHITECTURE
    CUSTOM
        "product"       "MyProduct"
        "edition"       "Community"
        "apiVersion"    "3"
        "compression"   "true"
)
```

Das Beispielprojekt verwendet genau diese Auswahl. Die JSON-Ausgabe enthält neun Standardfelder und vier eigene Werte. `name`, `config` und `cmakeVersion` fehlen, weil sie in dieser Auswahl nicht vorkommen. Der Schalter `-DBUILDSEAL_DEMO_CUSTOM_FIELDS=OFF` aktiviert im Beispiel den bisherigen Aufruf mit allen zwölf Standardfeldern.

## Linux über den Dateipfad oder die PID abfragen

Im entpackten Projektverzeichnis ausführen.

```sh
cmake -S . -B build -DCMAKE_BUILD_TYPE=Release
cmake --build build
cmake --build build --target MyApplication_show_build_seal

# Nur den selbst definierten Wert compression ausgeben
cmake -DBUILDSEAL_BINARY=build/MyApplication -DBUILDSEAL_FIELD=compression -P cmake/ReadBuildSeal.cmake

# Das vollständige JSON aus dem Binary eines laufenden Prozesses lesen
cmake -DBUILDSEAL_BINARY=/proc/12345/exe -P cmake/ReadBuildSeal.cmake

# Alternativ alle ELF-Notes anzeigen
readelf -n build/MyApplication
```

Ersetze `12345` durch die tatsächliche PID. Nach einem Update kann der Installationspfad bereits auf eine neue Datei verweisen. Über `/proc/<PID>/exe` erhältst du mit den nötigen Zugriffsrechten weiterhin das Binary des Prozesses. Für einzelne Felder gibt das Skript Text ohne Anführungszeichen aus. Für boolesche Werte und Null verwendet es `true`, `false` und `null`.

Das erzeugte Target `<Target>_show_build_seal` liest die vorhandene Datei und erhöht den Zähler auch bei `EVERY_BUILD` nicht. Fehlt die Datei, schlägt die Abfrage fehl. Bei Ninja Multi-Config für Build und Abfrage jeweils `--config Release` mitgeben. Die ausführbare Datei liegt dann üblicherweise in `build/Release/`.

## Felder auswählen

Ohne `INCLUDE` sind alle zwölf Standardfelder ausgewählt. `CUSTOM` allein ergänzt diese Auswahl. Die beiden Schalter schränken die Auswahl anschließend ein. Die folgenden Aufrufe sind Alternativen für dasselbe Target.

```cmake
# Alle Standardfelder
target_build_seal(MyApplication)

# Alle Standardfelder und ein zusätzliches Feld
target_build_seal(MyApplication CUSTOM edition "Community")

# Ausschließlich Version und Build-Nummer
target_build_seal(MyApplication INCLUDE VERSION BUILD_NUMBER)

# Ausschließlich eigene Felder
target_build_seal(MyApplication INCLUDE NONE CUSTOM product "MyProduct" apiVersion 3)
```

| Auswahl über INCLUDE | JSON-Schlüssel | Herkunft und Typ |
| --- | --- | --- |
| `NAME` | `name` | Projektname als Text |
| `VERSION` | `version` | Version aus `project(... VERSION ...)` als Text |
| `BUILD_NUMBER` | `build` | Lokaler Zähler als Ganzzahl |
| `BUILD_DATE` | `buildDate` | UTC-Zeit im ISO-8601-Format. CMake berücksichtigt `SOURCE_DATE_EPOCH`, falls gesetzt. |
| `BUILD_TYPE` | `config` | Aktive Build-Konfiguration, etwa `Release` |
| `GIT_COMMIT` | `commit` | Vollständige Commit-ID |
| `GIT_BRANCH` | `branch` | Lokaler Branch, bei Detached HEAD `null` |
| `GIT_DIRTY` | `dirty` | Boolescher Wert für Änderungen an bereits versionierten Dateien gegenüber HEAD. Neue unversionierte Dateien bleiben unberücksichtigt. |
| `COMPILER` | `compiler` | C++-Compiler und Version als Text |
| `CPP_STANDARD` | `cppStandard` | Wert der Target-Eigenschaft `CXX_STANDARD` beim Funktionsaufruf als Text |
| `ARCHITECTURE` | `architecture` | Zielarchitektur, bei mehreren macOS-Architekturen beispielsweise `x86_64+arm64` |
| `CMAKE_VERSION` | `cmakeVersion` | Verwendete CMake-Version als Text |

`INCLUDE ALL` entspricht dem Standard. `PROJECT_NAME`, `PROJECT_VERSION` und `CONFIG` sind alternative Schreibweisen für `NAME`, `VERSION` und `BUILD_TYPE`. Verwende `ALL` oder `NONE` jeweils allein im `INCLUDE`-Block.

Fehlende optionale Angaben erhalten `null`. Ohne ausgewählte Git-Felder wird Git nicht aufgerufen. Eine Projektversion ist nur erforderlich, wenn `VERSION` ausgewählt ist. Ohne `BUILD_NUMBER` und ohne `EVERY_BUILD` wird kein Zähler angelegt oder erhöht.

## Eigene JSON-Werte

`CUSTOM` erwartet abwechselnd einen nicht leeren Schlüssel und einen Wert. Die Schreibweise in Anführungszeichen gruppiert in CMake ein Argument. Sie legt den JSON-Typ nicht fest.

| CMake-Wert | Ergebnis in JSON |
| --- | --- |
| `"Community"` | `"Community"` |
| `"3"`, `"-1.25"` | `3`, `-1.25` |
| `"true"`, `"false"`, `"null"` | `true`, `false`, `null` |
| `"string:3"`, `"string:true"` | `"3"`, `"true"` |
| `"007"`, `""` | `"007"`, `""` |
| `[=[["gzip","zstd"]]=]` | `["gzip","zstd"]` |
| `[=[{"enabled":true}]=]` | `{"enabled":true}` |

Ein Wert, der mit `{` oder `[` beginnt, wird als JSON verarbeitet. `json:` fordert ausdrücklich einen JSON-Wert an. `string:` erzwingt Text, etwa für Versionsangaben wie `"string:1.20"`. Die Literale `true`, `false` und `null` werden kleingeschrieben. `ON` und `OFF` ergeben Text.

```cmake
target_build_seal(MyApplication
    INCLUDE NAME VERSION BUILD_NUMBER
    CUSTOM
        "apiVersion" "string:1.20"
        "features"   [=[{"compression":true,"debugLogging":false}]=]
        "codecs"     [=[["gzip","zstd"]]=]
        "flags"      [=[{"lto":true,"optimization":"O3"}]=]
)
```

CMake-Variablen wie `"${MY_EDITION}"` werden beim Konfigurieren übergeben. Generatorausdrücke wie `$<CONFIG>` bleiben in eigenen Werten wörtlich erhalten. Für die aktuelle Konfiguration steht `BUILD_TYPE` bereit. Verwende `[=[...]=]`, wenn CMake Anführungszeichen, Semikolons und Backslashes unverändert übernehmen soll.

Die Wörter `INCLUDE`, `CUSTOM`, `EVERY_BUILD`, `FINGERPRINT`, `SIGNATURE`, `IMA` und `NATIVE_SIGNATURE` sind als Schlüsselwörter reserviert. Als Textwert kannst du sie mit `string:` übergeben. Bei aktiver Integritätsfunktion ist `buildSeal` auf allen drei Plattformen reserviert. Unbekannte oder doppelte Standardfelder, fehlende Werte, doppelte eigene Schlüssel und Kollisionen mit ausgewählten Standardfeldern führen beim Konfigurieren zu einer Fehlermeldung. Für ein eigenes Feld unter einem Standardnamen musst du das entsprechende Standardfeld von der Auswahl ausnehmen.

**Alle eingebetteten Angaben sind für jeden mit Lesezugriff auf das Binary sichtbar.** Verwende keine Zugangsdaten oder vertraulichen Inhalte.

## Zählweise

Die folgende Tabelle gilt bei `BUILDSEAL_ENABLE_BUILD_COUNTER=ON`.

```cmake
target_build_seal(MyApplication EVERY_BUILD
    INCLUDE VERSION BUILD_NUMBER
    CUSTOM edition "Community"
)
```

| Ereignis | Standard mit BUILD_NUMBER | Mit EVERY_BUILD |
| --- | --- | --- |
| Erstes Bauen des Targets | 1 | 1 |
| Erneuter Build ohne Änderungen | Unverändert | +1 und erneutes Linken |
| Neue Version oder geänderte eigene Werte | +1 beim nächsten Linken | +1 beim nächsten Build |
| Nur konfigurieren oder auslesen | Unverändert | Unverändert |
| Compilerfehler vor dem Linken | Unverändert | Nummer bereits vergeben |
| Linkerfehler nach Vergabe | Nummer bereits vergeben | Nummer bereits vergeben |

Jedes Target und jede Konfiguration haben im jeweiligen Build-Verzeichnis einen eigenen Zähler. Ein normales `clean` bewahrt ihn. Nach dem Löschen des Build-Verzeichnisses startet er bei 1. Ein Git-Commit allein erzwingt im Standardmodus kein erneutes Linken. Die Angaben beschreiben den Stand beim Erzeugen des Binary.

Mit aktiviertem Zähler und `EVERY_BUILD` erzeugt das Modul vor der Kompilierung `build_number.hpp` mit der C++17-Konstanten `BUILD_NUMBER`. Dieser interne Zähler läuft auch dann weiter, wenn du `BUILD_NUMBER` nicht ins JSON aufnimmst. Binde den Header möglichst nur in einer Quelldatei ein, um unnötige Neukompilierungen zu vermeiden. Im Beispielprojekt kannst du die Option mit `-DBUILDSEAL_COUNT_EVERY_BUILD=ON` einschalten.

## Tests

```sh
ctest --test-dir build -C Release --output-on-failure
```

Die 15 Linux-Basistests konfigurieren isolierte Beispielprojekte, linken Programme und lesen die ELF-Daten ohne Programmstart aus. Sie prüfen die Feldauswahl, die JSON-Typen, Sonderzeichen, die Zählweise, deaktivierte Build-Daten und Fehlerdiagnosen. Mit `-DBUILDSEAL_INTEGRITY_TESTS=ON` aktivierst du die [erweiterten Tests](INTEGRITY.md#tests) einschließlich der Prüfung älterer Signaturen unter Linux. Die PE- und Mach-O-Tests prüfen die Schalter auch an den nativen Versionsfeldern, Änderungen am Binary und fehlende Begleitdateien. Auf macOS kommt eine lokale Ad-hoc-Signatur hinzu. Ist `osslsigncode` verfügbar, prüfen die erweiterten Windows-Tests eine Authenticode-Signatur mit einem kurzlebigen Testzertifikat.

## Referenzen

- [UAPI.8 zur ELF-Note .note.package](https://uapi-group.org/specifications/specs/package_metadata_for_executable_files/)
- [GNU ld und die Option --package-metadata](https://sourceware.org/binutils/docs/ld/Options.html)
- [CMake-Build-Ereignisse einschließlich PRE_LINK](https://cmake.org/cmake/help/latest/command/add_custom_command.html#build-events)
- [Linux-Handbuch zu /proc/pid/exe](https://man7.org/linux/man-pages/man5/proc_pid_exe.5.html)
