cmake_minimum_required(VERSION 3.20)
project(cellbridge_fw LANGUAGES CXX)

set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_CXX_EXTENSIONS OFF)

add_library(cellbridge_core STATIC
    src/SafetyHealthGate.cpp
    src/SnapshotVault.cpp
    src/ProtocolRegistry.cpp
    src/MakitaLxtProtocol.cpp
    src/MilwaukeeM18Protocol.cpp
    src/MakitaXgtProtocol.cpp
    src/HikokiProtocol.cpp
    src/OledViewModel.cpp
    src/CellBridgeService.cpp
    src/PulseIrMath.cpp
    src/ButtonLadderDecoder.cpp
    src/SmartAdapterProtocol.cpp
)
target_include_directories(cellbridge_core PUBLIC include)
target_compile_options(cellbridge_core PRIVATE -Wall -Wextra -Wpedantic -Werror -fno-exceptions -fno-rtti)

# Shared adapter-cartridge logic: identical code runs on STM32G031 targets.
add_library(cellbridge_adapter_core STATIC
    adapter/AdapterCore.cpp
    adapter/I2cMailbox.cpp
    adapter/OneWire.cpp
    adapter/SoftUart.cpp
    adapter/SerialLink.cpp
    adapter/SerialBrands.cpp
)
target_include_directories(cellbridge_adapter_core PUBLIC adapter)
target_compile_options(cellbridge_adapter_core PRIVATE
    -Wall -Wextra -Wpedantic -Werror -fno-exceptions -fno-rtti)

option(CELLBRIDGE_BUILD_TESTS "Build native ASan/UBSan host tests" ON)
if(CELLBRIDGE_BUILD_TESTS)
    set(SAN_FLAGS -g -O1 -fsanitize=address,undefined)
    set(WARN_FLAGS -Wall -Wextra -Wpedantic -Werror -fno-rtti)

    add_executable(cellbridge_tests tests/test_cellbridge.cpp)
    target_link_libraries(cellbridge_tests PRIVATE cellbridge_core)
    target_compile_options(cellbridge_tests PRIVATE ${WARN_FLAGS} ${SAN_FLAGS})
    target_link_options(cellbridge_tests PRIVATE -fsanitize=address,undefined)

    add_executable(test_bootloader_sim tests/test_bootloader_sim.cpp)
    target_link_libraries(test_bootloader_sim PRIVATE cellbridge_core)
    target_compile_options(test_bootloader_sim PRIVATE ${WARN_FLAGS} ${SAN_FLAGS})
    target_link_options(test_bootloader_sim PRIVATE -fsanitize=address,undefined)

    add_executable(test_adapter_core tests/test_adapter_core.cpp)
    target_link_libraries(test_adapter_core PRIVATE cellbridge_adapter_core)
    target_compile_options(test_adapter_core PRIVATE ${WARN_FLAGS} ${SAN_FLAGS})
    target_link_options(test_adapter_core PRIVATE -fsanitize=address,undefined)

    # The chip's registers become host memory at their own 32-bit addresses. No ASan here: on x86-64 it reserves the
    # range that holds the NVIC (0xE000E000).
    find_package(Threads REQUIRED)
    add_executable(test_stm32_hal tests/test_stm32_hal.cpp target/stm32g031/hal_stm32.cpp)
    target_link_libraries(test_stm32_hal PRIVATE cellbridge_adapter_core Threads::Threads)
    target_compile_definitions(test_stm32_hal PRIVATE STM32G031xx)
    target_include_directories(test_stm32_hal SYSTEM PRIVATE third_party/cmsis)
    target_compile_options(test_stm32_hal PRIVATE ${WARN_FLAGS} -g -O1 -fsanitize=undefined -Wno-int-to-pointer-cast)
    target_link_options(test_stm32_hal PRIVATE -fsanitize=undefined)

    add_executable(test_ina228 tests/test_ina228.cpp target/esp32s3/src/ina228.cpp)
    target_include_directories(test_ina228 PRIVATE target/esp32s3/src)
    target_compile_options(test_ina228 PRIVATE ${WARN_FLAGS} ${SAN_FLAGS})
    target_link_options(test_ina228 PRIVATE -fsanitize=address,undefined)

    add_executable(test_nor_vault tests/test_nor_vault.cpp target/esp32s3/src/nor_vault.cpp)
    target_include_directories(test_nor_vault PRIVATE target/esp32s3/src)
    target_compile_options(test_nor_vault PRIVATE ${WARN_FLAGS} ${SAN_FLAGS})
    target_link_options(test_nor_vault PRIVATE -fsanitize=address,undefined)

    # Base, mailbox, adapter and a simulated pack in one program.
    add_executable(test_makita_link tests/test_makita_link.cpp)
    target_link_libraries(test_makita_link PRIVATE cellbridge_core cellbridge_adapter_core)
    target_compile_options(test_makita_link PRIVATE ${WARN_FLAGS} ${SAN_FLAGS})
    target_link_options(test_makita_link PRIVATE -fsanitize=address,undefined)

    add_executable(test_serial_links tests/test_serial_links.cpp)
    target_link_libraries(test_serial_links PRIVATE cellbridge_core cellbridge_adapter_core)
    target_compile_options(test_serial_links PRIVATE ${WARN_FLAGS} ${SAN_FLAGS})
    target_link_options(test_serial_links PRIVATE -fsanitize=address,undefined)

    find_package(Python3 COMPONENTS Interpreter REQUIRED)
    # synthetic embedded images for the manifest test (no ARM toolchain needed)
    execute_process(COMMAND ${Python3_EXECUTABLE} ${CMAKE_CURRENT_SOURCE_DIR}/../scripts/gen_adapter_manifest.py
        --synthetic --out-cpp ${CMAKE_CURRENT_BINARY_DIR}/generated/test_images.cpp
        --out-json ${CMAKE_CURRENT_BINARY_DIR}/generated/test_manifest.json
        RESULT_VARIABLE GEN_RC)
    if(NOT GEN_RC EQUAL 0)
        message(FATAL_ERROR "gen_adapter_manifest.py failed")
    endif()
    add_executable(test_manifest tests/test_manifest.cpp
        ${CMAKE_CURRENT_BINARY_DIR}/generated/test_images.cpp)
    target_link_libraries(test_manifest PRIVATE cellbridge_adapter_core)
    target_include_directories(test_manifest PRIVATE ${CMAKE_CURRENT_SOURCE_DIR})
    target_compile_options(test_manifest PRIVATE ${WARN_FLAGS} ${SAN_FLAGS})
    target_link_options(test_manifest PRIVATE -fsanitize=address,undefined)

    add_executable(cellbridge_app src/main.cpp)
    target_link_libraries(cellbridge_app PRIVATE cellbridge_core)
    target_compile_options(cellbridge_app PRIVATE -Wall -Wextra -Wpedantic -Werror)
endif()
