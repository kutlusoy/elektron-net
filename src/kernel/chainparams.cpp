// Copyright (c) 2010 Satoshi Nakamoto
// Copyright (c) 2009-present The Bitcoin Core developers
// Copyright (c) 2025-present The Elektron Net developers
// Distributed under the MIT software license, see the accompanying
// file COPYING or http://www.opensource.org/licenses/mit-license.php.

#include <kernel/chainparams.h>

#include <chainparamsseeds.h>
#include <consensus/amount.h>
#include <consensus/merkle.h>
#include <consensus/params.h>
#include <crypto/hex_base.h>
#include <hash.h>
#include <kernel/messagestartchars.h>
#include <primitives/block.h>
#include <primitives/transaction.h>
#include <script/interpreter.h>
#include <script/script.h>
#include <uint256.h>
#include <util/chaintype.h>
#include <util/log.h>
#include <util/strencodings.h>

#include <algorithm>
#include <array>
#include <cassert>
#include <cstdint>
#include <cstring>
#include <iterator>
#include <map>
#include <span>
#include <utility>

using namespace util::hex_literals;

static CBlock CreateGenesisBlock(const char* pszTimestamp, const CScript& genesisOutputScript, uint32_t nTime, uint32_t nNonce, uint32_t nBits, int32_t nVersion, const CAmount& genesisReward)
{
    CMutableTransaction txNew;
    txNew.version = 1;
    txNew.vin.resize(1);
    txNew.vout.resize(1);
    txNew.vin[0].scriptSig = CScript() << 486604799 << CScriptNum(4) << std::vector<unsigned char>((const unsigned char*)pszTimestamp, (const unsigned char*)pszTimestamp + strlen(pszTimestamp));
    txNew.vout[0].nValue = genesisReward;
    txNew.vout[0].scriptPubKey = genesisOutputScript;

    CBlock genesis;
    genesis.nTime    = nTime;
    genesis.nBits    = nBits;
    genesis.nNonce   = nNonce;
    genesis.nVersion = nVersion;
    genesis.vtx.push_back(MakeTransactionRef(std::move(txNew)));
    genesis.hashPrevBlock.SetNull();
    genesis.hashMerkleRoot = BlockMerkleRoot(genesis);
    return genesis;
}

/**
 * Build the genesis block. Note that the output of its generation
 * transaction cannot be spent since it did not originally exist in the
 * database.
 *
 * CBlock(hash=000000000019d6, ver=1, hashPrevBlock=00000000000000, hashMerkleRoot=4a5e1e, nTime=1231006505, nBits=1d00ffff, nNonce=2083236893, vtx=1)
 *   CTransaction(hash=4a5e1e, ver=1, vin.size=1, vout.size=1, nLockTime=0)
 *     CTxIn(COutPoint(000000, -1), coinbase 04ffff001d0104455468652054696d65732030332f4a616e2f32303039204368616e63656c6c6f72206f6e206272696e6b206f66207365636f6e64206261696c6f757420666f722062616e6b73)
 *     CTxOut(nValue=50.00000000, scriptPubKey=0x5F1DF16B2B704C8A578D0B)
 *   vMerkleTree: 4a5e1e
 */
static CBlock CreateGenesisBlock(uint32_t nTime, uint32_t nNonce, uint32_t nBits, int32_t nVersion, const CAmount& genesisReward)
{
    const char* pszTimestamp = "Mathematics secures your money. Time erases your traces. You own the moment.";
    const CScript genesisOutputScript = CScript() << "045e63e670b5b45bf8b371cfd15e03503db200509292e472750b4967c60c756d11ecd99bff51e91a01a04609c466e42345463bbeb194adb1ff3af595ceaaf5ef3d"_hex << OP_CHECKSIG;
    return CreateGenesisBlock(pszTimestamp, genesisOutputScript, nTime, nNonce, nBits, nVersion, genesisReward);
}

/**
 * Main network on which people trade goods and services.
 */
