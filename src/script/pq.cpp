// Copyright (c) 2026 The Elektron Net developers
// Distributed under the MIT software license, see the accompanying
// file COPYING or http://www.opensource.org/licenses/mit-license.php.

#include <script/pq.h>

#include <hash.h>

#include <algorithm>
#include <string>

namespace pq {

Genesis GenesisBytes(const uint256& genesis_hash)
{
    Genesis g;
    std::reverse_copy(genesis_hash.begin(), genesis_hash.end(), g.begin());
    return g;
}

uint256 LeafHash(Suite suite, const Genesis& g, std::span<const uint8_t> locator, std::span<const uint8_t> pk)
{
    HashWriter h{TaggedHash(Info(suite).leaf_tag)};
    h << std::span{g} << locator << pk;
    return h.GetSHA256();
}

uint256 BranchHash(const uint256& first, const uint256& second)
{
    HashWriter h{TaggedHash("ElektronNet/DOA-PQ/v2/branch")};
    h << first << second;
    return h.GetSHA256();
}

uint256 ReconstructRoot(Suite suite, const Genesis& g, std::span<const uint8_t> locator,
                        std::span<const uint8_t> pk, std::span<const uint8_t> sibling)
{
    const uint256 mine = LeafHash(suite, g, locator, pk);
    const uint256 other{sibling};
    return suite == Suite::ML_DSA_44 ? BranchHash(mine, other) : BranchHash(other, mine);
}

uint256 SigMessage(Suite suite, const Genesis& g, const uint256& inner_digest)
{
    HashWriter h{TaggedHash(Info(suite).sighash_tag)};
    h << std::span{g} << inner_digest;
    return h.GetSHA256();
}

ScriptError CheckWitnessShape(Suite suite, const Genesis& g, std::span<const uint8_t> program,
                              std::span<const std::vector<unsigned char>> items)
{
    const SuiteInfo& info = Info(suite);
    if (items.size() != WITNESS_ITEMS) return SCRIPT_ERR_PQ_WITNESS_SIZE;
    if (items[0].size() != info.pk_size || items[1].size() != info.sig_size || items[2].size() != ROOT_SIZE) {
        return SCRIPT_ERR_PQ_WITNESS_SIZE;
    }
    const auto locator = program.first(LOCATOR_SIZE);
    const auto root = program.subspan(LOCATOR_SIZE, ROOT_SIZE);
    const uint256 rebuilt = ReconstructRoot(suite, g, locator, items[0], items[2]);
    if (!std::equal(root.begin(), root.end(), rebuilt.begin())) return SCRIPT_ERR_PQ_COMMITMENT;
    return SCRIPT_ERR_OK;
}

} // namespace pq
