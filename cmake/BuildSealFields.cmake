include_guard(GLOBAL)

# Die Textform bleibt auch auf CMake 3.20 und bei UTF-8 identisch.
function(_buildseal_quote out text)
    string(ASCII 1 first)
    string(ASCII 31 last)
    if("${text}" MATCHES "[${first}-${last}]")
        message(FATAL_ERROR "Build-Metadaten dürfen keine Steuerzeichen enthalten.")
    endif()
    string(REPLACE "\\" "\\\\" text "${text}")
    string(REPLACE "\"" "\\\"" text "${text}")
    set("${out}" "\"${text}\"" PARENT_SCOPE)
endfunction()

# CMake übergibt alle Argumente als Text, auch "3" und "true".
function(_buildseal_custom_value out key value)
    if("${value}" MATCHES "^string:")
        string(SUBSTRING "${value}" 7 -1 value)
        _buildseal_quote(json "${value}")
    elseif("${value}" MATCHES "^json:" OR "${value}" MATCHES "^[ \t\r\n]*[\\[{]")
        string(REGEX REPLACE "^json:" "" json "${value}")
        # Die Hülle prüft zusätzlich, dass genau ein Wert übergeben wurde.
        string(JSON count ERROR_VARIABLE error LENGTH "[${json}]")
        if(error OR NOT "${count}" STREQUAL "1")
            message(FATAL_ERROR "CUSTOM '${key}' erwartet einen JSON-Wert. Für reinen Text string: voranstellen.")
        endif()
        string(REGEX REPLACE "[\r\n\t]" " " json "${json}")
    elseif("${value}" MATCHES "^(true|false|null)$" OR
           "${value}" MATCHES "^-?(0|[1-9][0-9]*)(\\.[0-9]+)?([eE][+-]?[0-9]+)?$")
        set(json "${value}")
    else()
        _buildseal_quote(json "${value}")
    endif()
    set("${out}" "${json}" PARENT_SCOPE)
endfunction()

# Rückgabe sind die unveränderten JSON-Schlüssel des bisherigen Formats.
function(_buildseal_select_fields out)
    set(mapping
        NAME            name
        VERSION         version
        BUILD_NUMBER    build
        GIT_COMMIT      commit
        GIT_BRANCH      branch
        GIT_DIRTY       dirty
        BUILD_TYPE      config
        BUILD_DATE      buildDate
        COMPILER        compiler
        CPP_STANDARD    cppStandard
        ARCHITECTURE    architecture
        CMAKE_VERSION   cmakeVersion)
    set(known "")
    while(mapping)
        list(POP_FRONT mapping symbol key)
        list(APPEND known "${symbol}")
        set("field_${symbol}" "${key}")
    endwhile()

    set(requested "${ARGN}")
    if("${requested}" STREQUAL "" OR "${requested}" STREQUAL "ALL")
        set(requested "${known}")
    elseif("${requested}" STREQUAL "NONE")
        set(requested "")
    endif()

    set(selected "")
    foreach(symbol IN LISTS requested)
        if(symbol STREQUAL "CONFIG")
            set(symbol BUILD_TYPE)
        elseif(symbol STREQUAL "PROJECT_NAME")
            set(symbol NAME)
        elseif(symbol STREQUAL "PROJECT_VERSION")
            set(symbol VERSION)
        endif()
        if(NOT symbol IN_LIST known)
            message(FATAL_ERROR "Unbekanntes INCLUDE-Feld '${symbol}'. Erlaubt sind ${known} oder ALL bzw. NONE allein.")
        endif()
        set(key "${field_${symbol}}")
        if(key IN_LIST selected)
            message(FATAL_ERROR "Doppeltes INCLUDE-Feld '${symbol}' für den JSON-Schlüssel '${key}'.")
        endif()
        list(APPEND selected "${key}")
    endforeach()
    set("${out}" "${selected}" PARENT_SCOPE)
endfunction()
