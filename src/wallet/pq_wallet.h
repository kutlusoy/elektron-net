// Copyright (c) 2026 The Elektron Net developers
// Distributed under the MIT software license, see the accompanying
// file COPYING or http://www.opensource.org/licenses/mit-license.php.

#ifndef ELEKTRON_WALLET_PQ_WALLET_H
#define ELEKTRON_WALLET_PQ_WALLET_H

#include <addresstype.h>
#include <consensus/amount.h>
#include <crypto/pq/pq_sigs.h>
#include <policy/feerate.h>
#include <primitives/transaction.h>
#include <script/pq.h>
#include <sync.h>
#include <uint256.h>
#include <util/result.h>
#include <wallet/crypter.h>

#include <array>
#include <cstdint>
#include <map>
#include <span>
#include <string>
#include <vector>

namespace wallet {
class CWallet;
class WalletBatch;

/** Addresses derived ahead of the first unused index, so that incoming payments are recognized while the wallet is locked. */
inline constexpr uint32_t PQ_DEFAULT_LOOKAHEAD = 20;
inline constexpr uint32_t PQ_MAX_LOOKAHEAD = 1000;
inline constexpr size_t PQ_SEED_SIZE = 32;

/** Persistent PQ state of a wallet (EIP-2). Guarded by CWallet::cs_wallet. */
struct PQWalletData {
    bool has_seed{false};
    bool seed_crypted{false};
    std::vector<unsigned char> seed_crypted_data;
    CKeyingMaterial seed_plain;
    uint32_t next_index{0};
    std::map<std::vector<unsigned char>, uint32_t> programs; // 40-byte program -> index
};

/** Key material of one PQ output, derived from the wallet seed. */
struct PQLeaves {
    std::array<uint8_t, pq::LOCATOR_SIZE> locator{};
    std::vector<uint8_t> pk_ml, pk_slh;
    CKeyingMaterial sk_ml, sk_slh;
    uint256 leaf_ml, leaf_slh;
    std::vector<unsigned char> program;
};

/** Derivation of the EIP-2 wallet keys: HKDF-SHA256 over the wallet seed, bound to the genesis hash. */
class PQDeriver
{
    CKeyingMaterial m_prk;
    std::array<uint8_t, 32> m_k_tag{};
    pq::Genesis m_genesis;

public:
    PQDeriver(std::span<const unsigned char> seed, const pq::Genesis& genesis);
    ~PQDeriver();
    std::array<uint8_t, pq::LOCATOR_SIZE> Locator(uint64_t index) const;
    PQLeaves Derive(uint64_t index) const;
    const pq::Genesis& Genesis() const { return m_genesis; }
};

bool PQHasSeed(const CWallet& wallet);

/** Stores a seed (generated when `seed` is empty) and derives the lookahead window. */
util::Result<void> PQSetupSeed(CWallet& wallet, std::span<const unsigned char> seed, uint32_t lookahead);

/** Exports the seed. Requires an unlocked wallet. */
util::Result<CKeyingMaterial> PQGetSeed(CWallet& wallet);

/** Next unused PQ address. Creates the seed on first use. */
util::Result<CTxDestination> PQGetNewDestination(CWallet& wallet, const std::string& label);

/** True if the script is a PQ program derived by this wallet. */
bool PQIsMineScript(const CWallet& wallet, const CScript& script);

/** Called from CWallet::EncryptWallet with the plain master key. */
bool PQEncryptSeed(CWallet& wallet, const CKeyingMaterial& master_key, WalletBatch& batch);

struct PQCoin {
    COutPoint outpoint;
    CTxOut txout;
    uint32_t index;
    int depth;
};

std::vector<PQCoin> PQListUnspent(const CWallet& wallet);

/** True if the output pays to a program of this wallet. */
bool PQOwnsOutpoint(const CWallet& wallet, const COutPoint& outpoint);

struct PQSendResult {
    CTransactionRef tx;
    CAmount fee;
    bool standby;
};

/** Builds, signs, verifies and commits a transaction paying `dests` from PQ coins. Change goes to a new PQ address. */
util::Result<PQSendResult> PQSend(CWallet& wallet, const std::vector<std::pair<CTxDestination, CAmount>>& dests,
                                  const CFeeRate& feerate, bool subtract_fee_from_first,
                                  const std::vector<COutPoint>* only_coins = nullptr, bool commit = true);

/** A PQ seed that follows from the private key at index 0 of a receive chain of the wallet, for example 84h/1370h/0h/0 or 84h/0h/0h/0. */
struct PQSeedCandidate {
    std::string path;
    bool active;
    CKeyingMaterial seed;
};

/** All seeds the wallet keys lead to, the active receive chain first. Needs an unlocked wallet. */
std::vector<PQSeedCandidate> PQSeedCandidates(CWallet& wallet);

} // namespace wallet

#endif // ELEKTRON_WALLET_PQ_WALLET_H
