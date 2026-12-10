cmake_minimum_required(VERSION 3.20)
project(MyApplication VERSION 1.2.3 LANGUAGES CXX)

option(COUNT_EVERY_BUILD "Bei jedem Build des Targets zählen" OFF)
option(DEMO_CUSTOM_FIELDS "Die Feldauswahl mit vier eigenen Werten zeigen" ON)
set(FINGERPRINT_MODE "OFF" CACHE STRING "SHA-256 für das Beispiel")
set(SIGNATURE_MODE "OFF" CACHE STRING "Ed25519 für das Beispiel")
set_property(CACHE FINGERPRINT_MODE SIGNATURE_MODE PROPERTY STRINGS OFF EMBEDDED DETACHED BOTH)
set(IMA_MODE "OFF" CACHE STRING "Linux IMA-Signatur für das Beispiel")
set_property(CACHE IMA_MODE PROPERTY STRINGS OFF DETACHED XATTR BOTH)
set(IMA_PRIVATE_KEY "" CACHE FILEPATH "Privater RSA-Schlüssel für IMA (PEM)")
set(IMA_CERTIFICATE "" CACHE FILEPATH "Vertrauenswürdiges IMA-Zertifikat (X.509 DER oder PEM)")
set(SIGNING_KEY "" CACHE FILEPATH "Pfad zum privaten PEM-Schlüssel")
set(PUBLIC_KEY "" CACHE FILEPATH "Pfad zum vertrauenswürdigen öffentlichen PEM-Schlüssel")
set(KEY_ID "release-key-2026" CACHE STRING "Kennung für den Signaturschlüssel")
option(NATIVE_SIGNATURE "Plattformsignatur für das Zielsystem" OFF)
option(BUILD_APP_BUNDLE "Auf macOS ein .app-Bundle erzeugen" OFF)
set(MACOS_IDENTITY "" CACHE STRING "Vollständige Code-Signing-Identität oder - für Ad-hoc")
option(MACOS_HARDENED_RUNTIME "Hardened Runtime aktivieren" ON)
option(MACOS_NOTARIZE "Über Apple notarytool beglaubigen" OFF)
set(MACOS_KEYCHAIN_PROFILE "" CACHE STRING "Name des vorhandenen notarytool-Keychain-Profils")
set(MACOS_ENTITLEMENTS "" CACHE FILEPATH "Optionales Entitlements-Plist")
set(WINDOWS_CERTIFICATE_THUMBPRINT "" CACHE STRING "SHA-1-Kennung des Code-Signing-Zertifikats")
set(WINDOWS_TIMESTAMP_URL "" CACHE STRING "RFC-3161-Zeitstempeldienst")
set(WINDOWS_CERTIFICATE "" CACHE FILEPATH "Nur osslsigncode: Blattzertifikat mit optionaler Kette (PEM)")
set(WINDOWS_PRIVATE_KEY "" CACHE FILEPATH "Nur osslsigncode: privater PEM-Schlüssel")
set(WINDOWS_CA_FILE "" CACHE FILEPATH "Nur osslsigncode: vertrauenswürdige CA-Datei")
add_executable(MyApplication main.cpp)
set_target_properties(MyApplication PROPERTIES CXX_STANDARD 17 CXX_STANDARD_REQUIRED YES)
if(APPLE AND BUILD_APP_BUNDLE)
    set_target_properties(MyApplication PROPERTIES MACOSX_BUNDLE YES
        MACOSX_BUNDLE_GUI_IDENTIFIER "org.example.MyApplication"
        MACOSX_BUNDLE_BUNDLE_NAME "MyApplication")
endif()

include(cmake/BuildInfo.cmake)
set(mode "")
if(COUNT_EVERY_BUILD)
    set(mode EVERY_BUILD)
endif()
if(NOT FINGERPRINT_MODE STREQUAL "OFF")
    list(APPEND mode FINGERPRINT ALGORITHM SHA256 MODE "${FINGERPRINT_MODE}")
endif()
if(NOT SIGNATURE_MODE STREQUAL "OFF")
    if(NOT SIGNING_KEY)
        set(SIGNING_KEY "$ENV{SIGNING_KEY}")
    endif()
    if(NOT SIGNING_KEY)
        message(FATAL_ERROR "Für das signierte Beispiel bitte -DSIGNING_KEY=/pfad/zum/privaten.pem setzen.")
    endif()
    list(APPEND mode SIGNATURE ALGORITHM ED25519 MODE "${SIGNATURE_MODE}"
        PRIVATE_KEY "${SIGNING_KEY}" KEY_ID "${KEY_ID}")
    if(PUBLIC_KEY)
        list(APPEND mode PUBLIC_KEY "${PUBLIC_KEY}")
    endif()
endif()

if(NATIVE_SIGNATURE AND CMAKE_SYSTEM_NAME STREQUAL "Linux" AND IMA_MODE STREQUAL "OFF")
    set(IMA_MODE DETACHED)
endif()
if(NOT IMA_MODE STREQUAL "OFF")
    if(NOT IMA_PRIVATE_KEY OR NOT IMA_CERTIFICATE)
        message(FATAL_ERROR "Für IMA bitte IMA_PRIVATE_KEY und IMA_CERTIFICATE angeben.")
    endif()
    list(APPEND mode NATIVE_SIGNATURE LINUX TYPE IMA MODE "${IMA_MODE}" PRIVATE_KEY "${IMA_PRIVATE_KEY}"
        CERTIFICATE "${IMA_CERTIFICATE}")
