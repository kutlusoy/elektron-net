// Copyright (c) 2026-present The Elektron Net developers
// Distributed under the MIT software license, see the accompanying
// file COPYING or http://www.opensource.org/licenses/mit-license.php.

#include <chainparams.h>
#include <key_io.h>
#include <script/solver.h>
#include <txmempool.h>
#include <util/check.h>
#include <consensus/amount.h>
#include <crypto/pq/pq_sigs.h>
#include <primitives/transaction.h>
#include <script/interpreter.h>
#include <script/pq.h>
#include <script/script.h>
#include <serialize.h>
#include <streams.h>
#include <test/util/setup_common.h>
#include <validation.h>

#include <boost/test/unit_test.hpp>

#include <vector>

namespace {

using Bytes = std::vector<unsigned char>;

struct Leaf {
    Bytes pk;
    Bytes sk;
};

Leaf MakeLeaf(pq::Suite suite, uint8_t tag)
{
    const pq::SuiteInfo& info = pq::Info(suite);
    Bytes seed(info.seed_size, tag);
    Leaf leaf{Bytes(info.pk_size), Bytes(info.sk_size)};
    BOOST_REQUIRE(pq::KeyFromSeed(suite, seed, leaf.pk, leaf.sk));
    return leaf;
}

/** One PQ output with both leaves and everything needed to spend it. */
struct PQOutput {
    pq::Genesis g;
    Bytes locator{1, 2, 3, 4, 5, 6, 7, 8};
    Leaf ml;
    Leaf slh;
    uint256 leaf_ml;
    uint256 leaf_slh;
    CScript script_pubkey;

    explicit PQOutput(const uint256& genesis_hash, uint8_t tag = 1)
        : g{pq::GenesisBytes(genesis_hash)},
          ml{MakeLeaf(pq::Suite::ML_DSA_44, tag)},
          slh{MakeLeaf(pq::Suite::SLH_DSA_SHA2_128S, tag)}
    {
        leaf_ml = pq::LeafHash(pq::Suite::ML_DSA_44, g, locator, ml.pk);
        leaf_slh = pq::LeafHash(pq::Suite::SLH_DSA_SHA2_128S, g, locator, slh.pk);
        const uint256 root = pq::BranchHash(leaf_ml, leaf_slh);
        Bytes program{locator};
        program.insert(program.end(), root.begin(), root.end());
        script_pubkey = CScript() << OP_2 << program;
    }

    const Leaf& leaf(pq::Suite s) const { return s == pq::Suite::ML_DSA_44 ? ml : slh; }
    const uint256& sibling(pq::Suite s) const { return s == pq::Suite::ML_DSA_44 ? leaf_slh : leaf_ml; }
};

CMutableTransaction SpendTx(const CAmount amount)
{
    CMutableTransaction tx;
    tx.version = 2;
    tx.vin.emplace_back(COutPoint{Txid::FromUint256(uint256::ONE), 0});
    tx.vout.emplace_back(amount - 1000, CScript() << OP_RETURN);
    return tx;
}

PrecomputedTransactionData Precompute(const CMutableTransaction& tx, const CTxOut& spent, const uint256& genesis_hash)
{
    PrecomputedTransactionData txdata;
    txdata.Init(tx, std::vector<CTxOut>{spent}, /*force=*/true); // witness is still empty while signing
    txdata.SetPQGenesis(genesis_hash);
    return txdata;
}

/** Sign input 0 with `suite`, returning the three witness items. */
std::vector<Bytes> SignPQ(const PQOutput& out, pq::Suite suite, const CMutableTransaction& tx, const PrecomputedTransactionData& txdata)
{
    ScriptExecutionData execdata;
    execdata.m_annex_init = true;
    execdata.m_annex_present = false;
    uint256 inner;
    BOOST_REQUIRE(SignatureHashSchnorr(inner, execdata, tx, 0, SIGHASH_DEFAULT, SigVersion::TAPROOT, txdata, MissingDataBehavior::FAIL));
    const uint256 msg = pq::SigMessage(suite, out.g, inner);
    Bytes sig(pq::Info(suite).sig_size);
    BOOST_REQUIRE_EQUAL(pq::SignDeterministic(suite, out.leaf(suite).sk, msg, sig), sig.size());
    return {out.leaf(suite).pk, sig, Bytes(out.sibling(suite).begin(), out.sibling(suite).end())};
}

bool Run(const CMutableTransaction& tx, const CTxOut& spent, const PrecomputedTransactionData& txdata, script_verify_flags flags, ScriptError* err)
{
    const MutableTransactionSignatureChecker checker(&tx, 0, spent.nValue, txdata, MissingDataBehavior::FAIL);
    return VerifyScript(tx.vin[0].scriptSig, spent.scriptPubKey, &tx.vin[0].scriptWitness, flags, checker, err);
}

constexpr script_verify_flags BASE{SCRIPT_VERIFY_P2SH | SCRIPT_VERIFY_WITNESS | SCRIPT_VERIFY_TAPROOT};
constexpr script_verify_flags PRIMARY{BASE | SCRIPT_VERIFY_PQ};
constexpr script_verify_flags STANDBY{BASE | SCRIPT_VERIFY_PQ | SCRIPT_VERIFY_PQ_STANDBY};

} // namespace

