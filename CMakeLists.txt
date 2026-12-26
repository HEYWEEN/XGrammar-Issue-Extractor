cmake_minimum_required(VERSION 3.18)
project(xgrammar_issue LANGUAGES CXX)

option(XGRAMMAR_BUILD_PYTHON "Build the Python bindings" ON)
option(XGRAMMAR_BUILD_TESTS "Build native concurrency checks" OFF)
find_package(Threads REQUIRED)

add_library(xgrammar_issue_core STATIC
    src/native/grammar.cpp
    src/native/matcher.cpp
    src/native/token_decoder.cpp
)
target_compile_features(xgrammar_issue_core PUBLIC cxx_std_17)
target_link_libraries(xgrammar_issue_core PUBLIC Threads::Threads)
set_target_properties(xgrammar_issue_core PROPERTIES
    CXX_EXTENSIONS OFF
    POSITION_INDEPENDENT_CODE ON
)
target_include_directories(xgrammar_issue_core PUBLIC src/native)

if(XGRAMMAR_BUILD_TESTS)
    enable_testing()
    add_executable(cache_concurrency tests/native/cache_concurrency.cpp)
    target_link_libraries(cache_concurrency PRIVATE xgrammar_issue_core)
    add_test(NAME cache_concurrency COMMAND cache_concurrency)
endif()

if(XGRAMMAR_BUILD_PYTHON)
    find_package(Python REQUIRED COMPONENTS Interpreter Development.Module)
    find_package(pybind11 CONFIG REQUIRED)
    pybind11_add_module(_native src/native/bindings.cpp)
    target_link_libraries(_native PRIVATE xgrammar_issue_core)
    install(TARGETS _native LIBRARY DESTINATION xgrammar_issue)
endif()
