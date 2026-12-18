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
#include <memory>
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
    /** Set by a seed import that could not be completed from the UTXO set yet. Survives restarts, cleared by a completed scan. */
    bool recovery_pending{false};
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

/** With `request_recovery` the pending recovery flag is written in the same transaction as seed, window and index. A wallet whose earlier import left a recovery pending resumes it without replacing the seed. */
/** Stores a seed (generated when `seed` is empty) and derives the lookahead window. */
util::Result<void> PQSetupSeed(CWallet& wallet, std::span<const unsigned char> seed, uint32_t lookahead, bool request_recovery = false);

/** Exports the seed. Requires an unlocked wallet. */
util::Result<CKeyingMaterial> PQGetSeed(CWallet& wallet);

/** Next unused PQ address. Creates the seed on first use. */
util::Result<CTxDestination> PQGetNewDestination(CWallet& wallet, const std::string& label);

/** True if the script is a PQ program derived by this wallet. */
bool PQIsMineScript(const CWallet& wallet, const CScript& script);

/** Recognises PQ outputs of this wallet at any index, independent of the lookahead window.
 *  The index is read from the locator, the recognition tag is only a filter, and the wallet claims a program only when the complete
 *  program derived for that index equals it. Cost per output is one HMAC for a foreign program and one key derivation for an own one. */
class PQRecoverer
{
    std::unique_ptr<PQDeriver> m_deriver;
    CWallet& m_wallet;

public:
    /** Usable only if the wallet has a seed and (when encrypted) is unlocked. */
    explicit PQRecoverer(CWallet& wallet);
    bool Usable() const { return m_deriver != nullptr; }
    enum class Result { FOREIGN, RECOVERED, FAILED };
    /** FOREIGN: not an output of this wallet (or already known). RECOVERED: verified and stored. FAILED: verified as ours but the write failed, never a negative ownership result. */
    Result Claim(const CScript& script) EXCLUSIVE_LOCKS_REQUIRED(m_wallet.cs_wallet);
};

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

} // namespace wallet

#endif // ELEKTRON_WALLET_PQ_WALLET_H
