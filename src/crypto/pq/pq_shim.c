// Plain C entry points over the vendored ML-DSA-44 and SLH-DSA-SHA2-128s code.
#include "mldsa-native/mldsa_native.h"
#include "slhdsa-c/slh_dsa.h"
#include <string.h>

#define MLDSA44_CTX_MAX 255

int elektron_mldsa44_verify(const uint8_t* sig, const uint8_t* msg, size_t msg_len,
                            const uint8_t* ctx, size_t ctx_len, const uint8_t* pk)
{
    return PQCP_MLDSA_NATIVE_MLDSA44_verify(sig, msg, msg_len, ctx, ctx_len, pk) == 0;
}

int elektron_mldsa44_keypair_from_seed(uint8_t* pk, uint8_t* sk, const uint8_t* seed)
{
    return PQCP_MLDSA_NATIVE_MLDSA44_keypair_internal(pk, sk, seed) == 0;
}

// Deterministic signing (rnd = 0) for tests and reference vectors. Nodes never sign.
int elektron_mldsa44_sign_deterministic(uint8_t* sig, const uint8_t* msg, size_t msg_len,
                                        const uint8_t* ctx, size_t ctx_len, const uint8_t* sk)
{
    uint8_t pre[2 + MLDSA44_CTX_MAX];
    uint8_t rnd[32];
    if (ctx_len > MLDSA44_CTX_MAX) return 0;
    pre[0] = 0;
    pre[1] = (uint8_t)ctx_len;
    if (ctx_len) memcpy(pre + 2, ctx, ctx_len);
    memset(rnd, 0, sizeof(rnd));
    return PQCP_MLDSA_NATIVE_MLDSA44_signature_internal(sig, msg, msg_len, pre, 2 + ctx_len, rnd, sk, 0) == 0;
}

int elektron_slh128s_verify(const uint8_t* sig, size_t sig_len, const uint8_t* msg, size_t msg_len,
                            const uint8_t* ctx, size_t ctx_len, const uint8_t* pk)
{
    return slh_verify(msg, msg_len, sig, sig_len, ctx, ctx_len, pk, &slh_dsa_sha2_128s) == 1;
}

int elektron_slh128s_keypair_from_seed(uint8_t* pk, uint8_t* sk, const uint8_t* seed48)
{
    return slh_keygen_internal(sk, pk, seed48, seed48 + 16, seed48 + 32, &slh_dsa_sha2_128s) == 0;
}

size_t elektron_slh128s_sign_deterministic(uint8_t* sig, const uint8_t* msg, size_t msg_len,
                                           const uint8_t* ctx, size_t ctx_len, const uint8_t* sk)
{
    return slh_sign(sig, msg, msg_len, ctx, ctx_len, sk, NULL, &slh_dsa_sha2_128s);
}