elseif(NATIVE_SIGNATURE AND APPLE)
    list(APPEND mode NATIVE_SIGNATURE MACOS TYPE CODESIGN IDENTITY "${MACOS_IDENTITY}"
        HARDENED_RUNTIME "${MACOS_HARDENED_RUNTIME}" NOTARIZE "${MACOS_NOTARIZE}")
    if(MACOS_KEYCHAIN_PROFILE)
        list(APPEND mode KEYCHAIN_PROFILE "${MACOS_KEYCHAIN_PROFILE}")
    endif()
    if(MACOS_ENTITLEMENTS)
        list(APPEND mode ENTITLEMENTS "${MACOS_ENTITLEMENTS}")
    endif()
elseif(NATIVE_SIGNATURE AND WIN32)
    list(APPEND mode NATIVE_SIGNATURE WINDOWS TYPE AUTHENTICODE
        CERTIFICATE_THUMBPRINT "${WINDOWS_CERTIFICATE_THUMBPRINT}")
    foreach(key IN ITEMS TIMESTAMP_URL CERTIFICATE PRIVATE_KEY CA_FILE)
        if(WINDOWS_${key})
            list(APPEND mode ${key} "${WINDOWS_${key}}")
        endif()
    endforeach()
elseif(MACOS_NOTARIZE)
    message(FATAL_ERROR "MACOS_NOTARIZE setzt macOS und NATIVE_SIGNATURE=ON voraus.")
endif()

if(DEMO_CUSTOM_FIELDS)
    target_build_info(MyApplication ${mode}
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
    target_build_info(MyApplication ${mode})
endif()

include(CTest)
option(ELF_INTEGRITY_TESTS "Zusätzliche Tests mit temporären Ed25519- und IMA-Schlüsseln" OFF)
option(BUILDINFO_INTEGRITY_TESTS "Integritätstests mit temporären Schlüsseln" OFF)
if(BUILD_TESTING AND CMAKE_SYSTEM_NAME STREQUAL "Linux")
    foreach(scenario IN ITEMS example defaults extra only_custom reconfigure every_build controls plain
            unknown duplicate collision odd_pair invalid_json empty_include repeated_field)
        add_test(NAME "elf.${scenario}" COMMAND "${CMAKE_COMMAND}"
            "-DCASE=${scenario}" "-DGENERATOR=${CMAKE_GENERATOR}"
            "-DCXX=${CMAKE_CXX_COMPILER}" "-DMAKE_TOOL=${CMAKE_MAKE_PROGRAM}"
            -P "${CMAKE_CURRENT_SOURCE_DIR}/tests/check.cmake")
    endforeach()
    if(ELF_INTEGRITY_TESTS OR BUILDINFO_INTEGRITY_TESTS)
        find_package(Python3 3.9 REQUIRED COMPONENTS Interpreter)
        set(scenarios tamper keys pid errors switch controls ima ima_keys ima_xattr)
        find_program(IMA_EVMCTL evmctl)
        if(IMA_EVMCTL)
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
            add_test(NAME "integrity.${scenario}" COMMAND "${Python3_EXECUTABLE}" -I
                "${CMAKE_CURRENT_SOURCE_DIR}/tests/integrity.py" "--case=${scenario}"
                "--cmake=${CMAKE_COMMAND}" "--generator=${CMAKE_GENERATOR}"
                "--cxx=${CMAKE_CXX_COMPILER}" "--make=${CMAKE_MAKE_PROGRAM}"
                "--evmctl=${IMA_EVMCTL}")
        endforeach()
    endif()
elseif(BUILD_TESTING AND (WIN32 OR APPLE))
    find_package(Python3 3.9 REQUIRED COMPONENTS Interpreter)
    set(test_driver "${Python3_EXECUTABLE}" -I "${CMAKE_CURRENT_SOURCE_DIR}/tests/portable.py"
        "--cmake=${CMAKE_COMMAND}" "--generator=${CMAKE_GENERATOR}" "--system=${CMAKE_SYSTEM_NAME}"
        "--platform=${CMAKE_GENERATOR_PLATFORM}" "--toolset=${CMAKE_GENERATOR_TOOLSET}"
        "--make=${CMAKE_MAKE_PROGRAM}" "--toolchain=${CMAKE_TOOLCHAIN_FILE}" "--cxx=${CMAKE_CXX_COMPILER}")
    if(BUILDINFO_INTEGRITY_TESTS OR ELF_INTEGRITY_TESTS)
        list(APPEND test_driver --crypto)
    endif()
    add_test(NAME buildinfo.executable COMMAND ${test_driver})
    if(APPLE)
        add_test(NAME buildinfo.bundle COMMAND ${test_driver} --bundle)
        if(CMAKE_HOST_SYSTEM_NAME STREQUAL "Darwin")
            add_test(NAME buildinfo.codesign COMMAND ${test_driver} --bundle --native)
        endif()
    elseif(WIN32 AND BUILDINFO_INTEGRITY_TESTS)
        find_program(BUILDINFO_OSSLSIGNCODE osslsigncode NO_CMAKE_FIND_ROOT_PATH)
        if(BUILDINFO_OSSLSIGNCODE)
            add_test(NAME buildinfo.authenticode COMMAND ${test_driver} --native)
        endif()
    endif()
endif()
