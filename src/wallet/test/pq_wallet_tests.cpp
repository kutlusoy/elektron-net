// Copyright (c) 2026-present The Elektron Net developers
// Distributed under the MIT software license, see the accompanying
// file COPYING or http://www.opensource.org/licenses/mit-license.php.

#include <test/util/setup_common.h>
#include <wallet/pq_wallet.h>
#include <wallet/sqlite.h>
#include <wallet/wallet.h>

#include <sqlite3.h>

#include <boost/test/unit_test.hpp>

#include <string>
#include <string_view>

namespace wallet {
namespace {
std::string g_fail_marker;

class FailingBatch : public SQLiteBatch
{
public:
    using SQLiteBatch::SQLiteBatch;
    bool WriteKey(DataStream&& key, DataStream&& value, bool overwrite = true) override
    {
        const std::string_view k{reinterpret_cast<const char*>(key.data()), key.size()};
        if (!g_fail_marker.empty() && k.find(g_fail_marker) != std::string_view::npos) return false;
        return SQLiteBatch::WriteKey(std::move(key), std::move(value), overwrite);
    }
};

class FailingDatabase : public SQLiteDatabase
{
public:
    FailingDatabase() : SQLiteDatabase(fs::PathFromString("mock/"), fs::PathFromString("mock/wallet.dat"), DatabaseOptions(), SQLITE_OPEN_MEMORY) {}
    bool Backup(const std::string&) const override { return true; }
    std::string Filename() override { return "failing"; }
    std::vector<fs::path> Files() override { return {}; }
    std::string Format() override { return "sqlite-mock"; }
    std::unique_ptr<DatabaseBatch> MakeBatch() override { return std::make_unique<FailingBatch>(*this); }
};

std::unique_ptr<CWallet> MakeWallet()
{
    auto wallet = std::make_unique<CWallet>(nullptr, "", std::make_unique<FailingDatabase>());
    LOCK(wallet->cs_wallet);
    wallet->SetWalletFlag(WALLET_FLAG_DESCRIPTORS);
    return wallet;
}

bool Stored(CWallet& wallet, const std::string& key)
{
    return wallet.GetDatabase().MakeBatch()->Exists(key);
}
} // namespace

BOOST_FIXTURE_TEST_SUITE(pq_wallet_tests, BasicTestingSetup)

BOOST_AUTO_TEST_CASE(failed_seed_setup_changes_nothing_and_can_be_repeated)
{
    for (const std::string marker : {"pqprogram", "pqnext", "pqseed"}) {
        auto wallet = MakeWallet();
        const std::vector<unsigned char> seed(PQ_SEED_SIZE, 0x11);
        g_fail_marker = marker;
        {
            LOCK(wallet->cs_wallet);
            BOOST_CHECK(!PQSetupSeed(*wallet, seed, 5));
            BOOST_CHECK(!wallet->m_pq.has_seed);
            BOOST_CHECK(wallet->m_pq.programs.empty());
            BOOST_CHECK_EQUAL(wallet->m_pq.next_index, 0U);
        }
        // the seed record of the aborted transaction is not left behind
        BOOST_CHECK(!Stored(*wallet, "pqseed"));
        g_fail_marker.clear();
        LOCK(wallet->cs_wallet);
        BOOST_REQUIRE(PQSetupSeed(*wallet, seed, 5));
        BOOST_CHECK(wallet->m_pq.has_seed);
        BOOST_CHECK_EQUAL(wallet->m_pq.programs.size(), 5U);
        BOOST_CHECK(Stored(*wallet, "pqseed"));
    }
    g_fail_marker.clear();
}

BOOST_AUTO_TEST_CASE(failed_address_creation_does_not_advance_the_wallet)
{
    auto wallet = MakeWallet();
    {
        LOCK(wallet->cs_wallet);
        BOOST_REQUIRE(PQSetupSeed(*wallet, std::vector<unsigned char>(PQ_SEED_SIZE, 0x22), 3));
    }
    const auto programs = WITH_LOCK(wallet->cs_wallet, return wallet->m_pq.programs.size());
    g_fail_marker = "pqnext";
    BOOST_CHECK(!PQGetNewDestination(*wallet, "x"));
    g_fail_marker.clear();
    BOOST_CHECK_EQUAL(WITH_LOCK(wallet->cs_wallet, return wallet->m_pq.programs.size()), programs);
    BOOST_CHECK_EQUAL(WITH_LOCK(wallet->cs_wallet, return wallet->m_pq.next_index), 0U);
    BOOST_CHECK(PQGetNewDestination(*wallet, "x"));
    BOOST_CHECK_EQUAL(WITH_LOCK(wallet->cs_wallet, return wallet->m_pq.next_index), 1U);
}

BOOST_AUTO_TEST_SUITE_END()
} // namespace wallet
