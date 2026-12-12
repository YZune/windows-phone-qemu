# SPDX-License-Identifier: GPL-2.0-or-later
cmake_minimum_required(VERSION 3.25)
project(lumia800_peripherals LANGUAGES CXX)

set(CERF_SOURCE_DIR "" CACHE PATH "Patched libCerfCore checkout including its submodules")
if(NOT EXISTS "${CERF_SOURCE_DIR}/include/cerfcore/core/cerf_emulator.h")
    message(FATAL_ERROR "Set CERF_SOURCE_DIR to the patched libCerfCore checkout. See docs/en/lumia800.md.")
endif()
set(CERFCORE_DEV_MODE OFF CACHE BOOL "Disable development services")
set(CERFCORE_DEVICE_TRACES OFF CACHE BOOL "Disable per-device trace files")
set(CERFCORE_BUILD_TESTS OFF CACHE BOOL "Build the peripheral helper only")
add_subdirectory("${CERF_SOURCE_DIR}" cerfcore EXCLUDE_FROM_ALL)

add_executable(cerf-peripherals peripherals.cpp)
target_include_directories(cerf-peripherals PRIVATE "${CERF_SOURCE_DIR}/src")
# Hardware services register themselves in static constructors.
target_link_libraries(cerf-peripherals PRIVATE "$<LINK_LIBRARY:WHOLE_ARCHIVE,cerfcore>")

add_executable(maxtouch-test EXCLUDE_FROM_ALL ../../../tests/maxtouch.cpp)
add_executable(lumia800-graphics-test EXCLUDE_FROM_ALL ../../../tests/lumia800-graphics.cpp)
foreach(test IN ITEMS maxtouch-test lumia800-graphics-test)
    target_include_directories(${test} PRIVATE "${CERF_SOURCE_DIR}/src")
    target_link_libraries(${test} PRIVATE "$<LINK_LIBRARY:WHOLE_ARCHIVE,cerfcore>")
endforeach()

install(TARGETS cerf-peripherals RUNTIME DESTINATION .)
install(FILES "${CERFCORE_DB_JSON}" DESTINATION .)
install(FILES "${CERF_SOURCE_DIR}/LICENSE" DESTINATION . RENAME CERF-LICENSE.txt)
install(FILES "${CERF_SOURCE_DIR}/THIRD_PARTY_NOTICES.md" DESTINATION .)