class CMainParams : public CChainParams {
public:
    CMainParams() {
        m_chain_type = ChainType::MAIN;
        consensus.signet_blocks = false;
        consensus.signet_challenge.clear();
        consensus.nSubsidyHalvingInterval = 2102400;
        consensus.BIP34Height = 1;
        consensus.BIP34Hash = uint256{};
        consensus.BIP65Height = 1;
        consensus.BIP66Height = 1;
        consensus.CSVHeight = 1;
        consensus.SegwitHeight = 1;
        consensus.MinBIP9WarningHeight = 0;
        consensus.powLimit = uint256{"007fffff00000000000000000000000000000000000000000000000000000000"};
        // Elektron Net: fixes the powLimit/retarget overflow (see
        // doc-elektron/fix-report-powlimit-retarget-overflow.md) -- powLimit above,
        // right-shifted by 12 bits (divided by 4096), restores the safety invariant
        // powLimit * 4 * nPowTargetTimespan < 2^256 with a real ~4.3x margin, without
        // touching nPowTargetSpacing/nPowTargetTimespan. Activation height chosen with
        // real lead time ahead of the current mainnet tip (~190000 at the time this was
        // set); adjust before release if more or less lead time is needed.
        consensus.powLimitPostFix = uint256{"000007fffff00000000000000000000000000000000000000000000000000000"};
        consensus.PowLimitFixActivationHeight = 500000;
        consensus.nPowTargetTimespan = 2016 * 60; // 1.4 days
        consensus.nPowTargetSpacing = 60;
        consensus.fPowAllowMinDifficultyBlocks = false;
        consensus.MinDifficultyActivationHeight = 1; // Stoic Awakening active from block 1 (v4.0 genesis restart)
        // Stoic Awakening retirement: the >120s escape drops difficulty to
        // powLimit far more often than intended under normal, stable-hashrate
        // mining (~13.5% of blocks by the exponential inter-block-time model,
        // not the ~5% originally assumed), and if the escape block lands on
        // the last block of a retarget period, CalculateNextWorkRequired's
        // pindexLast->nBits baseline carries that crashed difficulty into the
        // entire next 2016-block epoch, requiring multiple +300%-capped
        // periods to recover -- days of anomalously low, easily-attackable
        // difficulty from a single unlucky timestamp, not an actual hashrate
        // shock. Chosen with the user directly: mainnet tip was ~86829 when
        // decided (2026-07-13), giving ~4-5 weeks of real lead time at the
        // then-current (bug-inflated) ~2150 blocks/day rate for every
        // operator to update. Briefly moved up twice (to 148360, then 151000)
        // on 2026-07-24/25 as part of the intra-block attestation incident
        // below, then reverted back here: matching the value every not-yet-
        // upgraded node already has compiled in removes the upgrade-
        // coordination race entirely, and there was no real benefit to
        // retiring this escape earlier than already planned. See
        // doc-elektron/CHANGELOG-stoic-awakening-retirement.md.
        consensus.StoicAwakeningEndHeight = 150000;
        // MuHash UTXO attestation (doc-elektron/fix-report-utxo-attestation-scalability.md):
        // activated 2026-07-02 at height 137000 -- chosen with real lead time from the
        // then-current tip (63214) for every operator to update, and deliberately before
        // the first mandatory checkpoint (MandatoryPruneDepth, 197280 below) so the very
        // first mainnet snapshot is written and cross-checked consistently as a MuHash
        // value throughout, never straddling the switch. See
        // doc-elektron/CHANGELOG-muhash-attestation.md for the full activation history
        // (Phase 1 exercised on testnet/testnet4/regtest first).
        consensus.MuhashAttestationActivationHeight = 137000;
        // Intra-block dependent-transaction attestation fix
        // (doc-elektron/fix-report-utxo-attestation-intra-block-chain.md): activated at
        // height 170000 -- chosen with the user directly: mainnet tip was ~147000 when
        // decided (2026-07-23), giving a comfortable margin of real lead time. The network
        // currently has only one other independent miner besides the user's own node, who
        // upgrades reliably, so the coordination risk here is lower than for
        // MuhashAttestationActivationHeight and StoicAwakeningEndHeight above, but the user
        // opted for a wider margin than the minimum anyway.
        //
        // 2026-07-24/25 incident: a dependent-transaction pair sitting in the mempool
        // stalled block production entirely network-wide well before this height could be
        // reached. This was first addressed by moving the activation height up twice (to
        // 148360, then 151000), but each attempt still left a live chain-split window
        // between nodes that had and had not yet upgraded before the chosen height
        // arrived -- exactly the risk this height-gating exists to prevent, not something
        // it should itself be causing. Reverted back to the original 170000 here: since
        // every not-yet-upgraded node already has this exact value compiled in, there is
        // no coordination race left to lose no matter how slowly the rollout goes.
        //
        // The actual operational fix for the stall is BlockAssembler::addChunks() in
        // src/node/miner.cpp: it skips any multi-transaction chunk (necessarily an
        // intra-block dependent set) while this fix is not yet active, instead of letting
        // CreateNewBlock() abort the whole template the way it did before. That is a
        // local mining-policy choice about what a given node puts in its own candidate
        // block, not a consensus rule, so it needs no coordinated rollout and carries
        // none of the chain-split risk the activation-height changes did -- any node
        // running it can resume mining immediately on its own, independent of when other
        // miners upgrade. See IntraBlockAttestationFixActivationHeight's doc comment in
        // consensus/params.h for why the underlying fix is height-gated at all rather
        // than applying unconditionally the moment it is deployed.
        consensus.IntraBlockAttestationFixActivationHeight = 170000;
        consensus.MandatoryPruneDepth = 197280; // 137 days at 60s blocks (mainnet default, explicit for clarity)
        consensus.enforce_BIP94 = false;
        consensus.fPowNoRetargeting = false;
        consensus.vDeployments[Consensus::DEPLOYMENT_TESTDUMMY].bit = 28;
        consensus.vDeployments[Consensus::DEPLOYMENT_TESTDUMMY].nStartTime = Consensus::BIP9Deployment::NEVER_ACTIVE;
        consensus.vDeployments[Consensus::DEPLOYMENT_TESTDUMMY].nTimeout = Consensus::BIP9Deployment::NO_TIMEOUT;
        consensus.vDeployments[Consensus::DEPLOYMENT_TESTDUMMY].min_activation_height = 0; // No activation delay
        consensus.vDeployments[Consensus::DEPLOYMENT_TESTDUMMY].threshold = 1815; // 90%
        consensus.vDeployments[Consensus::DEPLOYMENT_TESTDUMMY].period = 2016;

        consensus.nMinimumChainWork = uint256{};
        consensus.defaultAssumeValid = uint256{};

        /**
         * The message start string is designed to be unlikely to occur in normal data.
         * The characters are rarely used upper ASCII, not valid as UTF-8, and produce
         * a large 32-bit integer with any alignment.
         */
        pchMessageStart[0] = 0xe1;
        pchMessageStart[1] = 0xec;
        pchMessageStart[2] = 0x7a;
        pchMessageStart[3] = 0x6e;
        nDefaultPort = 8333;
        nPruneAfterHeight = 197280; // MANDATORY_PRUNE_DEPTH: prune once first checkpoint is reached; retain last 137 days
        m_assumed_blockchain_size = 10; // ~137-day window at 60s blocks (informational)
        m_assumed_chain_state_size = 2;

        genesis = CreateGenesisBlock(1781164284, 8892291, 0x1d7fffff, 1, 5 * COIN);
        consensus.hashGenesisBlock = genesis.GetHash();
        assert(consensus.hashGenesisBlock == uint256{"00000006b054338443f1a5d5534df21eab0d13232028158ae198edbb169f9dad"});
        assert(genesis.hashMerkleRoot == uint256{"0a7087d81dfb14868848c7e02da8408fe721540e63f6cab9a67d0dfc37b19b17"});

        // Note that of those which support the service bits prefix, most only support a subset of
        // possible options.
        // This is fine at runtime as we'll fall back to using them as an addrfetch if they don't support the
        // service bits we want, but we should get them updated to support all service bits wanted by any
        // release ASAP to avoid it where possible.
        vSeeds.emplace_back("seed.elektron-net.org");  // operated by kutlusoy
        vSeeds.emplace_back("seeder.eleknet.org.");  // operated by kutlusoy - elektron-net-1
        vSeeds.emplace_back("seed0.eleknet.org.");   // operated by kutlusoy - elektron-net-2
        vSeeds.emplace_back("seed1.eleknet.org.");   // reserved, currently kutlusoy's node — open for operators
        vSeeds.emplace_back("seed2.eleknet.org.");   // reserved, currently kutlusoy's node — open for operators
        vSeeds.emplace_back("seed3.eleknet.org.");   // reserved, currently kutlusoy's node — open for operators
        vSeeds.emplace_back("seed4.eleknet.org.");   // reserved, currently kutlusoy's node — open for operators
        vSeeds.emplace_back("seed5.eleknet.org.");   // reserved, currently kutlusoy's node — open for operators
        vSeeds.emplace_back("seed6.eleknet.org.");   // reserved, currently kutlusoy's node — open for operators
        vSeeds.emplace_back("seed7.eleknet.org.");   // reserved, currently kutlusoy's node — open for operators
        vSeeds.emplace_back("seed8.eleknet.org.");   // reserved, currently kutlusoy's node — open for operators
        vSeeds.emplace_back("seed9.eleknet.org.");   // reserved, currently kutlusoy's node — open for operators
        vSeeds.emplace_back("seed10.eleknet.org.");   // reserved, currently kutlusoy's node — open for operators
        vSeeds.emplace_back("seed11.eleknet.org.");   // reserved, currently kutlusoy's node — open for operators
        vSeeds.emplace_back("seed12.eleknet.org.");   // reserved, currently kutlusoy's node — open for operators
        vSeeds.emplace_back("seed13.eleknet.org.");   // reserved, currently kutlusoy's node — open for operators
        vSeeds.emplace_back("seed14.eleknet.org.");   // reserved, currently kutlusoy's node — open for operators
        vSeeds.emplace_back("seed15.eleknet.org.");   // reserved, currently kutlusoy's node — open for operators



        base58Prefixes[PUBKEY_ADDRESS] = std::vector<unsigned char>(1,0);
        base58Prefixes[SCRIPT_ADDRESS] = std::vector<unsigned char>(1,5);
        base58Prefixes[SECRET_KEY] =     std::vector<unsigned char>(1,128);
        base58Prefixes[EXT_PUBLIC_KEY] = {0x04, 0x88, 0xB2, 0x1E};
        base58Prefixes[EXT_SECRET_KEY] = {0x04, 0x88, 0xAD, 0xE4};

        bech32_hrp = "be";

        fDefaultConsistencyChecks = false;
        m_is_mockable_chain = false;

        m_assumeutxo_data = {};

        chainTxData = ChainTxData{
            .nTime    = 1781164284,
            .tx_count = 1,
            .dTxRate  = 0.0,
        };

        // Elektron Net: optimized for ~60s block time and smaller chain.
        // Original Bitcoin values (commitment_period=641, redownload_buffer_size=15218)
        // were calculated for a multi-hundred-thousand-block chain. With our faster
        // blocks and much smaller total height, we use tighter parameters that
        // still provide >20 bits of commitment security (2500/100 = 25).
        m_headers_sync_params = HeadersSyncParams{
            .commitment_period = 100,
            .redownload_buffer_size = 2500, // 2500/100 = 25 commitments
        };
    }
};

