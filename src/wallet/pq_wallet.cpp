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
#include <set>

namespace wallet {
namespace {

constexpr char HKDF_SALT[] = "ElektronNet/DOA-PQ/v2";

std::span<const unsigned char> Str(const char* s)
{
    return {reinterpret_cast<const unsigned char*>(s), strlen(s)};
}

std::vector<unsigned char> HmacSha256(std::span<const unsigned char> key, std::span<const unsigned char> a,
                                      std::span<const unsigned char> b = {}, std::span<const unsigned char> c = {})
{
    CHMAC_SHA256 h(key.data(), key.size());
    h.Write(a.data(), a.size());
    h.Write(b.data(), b.size());
    h.Write(c.data(), c.size());
    std::vector<unsigned char> out(CHMAC_SHA256::OUTPUT_SIZE);
    h.Finalize(out.data());
    return out;
}

CKeyingMaterial HkdfExpand(std::span<const unsigned char> prk, std::span<const unsigned char> info, size_t n)
{
    CKeyingMaterial out;
    std::vector<unsigned char> t;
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

bool PersistProgram(CWallet& wallet, WalletBatch& batch, uint32_t index, const std::vector<unsigned char>& program) EXCLUSIVE_LOCKS_REQUIRED(wallet.cs_wallet)
{
    AssertLockHeld(wallet.cs_wallet);
    wallet.m_pq.programs[program] = index;
    return batch.WritePQProgram(index, program);
}

/** Makes sure programs exist for all indices below `target`. */
util::Result<void> ExtendTo(CWallet& wallet, const PQDeriver& deriver, uint32_t target) EXCLUSIVE_LOCKS_REQUIRED(wallet.cs_wallet)
{
    AssertLockHeld(wallet.cs_wallet);
    WalletBatch batch(wallet.GetDatabase());
    std::set<uint32_t> known;
    for (const auto& [p, i] : wallet.m_pq.programs) known.insert(i);
    for (uint32_t i = 0; i < target; ++i) {
        if (known.count(i)) continue;
        if (!PersistProgram(wallet, batch, i, deriver.Derive(i).program)) return util::Error{Untranslated("Failed to write PQ program")};
    }
    return {};
}

/** First index that has neither been handed out nor received funds. */
uint32_t FirstUnusedIndex(const CWallet& wallet) EXCLUSIVE_LOCKS_REQUIRED(wallet.cs_wallet)
{
    AssertLockHeld(wallet.cs_wallet);
    uint32_t next = wallet.m_pq.next_index;
    for (const auto& [txid, wtx] : wallet.mapWallet) {
        for (const CTxOut& out : wtx.tx->vout) {
            const auto prog = ProgramOf(out.scriptPubKey);
            if (prog.empty()) continue;
            const auto it = wallet.m_pq.programs.find(prog);
            if (it != wallet.m_pq.programs.end()) next = std::max(next, it->second + 1);
        }
    }
    return next;
}

} // namespace

namespace {
// The PQ seed follows from the private key at index 0 of the active native segwit descriptor, so a wallet restored from its
// mnemonic or extended private key finds its PQ coins again without a separate backup.
std::optional<CKeyingMaterial> SeedOfManager(DescriptorScriptPubKeyMan* spkm) EXCLUSIVE_LOCKS_REQUIRED(!spkm->cs_desc_man)
{
    LOCK(spkm->cs_desc_man);
    const WalletDescriptor wd = spkm->GetWalletDescriptor();
    if (!wd.descriptor) return std::nullopt;
    std::vector<CScript> scripts;
    FlatSigningProvider out;
    if (!wd.descriptor->ExpandFromCache(0, wd.cache, scripts, out) && !wd.descriptor->Expand(0, DUMMY_SIGNING_PROVIDER, scripts, out)) return std::nullopt;
    for (const auto& [keyid, pubkey] : out.pubkeys) {
        const auto provider = spkm->GetSigningProvider(pubkey);
        CKey key;
        if (!provider || !provider->GetKey(keyid, key)) continue;
        const auto mac = HmacSha256(Str("ElektronNet/DOA-PQ/v2/wallet-key"), std::span<const unsigned char>{UCharCast(key.data()), key.size()});
        return CKeyingMaterial(mac.begin(), mac.end());
    }
    return std::nullopt;
}

std::optional<CKeyingMaterial> WalletDerivedSeed(CWallet& wallet) EXCLUSIVE_LOCKS_REQUIRED(wallet.cs_wallet)
{
    auto* spkm = dynamic_cast<DescriptorScriptPubKeyMan*>(wallet.GetScriptPubKeyMan(OutputType::BECH32, /*internal=*/false));
    if (!spkm) return std::nullopt;
    return SeedOfManager(spkm);
}
} // namespace

util::Result<void> PQSetupSeed(CWallet& wallet, std::span<const unsigned char> seed_in, uint32_t lookahead)
{
    LOCK(wallet.cs_wallet);
    if (wallet.IsWalletFlagSet(WALLET_FLAG_DISABLE_PRIVATE_KEYS)) return util::Error{Untranslated("Private keys are disabled for this wallet")};
    if (wallet.m_pq.has_seed) return util::Error{Untranslated("This wallet already has a PQ seed")};
    if (wallet.HasEncryptionKeys() && wallet.IsLocked()) return util::Error{Untranslated("Please enter the wallet passphrase with walletpassphrase first")};
    if (!seed_in.empty() && seed_in.size() != PQ_SEED_SIZE) return util::Error{Untranslated("The PQ seed must be 32 bytes")};
    if (lookahead == 0 || lookahead > PQ_MAX_LOOKAHEAD) return util::Error{Untranslated("lookahead out of range")};

    CKeyingMaterial seed;
    if (seed_in.empty()) {
        if (auto derived = WalletDerivedSeed(wallet)) {
            seed = std::move(*derived);
        } else {
            seed.resize(PQ_SEED_SIZE);
            GetStrongRandBytes(seed);
        }
    } else {
        seed.assign(seed_in.begin(), seed_in.end());
    }

    WalletBatch batch(wallet.GetDatabase());
    if (wallet.HasEncryptionKeys()) {
        std::vector<unsigned char> crypted;
        if (!wallet.WithEncryptionKey([&](const CKeyingMaterial& key) { return EncryptSecret(key, seed, SeedIV(), crypted); })) {
            return util::Error{Untranslated("Failed to encrypt the PQ seed")};
        }
        if (!batch.WritePQSeed(true, crypted)) return util::Error{Untranslated("Failed to write the PQ seed")};
        wallet.m_pq.seed_crypted = true;
        wallet.m_pq.seed_crypted_data = crypted;
    } else {
        if (!batch.WritePQSeed(false, std::vector<unsigned char>(seed.begin(), seed.end()))) return util::Error{Untranslated("Failed to write the PQ seed")};
        wallet.m_pq.seed_crypted = false;
        wallet.m_pq.seed_plain = seed;
    }
    wallet.m_pq.has_seed = true;
    wallet.m_pq.next_index = 0;
    const PQDeriver deriver(seed, ChainGenesis());
    return ExtendTo(wallet, deriver, lookahead);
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
    const uint32_t index = FirstUnusedIndex(wallet);
    const auto leaves = deriver.Derive(index);
    WalletBatch batch(wallet.GetDatabase());
    if (!PersistProgram(wallet, batch, index, leaves.program)) return util::Error{Untranslated("Failed to write PQ program")};
    wallet.m_pq.next_index = index + 1;
    if (!batch.WritePQNext(wallet.m_pq.next_index)) return util::Error{Untranslated("Failed to write PQ state")};
    if (auto r = ExtendTo(wallet, deriver, index + 1 + PQ_DEFAULT_LOOKAHEAD); !r) return util::Error{util::ErrorString(r)};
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
    const uint32_t change_index = FirstUnusedIndex(wallet);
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
        WalletBatch batch(wallet.GetDatabase());
        PersistProgram(wallet, batch, change_index, change_leaves.program);
        wallet.m_pq.next_index = std::max(wallet.m_pq.next_index, change_index + 1);
        batch.WritePQNext(wallet.m_pq.next_index);
        if (auto r = ExtendTo(wallet, deriver, change_index + 1 + PQ_DEFAULT_LOOKAHEAD); !r) return util::Error{util::ErrorString(r)};
    }
    CTransactionRef tx = MakeTransactionRef(std::move(mtx));
    if (commit) wallet.CommitTransaction(tx, {}, /*orderForm=*/{});
    return PQSendResult{tx, fee, standby};
}

} // namespace wallet

