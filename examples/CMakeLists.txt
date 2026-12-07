# Examples: small programs that show open-tick's pieces working together.
# They are run as tests too, so an example that stops working fails the build.

# The flywheel's machine is a profile (docs/profile-format.md), compiled to C
# at build time: building the example needs tools/profile/install.sh.
include(${PROJECT_SOURCE_DIR}/tools/profile/OtkProfile.cmake)
set(FLYWHEEL_SCHEMA ${CMAKE_CURRENT_SOURCE_DIR}/flywheel/profiles/schema.yml)
set(FLYWHEEL_PROFILES ${CMAKE_CURRENT_SOURCE_DIR}/flywheel/profiles/flywheel.yml)

add_executable(otk-flywheel flywheel/flywheel.c)
otk_profile_c(TARGET otk-flywheel SCHEMA ${FLYWHEEL_SCHEMA} PROFILES ${FLYWHEEL_PROFILES}
              OUT ${CMAKE_CURRENT_BINARY_DIR}/profiles/flywheel_profiles)
target_include_directories(otk-flywheel PRIVATE ${CMAKE_CURRENT_SOURCE_DIR}/flywheel)
target_compile_options(otk-flywheel PRIVATE ${OTK_WARNINGS})
otk_c11(otk-flywheel)
target_link_libraries(otk-flywheel PRIVATE opentick_core opentick_host m)
set_target_properties(otk-flywheel PROPERTIES RUNTIME_OUTPUT_DIRECTORY ${CMAKE_BINARY_DIR})
otk_profile_fidelity(NAME flywheel_fidelity SCHEMA ${FLYWHEEL_SCHEMA} PROFILE flywheel PROFILES ${FLYWHEEL_PROFILES}
                     OUT ${CMAKE_CURRENT_BINARY_DIR}/profiles/flywheel.fidelity.csv)

