cmake_minimum_required(VERSION 3.20)
project(cellbridge_fw LANGUAGES CXX)

set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_CXX_EXTENSIONS OFF)

add_library(cellbridge_core STATIC
    src/SafetyHealthGate.cpp
    src/SnapshotVault.cpp
    src/ProtocolRegistry.cpp
    src/OledViewModel.cpp
    src/CellBridgeService.cpp
    src/ButtonLadderDecoder.cpp
    src/SmartAdapterProtocol.cpp
)
target_include_directories(cellbridge_core PUBLIC include)
target_compile_options(cellbridge_core PRIVATE -Wall -Wextra -Wpedantic -Werror -fno-exceptions -fno-rtti)

option(CELLBRIDGE_BUILD_TESTS "Build native ASan/UBSan host tests" ON)
if(CELLBRIDGE_BUILD_TESTS)
    add_executable(cellbridge_tests tests/test_cellbridge.cpp)
    target_link_libraries(cellbridge_tests PRIVATE cellbridge_core)
    target_compile_options(cellbridge_tests PRIVATE
        -Wall -Wextra -Wpedantic -Werror -fno-rtti -g -O1 -fsanitize=address,undefined)
    target_link_options(cellbridge_tests PRIVATE -fsanitize=address,undefined)

    add_executable(cellbridge_app src/main.cpp)
    target_link_libraries(cellbridge_app PRIVATE cellbridge_core)
    target_compile_options(cellbridge_app PRIVATE -Wall -Wextra -Wpedantic -Werror)
endif()
