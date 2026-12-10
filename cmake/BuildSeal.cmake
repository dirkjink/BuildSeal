include_guard(GLOBAL)
include(CheckLinkerFlag)
include("${CMAKE_CURRENT_LIST_DIR}/BuildSealFields.cmake")

# Prefer an explicitly configured BuildSeal name. For old projects use the
# original cache entry directly, so repeated -DOLD=... builds still work.
function(_buildseal_setting key type initial help)
    if(DEFINED ${key})
        set(initial "${${key}}")
    else()
        foreach(alias IN LISTS ARGN)
            if(DEFINED ${alias})
                set("${key}" "${${alias}}" PARENT_SCOPE)
                return()
            endif()
        endforeach()
    endif()
    set("${key}" "${initial}" CACHE ${type} "${help}")
endfunction()

_buildseal_setting(BUILDSEAL_ENABLE_BUILD_INFO BOOL ON
    "Ausgewählte Build-Informationen und CUSTOM-Felder einbetten" ENABLE_BUILD_INFO)
_buildseal_setting(BUILDSEAL_ENABLE_BUILD_COUNTER BOOL ON
    "BUILD_NUMBER und EVERY_BUILD aktivieren" ENABLE_BUILD_COUNTER)

# Run after sealing, including the transition to a plain, uninstrumented target.
function(_buildseal_track_sidecars target base dir)
    set(tracker "${CMAKE_CURRENT_FUNCTION_LIST_DIR}/TrackBuildSealSidecars.cmake")
    set_property(TARGET "${target}" APPEND PROPERTY LINK_DEPENDS "${tracker}")
    add_custom_command(TARGET "${target}" POST_BUILD
        COMMAND "${CMAKE_COMMAND}" "-DBINARY=${base}" "-DOUT=${dir}"
            "-DSHA256=${bs_FINGERPRINT_MODE}" "-DSIG=${bs_SIGNATURE_MODE}"
            "-DIMA=${bs_IMA_MODE}" -P "${tracker}"
        VERBATIM)
endfunction()

# target_build_seal(<target> [EVERY_BUILD] [INCLUDE ...] [CUSTOM key value ...]
#   [FINGERPRINT ALGORITHM SHA256 MODE ...]
#   [SIGNATURE ALGORITHM ED25519 MODE ... PRIVATE_KEY ... KEY_ID ...]
#   [IMA MODE DETACHED|XATTR|BOTH PRIVATE_KEY ... CERTIFICATE ...]
#   [NATIVE_SIGNATURE LINUX ... MACOS ... WINDOWS ...])
# Im selben Verzeichnis wie add_executable() oder add_library() aufrufen.
function(target_build_seal target)
    set(buildseal_legacy FALSE)
    include("${CMAKE_CURRENT_FUNCTION_LIST_DIR}/BuildSealTarget.cmake")
endfunction()

# Keep the old layout for projects still using one of the old functions.
# Do not forward ARGN. Empty values and embedded semicolons must survive.
function(target_build_info target)
    set(buildseal_legacy TRUE)
    include("${CMAKE_CURRENT_FUNCTION_LIST_DIR}/BuildSealTarget.cmake")
endfunction()

function(target_elf_build_info target)
    set(buildseal_legacy TRUE)
    include("${CMAKE_CURRENT_FUNCTION_LIST_DIR}/BuildSealTarget.cmake")
endfunction()
