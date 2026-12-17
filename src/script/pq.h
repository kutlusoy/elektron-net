// Copyright (c) 2026 The Elektron Net developers
// Distributed under the MIT software license, see the accompanying
// file COPYING or http://www.opensource.org/licenses/mit-license.php.

#ifndef ELEKTRON_SCRIPT_PQ_H
#define ELEKTRON_SCRIPT_PQ_H

#include <crypto/pq/pq_sigs.h>
#include <script/script_error.h>
#include <uint256.h>

#include <array>
#include <cstdint>
#include <span>
#include <vector>

/** EIP-2 (DOA-PQ) byte contract: witness version 2, 40-byte program = 8-byte locator || 32-byte root. */
namespace pq {

inline constexpr size_t PROGRAM_SIZE = 40;
inline constexpr size_t LOCATOR_SIZE = 8;
inline constexpr size_t ROOT_SIZE = 32;
inline constexpr size_t WITNESS_ITEMS = 3;

using Genesis = std::array<uint8_t, 32>;

/** Genesis hash in canonical display order (reverse of the in-memory uint256 bytes). */
Genesis GenesisBytes(const uint256& genesis_hash);

uint256 LeafHash(Suite suite, const Genesis& g, std::span<const uint8_t> locator, std::span<const uint8_t> pk);
uint256 BranchHash(const uint256& first, const uint256& second);

/** Root of the ordered two-leaf tree. The leaf of `suite` is rebuilt from pk, the other leaf is `sibling`. */
uint256 ReconstructRoot(Suite suite, const Genesis& g, std::span<const uint8_t> locator,
                        std::span<const uint8_t> pk, std::span<const uint8_t> sibling);

/** Message signed by the suite: TH(sighash tag of the suite, g || inner BIP341 key-path digest). */
uint256 SigMessage(Suite suite, const Genesis& g, const uint256& inner_digest);

/** Item count, item sizes and commitment of a spend. Does not check the signature. */
ScriptError CheckWitnessShape(Suite suite, const Genesis& g, std::span<const uint8_t> program,
                              std::span<const std::vector<unsigned char>> items);

} // namespace pq

#endif // ELEKTRON_SCRIPT_PQ_H