namespace wallet {
std::vector<PQSeedCandidate> PQSeedCandidates(CWallet& wallet)
{
    LOCK(wallet.cs_wallet);
    std::vector<PQSeedCandidate> result;
    const auto* active = wallet.GetScriptPubKeyMan(OutputType::BECH32, /*internal=*/false);
    for (auto* spk : wallet.GetAllScriptPubKeyMans()) {
        auto* spkm = dynamic_cast<DescriptorScriptPubKeyMan*>(spk);
        if (!spkm) continue;
        std::string desc;
        {
            LOCK(spkm->cs_desc_man);
            const WalletDescriptor wd = spkm->GetWalletDescriptor();
            if (!wd.descriptor || !wd.descriptor->IsRange()) continue;
            desc = wd.descriptor->ToString();
        }
        // only the receive chain counts, an inactive change chain is not known as internal to the wallet, so the path decides
        if (desc.rfind("wpkh(", 0) != 0 || desc.find("/0/*") == std::string::npos) continue;
        const auto seed = SeedOfManager(spkm);
        if (!seed) continue;
        const auto pos = desc.find("/84h/");
        std::string path = "unknown";
        if (pos != std::string::npos) {
            const auto end = desc.find("/*", pos);
            path = desc.substr(pos + 1, end == std::string::npos ? std::string::npos : end - pos - 1);
        }
        const bool is_active = spk == active;
        const bool duplicate = std::any_of(result.begin(), result.end(), [&](const PQSeedCandidate& c) { return c.seed == *seed; });
        if (duplicate) continue;
        PQSeedCandidate cand{path, is_active, *seed};
        if (is_active) result.insert(result.begin(), std::move(cand)); else result.push_back(std::move(cand));
    }
    return result;
}
} // namespace wallet
