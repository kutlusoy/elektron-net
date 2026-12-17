// Copyright (c) 2026 The Elektron Net developers
// Distributed under the MIT software license, see the accompanying
// file COPYING or http://www.opensource.org/licenses/mit-license.php.

#ifndef ELEKTRON_CRYPTO_PQ_PQ_SIGS_H
#define ELEKTRON_CRYPTO_PQ_PQ_SIGS_H

#include <cstddef>
#include <cstdint>
#include <span>

namespace pq {

enum class Suite : uint8_t {
    ML_DSA_44,
    SLH_DSA_SHA2_128S,
};

struct SuiteInfo {
    size_t pk_size;
    size_t sig_size;
    size_t seed_size;
    size_t sk_size;
    const char* leaf_tag;
    const char* sighash_tag;
};

/** Context string of the pure signature API, identical for both suites (EIP-2). */
inline constexpr char SIGN_CONTEXT[] = "ElektronNet/DOA-PQ/v2";

const SuiteInfo& Info(Suite suite);

/** Pure-mode verification of a signature over a message. Sizes are checked first. */
bool Verify(Suite suite, std::span<const uint8_t> pk, std::span<const uint8_t> msg, std::span<const uint8_t> sig);

/** Deterministic key generation from the suite seed. For wallets and tests, never used by consensus. */
bool KeyFromSeed(Suite suite, std::span<const uint8_t> seed, std::span<uint8_t> pk_out, std::span<uint8_t> sk_out);

/** Deterministic signing for tests and reference vectors. Returns the signature size or 0. */
size_t SignDeterministic(Suite suite, std::span<const uint8_t> sk, std::span<const uint8_t> msg, std::span<uint8_t> sig_out);

} // namespace pq

#endif // ELEKTRON_CRYPTO_PQ_PQ_SIGS_H