/**
 * Testnet (v3): public test network which is reset from time to time.
 */
class CTestNetParams : public CChainParams {
public:
    CTestNetParams() {
        m_chain_type = ChainType::TESTNET;
        consensus.signet_blocks = false;
        consensus.signet_challenge.clear();
        consensus.nSubsidyHalvingInterval = 2102400;
        consensus.BIP34Height = 1;
        consensus.BIP34Hash = uint256{};
        consensus.BIP65Height = 1;
        consensus.BIP66Height = 1;
        consensus.CSVHeight = 1;
        consensus.SegwitHeight = 1;
        consensus.MinBIP9WarningHeight = 0;
        consensus.powLimit = uint256{"007fffff00000000000000000000000000000000000000000000000000000000"};
        // Elektron Net: powLimit overflow fix (doc-elektron/fix-report-powlimit-retarget-overflow.md).
        // Active immediately on testnet -- no operator-coordination need here, unlike mainnet.
        consensus.powLimitPostFix = uint256{"000007fffff00000000000000000000000000000000000000000000000000000"};
        consensus.PowLimitFixActivationHeight = 1;
        consensus.nPowTargetTimespan = 2016 * 60; // 1.4 days
        consensus.nPowTargetSpacing = 60;
        consensus.fPowAllowMinDifficultyBlocks = true;
        // MuHash UTXO attestation test activation (doc-elektron/fix-report-utxo-attestation-scalability.md,
        // doc-elektron/CHANGELOG-muhash-attestation.md). NOT active on mainnet. Lowered from 5000 to 250
        // for fast local testnet iteration (still verify against the live tip before real deployment).
        consensus.MuhashAttestationActivationHeight = 250;
        // Intra-block dependent-transaction attestation fix, lowered for fast local
        // testnet iteration -- see CMainParams::IntraBlockAttestationFixActivationHeight
        // above and doc-elektron/fix-report-utxo-attestation-intra-block-chain.md.
        consensus.IntraBlockAttestationFixActivationHeight = 260;
        // Lower checkpoint interval so the automatic UTXO snapshot cycle can actually be
        // observed on testnet without waiting for 197,280 blocks (mainnet default).
        consensus.MandatoryPruneDepth = 300;
        consensus.enforce_BIP94 = false;
        consensus.fPowNoRetargeting = false;
        consensus.vDeployments[Consensus::DEPLOYMENT_TESTDUMMY].bit = 28;
        consensus.vDeployments[Consensus::DEPLOYMENT_TESTDUMMY].nStartTime = Consensus::BIP9Deployment::NEVER_ACTIVE;
        consensus.vDeployments[Consensus::DEPLOYMENT_TESTDUMMY].nTimeout = Consensus::BIP9Deployment::NO_TIMEOUT;
        consensus.vDeployments[Consensus::DEPLOYMENT_TESTDUMMY].min_activation_height = 0; // No activation delay
        consensus.vDeployments[Consensus::DEPLOYMENT_TESTDUMMY].threshold = 1512; // 75%
        consensus.vDeployments[Consensus::DEPLOYMENT_TESTDUMMY].period = 2016;

        consensus.nMinimumChainWork = uint256{};
        consensus.defaultAssumeValid = uint256{};

        pchMessageStart[0] = 0x0b;
        pchMessageStart[1] = 0x11;
        pchMessageStart[2] = 0x09;
        pchMessageStart[3] = 0x07;
        nDefaultPort = 18333;
        nPruneAfterHeight = 300; // matches MandatoryPruneDepth above -- pruning starts at the first checkpoint, same principle as mainnet
        // Mandatory pruning keeps about 300 blocks on this network: a few megabytes, not Bitcoin's testnet3 figures.
        m_assumed_blockchain_size = 1;
        m_assumed_chain_state_size = 1;

        genesis = CreateGenesisBlock(1781164421, 7265942, 0x1d7fffff, 1, 5 * COIN);
        consensus.hashGenesisBlock = genesis.GetHash();
        assert(consensus.hashGenesisBlock == uint256{"00000078233832d6ba39d7693ad96e9e6a8bc869a5f49cfaf4760f2c73c73e4f"});
        assert(genesis.hashMerkleRoot == uint256{"0a7087d81dfb14868848c7e02da8408fe721540e63f6cab9a67d0dfc37b19b17"});

        vFixedSeeds.clear();
        vSeeds.clear();

        base58Prefixes[PUBKEY_ADDRESS] = std::vector<unsigned char>(1,111);
        base58Prefixes[SCRIPT_ADDRESS] = std::vector<unsigned char>(1,196);
        base58Prefixes[SECRET_KEY] =     std::vector<unsigned char>(1,239);
        base58Prefixes[EXT_PUBLIC_KEY] = {0x04, 0x35, 0x87, 0xCF};
        base58Prefixes[EXT_SECRET_KEY] = {0x04, 0x35, 0x83, 0x94};

        bech32_hrp = "tbe";

        vFixedSeeds.clear();

        fDefaultConsistencyChecks = false;
        m_is_mockable_chain = false;

        m_assumeutxo_data = {};

        chainTxData = ChainTxData{
            .nTime    = 1781164421,
            .tx_count = 1,
            .dTxRate  = 0.0,
        };

        // Generated by headerssync-params.py on 2026-02-25.
        m_headers_sync_params = HeadersSyncParams{
            .commitment_period = 673,
            .redownload_buffer_size = 14460, // 14460/673 = ~21.5 commitments
        };
    }
};