BOOST_FIXTURE_TEST_SUITE(pq_script_tests, BasicTestingSetup)

BOOST_AUTO_TEST_CASE(suite_adapters_roundtrip)
{
    for (const auto suite : {pq::Suite::ML_DSA_44, pq::Suite::SLH_DSA_SHA2_128S}) {
        const Leaf leaf = MakeLeaf(suite, 9);
        const Bytes msg(32, 0x42);
        Bytes sig(pq::Info(suite).sig_size);
        BOOST_REQUIRE_EQUAL(pq::SignDeterministic(suite, leaf.sk, msg, sig), sig.size());
        BOOST_CHECK(pq::Verify(suite, leaf.pk, msg, sig));
        Bytes other_msg = msg;
        other_msg[0] ^= 1;
        BOOST_CHECK(!pq::Verify(suite, leaf.pk, other_msg, sig));
        Bytes bad_sig = sig;
        bad_sig.back() ^= 1;
        BOOST_CHECK(!pq::Verify(suite, leaf.pk, msg, bad_sig));
        BOOST_CHECK(!pq::Verify(suite, leaf.pk, msg, Bytes(sig.begin(), sig.end() - 1)));
    }
}

BOOST_AUTO_TEST_CASE(primary_and_standby_spend)
{
    const uint256 genesis = Params().GenesisBlock().GetHash();
    const PQOutput out{genesis};
    const CTxOut spent{50 * COIN, out.script_pubkey};
    CMutableTransaction tx = SpendTx(spent.nValue);
    const auto txdata = Precompute(tx, spent, genesis);
    ScriptError err;

    // The same program is spent with one or the other suite depending only on the flags.
    for (const auto suite : {pq::Suite::ML_DSA_44, pq::Suite::SLH_DSA_SHA2_128S}) {
        const bool primary = suite == pq::Suite::ML_DSA_44;
        const auto items = SignPQ(out, suite, tx, txdata);
        tx.vin[0].scriptWitness.stack = items;
        BOOST_CHECK_EQUAL(Run(tx, spent, txdata, primary ? PRIMARY : STANDBY, &err), true);
        BOOST_CHECK_EQUAL(Run(tx, spent, txdata, primary ? STANDBY : PRIMARY, &err), false);
        BOOST_CHECK(err == SCRIPT_ERR_PQ_WITNESS_SIZE);

        // Serialized witness sizes of EIP-2 Section 13.1.
        DataStream ss;
        ss << tx.vin[0].scriptWitness.stack;
        BOOST_CHECK_EQUAL(ss.size(), primary ? 3772U : 7926U);
    }
}

BOOST_AUTO_TEST_CASE(not_enforced_without_flag)
{
    const uint256 genesis = Params().GenesisBlock().GetHash();
    const PQOutput out{genesis};
    const CTxOut spent{50 * COIN, out.script_pubkey};
    CMutableTransaction tx = SpendTx(spent.nValue);
    const auto txdata = Precompute(tx, spent, genesis);
    tx.vin[0].scriptWitness.stack = {Bytes{1}};
    ScriptError err;
    BOOST_CHECK(Run(tx, spent, txdata, BASE, &err)); // unknown witness version, anyone can spend before activation
    BOOST_CHECK(!Run(tx, spent, txdata, PRIMARY, &err));
}

