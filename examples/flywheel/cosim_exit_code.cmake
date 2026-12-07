# Runs otk-flywheel with a misbehaving echo peer and checks its exit code is
# 6 (EXIT_COSIM). Called by examples/CMakeLists.txt with CMD, SCENARIO, PEER
# and CASE (refused, timeout or peer_exits).
if(CASE STREQUAL "refused")
    set(peer "${PEER},extra")
elseif(CASE STREQUAL "timeout")
    set(peer "${PEER} --hang-at 100")
else()
    set(peer "${PEER} --exit-at 100")
endif()
execute_process(COMMAND ${CMD} ${SCENARIO} --quiet --cosim-peer ${peer} RESULT_VARIABLE rc OUTPUT_QUIET ERROR_QUIET)
if(NOT rc EQUAL 6)
    message(FATAL_ERROR "otk-flywheel exited with ${rc}, not 6, for a peer that ${CASE}")
endif()