/**
 * Testnet (v4): public test network which is reset from time to time.
 */
class CTestNet4Params : public CChainParams {
public:
    CTestNet4Params() {
        m_chain_type = ChainType::TESTNET4;
        consensus.signet_blocks = false;
        consensus.signet_challenge.clear();
        consensus.nSubsidyHalvingInterval = 2102400;
        consensus.BIP34Height = 1;
        consensus.BIP34Hash = uint256{};
        consensus.BIP65Height = 1;
        consensus.BIP66Height = 1;
        consensus.CSVHeight = 1;
        consensus.SegwitHeight = 1;
        consensus.MinBIP9WarningHeight = 0;
        consensus.powLimit = uint256{"007fffff00000000000000000000000000000000000000000000000000000000"};
        // Elektron Net: powLimit overflow fix (doc-elektron/fix-report-powlimit-retarget-overflow.md).
        // Active immediately on testnet4 -- no operator-coordination need here, unlike mainnet.
        consensus.powLimitPostFix = uint256{"000007fffff00000000000000000000000000000000000000000000000000000"};
        consensus.PowLimitFixActivationHeight = 1;
        consensus.nPowTargetTimespan = 2016 * 60; // 1.4 days
        consensus.nPowTargetSpacing = 60;
        consensus.fPowAllowMinDifficultyBlocks = true;
        // Testnet4 starts with the attestation rules that are already proven on mainnet (MuHash
        // attestation active since 137000, the intra-block fix since 170000): both are active from
        // the first block, so the chain never runs the legacy HASH_SERIALIZED path and new nodes,
        // snapshots and pools need no special case below a transition height. The transition itself
        // is still exercised on regtest (50 / 110). Rules that are still under test, such as
        // PQActivationHeight, stay disabled (-1) and are set by a later release with lead time.
        consensus.MuhashAttestationActivationHeight = 1;
        consensus.IntraBlockAttestationFixActivationHeight = 1;
        consensus.MandatoryPruneDepth = 197280; // mainnet value: checkpoints and snapshots follow the mainnet schedule
        consensus.enforce_BIP94 = true;
        consensus.fPowNoRetargeting = false;

        consensus.vDeployments[Consensus::DEPLOYMENT_TESTDUMMY].bit = 28;
        consensus.vDeployments[Consensus::DEPLOYMENT_TESTDUMMY].nStartTime = Consensus::BIP9Deployment::NEVER_ACTIVE;
        consensus.vDeployments[Consensus::DEPLOYMENT_TESTDUMMY].nTimeout = Consensus::BIP9Deployment::NO_TIMEOUT;
        consensus.vDeployments[Consensus::DEPLOYMENT_TESTDUMMY].min_activation_height = 0; // No activation delay
        consensus.vDeployments[Consensus::DEPLOYMENT_TESTDUMMY].threshold = 1512; // 75%
        consensus.vDeployments[Consensus::DEPLOYMENT_TESTDUMMY].period = 2016;

        consensus.nMinimumChainWork = uint256{};
        consensus.defaultAssumeValid = uint256{};

        pchMessageStart[0] = 0x1c;
        pchMessageStart[1] = 0x16;
        pchMessageStart[2] = 0x3f;
        pchMessageStart[3] = 0x28;
        nDefaultPort = 48333;
        nPruneAfterHeight = 197280; // matches MandatoryPruneDepth above
        m_assumed_blockchain_size = 10; // ~137-day window at 60s blocks (informational), as mainnet
        m_assumed_chain_state_size = 2;

        const char* testnet4_genesis_msg = "03/May/2024 000000000000000000001ebd58c244970b3aa9d783bb001011fbe8ea8e98e00e";
        const CScript testnet4_genesis_script = CScript() << "000000000000000000000000000000000000000000000000000000000000000000"_hex << OP_CHECKSIG;
        genesis = CreateGenesisBlock(testnet4_genesis_msg,
                testnet4_genesis_script,
                1781164558,
                1618547,
                0x1d7fffff,
                1,
                5 * COIN);
        consensus.hashGenesisBlock = genesis.GetHash();
        assert(consensus.hashGenesisBlock == uint256{"000000165a03e2afd7a326609e05ea55626c9464b52fe0d2828cabe78d9018ec"});
        assert(genesis.hashMerkleRoot == uint256{"fa6b057c611cbc9a40df72e36140da01bfa98d1371d5e7b36f789228c5004bf5"});

        vFixedSeeds.clear();
        vSeeds.clear();

        base58Prefixes[PUBKEY_ADDRESS] = std::vector<unsigned char>(1,111);
        base58Prefixes[SCRIPT_ADDRESS] = std::vector<unsigned char>(1,196);
        base58Prefixes[SECRET_KEY] =     std::vector<unsigned char>(1,239);
        base58Prefixes[EXT_PUBLIC_KEY] = {0x04, 0x35, 0x87, 0xCF};
        base58Prefixes[EXT_SECRET_KEY] = {0x04, 0x35, 0x83, 0x94};

        bech32_hrp = "tbe";

        vFixedSeeds.clear();

        fDefaultConsistencyChecks = false;
        m_is_mockable_chain = false;

        m_assumeutxo_data = {};

        chainTxData = ChainTxData{
            .nTime    = 1781164558,
            .tx_count = 1,
            .dTxRate  = 0.0,
        };

        // Generated by headerssync-params.py on 2026-02-25.
        m_headers_sync_params = HeadersSyncParams{
            .commitment_period = 606,
            .redownload_buffer_size = 16092, // 16092/606 = ~26.6 commitments
        };
    }
};

