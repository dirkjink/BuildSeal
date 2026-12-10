cmake_minimum_required(VERSION 3.20)
if(CASE STREQUAL "only_custom" OR CASE STREQUAL "controls")
    project(Fixture LANGUAGES CXX)
else()
    project(Fixture VERSION 2.0.1 LANGUAGES CXX)
endif()

add_executable(MyApplication ../main.cpp)
include(../cmake/ElfBuildInfo.cmake)
if(CASE STREQUAL "extra")
    target_elf_build_info(MyApplication CUSTOM edition Community)
elseif(CASE STREQUAL "only_custom")
    target_elf_build_info(MyApplication
        INCLUDE NONE
        CUSTOM
            tag "string:3"
            nullable "null"
            features [=[{"compression":true,"codecs":["gzip","zstd"]}]=]
            items [=[["A","B"]]=]
            digits "0007"
            empty ""
            literal [=[Größe; "x" \ 50% %22 ' $<CONFIG> @HOME@]=]
            debug false
            scale "-1.25e2"
    )
elseif(CASE STREQUAL "reconfigure")
    target_elf_build_info(MyApplication INCLUDE VERSION BUILD_NUMBER CUSTOM edition "${EDITION}")
elseif(CASE STREQUAL "every_build")
    target_elf_build_info(MyApplication EVERY_BUILD INCLUDE BUILD_NUMBER CUSTOM edition "Community")
elseif(CASE STREQUAL "controls")
    # Exercise the legacy entry point without a PROJECT_VERSION.
    target_elf_build_info(MyApplication EVERY_BUILD CUSTOM edition "Community")
elseif(CASE STREQUAL "unknown")
    target_elf_build_info(MyApplication INCLUDE WRONG_FIELD)
elseif(CASE STREQUAL "duplicate")
    target_elf_build_info(MyApplication CUSTOM name1 hello name1 world)
elseif(CASE STREQUAL "collision")
    target_elf_build_info(MyApplication INCLUDE VERSION CUSTOM version 2)
elseif(CASE STREQUAL "odd_pair")
    target_elf_build_info(MyApplication CUSTOM product MyProduct edition)
elseif(CASE STREQUAL "invalid_json")
    target_elf_build_info(MyApplication CUSTOM settings "json:{bad}")
elseif(CASE STREQUAL "empty_include")
    target_elf_build_info(MyApplication INCLUDE CUSTOM product MyProduct)
elseif(CASE STREQUAL "repeated_field")
    target_elf_build_info(MyApplication INCLUDE NAME VERSION NAME)
else()
    message(FATAL_ERROR "Unbekannter Testfall ${CASE}")
endif()
