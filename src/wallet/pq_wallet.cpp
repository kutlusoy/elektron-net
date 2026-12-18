// Copyright (c) 2026 The Elektron Net developers
// Distributed under the MIT software license, see the accompanying
// file COPYING or http://www.opensource.org/licenses/mit-license.php.

#include <wallet/pq_wallet.h>

#include <chainparams.h>
#include <crypto/hmac_sha256.h>
#include <hash.h>
#include <policy/policy.h>
#include <random.h>
#include <script/interpreter.h>
#include <script/descriptor.h>
#include <script/script.h>
#include <script/signingprovider.h>
#include <util/rbf.h>
#include <wallet/receive.h>
#include <wallet/scriptpubkeyman.h>
#include <wallet/spend.h>
#include <wallet/wallet.h>
#include <wallet/walletdb.h>

#include <algorithm>
#include <functional>
#include <limits>
#include <optional>
#include <set>

namespace wallet {
namespace {

constexpr char HKDF_SALT[] = "ElektronNet/DOA-PQ/v2";

std::span<const unsigned char> Str(const char* s)
{
    return {reinterpret_cast<const unsigned char*>(s), strlen(s)};
}

// results live in secure memory, the hash state is cleansed before it leaves scope
CKeyingMaterial HmacSha256(std::span<const unsigned char> key, std::span<const unsigned char> a,
                           std::span<const unsigned char> b = {}, std::span<const unsigned char> c = {})
{
    CHMAC_SHA256 h(key.data(), key.size());
    h.Write(a.data(), a.size());
    h.Write(b.data(), b.size());
    h.Write(c.data(), c.size());
    CKeyingMaterial out(CHMAC_SHA256::OUTPUT_SIZE);
    h.Finalize(out.data());
    memory_cleanse(&h, sizeof(h));
    return out;
}

CKeyingMaterial HkdfExpand(std::span<const unsigned char> prk, std::span<const unsigned char> info, size_t n)
{
    CKeyingMaterial out;
    CKeyingMaterial t;
    for (unsigned char i = 1; out.size() < n; ++i) {
        const unsigned char counter[1] = {i};
        t = HmacSha256(prk, t, info, counter);
        out.insert(out.end(), t.begin(), t.end());
    }
    out.resize(n);
    return out;
}

pq::Genesis ChainGenesis()
{
    return pq::GenesisBytes(Params().GenesisBlock().GetHash());
}

uint256 SeedIV()
{
    HashWriter w;
    w << std::string("elektron-pq-seed");
    return w.GetHash();
}

/** Program of a 42-byte `OP_2 <40 bytes>` script, or empty. */
std::vector<unsigned char> ProgramOf(const CScript& script)
{
    int version;
    std::vector<unsigned char> program;
    if (!script.IsWitnessProgram(version, program) || version != 2 || program.size() != pq::PROGRAM_SIZE) return {};
    return program;
}

} // namespace

PQDeriver::PQDeriver(std::span<const unsigned char> seed, const pq::Genesis& genesis) : m_genesis(genesis)
{
    const auto prk = HmacSha256(Str(HKDF_SALT), seed);
    m_prk.assign(prk.begin(), prk.end());
    const auto k = HkdfExpand(m_prk, Str("ElektronNet/DOA-PQ/v2/recognition"), 32);
    std::copy(k.begin(), k.end(), m_k_tag.begin());
}

PQDeriver::~PQDeriver()
{
    memory_cleanse(m_k_tag.data(), m_k_tag.size());
}

std::array<uint8_t, pq::LOCATOR_SIZE> PQDeriver::Locator(uint64_t index) const
{
    std::array<uint8_t, pq::LOCATOR_SIZE> l{};
    for (int i = 0; i < 6; ++i) l[i] = (index >> (8 * (5 - i))) & 0xff;
    const auto tag = HmacSha256(m_k_tag, Str("DOA-R64"), std::span<const unsigned char>(l.data(), 6));
    l[6] = tag[0];
    l[7] = tag[1];
    return l;
}

PQLeaves PQDeriver::Derive(uint64_t index) const
{
    PQLeaves r;
    r.locator = Locator(index);
    auto info = [&](const char* label) {
        std::vector<unsigned char> v(Str(label).begin(), Str(label).end());
        v.insert(v.end(), m_genesis.begin(), m_genesis.end());
        v.insert(v.end(), r.locator.begin(), r.locator.end());
        return v;
    };
    const auto& ml = pq::Info(pq::Suite::ML_DSA_44);
    const auto& slh = pq::Info(pq::Suite::SLH_DSA_SHA2_128S);
    const auto seed_ml = HkdfExpand(m_prk, info("ElektronNet/DOA-PQ/v2/primary"), ml.seed_size);
    const auto seed_slh = HkdfExpand(m_prk, info("ElektronNet/DOA-PQ/v2/standby"), slh.seed_size);
    r.pk_ml.resize(ml.pk_size);
    r.sk_ml.resize(ml.sk_size);
    r.pk_slh.resize(slh.pk_size);
    r.sk_slh.resize(slh.sk_size);
    if (!pq::KeyFromSeed(pq::Suite::ML_DSA_44, seed_ml, r.pk_ml, r.sk_ml) ||
        !pq::KeyFromSeed(pq::Suite::SLH_DSA_SHA2_128S, seed_slh, r.pk_slh, r.sk_slh)) {
        throw std::runtime_error("PQ key derivation failed");
    }
    r.leaf_ml = pq::LeafHash(pq::Suite::ML_DSA_44, m_genesis, r.locator, r.pk_ml);
    r.leaf_slh = pq::LeafHash(pq::Suite::SLH_DSA_SHA2_128S, m_genesis, r.locator, r.pk_slh);
    const uint256 root = pq::BranchHash(r.leaf_ml, r.leaf_slh);
    r.program.assign(r.locator.begin(), r.locator.end());
    r.program.insert(r.program.end(), root.begin(), root.end());
    return r;
}

bool PQHasSeed(const CWallet& wallet)
{
    LOCK(wallet.cs_wallet);
    return wallet.m_pq.has_seed;
}

namespace {

/** Plain seed, decrypting when needed. Fails while the wallet is locked. */
bool GetSeed(const CWallet& wallet, CKeyingMaterial& seed) EXCLUSIVE_LOCKS_REQUIRED(wallet.cs_wallet)
{
    AssertLockHeld(wallet.cs_wallet);
    const auto& d = wallet.m_pq;
    if (!d.has_seed) return false;
    if (!d.seed_crypted) {
        seed = d.seed_plain;
        return true;
    }
    return wallet.WithEncryptionKey([&](const CKeyingMaterial& key) {
        return DecryptSecret(key, d.seed_crypted_data, SeedIV(), seed);
    });
}

/** Index that has neither been handed out nor received funds, or a value above the 32-bit range when the space is exhausted. */
uint64_t FirstUnusedIndex(const CWallet& wallet) EXCLUSIVE_LOCKS_REQUIRED(wallet.cs_wallet)
{
    AssertLockHeld(wallet.cs_wallet);
    uint64_t next = wallet.m_pq.next_index;
    for (const auto& [txid, wtx] : wallet.mapWallet) {
        for (const CTxOut& out : wtx.tx->vout) {
            const auto prog = ProgramOf(out.scriptPubKey);
            if (prog.empty()) continue;
            const auto it = wallet.m_pq.programs.find(prog);
            if (it != wallet.m_pq.programs.end()) next = std::max<uint64_t>(next, uint64_t{it->second} + 1);
        }
    }
    return next;
}

/** Programs to register in one step: the program at `index` (if given) and the window after it. */
struct PQNewPrograms {
    std::vector<std::pair<uint32_t, std::vector<unsigned char>>> entries;
};

/** Derives the programs of the window [from, to) that the wallet does not know yet. Only the window is derived, never the indices below it. */
PQNewPrograms DeriveWindow(const CWallet& wallet, const PQDeriver& deriver, uint64_t from, uint64_t to) EXCLUSIVE_LOCKS_REQUIRED(wallet.cs_wallet)
{
    AssertLockHeld(wallet.cs_wallet);
    PQNewPrograms out;
    std::set<uint32_t> known;
    for (const auto& [p, i] : wallet.m_pq.programs) known.insert(i);
    to = std::min<uint64_t>(to, uint64_t{std::numeric_limits<uint32_t>::max()} + 1);
    for (uint64_t i = from; i < to; ++i) {
        if (known.count(static_cast<uint32_t>(i))) continue;
        out.entries.emplace_back(static_cast<uint32_t>(i), deriver.Derive(i).program);
    }
    return out;
}

/** Writes the new programs, the next index and optionally the seed in ONE database transaction. The in-memory state changes only after the commit,
 *  so a failed write leaves memory and database as they were and the call can be repeated. */
util::Result<void> PersistAtomically(CWallet& wallet, const PQNewPrograms& add, std::optional<uint32_t> next_index,
                                     const std::function<bool(WalletBatch&)>& extra = {}) EXCLUSIVE_LOCKS_REQUIRED(wallet.cs_wallet)
{
    AssertLockHeld(wallet.cs_wallet);
    WalletBatch batch(wallet.GetDatabase());
    if (!batch.TxnBegin()) return util::Error{Untranslated("Failed to start the database transaction for the PQ state")};
    bool ok = !extra || extra(batch);
    for (const auto& [index, program] : add.entries) {
        if (!ok) break;
        ok = batch.WritePQProgram(index, program);
    }
    if (ok && next_index) ok = batch.WritePQNext(*next_index);
    if (!ok) {
        batch.TxnAbort();
        return util::Error{Untranslated("Failed to write the PQ state, nothing was changed")};
    }
    if (!batch.TxnCommit()) return util::Error{Untranslated("Failed to commit the PQ state, nothing was changed")};
    for (const auto& [index, program] : add.entries) wallet.m_pq.programs[program] = index;
    if (next_index) wallet.m_pq.next_index = *next_index;
    return {};
}

} // namespace

namespace {
// The PQ seed follows from the master key (BIP32 depth 0): a hardened child at m/2'/0' (EIP-2, derivation version 0), independent of
// coin type, account, chain and index, so no key that appears on the chain leads to it. A wallet restored from its mnemonic or master
// extended private key finds its PQ coins again without a separate backup.
void WipeChainCode(CExtKey& key)
{
    memory_cleanse(key.chaincode.data(), key.chaincode.size());
}

std::optional<CKeyingMaterial> SeedFromMaster(const CExtKey& master)
{
    CExtKey k1, k2;
    std::optional<CKeyingMaterial> result;
    if (master.Derive(k1, 2 | 0x80000000U) && k1.Derive(k2, 0x80000000U)) {
        result = HmacSha256(Str("ElektronNet/DOA-PQ/v2/master-key"), std::span<const unsigned char>{UCharCast(k2.key.data()), k2.key.size()});
    }
    WipeChainCode(k1);
    WipeChainCode(k2);
    return result;
}

// The seed of the one master key the wallet holds, whatever its classical descriptors look like (active or not, any address type).
// Several different master keys are refused: the wallet does not guess which one the PQ coins belong to.
util::Result<CKeyingMaterial> WalletDerivedSeed(CWallet& wallet) EXCLUSIVE_LOCKS_REQUIRED(wallet.cs_wallet)
{
    std::vector<CKeyingMaterial> seeds;
    for (auto* spk : wallet.GetAllScriptPubKeyMans()) {
        auto* spkm = dynamic_cast<DescriptorScriptPubKeyMan*>(spk);
        if (!spkm) continue;
        auto masters = spkm->GetMasterExtKeys();
        for (CExtKey& master : masters) {
            auto seed = SeedFromMaster(master);
            WipeChainCode(master);
            if (seed && std::find(seeds.begin(), seeds.end(), *seed) == seeds.end()) seeds.push_back(std::move(*seed));
        }
    }
    if (seeds.empty()) return util::Error{Untranslated("This wallet has no master key to derive a PQ seed from. Import a PQ seed with importpqseed <seed>")};
    if (seeds.size() > 1) return util::Error{Untranslated("This wallet holds more than one master key, so the PQ seed is ambiguous. Import the PQ seed you mean with importpqseed <seed>")};
    return std::move(seeds.front());
}
} // namespace

util::Result<void> PQSetupSeed(CWallet& wallet, std::span<const unsigned char> seed_in, uint32_t lookahead, bool request_recovery)
{
    LOCK(wallet.cs_wallet);
    if (wallet.IsWalletFlagSet(WALLET_FLAG_DISABLE_PRIVATE_KEYS)) return util::Error{Untranslated("Private keys are disabled for this wallet")};
    if (wallet.m_pq.has_seed) {
        if (request_recovery && wallet.m_pq.recovery_pending) {
            if (!seed_in.empty()) {
                CKeyingMaterial existing;
                if (!GetSeed(wallet, existing)) return util::Error{Untranslated("Please enter the wallet passphrase with walletpassphrase first")};
                if (existing.size() != seed_in.size() || !std::equal(existing.begin(), existing.end(), seed_in.begin())) {
                    return util::Error{Untranslated("This wallet has a different PQ seed with a pending recovery")};
                }
            }
            return {};
        }
        return util::Error{Untranslated("This wallet already has a PQ seed")};
    }
    if (wallet.HasEncryptionKeys() && wallet.IsLocked()) return util::Error{Untranslated("Please enter the wallet passphrase with walletpassphrase first")};
    if (!seed_in.empty() && seed_in.size() != PQ_SEED_SIZE) return util::Error{Untranslated("The PQ seed must be 32 bytes")};
    if (lookahead == 0 || lookahead > PQ_MAX_LOOKAHEAD) return util::Error{Untranslated("lookahead out of range")};

    CKeyingMaterial seed;
    if (seed_in.empty()) {
        auto derived = WalletDerivedSeed(wallet);
        if (!derived) return util::Error{util::ErrorString(derived)};
        seed = std::move(*derived);
    } else {
        seed.assign(seed_in.begin(), seed_in.end());
    }

    std::vector<unsigned char> crypted;
    const bool encrypted = wallet.HasEncryptionKeys();
    if (encrypted && !wallet.WithEncryptionKey([&](const CKeyingMaterial& key) { return EncryptSecret(key, seed, SeedIV(), crypted); })) {
        return util::Error{Untranslated("Failed to encrypt the PQ seed")};
    }
    const PQDeriver deriver(seed, ChainGenesis());
    const PQNewPrograms window = DeriveWindow(wallet, deriver, 0, lookahead);
    // seed, first window and next index are written together: a failure leaves a wallet without seed, and the import can be repeated
    auto res = PersistAtomically(wallet, window, 0, [&](WalletBatch& batch) {
        const bool seed_ok = encrypted ? batch.WritePQSeed(true, crypted) : batch.WritePQSeed(false, std::vector<unsigned char>(seed.begin(), seed.end()));
        return seed_ok && (!request_recovery || batch.WritePQRecovery(true));
    });
    if (!res) return res;
    wallet.m_pq.seed_crypted = encrypted;
    if (encrypted) {
        wallet.m_pq.seed_crypted_data = crypted;
    } else {
        wallet.m_pq.seed_plain = seed;
    }
    wallet.m_pq.has_seed = true;
    if (request_recovery) wallet.m_pq.recovery_pending = true;
    return {};
}

PQRecoverer::PQRecoverer(CWallet& wallet) : m_wallet(wallet)
{
    LOCK(wallet.cs_wallet);
    if (!wallet.m_pq.has_seed) return;
    CKeyingMaterial seed;
    if (!GetSeed(wallet, seed)) return;
    m_deriver = std::make_unique<PQDeriver>(seed, ChainGenesis());
}

PQRecoverer::Result PQRecoverer::Claim(const CScript& script)
{
    AssertLockHeld(m_wallet.cs_wallet);
    if (!m_deriver) return Result::FOREIGN;
    const auto program = ProgramOf(script);
    if (program.empty() || m_wallet.m_pq.programs.count(program)) return Result::FOREIGN;
    uint64_t index{0};
    for (size_t i = 0; i < 6; ++i) index = (index << 8) | program[i];
    if (index > std::numeric_limits<uint32_t>::max()) return Result::FOREIGN;
    const auto locator = m_deriver->Locator(index);
    if (!std::equal(locator.begin(), locator.end(), program.begin())) return Result::FOREIGN;
    if (m_deriver->Derive(index).program != program) return Result::FOREIGN;
    PQNewPrograms add;
    add.entries.emplace_back(static_cast<uint32_t>(index), program);
    // next_index stays: a recovered output is not a handed-out address, FirstUnusedIndex accounts for it through the wallet transactions
    return PersistAtomically(m_wallet, add, std::nullopt) ? Result::RECOVERED : Result::FAILED;
}

util::Result<CKeyingMaterial> PQGetSeed(CWallet& wallet)
{
    LOCK(wallet.cs_wallet);
    if (!wallet.m_pq.has_seed) return util::Error{Untranslated("This wallet has no PQ seed")};
    CKeyingMaterial seed;
    if (!GetSeed(wallet, seed)) return util::Error{Untranslated("Please enter the wallet passphrase with walletpassphrase first")};
    return seed;
}

util::Result<CTxDestination> PQGetNewDestination(CWallet& wallet, const std::string& label)
{
    LOCK(wallet.cs_wallet);
    if (!wallet.m_pq.has_seed) {
        auto r = PQSetupSeed(wallet, {}, PQ_DEFAULT_LOOKAHEAD);
        if (!r) return util::Error{util::ErrorString(r)};
    }
    CKeyingMaterial seed;
    if (!GetSeed(wallet, seed)) return util::Error{Untranslated("Please enter the wallet passphrase with walletpassphrase first")};
    const PQDeriver deriver(seed, ChainGenesis());
    const uint64_t first = FirstUnusedIndex(wallet);
    if (first > std::numeric_limits<uint32_t>::max()) return util::Error{Untranslated("The PQ index space of this wallet is exhausted")};
    const uint32_t index = static_cast<uint32_t>(first);
    const auto leaves = deriver.Derive(index);
    PQNewPrograms add = DeriveWindow(wallet, deriver, uint64_t{index} + 1, uint64_t{index} + 1 + PQ_DEFAULT_LOOKAHEAD);
    if (!wallet.m_pq.programs.count(leaves.program)) add.entries.emplace_back(index, leaves.program);
    if (auto r = PersistAtomically(wallet, add, static_cast<uint32_t>(std::min<uint64_t>(uint64_t{index} + 1, std::numeric_limits<uint32_t>::max()))); !r) {
        return util::Error{util::ErrorString(r)};
    }
    const CTxDestination dest = WitnessUnknown{2, leaves.program};
    wallet.SetAddressBook(dest, label, AddressPurpose::RECEIVE);
    return dest;
}

bool PQIsMineScript(const CWallet& wallet, const CScript& script)
{
    AssertLockHeld(wallet.cs_wallet);
    if (wallet.m_pq.programs.empty()) return false;
    const auto program = ProgramOf(script);
    return !program.empty() && wallet.m_pq.programs.count(program) > 0;
}

bool PQEncryptSeed(CWallet& wallet, const CKeyingMaterial& master_key, WalletBatch& batch)
{
    AssertLockHeld(wallet.cs_wallet);
    auto& d = wallet.m_pq;
    if (!d.has_seed || d.seed_crypted) return true;
    std::vector<unsigned char> crypted;
    if (!EncryptSecret(master_key, d.seed_plain, SeedIV(), crypted)) return false;
    if (!batch.WritePQSeed(true, crypted)) return false;
    d.seed_crypted = true;
    d.seed_crypted_data = crypted;
    memory_cleanse(d.seed_plain.data(), d.seed_plain.size());
    d.seed_plain.clear();
    return true;
}

std::vector<PQCoin> PQListUnspent(const CWallet& wallet)
{
    AssertLockHeld(wallet.cs_wallet);
    std::vector<PQCoin> coins;
    for (const auto& [txid, wtx] : wallet.mapWallet) {
        const int depth = wallet.GetTxDepthInMainChain(wtx);
        if (depth < 0) continue;
        if (wtx.IsCoinBase() && wallet.GetTxBlocksToMaturity(wtx) > 0) continue;
        if (depth == 0 && !CachedTxIsTrusted(wallet, wtx)) continue;
        for (uint32_t n = 0; n < wtx.tx->vout.size(); ++n) {
            const CTxOut& out = wtx.tx->vout[n];
            const auto program = ProgramOf(out.scriptPubKey);
            if (program.empty()) continue;
            const auto it = wallet.m_pq.programs.find(program);
            if (it == wallet.m_pq.programs.end()) continue;
            // an output recovered from the UTXO set sits in a partial transaction that names the real outpoint
            const COutPoint op = CWallet::IsRecoveredPartial(*wtx.tx) ? wtx.tx->vin[0].prevout : COutPoint(wtx.GetHash(), n);
            if (wallet.IsSpent(op)) continue;
            coins.push_back({op, out, it->second, depth});
        }
    }
    return coins;
}

bool PQOwnsOutpoint(const CWallet& wallet, const COutPoint& outpoint)
{
    AssertLockHeld(wallet.cs_wallet);
    if (wallet.m_pq.programs.empty()) return false;
    const auto txo = wallet.GetTXO(outpoint);
    CScript script;
    if (txo) {
        script = txo->GetTxOut().scriptPubKey;
    } else {
        const CWalletTx* wtx = wallet.GetWalletTx(outpoint.hash);
        if (!wtx || outpoint.n >= wtx->tx->vout.size()) return false;
        script = wtx->tx->vout[outpoint.n].scriptPubKey;
    }
    const auto program = ProgramOf(script);
    return !program.empty() && wallet.m_pq.programs.count(program) > 0;
}

namespace {

size_t WitnessSize(pq::Suite suite)
{
    const auto& i = pq::Info(suite);
    auto cs = [](size_t n) { return GetSizeOfCompactSize(n); };
    return cs(3) + cs(i.pk_size) + i.pk_size + cs(i.sig_size) + i.sig_size + cs(32) + 32;
}

int64_t EstimateVsize(size_t n_in, const std::vector<CTxOut>& outs, pq::Suite suite)
{
    size_t base = 4 + GetSizeOfCompactSize(n_in) + n_in * 41 + GetSizeOfCompactSize(outs.size()) + 4;
    for (const auto& o : outs) base += 8 + GetSizeOfCompactSize(o.scriptPubKey.size()) + o.scriptPubKey.size();
    const int64_t weight = int64_t(base) * WITNESS_SCALE_FACTOR + 2 + int64_t(n_in) * WitnessSize(suite);
    return (weight + WITNESS_SCALE_FACTOR - 1) / WITNESS_SCALE_FACTOR;
}

} // namespace

util::Result<PQSendResult> PQSend(CWallet& wallet, const std::vector<std::pair<CTxDestination, CAmount>>& dests,
                                  const CFeeRate& feerate, bool subtract_fee_from_first,
                                  const std::vector<COutPoint>* only_coins, bool commit)
{
    LOCK(wallet.cs_wallet);
    const auto& consensus = Params().GetConsensus();
    const int height = wallet.GetLastBlockHeight() + 1;
    if (!consensus.PQEnforcedAt(height)) return util::Error{Untranslated("PQ outputs are not active yet")};
    const bool standby = consensus.PQStandbyAt(height);
    const pq::Suite suite = standby ? pq::Suite::SLH_DSA_SHA2_128S : pq::Suite::ML_DSA_44;
    if (dests.empty()) return util::Error{Untranslated("No recipients")};
    if (!wallet.m_pq.has_seed) return util::Error{Untranslated("This wallet has no PQ seed")};
    CKeyingMaterial seed;
    if (!GetSeed(wallet, seed)) return util::Error{Untranslated("Please enter the wallet passphrase with walletpassphrase first")};

    CAmount target = 0;
    std::vector<CTxOut> outs;
    for (const auto& [dest, amount] : dests) {
        if (amount <= 0) return util::Error{Untranslated("Invalid amount")};
        outs.emplace_back(amount, GetScriptForDestination(dest));
        target += amount;
    }

    auto coins = PQListUnspent(wallet);
    std::sort(coins.begin(), coins.end(), [](const PQCoin& a, const PQCoin& b) { return a.txout.nValue > b.txout.nValue; });
    if (only_coins) {
        std::vector<PQCoin> selected;
        for (const auto& op : *only_coins) {
            const auto it = std::find_if(coins.begin(), coins.end(), [&](const PQCoin& c) { return c.outpoint == op; });
            if (it == coins.end()) return util::Error{Untranslated("A selected output is not a spendable PQ coin")};
            selected.push_back(*it);
        }
        coins = std::move(selected);
    }

    const PQDeriver deriver(seed, ChainGenesis());
    const uint64_t first_change = FirstUnusedIndex(wallet);
    if (first_change > std::numeric_limits<uint32_t>::max()) return util::Error{Untranslated("The PQ index space of this wallet is exhausted")};
    const uint32_t change_index = static_cast<uint32_t>(first_change);
    const auto change_leaves = deriver.Derive(change_index);
    const CScript change_script = CScript() << OP_2 << change_leaves.program;
    auto outs_with_change = outs;
    outs_with_change.emplace_back(0, change_script);

    std::vector<PQCoin> chosen;
    CAmount in_total = 0;
    CAmount fee_change = 0, fee_nochange = 0;
    bool funded = false;
    CAmount all_total = 0;
    for (const auto& c : coins) all_total += c.txout.nValue;
    bool too_large = false;
    for (const auto& c : coins) {
        chosen.push_back(c);
        // PQ witnesses are large, so the standard weight limit bounds the number of inputs
        if (EstimateVsize(chosen.size(), outs_with_change, suite) * WITNESS_SCALE_FACTOR > MAX_STANDARD_TX_WEIGHT - 4000) {
            chosen.pop_back();
            too_large = true;
            break;
        }
        in_total += c.txout.nValue;
        fee_change = feerate.GetFee(EstimateVsize(chosen.size(), outs_with_change, suite));
        fee_nochange = feerate.GetFee(EstimateVsize(chosen.size(), outs, suite));
        if (in_total >= (subtract_fee_from_first ? target : target + fee_nochange)) {
            funded = true;
            if (!only_coins) break;
        }
    }
    if (only_coins && too_large) return util::Error{Untranslated("Too many PQ inputs selected for one transaction")};
    if (!funded) {
        if (too_large && all_total >= target) return util::Error{Untranslated("Too many PQ inputs for one transaction, send a smaller amount first")};
        return util::Error{Untranslated("Insufficient PQ funds")};
    }

    CMutableTransaction mtx;
    mtx.version = 2;
    mtx.nLockTime = wallet.GetLastBlockHeight();
    for (const auto& c : chosen) mtx.vin.emplace_back(c.outpoint, CScript(), MAX_BIP125_RBF_SEQUENCE);
    mtx.vout = outs;

    // Change exists only when it is not dust after the fee for the larger transaction
    const CAmount change = subtract_fee_from_first ? in_total - target : in_total - target - fee_change;
    const CTxOut change_out(change, change_script);
    const bool have_change = change > 0 && !IsDust(change_out, wallet.chain().relayDustFee());
    const CAmount fee_x = have_change ? fee_change : fee_nochange;
    if (subtract_fee_from_first) {
        if (mtx.vout[0].nValue <= fee_x) return util::Error{Untranslated("Amount too small to pay the fee")};
        mtx.vout[0].nValue -= fee_x;
    }
    if (have_change) mtx.vout.push_back(change_out);
    for (const auto& o : mtx.vout) {
        if (IsDust(o, wallet.chain().relayDustFee())) return util::Error{Untranslated("Transaction amount too small")};
    }
    CAmount out_total = 0;
    for (const auto& o : mtx.vout) out_total += o.nValue;
    const CAmount fee = in_total - out_total;
    if (fee < 0) return util::Error{Untranslated("Insufficient PQ funds")};

    std::vector<CTxOut> spent;
    for (const auto& c : chosen) spent.push_back(c.txout);
    PrecomputedTransactionData txdata;
    txdata.Init(mtx, std::vector<CTxOut>(spent), /*force=*/true);
    txdata.SetPQGenesis(Params().GenesisBlock().GetHash());

    for (size_t i = 0; i < chosen.size(); ++i) {
        const auto leaves = deriver.Derive(chosen[i].index);
        if (leaves.program != ProgramOf(chosen[i].txout.scriptPubKey)) return util::Error{Untranslated("PQ key derivation mismatch")};
        ScriptExecutionData execdata;
        execdata.m_annex_init = true;
        execdata.m_annex_present = false;
        uint256 inner;
        if (!SignatureHashSchnorr(inner, execdata, mtx, i, SIGHASH_DEFAULT, SigVersion::TAPROOT, txdata, MissingDataBehavior::FAIL)) {
            return util::Error{Untranslated("Failed to compute the signature hash")};
        }
        const uint256 msg = pq::SigMessage(suite, deriver.Genesis(), inner);
        const auto& sk = standby ? leaves.sk_slh : leaves.sk_ml;
        const auto& pk = standby ? leaves.pk_slh : leaves.pk_ml;
        const uint256& sibling = standby ? leaves.leaf_ml : leaves.leaf_slh;
        std::vector<unsigned char> sig(pq::Info(suite).sig_size);
        if (pq::SignDeterministic(suite, sk, msg, sig) != sig.size()) return util::Error{Untranslated("PQ signing failed")};
        mtx.vin[i].scriptWitness.stack = {pk, sig, std::vector<unsigned char>(sibling.begin(), sibling.end())};
    }

    script_verify_flags flags = SCRIPT_VERIFY_P2SH | SCRIPT_VERIFY_WITNESS | SCRIPT_VERIFY_TAPROOT | SCRIPT_VERIFY_PQ;
    if (standby) flags |= SCRIPT_VERIFY_PQ_STANDBY;
    PrecomputedTransactionData vdata;
    vdata.Init(mtx, std::vector<CTxOut>(spent), /*force=*/true);
    vdata.SetPQGenesis(Params().GenesisBlock().GetHash());
    for (size_t i = 0; i < chosen.size(); ++i) {
        const MutableTransactionSignatureChecker checker(&mtx, i, chosen[i].txout.nValue, vdata, MissingDataBehavior::FAIL);
        ScriptError err;
        if (!VerifyScript(mtx.vin[i].scriptSig, chosen[i].txout.scriptPubKey, &mtx.vin[i].scriptWitness, flags, checker, &err)) {
            return util::Error{Untranslated(strprintf("Self check of the PQ signature failed: %s", ScriptErrorString(err)))};
        }
    }

    if (have_change) {
        // the change program is stored before anything is committed or broadcast, a failed write aborts the send
        PQNewPrograms add = DeriveWindow(wallet, deriver, uint64_t{change_index} + 1, uint64_t{change_index} + 1 + PQ_DEFAULT_LOOKAHEAD);
        if (!wallet.m_pq.programs.count(change_leaves.program)) add.entries.emplace_back(change_index, change_leaves.program);
        const uint32_t next = std::max<uint32_t>(wallet.m_pq.next_index, static_cast<uint32_t>(std::min<uint64_t>(uint64_t{change_index} + 1, std::numeric_limits<uint32_t>::max())));
        if (auto r = PersistAtomically(wallet, add, next); !r) return util::Error{util::ErrorString(r)};
    }
    CTransactionRef tx = MakeTransactionRef(std::move(mtx));
    if (commit) wallet.CommitTransaction(tx, {}, /*orderForm=*/{});
    return PQSendResult{tx, fee, standby};
}

} // namespace wallet