/**
 * Signet: test network with an additional consensus parameter (see BIP325).
 */
class SigNetParams : public CChainParams {
public:
    explicit SigNetParams(const SigNetOptions& options)
    {
        std::vector<uint8_t> bin;
        vFixedSeeds.clear();
        vSeeds.clear();

        if (!options.challenge) {
            bin = "512103ad5e0edad18cb1f0fc0d28a3d4f1f3e445640337489abb10404f2d1e086be430210359ef5021964fe22d6f8e05b2463c9540ce96883fe3b278760f048f5189f2e6c452ae"_hex_v_u8;
            vFixedSeeds.clear();
            vSeeds.clear();

            consensus.nMinimumChainWork = uint256{};
            consensus.defaultAssumeValid = uint256{};
            m_assumed_blockchain_size = 1;
            m_assumed_chain_state_size = 1;
            chainTxData = ChainTxData{
                .nTime    = 1781164695,
                .tx_count = 1,
                .dTxRate  = 0.0,
            };
        } else {
            bin = *options.challenge;
            consensus.nMinimumChainWork = uint256{};
            consensus.defaultAssumeValid = uint256{};
            m_assumed_blockchain_size = 0;
            m_assumed_chain_state_size = 0;
            chainTxData = ChainTxData{
                0,
                0,
                0,
            };
            LogInfo("Signet with challenge %s", HexStr(bin));
        }

        if (options.seeds) {
            vSeeds = *options.seeds;
        }

        m_chain_type = ChainType::SIGNET;
        consensus.signet_blocks = true;
        consensus.signet_challenge.assign(bin.begin(), bin.end());
        consensus.nSubsidyHalvingInterval = 2102400;
        consensus.BIP34Height = 1;
        consensus.BIP34Hash = uint256{};
        consensus.BIP65Height = 1;
        consensus.BIP66Height = 1;
        consensus.CSVHeight = 1;
        consensus.SegwitHeight = 1;
        consensus.nPowTargetTimespan = 2016 * 60; // 1.4 days
        consensus.nPowTargetSpacing = 60;
        consensus.fPowAllowMinDifficultyBlocks = false;
        consensus.enforce_BIP94 = false;
        consensus.fPowNoRetargeting = false;
        consensus.MinBIP9WarningHeight = 0;
        consensus.powLimit = uint256{"00000377ae000000000000000000000000000000000000000000000000000000"};
        consensus.vDeployments[Consensus::DEPLOYMENT_TESTDUMMY].bit = 28;
        consensus.vDeployments[Consensus::DEPLOYMENT_TESTDUMMY].nStartTime = Consensus::BIP9Deployment::NEVER_ACTIVE;
        consensus.vDeployments[Consensus::DEPLOYMENT_TESTDUMMY].nTimeout = Consensus::BIP9Deployment::NO_TIMEOUT;
        consensus.vDeployments[Consensus::DEPLOYMENT_TESTDUMMY].min_activation_height = 0; // No activation delay
        consensus.vDeployments[Consensus::DEPLOYMENT_TESTDUMMY].threshold = 1815; // 90%
        consensus.vDeployments[Consensus::DEPLOYMENT_TESTDUMMY].period = 2016;

        // message start is defined as the first 4 bytes of the sha256d of the block script
        HashWriter h{};
        h << consensus.signet_challenge;
        uint256 hash = h.GetHash();
        std::copy_n(hash.begin(), 4, pchMessageStart.begin());

        nDefaultPort = 38333;
        nPruneAfterHeight = 1000;

        genesis = CreateGenesisBlock(1781164695, 1701524, 0x1d7fffff, 1, 5 * COIN);
        consensus.hashGenesisBlock = genesis.GetHash();
        assert(consensus.hashGenesisBlock == uint256{"00000040557e250978f497ad47c7e81a7b429c76abb1c96f28cc584623fd1388"});
        assert(genesis.hashMerkleRoot == uint256{"0a7087d81dfb14868848c7e02da8408fe721540e63f6cab9a67d0dfc37b19b17"});

        m_assumeutxo_data = {};

        base58Prefixes[PUBKEY_ADDRESS] = std::vector<unsigned char>(1,111);
        base58Prefixes[SCRIPT_ADDRESS] = std::vector<unsigned char>(1,196);
        base58Prefixes[SECRET_KEY] =     std::vector<unsigned char>(1,239);
        base58Prefixes[EXT_PUBLIC_KEY] = {0x04, 0x35, 0x87, 0xCF};
        base58Prefixes[EXT_SECRET_KEY] = {0x04, 0x35, 0x83, 0x94};

        bech32_hrp = "tbe";

        fDefaultConsistencyChecks = false;
        m_is_mockable_chain = false;

        // Generated by headerssync-params.py on 2026-02-25.
        m_headers_sync_params = HeadersSyncParams{
            .commitment_period = 620,
            .redownload_buffer_size = 15724, // 15724/620 = ~25.4 commitments
        };
    }
};

