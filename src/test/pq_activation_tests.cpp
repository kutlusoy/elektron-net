// Copyright (c) 2026-present The Elektron Net developers
// Distributed under the MIT software license, see the accompanying
// file COPYING or http://www.opensource.org/licenses/mit-license.php.

#include <chainparams.h>
#include <test/util/setup_common.h>

#include <boost/test/unit_test.hpp>

#include <limits>

BOOST_FIXTURE_TEST_SUITE(pq_activation_tests, BasicTestingSetup)

BOOST_AUTO_TEST_CASE(pq_never_active_by_default)
{
    for (const auto& params : {CChainParams::Main(), CChainParams::TestNet(), CChainParams::TestNet4(),
                               CChainParams::RegTest({})}) {
        const auto& consensus{params->GetConsensus()};
        BOOST_CHECK_EQUAL(consensus.PQActivationHeight, -1);
        BOOST_CHECK(!consensus.PQPaymentsAllowed(std::numeric_limits<int>::max()));
    }
}

BOOST_AUTO_TEST_CASE(pq_regtest_activation_height)
{
    CChainParams::RegTestOptions options;
    options.pq_activation_height = 100;
    const auto& consensus{CChainParams::RegTest(options)->GetConsensus()};
    BOOST_CHECK(!consensus.PQPaymentsAllowed(105));
    BOOST_CHECK(consensus.PQPaymentsAllowed(106));
}

// Existing activations must not move when PQ parameters are added.
BOOST_AUTO_TEST_CASE(existing_activation_heights_unchanged)
{
    const auto& main{CChainParams::Main()->GetConsensus()};
    BOOST_CHECK_EQUAL(main.MuhashAttestationActivationHeight, 137000);
    BOOST_CHECK_EQUAL(main.IntraBlockAttestationFixActivationHeight, 170000);
    BOOST_CHECK_EQUAL(main.PowLimitFixActivationHeight, 500000);
    BOOST_CHECK_EQUAL(main.StoicAwakeningEndHeight, 150000);
    BOOST_CHECK_EQUAL(main.MandatoryPruneDepth, 197280U);

    {
        const auto& consensus{CChainParams::TestNet()->GetConsensus()};
        BOOST_CHECK_EQUAL(consensus.MuhashAttestationActivationHeight, 250);
        BOOST_CHECK_EQUAL(consensus.IntraBlockAttestationFixActivationHeight, 260);
        BOOST_CHECK_EQUAL(consensus.PowLimitFixActivationHeight, 1);
        BOOST_CHECK_EQUAL(consensus.MandatoryPruneDepth, main.MandatoryPruneDepth); // same depth as mainnet
    }
    // Testnet4 starts with the attestation rules proven on mainnet, active from the first block.
    {
        const auto& consensus{CChainParams::TestNet4()->GetConsensus()};
        BOOST_CHECK_EQUAL(consensus.MuhashAttestationActivationHeight, 1);
        BOOST_CHECK_EQUAL(consensus.IntraBlockAttestationFixActivationHeight, 1);
        BOOST_CHECK_EQUAL(consensus.PowLimitFixActivationHeight, 1);
        BOOST_CHECK_EQUAL(consensus.MandatoryPruneDepth, main.MandatoryPruneDepth); // same depth as mainnet
        BOOST_CHECK_EQUAL(consensus.PQActivationHeight, -1); // rules under test are set by a later release
    }
}

BOOST_AUTO_TEST_SUITE_END()
