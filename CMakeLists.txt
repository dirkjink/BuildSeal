cmake_minimum_required(VERSION 3.20)
project(BuildSeal VERSION 1.2.3 DESCRIPTION "Cross-platform build metadata, fingerprints and signatures" LANGUAGES CXX)

include(cmake/BuildSeal.cmake)

_buildseal_setting(BUILDSEAL_COUNT_EVERY_BUILD BOOL OFF "Bei jedem Build des Targets zählen" COUNT_EVERY_BUILD)
_buildseal_setting(BUILDSEAL_DEMO_CUSTOM_FIELDS BOOL ON "Die Feldauswahl mit vier eigenen Werten zeigen" DEMO_CUSTOM_FIELDS)
_buildseal_setting(BUILDSEAL_FINGERPRINT_MODE STRING "OFF" "SHA-256 für das Beispiel" FINGERPRINT_MODE)
_buildseal_setting(BUILDSEAL_SIGNATURE_MODE STRING "OFF" "Ed25519 für das Beispiel" SIGNATURE_MODE)
foreach(setting IN ITEMS BUILDSEAL_FINGERPRINT_MODE BUILDSEAL_SIGNATURE_MODE)
    if(DEFINED CACHE{${setting}})
        set_property(CACHE ${setting} PROPERTY STRINGS OFF EMBEDDED DETACHED BOTH)
    endif()
endforeach()
_buildseal_setting(BUILDSEAL_IMA_MODE STRING "OFF" "Linux IMA-Signatur für das Beispiel" IMA_MODE)
if(DEFINED CACHE{BUILDSEAL_IMA_MODE})
    set_property(CACHE BUILDSEAL_IMA_MODE PROPERTY STRINGS OFF DETACHED XATTR BOTH)
endif()
_buildseal_setting(BUILDSEAL_IMA_PRIVATE_KEY FILEPATH "" "Privater RSA-Schlüssel für IMA (PEM)" IMA_PRIVATE_KEY)
_buildseal_setting(BUILDSEAL_IMA_CERTIFICATE FILEPATH "" "Vertrauenswürdiges IMA-Zertifikat (X.509 DER oder PEM)" IMA_CERTIFICATE)
_buildseal_setting(BUILDSEAL_SIGNING_KEY FILEPATH "" "Pfad zum privaten PEM-Schlüssel" SIGNING_KEY)
_buildseal_setting(BUILDSEAL_PUBLIC_KEY FILEPATH "" "Pfad zum vertrauenswürdigen öffentlichen PEM-Schlüssel" PUBLIC_KEY)
_buildseal_setting(BUILDSEAL_KEY_ID STRING "release-key-2026" "Kennung für den Signaturschlüssel" KEY_ID)
_buildseal_setting(BUILDSEAL_NATIVE_SIGNATURE BOOL OFF "Plattformsignatur für das Zielsystem" NATIVE_SIGNATURE)
_buildseal_setting(BUILDSEAL_BUILD_APP_BUNDLE BOOL OFF "Auf macOS ein .app-Bundle erzeugen" BUILD_APP_BUNDLE)
_buildseal_setting(BUILDSEAL_MACOS_IDENTITY STRING "" "Vollständige Code-Signing-Identität oder - für Ad-hoc" MACOS_IDENTITY)
_buildseal_setting(BUILDSEAL_MACOS_HARDENED_RUNTIME BOOL ON "Hardened Runtime aktivieren" MACOS_HARDENED_RUNTIME)
_buildseal_setting(BUILDSEAL_MACOS_NOTARIZE BOOL OFF "Über Apple notarytool beglaubigen" MACOS_NOTARIZE)
_buildseal_setting(BUILDSEAL_MACOS_KEYCHAIN_PROFILE STRING "" "Name des vorhandenen notarytool-Keychain-Profils" MACOS_KEYCHAIN_PROFILE)
_buildseal_setting(BUILDSEAL_MACOS_ENTITLEMENTS FILEPATH "" "Optionales Entitlements-Plist" MACOS_ENTITLEMENTS)
_buildseal_setting(BUILDSEAL_WINDOWS_CERTIFICATE_THUMBPRINT STRING "" "SHA-1-Kennung des Code-Signing-Zertifikats" WINDOWS_CERTIFICATE_THUMBPRINT)
_buildseal_setting(BUILDSEAL_WINDOWS_TIMESTAMP_URL STRING "" "RFC-3161-Zeitstempeldienst" WINDOWS_TIMESTAMP_URL)
_buildseal_setting(BUILDSEAL_WINDOWS_CERTIFICATE FILEPATH "" "Nur osslsigncode: Blattzertifikat mit optionaler Kette (PEM)" WINDOWS_CERTIFICATE)
_buildseal_setting(BUILDSEAL_WINDOWS_PRIVATE_KEY FILEPATH "" "Nur osslsigncode: privater PEM-Schlüssel" WINDOWS_PRIVATE_KEY)
_buildseal_setting(BUILDSEAL_WINDOWS_CA_FILE FILEPATH "" "Nur osslsigncode: vertrauenswürdige CA-Datei" WINDOWS_CA_FILE)
add_executable(MyApplication main.cpp)
set_target_properties(MyApplication PROPERTIES CXX_STANDARD 17 CXX_STANDARD_REQUIRED YES)
if(APPLE AND BUILDSEAL_BUILD_APP_BUNDLE)
    set_target_properties(MyApplication PROPERTIES MACOSX_BUNDLE YES
        MACOSX_BUNDLE_GUI_IDENTIFIER "org.example.MyApplication"
        MACOSX_BUNDLE_BUNDLE_NAME "MyApplication")