/**
 * Regression test: intended for private networks only. Has minimal difficulty to ensure that
 * blocks can be found instantly.
 */
class CRegTestParams : public CChainParams
{
public:
    explicit CRegTestParams(const RegTestOptions& opts)
    {
        m_chain_type = ChainType::REGTEST;
        consensus.signet_blocks = false;
        consensus.signet_challenge.clear();
        consensus.nSubsidyHalvingInterval = 150;
        consensus.BIP34Height = 1; // Always active unless overridden
        consensus.BIP34Hash = uint256();
        consensus.BIP65Height = 1;  // Always active unless overridden
        consensus.BIP66Height = 1;  // Always active unless overridden
        consensus.CSVHeight = 1;    // Always active unless overridden
        consensus.SegwitHeight = 0; // Always active unless overridden
        consensus.MinBIP9WarningHeight = 0;
        consensus.powLimit = uint256{"7fffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffff"};
        // Elektron Net: powLimit overflow fix (doc-elektron/fix-report-powlimit-retarget-overflow.md).
        // Set here for structural consistency with the other networks only -- regtest's
        // powLimit is already near the top of the 256-bit range (right-shifting it by 12
        // bits still doesn't satisfy the safety invariant on its own), but this is a
        // no-op at runtime either way: fPowNoRetargeting below means
        // CalculateNextWorkRequired() is never actually called on regtest, and
        // sanity_check_chainparams() (pow_tests.cpp) already skips the overflow check
        // entirely whenever fPowNoRetargeting is set.
        consensus.powLimitPostFix = uint256{"0007ffffffffffffffffffffffffffffffffffffffffffffffffffffffffffff"};
        consensus.PowLimitFixActivationHeight = -1; // regtest keeps the original powLimit, so the bits stay constant
        consensus.nPowTargetTimespan = 2016 * 60; // 1.4 days
        consensus.nPowTargetSpacing = 60;
        consensus.fPowAllowMinDifficultyBlocks = true;
        // MuHash UTXO attestation: fixed low activation height so the switchover is
        // exercised in every regtest run / functional test (see fix-report §5).
        consensus.MuhashAttestationActivationHeight = 50;
        // Intra-block dependent-transaction attestation fix: fixed activation height, kept
        // above COINBASE_MATURITY (100) so a functional test can actually spend a real
        // (matured) coinbase output to build a dependent-transaction pair on both sides of
        // the gate, not just above MuhashAttestationActivationHeight -- see
        // doc-elektron/fix-report-utxo-attestation-intra-block-chain.md.
        consensus.IntraBlockAttestationFixActivationHeight = 110;
        // Checkpoint interval likewise fixed low so a full snapshot cycle is reachable
        // in a manual/local regtest session without mining hundreds of thousands of blocks.
        consensus.MandatoryPruneDepth = 100;
        consensus.enforce_BIP94 = opts.enforce_bip94;
        consensus.fPowNoRetargeting = true;

        consensus.vDeployments[Consensus::DEPLOYMENT_TESTDUMMY].bit = 28;
        consensus.vDeployments[Consensus::DEPLOYMENT_TESTDUMMY].nStartTime = 0;
        consensus.vDeployments[Consensus::DEPLOYMENT_TESTDUMMY].nTimeout = Consensus::BIP9Deployment::NO_TIMEOUT;
        consensus.vDeployments[Consensus::DEPLOYMENT_TESTDUMMY].min_activation_height = 0; // No activation delay
        consensus.vDeployments[Consensus::DEPLOYMENT_TESTDUMMY].threshold = 108; // 75%
        consensus.vDeployments[Consensus::DEPLOYMENT_TESTDUMMY].period = 144; // Faster than normal for regtest (144 instead of 2016)

        consensus.nMinimumChainWork = uint256{};
        consensus.defaultAssumeValid = uint256{};

        pchMessageStart[0] = 0xfa;
        pchMessageStart[1] = 0xbf;
        pchMessageStart[2] = 0xb5;
        pchMessageStart[3] = 0xda;
        nDefaultPort = 18444;
        nPruneAfterHeight = 100; // matches MandatoryPruneDepth above -- pruning starts at the first checkpoint
        m_assumed_blockchain_size = 0;
        m_assumed_chain_state_size = 0;

        if (opts.pq_activation_height) consensus.PQActivationHeight = *opts.pq_activation_height;
        if (opts.pq_standby_height) consensus.PQStandbyHeight = *opts.pq_standby_height;
        if (opts.initial_subsidy) consensus.nInitialSubsidy = *opts.initial_subsidy;
        if (opts.intra_block_fix_height) consensus.IntraBlockAttestationFixActivationHeight = *opts.intra_block_fix_height;
        if (opts.mandatory_prune_depth) {
            consensus.MandatoryPruneDepth = *opts.mandatory_prune_depth;
            nPruneAfterHeight = *opts.mandatory_prune_depth;
        }

        for (const auto& [dep, height] : opts.activation_heights) {
            switch (dep) {
            case Consensus::BuriedDeployment::DEPLOYMENT_SEGWIT:
                consensus.SegwitHeight = int{height};
                break;
            case Consensus::BuriedDeployment::DEPLOYMENT_HEIGHTINCB:
                consensus.BIP34Height = int{height};
                break;
            case Consensus::BuriedDeployment::DEPLOYMENT_DERSIG:
                consensus.BIP66Height = int{height};
                break;
            case Consensus::BuriedDeployment::DEPLOYMENT_CLTV:
                consensus.BIP65Height = int{height};
                break;
            case Consensus::BuriedDeployment::DEPLOYMENT_CSV:
                consensus.CSVHeight = int{height};
                break;
            }
        }

        for (const auto& [deployment_pos, version_bits_params] : opts.version_bits_parameters) {
            consensus.vDeployments[deployment_pos].nStartTime = version_bits_params.start_time;
            consensus.vDeployments[deployment_pos].nTimeout = version_bits_params.timeout;
            consensus.vDeployments[deployment_pos].min_activation_height = version_bits_params.min_activation_height;
        }

        genesis = CreateGenesisBlock(1296688602, 2, 0x207fffff, 1, 5 * COIN);
        consensus.hashGenesisBlock = genesis.GetHash();
        assert(consensus.hashGenesisBlock == uint256{"752eeff40cb87937e666970e00ffdca686f950c5feca8894d7714086848c6d4f"});
        assert(genesis.hashMerkleRoot == uint256{"0a7087d81dfb14868848c7e02da8408fe721540e63f6cab9a67d0dfc37b19b17"});

        vFixedSeeds.clear(); //!< Regtest mode doesn't have any fixed seeds.
        vSeeds.clear();
        vSeeds.emplace_back("dummySeed.invalid.");

        fDefaultConsistencyChecks = true;
        m_is_mockable_chain = true;

        m_assumeutxo_data = {
            {   // For use by unit tests
                .height = 110,
                .hash_serialized = AssumeutxoHash{uint256{"b4c31a0217aa2f9a50dd5f3b972560b05fdbc7c73867c20eebc5880fb1eb9a9f"}},
                .m_chain_tx_count = 111,
                .blockhash = uint256{"73bec2473b636d62140ba9d4ec6dc44b617ed4e5b35d1f9d11176ca801185d70"},
            },
            {
                // For use by fuzz target src/test/fuzz/utxo_snapshot.cpp
                .height = 200,
                .hash_serialized = AssumeutxoHash{uint256{"1adc436d3958b17a770cff2116a7cdf8ef9a32723b5df0cc253c48397f057240"}},
                .m_chain_tx_count = 201,
                .blockhash = uint256{"25db4ca434500c2b06a93d120f5eb048b9e9c3384ddb4a6a933e04bb4fff6401"},
            },
            {
                // For use by test/functional/feature_assumeutxo.py and test/functional/tool_bitcoin_chainstate.py
                .height = 299,
                .hash_serialized = AssumeutxoHash{uint256{"6b1244c5dd5bdd1431a5c4a759248ffe13919dce391c73d370e00dc1438da83f"}},
                .m_chain_tx_count = 334,
                .blockhash = uint256{"709b01af5b41fb123fb07876c0d13d2c95b3de5c62eda8851b27349bb5519d04"},
            },
        };

        chainTxData = ChainTxData{
            .nTime = 0,
            .tx_count = 0,
            .dTxRate = 0.001, // Set a non-zero rate to make it testable
        };

        base58Prefixes[PUBKEY_ADDRESS] = std::vector<unsigned char>(1,111);
        base58Prefixes[SCRIPT_ADDRESS] = std::vector<unsigned char>(1,196);
        base58Prefixes[SECRET_KEY] =     std::vector<unsigned char>(1,239);
        base58Prefixes[EXT_PUBLIC_KEY] = {0x04, 0x35, 0x87, 0xCF};
        base58Prefixes[EXT_SECRET_KEY] = {0x04, 0x35, 0x83, 0x94};

        bech32_hrp = "rbe";

        // Copied from Testnet4.
        m_headers_sync_params = HeadersSyncParams{
            .commitment_period = 275,
            .redownload_buffer_size = 7017, // 7017/275 = ~25.5 commitments
        };
    }
};

