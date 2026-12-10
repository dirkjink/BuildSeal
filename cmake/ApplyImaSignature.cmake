cmake_minimum_required(VERSION 3.20)
# Explicit deployment step. Never run as a side effect of verification.
foreach(var IN ITEMS BINARY IMA_CERTIFICATE)
    if(NOT DEFINED ${var} OR "${${var}}" STREQUAL "")
        message(FATAL_ERROR "Bitte -D${var}=Pfad angeben.")
    endif()
endforeach()
if(NOT DEFINED IMA_FILE)
    set(IMA_FILE "${BINARY}.ima")
elseif("${IMA_FILE}" STREQUAL "")
    message(FATAL_ERROR "Leere IMA_FILE.")
endif()
find_program(ELF_PYTHON NAMES python3 REQUIRED)
execute_process(
    COMMAND "${ELF_PYTHON}" -I "${CMAKE_CURRENT_LIST_DIR}/elf_integrity.py" apply-ima
        "--binary=${BINARY}" "--ima-certificate=${IMA_CERTIFICATE}" "--ima-file=${IMA_FILE}"
    COMMAND_ERROR_IS_FATAL ANY)
