include_guard(GLOBAL)

# Called by target_build_info and its legacy alias.
function(_elf_enable_integrity target root output)
    if(NOT ebi_FINGERPRINT_ALGORITHM STREQUAL "SHA256")
        message(FATAL_ERROR "FINGERPRINT unterstützt ALGORITHM SHA256.")
    endif()
    if(NOT ebi_SIGNATURE_ALGORITHM STREQUAL "ED25519")
        message(FATAL_ERROR "SIGNATURE unterstützt ALGORITHM ED25519.")
    endif()
    if(NOT ebi_IMA_ALGORITHM STREQUAL "RSA_SHA256")
        message(FATAL_ERROR "IMA unterstützt ALGORITHM RSA_SHA256.")
    endif()
    set(modes "")
    foreach(block IN LISTS integrity_blocks)
        set(mode "${ebi_${block}_MODE}")
        if(block STREQUAL "IMA")
            if(NOT mode MATCHES "^(DETACHED|XATTR|BOTH)$")
                message(FATAL_ERROR "Ungültiger MODE für IMA. Erlaubt sind DETACHED, XATTR und BOTH.")
            endif()
        elseif(NOT mode MATCHES "^(EMBEDDED|DETACHED|BOTH)$")
            message(FATAL_ERROR "Ungültiger MODE für ${block}. Erlaubt sind EMBEDDED, DETACHED und BOTH.")
        endif()
        string(TOLOWER "${block}" lower)
        list(APPEND modes "--${lower}=${mode}")
    endforeach()

    set(program "${CMAKE_CURRENT_FUNCTION_LIST_DIR}/elf_integrity.py")
    set(deps "${CMAKE_CURRENT_FUNCTION_LIST_FILE}" "${program}" "${modules}/native_sign.py"
        "${modules}/binary_formats.py" "${modules}/NativeSignature.cmake" ${native_files})
    set(sign_args "")
    set(public_args "")
    set(ima_args "")
    set(id_arg "")
    # Only pass paths. Private keys are read exclusively by the seal step.
    foreach(which IN ITEMS SIGNATURE_PRIVATE_KEY SIGNATURE_PUBLIC_KEY IMA_PRIVATE_KEY IMA_CERTIFICATE)
        set(path "${ebi_${which}}")
        if("${path}" STREQUAL "")
            continue()
        endif()
        if(path MATCHES "[;\r\n]" OR path MATCHES "\\$<" OR path MATCHES "-----BEGIN ")
            message(FATAL_ERROR "${which} erwartet einen Dateipfad. Keine PEM-Daten oder Generatorausdrücke angeben.")
        endif()
        get_filename_component(path "${path}" ABSOLUTE BASE_DIR "${CMAKE_CURRENT_SOURCE_DIR}")
        if(NOT EXISTS "${path}" OR IS_DIRECTORY "${path}")
            message(FATAL_ERROR "Die Datei für ${which} fehlt.")
        endif()
        list(APPEND deps "${path}")
        if(which STREQUAL "SIGNATURE_PRIVATE_KEY")
            list(APPEND sign_args "--private-key=${path}")
        elseif(which STREQUAL "SIGNATURE_PUBLIC_KEY")
            list(APPEND public_args "--public-key=${path}")
        elseif(which STREQUAL "IMA_PRIVATE_KEY")
            list(APPEND sign_args "--ima-private-key=${path}")
        else()
            list(APPEND ima_args "--ima-certificate=${path}")
        endif()
    endforeach()
    if("IMA" IN_LIST integrity_blocks AND
            ("${ebi_IMA_PRIVATE_KEY}" STREQUAL "" OR "${ebi_IMA_CERTIFICATE}" STREQUAL ""))
        message(FATAL_ERROR "IMA benötigt PRIVATE_KEY und CERTIFICATE.")
    endif()
    if("SIGNATURE" IN_LIST integrity_blocks)
        if("${ebi_SIGNATURE_PRIVATE_KEY}" STREQUAL "")
            message(FATAL_ERROR "SIGNATURE benötigt PRIVATE_KEY mit dem Pfad zu einem Ed25519-PEM-Schlüssel.")
        endif()
        if(NOT "${ebi_SIGNATURE_KEY_ID}" STREQUAL "")
            if(ebi_SIGNATURE_KEY_ID MATCHES "[;\r\n]" OR ebi_SIGNATURE_KEY_ID MATCHES "\\$<")
                message(FATAL_ERROR "KEY_ID darf keine Zeilenumbrüche, Semikolons oder Generatorausdrücke enthalten.")
            endif()
            _elf_quote(validated_key_id "${ebi_SIGNATURE_KEY_ID}")
            set(id_arg "--key-id=${ebi_SIGNATURE_KEY_ID}")
        endif()
    endif()

    # Only the host needs Python. The target itself acquires no runtime dependency.
    find_package(Python3 3.9 REQUIRED COMPONENTS Interpreter)
    set(tool "${Python3_EXECUTABLE}" -I "${program}")
    execute_process(COMMAND ${tool} layout ${modes} ${id_arg} ${ima_args} ${native_verify}
        RESULT_VARIABLE rc OUTPUT_VARIABLE schema OUTPUT_STRIP_TRAILING_WHITESPACE
        ERROR_VARIABLE err)
    if(NOT "${rc}" STREQUAL "0")
        message(FATAL_ERROR "Integritätsformat konnte nicht vorbereitet werden. ${err}")
    endif()
    set("${output}" "${schema}" PARENT_SCOPE)

    # Trigger a relink on changes to modes, helper, key files and key paths.
    # Store only a hash of the arguments in this additional dependency.
    string(SHA256 config_id "${tool}|${modes}|${id_arg}|${sign_args}|${public_args}|${ima_args}|${native_verify}|${native_sign}")
    set(config "${root}/integrity-config.txt")
    file(CONFIGURE OUTPUT "${config}" CONTENT "@config_id@" @ONLY)
    set_property(TARGET "${target}" APPEND PROPERTY LINK_DEPENDS "${config}" ${deps})
    add_custom_command(TARGET "${target}" POST_BUILD
        COMMAND ${tool} seal "--binary=$<TARGET_FILE:${target}>" ${modes} ${id_arg} ${sign_args} ${public_args} ${ima_args}
            ${native_verify} ${native_sign}
        COMMENT "Integritätsdaten für ${target} erzeugen"
        VERBATIM)

    # Do not create an implicit dependency on the target to be inspected.
    # In particular, verifying a tampered binary must NEVER sign it again.
    set(binary "$<TARGET_FILE_DIR:${target}>/$<TARGET_FILE_NAME:${target}>")
    add_custom_target("${target}_show_integrity"
        COMMAND ${tool} inspect "--binary=${binary}" ${public_args} ${ima_args} ${native_verify}
        VERBATIM)
    add_custom_target("${target}_verify"
        COMMAND ${tool} verify "--binary=${binary}" ${modes} ${public_args} ${ima_args} ${native_verify}
        VERBATIM)
    if(native_kind)
        add_custom_target("${target}_verify_native"
            COMMAND ${tool} verify "--binary=${binary}" ${native_verify}
            VERBATIM)
    elseif("IMA" IN_LIST integrity_blocks)
        add_custom_target("${target}_verify_native"
            COMMAND ${tool} verify "--binary=${binary}" "--ima=${ebi_IMA_MODE}" ${ima_args}
            VERBATIM)
    endif()
    foreach(block IN LISTS integrity_blocks)
        string(TOLOWER "${block}" lower)
        set(required_key "")
        set(ext ".sha256")
        if(block STREQUAL "SIGNATURE")
            set(required_key ${public_args})
            set(ext ".sig")
        elseif(block STREQUAL "IMA")
            set(required_key ${ima_args})
            set(ext ".ima")
        endif()
        add_custom_target("${target}_verify_${lower}"
            COMMAND ${tool} verify "--binary=${binary}" "--${lower}=${ebi_${block}_MODE}" ${required_key}
            VERBATIM)
        if(ebi_${block}_MODE MATCHES "^(DETACHED|BOTH)$")
            set_property(TARGET "${target}" APPEND PROPERTY ADDITIONAL_CLEAN_FILES "${sidecar_base}${ext}")
        endif()
    endforeach()
endfunction()