endif()

set(mode "")
if(BUILDSEAL_COUNT_EVERY_BUILD)
    set(mode EVERY_BUILD)
endif()
if(NOT BUILDSEAL_FINGERPRINT_MODE STREQUAL "OFF")
    list(APPEND mode FINGERPRINT ALGORITHM SHA256 MODE "${BUILDSEAL_FINGERPRINT_MODE}")
endif()
if(NOT BUILDSEAL_SIGNATURE_MODE STREQUAL "OFF")
    if(NOT BUILDSEAL_SIGNING_KEY)
        set(BUILDSEAL_SIGNING_KEY "$ENV{BUILDSEAL_SIGNING_KEY}")
        if(NOT BUILDSEAL_SIGNING_KEY)
            set(BUILDSEAL_SIGNING_KEY "$ENV{SIGNING_KEY}")
        endif()
    endif()
    if(NOT BUILDSEAL_SIGNING_KEY)
        message(FATAL_ERROR "Für das signierte Beispiel bitte -DBUILDSEAL_SIGNING_KEY=/pfad/zum/privaten.pem setzen.")
    endif()
    list(APPEND mode SIGNATURE ALGORITHM ED25519 MODE "${BUILDSEAL_SIGNATURE_MODE}"
        PRIVATE_KEY "${BUILDSEAL_SIGNING_KEY}" KEY_ID "${BUILDSEAL_KEY_ID}")
    if(BUILDSEAL_PUBLIC_KEY)
        list(APPEND mode PUBLIC_KEY "${BUILDSEAL_PUBLIC_KEY}")
    endif()
endif()

if(BUILDSEAL_NATIVE_SIGNATURE AND CMAKE_SYSTEM_NAME STREQUAL "Linux" AND BUILDSEAL_IMA_MODE STREQUAL "OFF")
    set(BUILDSEAL_IMA_MODE DETACHED)
endif()
if(NOT BUILDSEAL_IMA_MODE STREQUAL "OFF")
    if(NOT BUILDSEAL_IMA_PRIVATE_KEY OR NOT BUILDSEAL_IMA_CERTIFICATE)
        message(FATAL_ERROR "Für IMA bitte BUILDSEAL_IMA_PRIVATE_KEY und BUILDSEAL_IMA_CERTIFICATE angeben.")
    endif()
    list(APPEND mode NATIVE_SIGNATURE LINUX TYPE IMA MODE "${BUILDSEAL_IMA_MODE}" PRIVATE_KEY "${BUILDSEAL_IMA_PRIVATE_KEY}"
        CERTIFICATE "${BUILDSEAL_IMA_CERTIFICATE}")
elseif(BUILDSEAL_NATIVE_SIGNATURE AND APPLE)
    list(APPEND mode NATIVE_SIGNATURE MACOS TYPE CODESIGN IDENTITY "${BUILDSEAL_MACOS_IDENTITY}"
        HARDENED_RUNTIME "${BUILDSEAL_MACOS_HARDENED_RUNTIME}" NOTARIZE "${BUILDSEAL_MACOS_NOTARIZE}")
    if(BUILDSEAL_MACOS_KEYCHAIN_PROFILE)
        list(APPEND mode KEYCHAIN_PROFILE "${BUILDSEAL_MACOS_KEYCHAIN_PROFILE}")
    endif()
    if(BUILDSEAL_MACOS_ENTITLEMENTS)
        list(APPEND mode ENTITLEMENTS "${BUILDSEAL_MACOS_ENTITLEMENTS}")
    endif()
elseif(BUILDSEAL_NATIVE_SIGNATURE AND WIN32)
    list(APPEND mode NATIVE_SIGNATURE WINDOWS TYPE AUTHENTICODE
        CERTIFICATE_THUMBPRINT "${BUILDSEAL_WINDOWS_CERTIFICATE_THUMBPRINT}")
    foreach(key IN ITEMS TIMESTAMP_URL CERTIFICATE PRIVATE_KEY CA_FILE)
        if(BUILDSEAL_WINDOWS_${key})
            list(APPEND mode ${key} "${BUILDSEAL_WINDOWS_${key}}")
        endif()
    endforeach()