if(OTK_BUILD_TESTS)
    # The profile: its tables in parameters.md, and its generated fidelity file
    # against examples/flywheel/fidelity.csv, the one a hard run is given.
    otk_profile_doc_test(NAME example_flywheel_parameters_doc SCHEMA ${FLYWHEEL_SCHEMA}
                         DOC ${CMAKE_CURRENT_SOURCE_DIR}/flywheel/parameters.md PROFILES ${FLYWHEEL_PROFILES})
    add_test(NAME example_flywheel_fidelity
             COMMAND ${CMAKE_COMMAND} -E compare_files ${CMAKE_CURRENT_SOURCE_DIR}/flywheel/fidelity.csv
                     ${CMAKE_CURRENT_BINARY_DIR}/profiles/flywheel.fidelity.csv)

    set(FLYWHEEL_SCENARIO ${CMAKE_CURRENT_SOURCE_DIR}/flywheel/step.csv)
    set(FLYWHEEL_OUT ${CMAKE_CURRENT_BINARY_DIR})

    # Free-run is deterministic: two runs give the same trace, byte for byte.
    add_test(NAME example_flywheel_run_a
             COMMAND otk-flywheel ${FLYWHEEL_SCENARIO} --quiet --trace ${FLYWHEEL_OUT}/flywheel_a.csv)
    add_test(NAME example_flywheel_run_b
             COMMAND otk-flywheel ${FLYWHEEL_SCENARIO} --quiet --trace ${FLYWHEEL_OUT}/flywheel_b.csv)
    set_tests_properties(example_flywheel_run_a example_flywheel_run_b PROPERTIES FIXTURES_SETUP flywheel_traces)
    add_test(NAME example_flywheel_deterministic
             COMMAND ${CMAKE_COMMAND} -E compare_files ${FLYWHEEL_OUT}/flywheel_a.csv ${FLYWHEEL_OUT}/flywheel_b.csv)
    set_tests_properties(example_flywheel_deterministic PROPERTIES FIXTURES_REQUIRED flywheel_traces)

    # The same program, paced by the wall clock: 5 s of scenario in about 5 s.
    add_test(NAME example_flywheel_paced
             COMMAND otk-flywheel ${FLYWHEEL_SCENARIO} --quiet --driver paced)

    # The oracle grades the toy controller by its DUTY frames alone.
    add_test(NAME example_flywheel_accept
             COMMAND otk-flywheel ${FLYWHEEL_SCENARIO} --quiet --criteria ${CMAKE_CURRENT_SOURCE_DIR}/flywheel/step.accept.csv)

    # The verdict file (docs/verdict-format.md) is the one kept in the repository, byte for byte.
    add_test(NAME example_flywheel_verdicts_write
             COMMAND otk-flywheel ${FLYWHEEL_SCENARIO} --quiet --criteria ${CMAKE_CURRENT_SOURCE_DIR}/flywheel/step.accept.csv
                     --verdicts ${FLYWHEEL_OUT}/step.verdicts.csv)
    set_tests_properties(example_flywheel_verdicts_write PROPERTIES FIXTURES_SETUP flywheel_verdicts)
    add_test(NAME example_flywheel_verdicts
             COMMAND ${CMAKE_COMMAND} -E compare_files ${CMAKE_CURRENT_SOURCE_DIR}/flywheel/step.verdicts.csv
                     ${FLYWHEEL_OUT}/step.verdicts.csv)
    set_tests_properties(example_flywheel_verdicts PROPERTIES FIXTURES_REQUIRED flywheel_verdicts)

    # Link faults (docs/link-faults.md): SPEED frames delayed past the controller's timeout.
    set(FLYWHEEL_DELAY ${CMAKE_CURRENT_SOURCE_DIR}/flywheel/delay.csv)
    add_test(NAME example_flywheel_delay_accept
             COMMAND otk-flywheel ${FLYWHEEL_DELAY} --quiet --criteria ${CMAKE_CURRENT_SOURCE_DIR}/flywheel/delay.accept.csv)
    add_test(NAME example_flywheel_delay_run_a
             COMMAND otk-flywheel ${FLYWHEEL_DELAY} --quiet --trace ${FLYWHEEL_OUT}/flywheel_delay_a.csv)
    add_test(NAME example_flywheel_delay_run_b
             COMMAND otk-flywheel ${FLYWHEEL_DELAY} --quiet --trace ${FLYWHEEL_OUT}/flywheel_delay_b.csv)
    set_tests_properties(example_flywheel_delay_run_a example_flywheel_delay_run_b PROPERTIES FIXTURES_SETUP flywheel_delay_traces)
    add_test(NAME example_flywheel_delay_deterministic
             COMMAND ${CMAKE_COMMAND} -E compare_files ${FLYWHEEL_OUT}/flywheel_delay_a.csv ${FLYWHEEL_OUT}/flywheel_delay_b.csv)
    set_tests_properties(example_flywheel_delay_deterministic PROPERTIES FIXTURES_REQUIRED flywheel_delay_traces)

    # Frame log (docs/frame-log-format.md) of the delay scenario: the one kept in
    # the repository, byte for byte, and the same on a second run.
    add_test(NAME example_flywheel_frames_write
             COMMAND otk-flywheel ${FLYWHEEL_DELAY} --quiet --frames ${FLYWHEEL_OUT}/delay.frames.csv)
    add_test(NAME example_flywheel_frames_write_b
             COMMAND otk-flywheel ${FLYWHEEL_DELAY} --quiet --frames ${FLYWHEEL_OUT}/delay_b.frames.csv)
    set_tests_properties(example_flywheel_frames_write example_flywheel_frames_write_b PROPERTIES FIXTURES_SETUP flywheel_frames)
    add_test(NAME example_flywheel_frames
             COMMAND ${CMAKE_COMMAND} -E compare_files ${CMAKE_CURRENT_SOURCE_DIR}/flywheel/delay.frames.csv
                     ${FLYWHEEL_OUT}/delay.frames.csv)
    add_test(NAME example_flywheel_frames_deterministic
             COMMAND ${CMAKE_COMMAND} -E compare_files ${FLYWHEEL_OUT}/delay.frames.csv ${FLYWHEEL_OUT}/delay_b.frames.csv)
    set_tests_properties(example_flywheel_frames example_flywheel_frames_deterministic PROPERTIES FIXTURES_REQUIRED flywheel_frames)

    # --seed (the speed link's jitter, examples/flywheel/jitter.csv): no --seed
    # is seed 1; the same seed twice gives the same frames; seeds 1 and 2 differ.
    set(FLYWHEEL_JITTER ${CMAKE_CURRENT_SOURCE_DIR}/flywheel/jitter.csv)
    foreach(run default 1 2 2b)
        if(run STREQUAL "default")
            set(seed_args "")
        elseif(run STREQUAL "2b")
            set(seed_args --seed 2)
        else()
            set(seed_args --seed ${run})
        endif()
        add_test(NAME example_flywheel_jitter_${run}
                 COMMAND otk-flywheel ${FLYWHEEL_JITTER} --quiet ${seed_args}
                         --frames ${FLYWHEEL_OUT}/jitter_${run}.frames.csv)
        set_tests_properties(example_flywheel_jitter_${run} PROPERTIES FIXTURES_SETUP flywheel_jitter)
    endforeach()
    add_test(NAME example_flywheel_seed_default_is_1
             COMMAND ${CMAKE_COMMAND} -E compare_files ${FLYWHEEL_OUT}/jitter_default.frames.csv ${FLYWHEEL_OUT}/jitter_1.frames.csv)
    add_test(NAME example_flywheel_seed_deterministic
             COMMAND ${CMAKE_COMMAND} -E compare_files ${FLYWHEEL_OUT}/jitter_2.frames.csv ${FLYWHEEL_OUT}/jitter_2b.frames.csv)
    add_test(NAME example_flywheel_seed_changes_draws
             COMMAND ${CMAKE_COMMAND} -E compare_files ${FLYWHEEL_OUT}/jitter_1.frames.csv ${FLYWHEEL_OUT}/jitter_2.frames.csv)
    set_tests_properties(example_flywheel_seed_changes_draws PROPERTIES WILL_FAIL TRUE)
    set_tests_properties(example_flywheel_seed_default_is_1 example_flywheel_seed_deterministic
                         example_flywheel_seed_changes_draws PROPERTIES FIXTURES_REQUIRED flywheel_jitter)
    add_test(NAME example_flywheel_seed_rejects_bad
             COMMAND otk-flywheel ${FLYWHEEL_JITTER} --quiet --seed -1)
    set_tests_properties(example_flywheel_seed_rejects_bad PROPERTIES WILL_FAIL TRUE)
