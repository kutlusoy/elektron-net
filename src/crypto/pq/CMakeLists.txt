# Copyright (c) 2026 The Elektron Net developers
# Distributed under the MIT software license, see the accompanying
# file COPYING or https://opensource.org/license/mit/.

add_library(elektron_pq STATIC EXCLUDE_FROM_ALL
  pq_shim.c
  mldsa-native/mldsa_native.c
  slhdsa-c/slh_dsa.c
  slhdsa-c/slh_sha2.c
  slhdsa-c/sha2_256.c
  slhdsa-c/sha2_512.c
  pq_sigs.cpp
)
target_include_directories(elektron_pq
  PUBLIC ${PROJECT_SOURCE_DIR}/src
  PRIVATE mldsa-native
)
target_compile_definitions(elektron_pq PRIVATE
  MLD_CONFIG_PARAMETER_SET=44
  MLD_CONFIG_NO_RANDOMIZED_API
)
set_target_properties(elektron_pq PROPERTIES POSITION_INDEPENDENT_CODE ON)

target_link_libraries(elektron_pq PRIVATE core_interface)