BOOST_AUTO_TEST_CASE(rejections)
{
    const uint256 genesis = Params().GenesisBlock().GetHash();
    const PQOutput out{genesis};
    const CTxOut spent{50 * COIN, out.script_pubkey};
    CMutableTransaction tx = SpendTx(spent.nValue);
    const auto txdata = Precompute(tx, spent, genesis);
    const auto good = SignPQ(out, pq::Suite::ML_DSA_44, tx, txdata);
    ScriptError err;

    auto check = [&](std::vector<Bytes> items, ScriptError want, const char* what) {
        tx.vin[0].scriptWitness.stack = std::move(items);
        BOOST_CHECK_MESSAGE(!Run(tx, spent, txdata, PRIMARY, &err), what);
        BOOST_CHECK_MESSAGE(err == want, what);
    };

    auto wrong_sibling = good;
    wrong_sibling[2][0] ^= 1;
    check(wrong_sibling, SCRIPT_ERR_PQ_COMMITMENT, "wrong sibling");

    // Swapping the order of the leaves must not satisfy the commitment.
    auto swapped = good;
    swapped[2] = Bytes(out.leaf_ml.begin(), out.leaf_ml.end());
    check(swapped, SCRIPT_ERR_PQ_COMMITMENT, "sibling is the own leaf");

    auto wrong_key = good;
    wrong_key[0] = MakeLeaf(pq::Suite::ML_DSA_44, 77).pk;
    check(wrong_key, SCRIPT_ERR_PQ_COMMITMENT, "wrong public key");

    auto bad_sig = good;
    bad_sig[1].back() ^= 1;
    check(bad_sig, SCRIPT_ERR_PQ_SIG, "corrupted signature");

    auto two_items = good;
    two_items.pop_back();
    check(two_items, SCRIPT_ERR_PQ_WITNESS_SIZE, "two items");

    auto four_items = good;
    four_items.push_back(Bytes{});
    check(four_items, SCRIPT_ERR_PQ_WITNESS_SIZE, "four items");

    auto short_pk = good;
    short_pk[0].pop_back();
    check(short_pk, SCRIPT_ERR_PQ_WITNESS_SIZE, "short public key");

    auto long_sibling = good;
    long_sibling[2].push_back(0);
    check(long_sibling, SCRIPT_ERR_PQ_WITNESS_SIZE, "long sibling");

    // Signature commits to the whole transaction.
    tx.vin[0].scriptWitness.stack = good;
    CMutableTransaction tampered = tx;
    tampered.vout[0].nValue -= 1;
    const auto tampered_data = Precompute(tampered, spent, genesis);
    BOOST_CHECK(!Run(tampered, spent, tampered_data, PRIMARY, &err));
    BOOST_CHECK(err == SCRIPT_ERR_PQ_SIG);

    // Signature commits to the chain: another genesis hash gives another leaf and message.
    const auto other_chain = Precompute(tx, spent, uint256::ONE);
    BOOST_CHECK(!Run(tx, spent, other_chain, PRIMARY, &err));

    // Missing genesis is a deterministic failure, not an acceptance.
    PrecomputedTransactionData no_genesis;
    no_genesis.Init(tx, std::vector<CTxOut>{spent});
    BOOST_CHECK(!Run(tx, spent, no_genesis, PRIMARY, &err));

    // The untouched spend still works.
    BOOST_CHECK(Run(tx, spent, txdata, PRIMARY, &err));
}

BOOST_AUTO_TEST_CASE(p2sh_nested_is_not_pq)
{
    const uint256 genesis = Params().GenesisBlock().GetHash();
    const PQOutput out{genesis};
    CMutableTransaction tx = SpendTx(50 * COIN);
    CScript redeem = out.script_pubkey;
    const CTxOut spent{50 * COIN, GetScriptForDestination(ScriptHash(redeem))};
    tx.vin[0].scriptSig = CScript() << std::vector<unsigned char>(redeem.begin(), redeem.end());
    tx.vin[0].scriptWitness.stack = {Bytes{1}};
    const auto txdata = Precompute(tx, spent, genesis);
    ScriptError err;
    // Not treated as native PQ: the v2 program is handled as an unknown witness version.
    BOOST_CHECK(Run(tx, spent, txdata, PRIMARY, &err));
}