endif()

# Co-simulation (docs/cosim-protocol.md; ROADMAP v0.6, criterion 2): the
# flywheel in lockstep with a peer process, cosim_load.py, a second flywheel
# in Python. Two runs give the same trace byte for byte; the controller is
# graded against the peer's load (cosim.accept.csv), which the run without
# the peer fails; a peer that refuses, goes silent or exits ends the run with
# the error's name. Linux only, as the link is.
if(OTK_BUILD_TESTS)
    set(OTK_COSIM_PYTHON ${OTK_PROFILE_PYTHON} CACHE FILEPATH
        "CPython 3.10 or later that runs the co-simulation peers in the tests (standard library only)")
    set(FLYWHEEL_PEER "${OTK_COSIM_PYTHON} -I ${CMAKE_CURRENT_SOURCE_DIR}/flywheel/cosim_load.py")
    set(ECHO_PEER "${OTK_COSIM_PYTHON} -I ${PROJECT_SOURCE_DIR}/tools/cosim/otk_cosim.py --to-peer omega_rad_s --to-bench load_nm,load_wheel_rpm")
    foreach(run a b)
        add_test(NAME example_flywheel_cosim_run_${run}
                 COMMAND otk-flywheel ${FLYWHEEL_SCENARIO} --quiet --cosim-peer ${FLYWHEEL_PEER}
                         --trace ${FLYWHEEL_OUT}/flywheel_cosim_${run}.csv)
        set_tests_properties(example_flywheel_cosim_run_${run} PROPERTIES FIXTURES_SETUP flywheel_cosim_traces)
    endforeach()
    add_test(NAME example_flywheel_cosim_deterministic
             COMMAND ${CMAKE_COMMAND} -E compare_files ${FLYWHEEL_OUT}/flywheel_cosim_a.csv ${FLYWHEEL_OUT}/flywheel_cosim_b.csv)
    set_tests_properties(example_flywheel_cosim_deterministic PROPERTIES FIXTURES_REQUIRED flywheel_cosim_traces)

    set(COSIM_ACCEPT ${CMAKE_CURRENT_SOURCE_DIR}/flywheel/cosim.accept.csv)
    add_test(NAME example_flywheel_cosim_accept
             COMMAND otk-flywheel ${FLYWHEEL_SCENARIO} --quiet --cosim-peer ${FLYWHEEL_PEER} --criteria ${COSIM_ACCEPT})
    add_test(NAME example_flywheel_cosim_accept_needs_the_peer
             COMMAND otk-flywheel ${FLYWHEEL_SCENARIO} --quiet --criteria ${COSIM_ACCEPT})
    set_tests_properties(example_flywheel_cosim_accept_needs_the_peer PROPERTIES WILL_FAIL TRUE)

    # Each failure ends the run with its name (exit code 6).
    add_test(NAME example_flywheel_cosim_refused
             COMMAND otk-flywheel ${FLYWHEEL_SCENARIO} --quiet --cosim-peer "${ECHO_PEER},extra")
    set_tests_properties(example_flywheel_cosim_refused PROPERTIES PASS_REGULAR_EXPRESSION "co-simulation vectors:")
    add_test(NAME example_flywheel_cosim_timeout
             COMMAND otk-flywheel ${FLYWHEEL_SCENARIO} --quiet --cosim-peer "${ECHO_PEER} --hang-at 100")
    set_tests_properties(example_flywheel_cosim_timeout PROPERTIES PASS_REGULAR_EXPRESSION "co-simulation timeout:.*step 100")
    add_test(NAME example_flywheel_cosim_peer_exits
             COMMAND otk-flywheel ${FLYWHEEL_SCENARIO} --quiet --cosim-peer "${ECHO_PEER} --exit-at 100")
    set_tests_properties(example_flywheel_cosim_peer_exits PROPERTIES PASS_REGULAR_EXPRESSION "co-simulation peer_exited:.*step 100")
    foreach(t refused timeout peer_exits)
        add_test(NAME example_flywheel_cosim_${t}_code
                 COMMAND ${CMAKE_COMMAND} -DCMD=$<TARGET_FILE:otk-flywheel> -DSCENARIO=${FLYWHEEL_SCENARIO}
                         -DPEER=${ECHO_PEER} -DCASE=${t} -P ${CMAKE_CURRENT_SOURCE_DIR}/flywheel/cosim_exit_code.cmake)
    endforeach()
endif()