std::unique_ptr<const CChainParams> CChainParams::SigNet(const SigNetOptions& options)
{
    return std::make_unique<const SigNetParams>(options);
}

std::unique_ptr<const CChainParams> CChainParams::RegTest(const RegTestOptions& options)
{
    return std::make_unique<const CRegTestParams>(options);
}

std::unique_ptr<const CChainParams> CChainParams::Main()
{
    return std::make_unique<const CMainParams>();
}

std::unique_ptr<const CChainParams> CChainParams::TestNet()
{
    return std::make_unique<const CTestNetParams>();
}

std::unique_ptr<const CChainParams> CChainParams::TestNet4()
{
    return std::make_unique<const CTestNet4Params>();
}

std::vector<int> CChainParams::GetAvailableSnapshotHeights() const
{
    std::vector<int> heights;
    heights.reserve(m_assumeutxo_data.size());

    for (const auto& data : m_assumeutxo_data) {
        heights.emplace_back(data.height);
    }
    return heights;
}

std::optional<ChainType> GetNetworkForMagic(const MessageStartChars& message)
{
    const auto mainnet_msg = CChainParams::Main()->MessageStart();
    const auto testnet_msg = CChainParams::TestNet()->MessageStart();
    const auto testnet4_msg = CChainParams::TestNet4()->MessageStart();
    const auto regtest_msg = CChainParams::RegTest({})->MessageStart();
    const auto signet_msg = CChainParams::SigNet({})->MessageStart();

    if (std::ranges::equal(message, mainnet_msg)) {
        return ChainType::MAIN;
    } else if (std::ranges::equal(message, testnet_msg)) {
        return ChainType::TESTNET;
    } else if (std::ranges::equal(message, testnet4_msg)) {
        return ChainType::TESTNET4;
    } else if (std::ranges::equal(message, regtest_msg)) {
        return ChainType::REGTEST;
    } else if (std::ranges::equal(message, signet_msg)) {
        return ChainType::SIGNET;
    }
    return std::nullopt;
}
