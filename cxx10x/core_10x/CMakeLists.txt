cmake_minimum_required(VERSION 3.27...3.30)
project(py10x_kernel)

set(CMAKE_CXX_STANDARD 20)
if(MSVC)
    set(CMAKE_CXX_FLAGS_DEBUG "/Zi /Od")
else()
    set(CMAKE_CXX_FLAGS_DEBUG "-g -O0")
endif()

#-- The shared helpers are in ../cmake; building the sdist copies them into cmake/ (gitignored), which it ships
set(XX_CMAKE_DIR ${CMAKE_CURRENT_SOURCE_DIR}/../cmake)
if(NOT EXISTS ${XX_CMAKE_DIR})
    set(XX_CMAKE_DIR ${CMAKE_CURRENT_SOURCE_DIR}/cmake)
elseif(SKBUILD_STATE STREQUAL "sdist")
    file(REMOVE_RECURSE ${CMAKE_CURRENT_SOURCE_DIR}/cmake)
    file(COPY ${XX_CMAKE_DIR}/ DESTINATION ${CMAKE_CURRENT_SOURCE_DIR}/cmake)
endif()
if(SKBUILD_STATE STREQUAL "sdist")
    return()
endif()

find_package(Python3 REQUIRED COMPONENTS Interpreter Development.Module)

include(${XX_CMAKE_DIR}/FetchPybind11Deps.cmake)
include(${XX_CMAKE_DIR}/PybindStubs.cmake)

#-- cpptrace, for current_stacktrace(). RHEL 9 backports _dl_find_object into glibc 2.34 under the GLIBC_2.35
#-- symbol version, so cpptrace's check finds it in the manylinux_2_34 image and the wheel would need glibc 2.35.
set(HAS_DL_FIND_OBJECT OFF)
#-- A Release module is stripped, so libdwarf would name no more frames than libdl, which spares fetching libdwarf and zstd
if(NOT WIN32 AND CMAKE_BUILD_TYPE MATCHES "^(Release|MinSizeRel)$")
    set(CPPTRACE_GET_SYMBOLS_WITH_LIBDL ON)
endif()
FetchContent_Declare(
        cpptrace
        GIT_REPOSITORY https://github.com/jeremy-rifkin/cpptrace.git
        GIT_TAG        ${CPPTRACE_VERSION}
        GIT_SHALLOW    TRUE
)
FetchContent_MakeAvailable(cpptrace)
#-- MSVC's STL records in each object whether ASan annotates strings and vectors, and the linker rejects a mix (LNK2038)
if(XX_CXX_SANITIZERS AND MSVC)
    get_target_property(cpptrace_lib cpptrace::cpptrace ALIASED_TARGET)
    target_compile_options(${cpptrace_lib} PRIVATE /fsanitize=address)
endif()

pybind11_add_module(py10x_kernel
        bnucleus.cpp
        bnode.cpp
        btrait.cpp
        btrait_processor.cpp
        btraitable.cpp
        btraitable_class.cpp
        btraitable_processor.cpp
        py10x_kernel.cpp
        py_linkage.cpp
        tid.cpp
        bprocess_context.cpp
        btraitable_ui_extension.cpp
        xcache.cpp
        os_user.cpp
        bcurve.cpp
        thread_context.cpp
        stack_check.cpp
        debug.cpp
)

# Export all symbols so that classes exposed via pybind11 (their vtables and
# typeinfo) are visible to other extension modules that subclass them.
# pybind11_add_module sets hidden visibility by default; we override it here.
set_target_properties(py10x_kernel PROPERTIES
        CXX_VISIBILITY_PRESET default
        VISIBILITY_INLINES_HIDDEN OFF
        # Generate an import library (.lib) on Windows so other extension modules
        # can link against our exported symbols at build time.
        # Only effective for MODULE targets on MSVC; ignored on other platforms.
        ENABLE_EXPORTS ON
)

target_link_libraries(py10x_kernel PRIVATE cpptrace::cpptrace)

target_compile_definitions(py10x_kernel PRIVATE
        VERSION_INFO="${SKBUILD_PROJECT_VERSION_FULL}"
        PY10X_KERNEL_EXPORTS   # activates __declspec(dllexport) on Windows
)

finalize_pybind_module(py10x_kernel)

install(TARGETS py10x_kernel
        LIBRARY DESTINATION .
        RUNTIME DESTINATION .
)