elseif(BUILDSEAL_MACOS_NOTARIZE)
    message(FATAL_ERROR "BUILDSEAL_MACOS_NOTARIZE setzt macOS und BUILDSEAL_NATIVE_SIGNATURE=ON voraus.")
endif()

if(BUILDSEAL_DEMO_CUSTOM_FIELDS)
    target_build_seal(MyApplication ${mode}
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
else()
    target_build_seal(MyApplication ${mode})
endif()

include(CTest)
_buildseal_setting(BUILDSEAL_INTEGRITY_TESTS BOOL OFF "Integritätstests mit temporären Schlüsseln" BUILDINFO_INTEGRITY_TESTS ELF_INTEGRITY_TESTS)
if(BUILD_TESTING AND CMAKE_SYSTEM_NAME STREQUAL "Linux")
    foreach(scenario IN ITEMS example defaults extra only_custom reconfigure every_build controls plain
            unknown duplicate collision odd_pair invalid_json empty_include repeated_field)
        add_test(NAME "buildseal.${scenario}" COMMAND "${CMAKE_COMMAND}"
            "-DCASE=${scenario}" "-DGENERATOR=${CMAKE_GENERATOR}"
            "-DCXX=${CMAKE_CXX_COMPILER}" "-DMAKE_TOOL=${CMAKE_MAKE_PROGRAM}"
            -P "${CMAKE_CURRENT_SOURCE_DIR}/tests/check.cmake")
    endforeach()
    if(BUILDSEAL_INTEGRITY_TESTS)
        find_package(Python3 3.9 REQUIRED COMPONENTS Interpreter)
        set(scenarios compatibility tamper keys pid errors switch controls ima ima_keys ima_xattr)
        find_program(BUILDSEAL_EVMCTL evmctl)
        if(BUILDSEAL_EVMCTL)
            list(APPEND scenarios ima_evmctl)
        endif()
        foreach(fp IN ITEMS OFF EMBEDDED DETACHED BOTH)
            foreach(sig IN ITEMS OFF EMBEDDED DETACHED BOTH)
                if(fp OR sig)
                    list(APPEND scenarios "modes_${fp}_${sig}")
                endif()
            endforeach()
        endforeach()
        foreach(scenario IN LISTS scenarios)
            add_test(NAME "buildseal.integrity.${scenario}" COMMAND "${Python3_EXECUTABLE}" -I
                "${CMAKE_CURRENT_SOURCE_DIR}/tests/integrity.py" "--case=${scenario}"
                "--cmake=${CMAKE_COMMAND}" "--generator=${CMAKE_GENERATOR}"
                "--cxx=${CMAKE_CXX_COMPILER}" "--make=${CMAKE_MAKE_PROGRAM}"
                "--evmctl=${BUILDSEAL_EVMCTL}")
        endforeach()
    endif()
elseif(BUILD_TESTING AND (WIN32 OR APPLE))
    find_package(Python3 3.9 REQUIRED COMPONENTS Interpreter)
    set(test_driver "${Python3_EXECUTABLE}" -I "${CMAKE_CURRENT_SOURCE_DIR}/tests/portable.py"
        "--cmake=${CMAKE_COMMAND}" "--generator=${CMAKE_GENERATOR}" "--system=${CMAKE_SYSTEM_NAME}"
        "--platform=${CMAKE_GENERATOR_PLATFORM}" "--toolset=${CMAKE_GENERATOR_TOOLSET}"
        "--make=${CMAKE_MAKE_PROGRAM}" "--toolchain=${CMAKE_TOOLCHAIN_FILE}" "--cxx=${CMAKE_CXX_COMPILER}")
    if(BUILDSEAL_INTEGRITY_TESTS)
        list(APPEND test_driver --crypto)
    endif()
    add_test(NAME buildseal.executable COMMAND ${test_driver})
    if(APPLE)
        add_test(NAME buildseal.bundle COMMAND ${test_driver} --bundle)
        if(CMAKE_HOST_SYSTEM_NAME STREQUAL "Darwin")
            add_test(NAME buildseal.codesign COMMAND ${test_driver} --bundle --native)
        endif()
    elseif(WIN32 AND BUILDSEAL_INTEGRITY_TESTS)
        find_program(BUILDSEAL_OSSLSIGNCODE osslsigncode NO_CMAKE_FIND_ROOT_PATH)
        if(BUILDSEAL_OSSLSIGNCODE)
            add_test(NAME buildseal.authenticode COMMAND ${test_driver} --native)
        endif()
    endif()
endif()
