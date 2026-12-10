cmake_minimum_required(VERSION 3.20)
include("${CMAKE_CURRENT_LIST_DIR}/BuildSealScriptArgs.cmake")
# Explicit deployment step. Never run as a side effect of verification.
foreach(var IN ITEMS BINARY IMA_CERTIFICATE)
    if(NOT DEFINED ${var} OR "${${var}}" STREQUAL "")
        message(FATAL_ERROR "Bitte -DBUILDSEAL_${var}=Pfad angeben.")
    endif()
endforeach()
if(NOT DEFINED IMA_FILE)
    set(IMA_FILE "${BINARY}.ima")
elseif("${IMA_FILE}" STREQUAL "")
    message(FATAL_ERROR "Leere BUILDSEAL_IMA_FILE.")
endif()
find_program(BUILDSEAL_PYTHON NAMES python3 REQUIRED)
execute_process(
    COMMAND "${BUILDSEAL_PYTHON}" -I "${CMAKE_CURRENT_LIST_DIR}/buildseal.py" apply-ima
        "--binary=${BINARY}" "--ima-certificate=${IMA_CERTIFICATE}" "--ima-file=${IMA_FILE}"
    COMMAND_ERROR_IS_FATAL ANY)
