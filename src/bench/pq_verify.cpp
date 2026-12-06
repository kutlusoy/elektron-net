// Copyright (c) 2026-present The Elektron Net developers
// Distributed under the MIT software license, see the accompanying
// file COPYING or http://www.opensource.org/licenses/mit-license.php.

// Cost of verifying the signatures of a full block of EIP-0002 (DOA-PQ) payments inside the
// node: SLH-DSA-SHA2-128s checks run in the CCheckQueue that validation uses for script
// checks. Only built with -DBUILD_PQ_BENCH=ON. The verifier is the SPHINCS+ reference code
// (sha2-128s-simple, src/bench/sphincsplus); it is a measurement tool, not consensus code.

#include <bench/bench.h>
#include <checkqueue.h>
#include <common/system.h>

#include <cstddef>
#include <cstdint>
#include <memory>
#include <optional>
#include <vector>

extern "C" {
#include <bench/sphincsplus/api.h>
}

namespace {
constexpr size_t SIGNATURES_PER_BLOCK{469}; // one-input payments in 4,000,000 WU
constexpr unsigned int QUEUE_BATCH_SIZE{8};

struct PQCheck {
    const unsigned char* sig;
    const unsigned char* msg;
    const unsigned char* pk;
    std::optional<int> operator()() const
    {
        if (crypto_sign_verify(sig, CRYPTO_BYTES, msg, 32, pk) == 0) return std::nullopt;
        return 1;
    }
};

struct Fixture {
    unsigned char pk[CRYPTO_PUBLICKEYBYTES];
    unsigned char msg[32]{7};
    std::vector<unsigned char> sig = std::vector<unsigned char>(CRYPTO_BYTES);
    Fixture()
    {
        unsigned char sk[CRYPTO_SECRETKEYBYTES];
        unsigned char seed[CRYPTO_SEEDBYTES]{1};
        crypto_sign_seed_keypair(pk, sk, seed);
        size_t len{0};
        crypto_sign_signature(sig.data(), &len, msg, sizeof(msg), sk);
    }
};

void RunBlock(benchmark::Bench& bench, size_t signatures, int worker_threads)
{
    Fixture f;
    CCheckQueue<PQCheck> queue{QUEUE_BATCH_SIZE, worker_threads};
    bench.minEpochIterations(3).batch(signatures).unit("sig").run([&] {
        CCheckQueueControl<PQCheck> control(queue);
        std::vector<PQCheck> checks(signatures, PQCheck{f.sig.data(), f.msg, f.pk});
        control.Add(std::move(checks));
        auto result = control.Complete();
        assert(!result.has_value());
    });
}
} // namespace

static void PQVerifyBlockMainThread(benchmark::Bench& bench) { RunBlock(bench, SIGNATURES_PER_BLOCK, 0); }
static void PQVerifyBlockTwoThreads(benchmark::Bench& bench) { RunBlock(bench, SIGNATURES_PER_BLOCK, 1); }
static void PQVerifyBlockAllCores(benchmark::Bench& bench) { RunBlock(bench, SIGNATURES_PER_BLOCK, std::max(0, GetNumCores() - 1)); }

BENCHMARK(PQVerifyBlockMainThread);
BENCHMARK(PQVerifyBlockTwoThreads);
BENCHMARK(PQVerifyBlockAllCores);
