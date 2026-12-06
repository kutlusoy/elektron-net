# Copyright (c) 2023-present The Bitcoin Core developers
# Distributed under the MIT software license, see the accompanying
# file COPYING or https://opensource.org/license/mit/.

add_executable(bench_elektron
  bench_bitcoin.cpp
  bench.cpp
  nanobench.cpp
# Benchmarks:
  addrman.cpp
  base58.cpp
  bech32.cpp
  bip324_ecdh.cpp
  block_assemble.cpp
  blockencodings.cpp
  ccoins_caching.cpp
  chacha20.cpp
  checkblock.cpp
  checkblockindex.cpp
  checkqueue.cpp
  cluster_linearize.cpp
  connectblock.cpp
  crypto_hash.cpp
  descriptors.cpp
  disconnected_transactions.cpp
  duplicate_inputs.cpp
  ellswift.cpp
  examples.cpp
  gcs_filter.cpp
  hashpadding.cpp
  index_blockfilter.cpp
  load_external.cpp
  lockedpool.cpp
  logging.cpp
  mempool_ephemeral_spends.cpp
  mempool_eviction.cpp
  mempool_stress.cpp
  merkle_root.cpp
  obfuscation.cpp
  parse_hex.cpp
  peer_eviction.cpp
  poly1305.cpp
  pool.cpp
  prevector.cpp
  random.cpp
  readwriteblock.cpp
  rollingbloom.cpp
  rpc_blockchain.cpp
  rpc_mempool.cpp
  sign_transaction.cpp
  streams_findbyte.cpp
  strencodings.cpp
  txgraph.cpp
  txorphanage.cpp
  util_time.cpp
  verify_script.cpp
)

if(BUILD_PQ_BENCH)
  enable_language(C)
  add_library(sphincsplus_ref STATIC
    sphincsplus/address.c
    sphincsplus/fors.c
    sphincsplus/hash_sha2.c
    sphincsplus/merkle.c
    sphincsplus/randombytes.c
    sphincsplus/sha2.c
    sphincsplus/sign.c
    sphincsplus/thash_sha2_simple.c
    sphincsplus/utils.c
    sphincsplus/utilsx1.c
    sphincsplus/wots.c
    sphincsplus/wotsx1.c
  )
  target_compile_definitions(sphincsplus_ref PUBLIC PARAMS=sphincs-sha2-128s)
  target_compile_options(sphincsplus_ref PRIVATE -O2 -w)
  target_include_directories(sphincsplus_ref PRIVATE ${CMAKE_CURRENT_SOURCE_DIR}/sphincsplus)
  target_sources(bench_elektron PRIVATE pq_verify.cpp)
  target_link_libraries(bench_elektron sphincsplus_ref)
endif()

add_windows_application_manifest(bench_elektron)

include(TargetDataSources)
target_raw_data_sources(bench_elektron NAMESPACE benchmark::data
  data/block413567.raw
)

target_link_libraries(bench_elektron
  core_interface
  test_util
  bitcoin_node
  Boost::headers
)

if(ENABLE_WALLET)
  target_sources(bench_elektron
    PRIVATE
      coin_selection.cpp
      wallet_balance.cpp
      wallet_create.cpp
      wallet_create_tx.cpp
      wallet_encrypt.cpp
      wallet_loading.cpp
      wallet_ismine.cpp
      wallet_migration.cpp
  )
  target_link_libraries(bench_elektron bitcoin_wallet)
endif()

install_binary_component(bench_elektron INTERNAL)