BOOST_AUTO_TEST_CASE(height_flags)
{
    CChainParams::RegTestOptions options;
    options.pq_activation_height = 100;
    options.pq_standby_height = 200;
    const auto& c = CChainParams::RegTest(options)->GetConsensus();
    BOOST_CHECK(PQScriptFlags(c, 99) == script_verify_flags{});
    BOOST_CHECK(PQScriptFlags(c, 100) == SCRIPT_VERIFY_PQ);
    BOOST_CHECK(PQScriptFlags(c, 199) == SCRIPT_VERIFY_PQ);
    BOOST_CHECK(PQScriptFlags(c, 200) == (SCRIPT_VERIFY_PQ | SCRIPT_VERIFY_PQ_STANDBY));
    BOOST_CHECK(PQScriptFlags(c, 100000) == (SCRIPT_VERIFY_PQ | SCRIPT_VERIFY_PQ_STANDBY));

    // Standby never takes effect without activation, and defaults are off.
    CChainParams::RegTestOptions standby_only;
    standby_only.pq_standby_height = 5;
    BOOST_CHECK(PQScriptFlags(CChainParams::RegTest(standby_only)->GetConsensus(), 10) == script_verify_flags{});
    BOOST_CHECK(PQScriptFlags(CChainParams::RegTest({})->GetConsensus(), 10) == script_verify_flags{});
    for (const auto& p : {CChainParams::Main(), CChainParams::TestNet(), CChainParams::TestNet4()}) {
        BOOST_CHECK(PQScriptFlags(p->GetConsensus(), std::numeric_limits<int>::max()) == script_verify_flags{});
    }
}

BOOST_AUTO_TEST_SUITE_END()

namespace {

struct PQChainSetup : public TestChain100Setup {
    static constexpr int ACTIVATION = 102;
    static constexpr int STANDBY = 110;
    static constexpr CAmount FEE = 100000;

    PQChainSetup() : TestChain100Setup{ChainType::REGTEST, {.extra_args = {"-testpqactivationheight=102", "-testpqstandbyheight=110"}}} {}

    int Height() { return WITH_LOCK(cs_main, return m_node.chainman->ActiveChain().Height()); }
    uint256 Genesis() { return m_node.chainman->GetParams().GenesisBlock().GetHash(); }
    CScript Payout() { return GetScriptForDestination(PKHash(coinbaseKey.GetPubKey())); }

    /** Mines `n` empty blocks. */
    void Mine(int n) { for (int i = 0; i < n; ++i) CreateAndProcessBlock({}, Payout()); }

    /** True if the block was accepted as the new tip. */
    bool Accepted(const CBlock& block) { return WITH_LOCK(cs_main, return m_node.chainman->ActiveChain().Tip()->GetBlockHash() == block.GetHash()); }

    CMutableTransaction Spend(const PQOutput& out, const COutPoint& prevout, CAmount value, pq::Suite suite)
    {
        const CTxOut spent{value, out.script_pubkey};
        CMutableTransaction tx;
        tx.version = 2;
        tx.vin.emplace_back(prevout);
        tx.vout.emplace_back(value - FEE, Payout());
        const auto txdata = Precompute(tx, spent, Genesis());
        tx.vin[0].scriptWitness.stack = SignPQ(out, suite, tx, txdata);
        return tx;
    }

    bool InMempool(const CMutableTransaction& tx) { return WITH_LOCK(m_node.mempool->cs, return m_node.mempool->exists(tx.GetHash())); }

    bool TryMempool(const CMutableTransaction& tx)
    {
        LOCK(cs_main);
        const auto res = m_node.chainman->ProcessTransaction(MakeTransactionRef(tx));
        if (res.m_result_type != MempoolAcceptResult::ResultType::VALID) BOOST_TEST_MESSAGE("mempool: " << res.m_state.ToString());
        return res.m_result_type == MempoolAcceptResult::ResultType::VALID;
    }
};

} // namespace

BOOST_FIXTURE_TEST_SUITE(pq_chain_tests, PQChainSetup)

