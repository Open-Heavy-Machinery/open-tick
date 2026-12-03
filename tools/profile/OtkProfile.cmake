# SPDX-License-Identifier: Apache-2.0
#
# open-tick's profile compiler in CMake (docs/profile-format.md). Only an
# application that uses profiles includes this file; open-tick's core never
# needs Python.
#
#   include(path/to/open-tick/tools/profile/OtkProfile.cmake)
#   otk_profile_c(TARGET my_sim SCHEMA profiles/schema.yml PROFILES profiles/a.yml profiles/b.yml
#                 OUT ${CMAKE_CURRENT_BINARY_DIR}/gen/my_profiles)
#   otk_profile_fidelity(NAME my_fidelity SCHEMA ... PROFILE a PROFILES ... OUT <file.csv>)
#   otk_profile_doc_test(NAME my_parameters_doc SCHEMA ... DOC docs/parameters.md PROFILES ...)
#
# otk_profile_c generates <OUT>.h and <OUT>.c at build time, adds the .c to
# TARGET's sources and <OUT>'s directory to its include path; they are
# regenerated whenever the schema, a profile or the compiler changes.
# otk_profile_fidelity adds a target that writes the machine-side fidelity file
# into the build directory. otk_profile_doc_test adds a test that fails while
# the document's tables differ from the profiles.
#
# The Python is OTK_PROFILE_PYTHON, by default the venv that
# tools/profile/install.sh builds in $OTK_PROFILE_DIR or
# ${XDG_CACHE_HOME:-~/.cache}/open-tick/profile. Configuring stops, saying
# what to run, if it is missing or was built from another lock.

include_guard(GLOBAL)

# Directory-scoped variables would be seen only where this file is first
# included: the functions find the compiler next to themselves instead.
set(OTK_PROFILE_TOOL_DIR ${CMAKE_CURRENT_LIST_DIR})

if(DEFINED ENV{OTK_PROFILE_DIR})
    set(_otk_profile_dir $ENV{OTK_PROFILE_DIR})
elseif(DEFINED ENV{XDG_CACHE_HOME})
    set(_otk_profile_dir $ENV{XDG_CACHE_HOME}/open-tick/profile)
else()
    set(_otk_profile_dir $ENV{HOME}/.cache/open-tick/profile)
endif()
set(OTK_PROFILE_PYTHON ${_otk_profile_dir}/venv/bin/python CACHE FILEPATH
    "Python with PyYAML for open-tick's profile compiler (tools/profile/install.sh)")

if(NOT EXISTS ${OTK_PROFILE_PYTHON})
    message(FATAL_ERROR "open-tick profiles: no Python at ${OTK_PROFILE_PYTHON}.\n"
                        "Run ${OTK_PROFILE_TOOL_DIR}/install.sh (a venv in ~/.cache, no sudo), "
                        "or pass -DOTK_PROFILE_PYTHON=<python with PyYAML 6.0.3>.")
endif()
# The installer's venv records the lock it was built from: a stale one is refused.
get_filename_component(_otk_profile_venv ${OTK_PROFILE_PYTHON} DIRECTORY)
get_filename_component(_otk_profile_venv ${_otk_profile_venv} DIRECTORY)
if(EXISTS ${_otk_profile_venv}/.lock.sha256)
    file(SHA256 ${OTK_PROFILE_TOOL_DIR}/requirements.lock _otk_lock_sha)
    file(STRINGS ${_otk_profile_venv}/.lock.sha256 _otk_venv_sha LIMIT_COUNT 1)
    if(NOT _otk_venv_sha STREQUAL _otk_lock_sha)
        message(FATAL_ERROR "open-tick profiles: ${_otk_profile_venv} was built from another requirements.lock.\n"
                            "Run ${OTK_PROFILE_TOOL_DIR}/install.sh again.")
    endif()
endif()

function(otk_profile_c)
    cmake_parse_arguments(P "" "TARGET;SCHEMA;OUT" "PROFILES" ${ARGN})
    if(NOT P_TARGET OR NOT P_SCHEMA OR NOT P_OUT OR NOT P_PROFILES)
        message(FATAL_ERROR "otk_profile_c: TARGET, SCHEMA, OUT and PROFILES are required")
    endif()
    get_filename_component(dir ${P_OUT} DIRECTORY)
    add_custom_command(
        OUTPUT ${P_OUT}.h ${P_OUT}.c
        COMMAND ${OTK_PROFILE_PYTHON} -I ${CMAKE_CURRENT_FUNCTION_LIST_DIR}/otk_profile.py c --schema ${P_SCHEMA} --out ${P_OUT} ${P_PROFILES}
        DEPENDS ${CMAKE_CURRENT_FUNCTION_LIST_DIR}/otk_profile.py ${P_SCHEMA} ${P_PROFILES}
        COMMENT "Compiling profiles into ${P_OUT}.c"
        VERBATIM)
    target_sources(${P_TARGET} PRIVATE ${P_OUT}.c ${P_OUT}.h)
    target_include_directories(${P_TARGET} PRIVATE ${dir})
endfunction()

function(otk_profile_fidelity)
    cmake_parse_arguments(P "" "NAME;SCHEMA;PROFILE;OUT" "PROFILES" ${ARGN})
    if(NOT P_NAME OR NOT P_SCHEMA OR NOT P_PROFILE OR NOT P_OUT OR NOT P_PROFILES)
        message(FATAL_ERROR "otk_profile_fidelity: NAME, SCHEMA, PROFILE, OUT and PROFILES are required")
    endif()
    add_custom_command(
        OUTPUT ${P_OUT}
        COMMAND ${OTK_PROFILE_PYTHON} -I ${CMAKE_CURRENT_FUNCTION_LIST_DIR}/otk_profile.py fidelity --schema ${P_SCHEMA}
                --profile ${P_PROFILE} --out ${P_OUT} ${P_PROFILES}
        DEPENDS ${CMAKE_CURRENT_FUNCTION_LIST_DIR}/otk_profile.py ${P_SCHEMA} ${P_PROFILES}
        COMMENT "Writing ${P_PROFILE}'s fidelity file"
        VERBATIM)
    add_custom_target(${P_NAME} ALL DEPENDS ${P_OUT})
endfunction()

function(otk_profile_doc_test)
    cmake_parse_arguments(P "" "NAME;SCHEMA;DOC" "PROFILES" ${ARGN})
    if(NOT P_NAME OR NOT P_SCHEMA OR NOT P_DOC OR NOT P_PROFILES)
        message(FATAL_ERROR "otk_profile_doc_test: NAME, SCHEMA, DOC and PROFILES are required")
    endif()
    add_test(NAME ${P_NAME}
             COMMAND ${OTK_PROFILE_PYTHON} -I ${CMAKE_CURRENT_FUNCTION_LIST_DIR}/otk_profile.py doc --schema ${P_SCHEMA}
                     --doc ${P_DOC} --check ${P_PROFILES})
endfunction()
