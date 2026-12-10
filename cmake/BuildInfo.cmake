include_guard(GLOBAL)
include(CheckLinkerFlag)
include("${CMAKE_CURRENT_LIST_DIR}/ElfBuildInfoFields.cmake")

option(ENABLE_BUILD_INFO "Ausgewählte Build-Informationen und CUSTOM-Felder einbetten" ON)
option(ENABLE_BUILD_COUNTER "BUILD_NUMBER und EVERY_BUILD aktivieren" ON)

# Run after sealing, including the transition to a plain, uninstrumented target.
function(_build_info_track_sidecars target base dir)
    set(tracker "${CMAKE_CURRENT_FUNCTION_LIST_DIR}/TrackElfSidecars.cmake")
    set_property(TARGET "${target}" APPEND PROPERTY LINK_DEPENDS "${tracker}")
    add_custom_command(TARGET "${target}" POST_BUILD
        COMMAND "${CMAKE_COMMAND}" "-DBINARY=${base}" "-DOUT=${dir}"
            "-DSHA256=${ebi_FINGERPRINT_MODE}" "-DSIG=${ebi_SIGNATURE_MODE}"
            "-DIMA=${ebi_IMA_MODE}" -P "${tracker}"
        VERBATIM)
endfunction()

# target_build_info(<target> [EVERY_BUILD] [INCLUDE ...] [CUSTOM key value ...]
#   [FINGERPRINT ALGORITHM SHA256 MODE ...]
#   [SIGNATURE ALGORITHM ED25519 MODE ... PRIVATE_KEY ... KEY_ID ...]
#   [IMA MODE DETACHED|XATTR|BOTH PRIVATE_KEY ... CERTIFICATE ...]
#   [NATIVE_SIGNATURE LINUX ... MACOS ... WINDOWS ...])
# Im selben Verzeichnis wie add_executable() oder add_library() aufrufen.
function(target_build_info target)
    include("${CMAKE_CURRENT_FUNCTION_LIST_DIR}/BuildInfoTarget.cmake")
endfunction()

function(target_elf_build_info target)
    include("${CMAKE_CURRENT_FUNCTION_LIST_DIR}/BuildInfoTarget.cmake")
endfunction()