BOOST_AUTO_TEST_CASE(activation_standby_switch_and_reorg)
{
    const CAmount funded = COIN / 2;
    constexpr int N = 6;
    std::vector<PQOutput> outs;
    for (int i = 0; i < N; ++i) outs.emplace_back(Genesis(), static_cast<uint8_t>(i + 1));

    // Fund six PQ outputs before activation: creating them is plain v2 output creation.
    std::vector<CTxOut> funding;
    for (const auto& o : outs) funding.emplace_back(funded, o.script_pubkey);
    const auto& cb = m_coinbase_txns[0];
    auto [fund_tx, fee] = CreateValidTransaction({cb}, {COutPoint{cb->GetHash(), 0}}, 1, {coinbaseKey}, funding, std::nullopt, std::nullopt);
    BOOST_REQUIRE(Accepted(CreateAndProcessBlock({fund_tx}, Payout())));
    BOOST_CHECK_EQUAL(Height(), 101);
    const Txid fund_id = fund_tx.GetHash();
    auto outpoint = [&](int i) { return COutPoint{fund_id, static_cast<uint32_t>(i)}; };

    // Height 102 is the first PQ block. A block at 102 is validated with PQ rules,
    // so a bad PQ spend is rejected there and a good primary spend is accepted.
    {
        auto bad = Spend(outs[0], outpoint(0), funded, pq::Suite::ML_DSA_44);
        bad.vin[0].scriptWitness.stack[1].back() ^= 1;
        BOOST_CHECK(!Accepted(CreateAndProcessBlock({bad}, Payout())));
        BOOST_CHECK_EQUAL(Height(), 101);
        // A standby spend is not authorized before the switch height.
        const auto early_standby = Spend(outs[0], outpoint(0), funded, pq::Suite::SLH_DSA_SHA2_128S);
        BOOST_CHECK(!Accepted(CreateAndProcessBlock({early_standby}, Payout())));
        BOOST_CHECK_EQUAL(Height(), 101);
        BOOST_CHECK(Accepted(CreateAndProcessBlock({Spend(outs[0], outpoint(0), funded, pq::Suite::ML_DSA_44)}, Payout())));
        BOOST_CHECK_EQUAL(Height(), 102);
    }

    // Mempool follows the rules of the next block.
    Mine(3); // tip 105
    const auto pri1 = Spend(outs[1], outpoint(1), funded, pq::Suite::ML_DSA_44);
    BOOST_CHECK(TryMempool(pri1));
    BOOST_CHECK(InMempool(pri1));
    BOOST_CHECK(!TryMempool(Spend(outs[2], outpoint(2), funded, pq::Suite::SLH_DSA_SHA2_128S)));
    BOOST_CHECK(Accepted(CreateAndProcessBlock({pri1}, Payout()))); // tip 106, mempool spend confirmed
    BOOST_CHECK(!InMempool(pri1));

    // A primary spend sitting in the mempool is dropped when the next block is a standby block.
    const auto pri2 = Spend(outs[2], outpoint(2), funded, pq::Suite::ML_DSA_44);
    BOOST_CHECK(TryMempool(pri2));
    Mine(2); // tip 108, next block 109 still primary
    BOOST_CHECK_EQUAL(Height(), 108);
    BOOST_CHECK(InMempool(pri2));
    Mine(1); // tip 109, next block 110 is the first standby block
    BOOST_CHECK(!InMempool(pri2));
    BOOST_CHECK(!TryMempool(pri2)); // primary spend is refused for the next (standby) block
    BOOST_CHECK(TryMempool(Spend(outs[2], outpoint(2), funded, pq::Suite::SLH_DSA_SHA2_128S)));
    // The standby spend was queued; clear it by mining it, so block 110 holds a standby spend.
    BOOST_CHECK(Accepted(CreateAndProcessBlock({Spend(outs[2], outpoint(2), funded, pq::Suite::SLH_DSA_SHA2_128S)}, Payout())));
    BOOST_CHECK_EQUAL(Height(), 110);

    // At and after the switch height the primary suite is refused, the standby accepted.
    BOOST_CHECK(!Accepted(CreateAndProcessBlock({Spend(outs[3], outpoint(3), funded, pq::Suite::ML_DSA_44)}, Payout())));
    BOOST_CHECK_EQUAL(Height(), 110);
    BOOST_CHECK(Accepted(CreateAndProcessBlock({Spend(outs[3], outpoint(3), funded, pq::Suite::SLH_DSA_SHA2_128S)}, Payout())));
    BOOST_CHECK_EQUAL(Height(), 111);

    // Reorg across the boundary: after undoing block 110 and 111 the next block is again block 110,
    // so the rule is the standby rule of that height, not the rule of the spend that was disconnected.
    const uint256 block110 = WITH_LOCK(cs_main, return m_node.chainman->ActiveChain()[110]->GetBlockHash());
    {
        BlockValidationState state;
        BOOST_REQUIRE(m_node.chainman->ActiveChainstate().InvalidateBlock(state, WITH_LOCK(cs_main, return m_node.chainman->m_blockman.LookupBlockIndex(block110))));
    }
    BOOST_CHECK_EQUAL(Height(), 109);
    BOOST_CHECK(!Accepted(CreateAndProcessBlock({Spend(outs[4], outpoint(4), funded, pq::Suite::ML_DSA_44)}, Payout())));
    BOOST_CHECK_EQUAL(Height(), 109);
    BOOST_CHECK(Accepted(CreateAndProcessBlock({Spend(outs[4], outpoint(4), funded, pq::Suite::SLH_DSA_SHA2_128S)}, Payout())));
    BOOST_CHECK_EQUAL(Height(), 110);
}

BOOST_AUTO_TEST_SUITE_END()
