// Copyright (c) 2026 The Elektron Net developers
// Distributed under the MIT software license, see the accompanying
// file COPYING or http://www.opensource.org/licenses/mit-license.php.

#include <crypto/pq/pq_sigs.h>

#include <cstring>

extern "C" {
int elektron_mldsa44_verify(const uint8_t*, const uint8_t*, size_t, const uint8_t*, size_t, const uint8_t*);
int elektron_mldsa44_keypair_from_seed(uint8_t*, uint8_t*, const uint8_t*);
int elektron_mldsa44_sign_deterministic(uint8_t*, const uint8_t*, size_t, const uint8_t*, size_t, const uint8_t*);
int elektron_slh128s_verify(const uint8_t*, size_t, const uint8_t*, size_t, const uint8_t*, size_t, const uint8_t*);
int elektron_slh128s_keypair_from_seed(uint8_t*, uint8_t*, const uint8_t*);
size_t elektron_slh128s_sign_deterministic(uint8_t*, const uint8_t*, size_t, const uint8_t*, size_t, const uint8_t*);
}

namespace pq {

static const SuiteInfo ML_INFO{1312, 2420, 32, 2560, "ElektronNet/DOA-PQ/v2/leaf/ML-DSA-44", "ElektronNet/DOA-PQ/v2/ml-dsa-44/sighash"};
static const SuiteInfo SLH_INFO{32, 7856, 48, 64, "ElektronNet/DOA-PQ/v2/leaf/SLH-DSA-SHA2-128s", "ElektronNet/DOA-PQ/v2/slh-sha2-128s/sighash"};

const SuiteInfo& Info(Suite suite)
{
    return suite == Suite::ML_DSA_44 ? ML_INFO : SLH_INFO;
}

static const uint8_t* ctx_ptr() { return reinterpret_cast<const uint8_t*>(SIGN_CONTEXT); }
static constexpr size_t CTX_LEN = sizeof(SIGN_CONTEXT) - 1;

bool Verify(Suite suite, std::span<const uint8_t> pk, std::span<const uint8_t> msg, std::span<const uint8_t> sig)
{
    const SuiteInfo& info = Info(suite);
    if (pk.size() != info.pk_size || sig.size() != info.sig_size) return false;
    if (suite == Suite::ML_DSA_44) {
        return elektron_mldsa44_verify(sig.data(), msg.data(), msg.size(), ctx_ptr(), CTX_LEN, pk.data()) != 0;
    }
    return elektron_slh128s_verify(sig.data(), sig.size(), msg.data(), msg.size(), ctx_ptr(), CTX_LEN, pk.data()) != 0;
}

bool KeyFromSeed(Suite suite, std::span<const uint8_t> seed, std::span<uint8_t> pk_out, std::span<uint8_t> sk_out)
{
    const SuiteInfo& info = Info(suite);
    if (seed.size() != info.seed_size || pk_out.size() != info.pk_size || sk_out.size() != info.sk_size) return false;
    if (suite == Suite::ML_DSA_44) return elektron_mldsa44_keypair_from_seed(pk_out.data(), sk_out.data(), seed.data()) != 0;
    return elektron_slh128s_keypair_from_seed(pk_out.data(), sk_out.data(), seed.data()) != 0;
}

size_t SignDeterministic(Suite suite, std::span<const uint8_t> sk, std::span<const uint8_t> msg, std::span<uint8_t> sig_out)
{
    const SuiteInfo& info = Info(suite);
    if (sk.size() != info.sk_size || sig_out.size() != info.sig_size) return 0;
    if (suite == Suite::ML_DSA_44) {
        return elektron_mldsa44_sign_deterministic(sig_out.data(), msg.data(), msg.size(), ctx_ptr(), CTX_LEN, sk.data()) != 0 ? info.sig_size : 0;
    }
    return elektron_slh128s_sign_deterministic(sig_out.data(), msg.data(), msg.size(), ctx_ptr(), CTX_LEN, sk.data());
}

} // namespace pq
