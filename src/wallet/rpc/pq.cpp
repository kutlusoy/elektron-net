// Copyright (c) 2026 The Elektron Net developers
// Distributed under the MIT software license, see the accompanying
// file COPYING or http://www.opensource.org/licenses/mit-license.php.

#include <core_io.h>
#include <key_io.h>
#include <rpc/util.h>
#include <util/strencodings.h>
#include <wallet/coincontrol.h>
#include <wallet/fees.h>
#include <wallet/pq_wallet.h>
#include <wallet/rpc/util.h>
#include <wallet/wallet.h>

namespace wallet {

RPCMethod getnewpqaddress()
{
    return RPCMethod{"getnewpqaddress",
        "Returns a new post-quantum address (EIP-2, witness version 2). The wallet creates its PQ seed on first use.\n",
        {
            {"label", RPCArg::Type::STR, RPCArg::Default{""}, "The label for the address."},
        },
        RPCResult{RPCResult::Type::STR, "address", "The new PQ address"},
        RPCExamples{HelpExampleCli("getnewpqaddress", "") + HelpExampleRpc("getnewpqaddress", "")},
        [](const RPCMethod& self, const JSONRPCRequest& request) -> UniValue
{
    const std::shared_ptr<CWallet> pwallet = GetWalletForJSONRPCRequest(request);
    if (!pwallet) return UniValue::VNULL;
    EnsureWalletIsUnlocked(*pwallet);
    LOCK(pwallet->cs_wallet);
    const std::string label = request.params[0].isNull() ? "" : request.params[0].get_str();
    auto dest = PQGetNewDestination(*pwallet, label);
    if (!dest) throw JSONRPCError(RPC_WALLET_ERROR, util::ErrorString(dest).original);
    return EncodeDestination(*dest);
},
    };
}

RPCMethod importpqseed()
{
    return RPCMethod{"importpqseed",
        "Sets up the PQ seed of a wallet that has none and derives the lookahead window. Without a seed it follows from the wallet key, so a wallet restored from its mnemonic or private key finds its PQ coins again. Run rescanblockchain afterwards.\n",
        {
            {"seed", RPCArg::Type::STR_HEX, RPCArg::Optional::OMITTED, "A 32-byte seed as hex, default: derived from the wallet key."},
            {"lookahead", RPCArg::Type::NUM, RPCArg::Default{int(PQ_DEFAULT_LOOKAHEAD)}, "Number of addresses to derive ahead."},
        },
        RPCResult{RPCResult::Type::NONE, "", ""},
        RPCExamples{HelpExampleCli("importpqseed", "\"0011...\"")},
        [](const RPCMethod& self, const JSONRPCRequest& request) -> UniValue
{
    const std::shared_ptr<CWallet> pwallet = GetWalletForJSONRPCRequest(request);
    if (!pwallet) return UniValue::VNULL;
    std::vector<unsigned char> seed;
    if (!request.params[0].isNull() && !request.params[0].get_str().empty()) {
        const std::string hex = request.params[0].get_str();
        if (!IsHex(hex)) throw JSONRPCError(RPC_INVALID_PARAMETER, "seed must be hex");
        seed = ParseHex(hex);
    }
    EnsureWalletIsUnlocked(*pwallet);
    const uint32_t lookahead = request.params[1].isNull() ? PQ_DEFAULT_LOOKAHEAD : request.params[1].getInt<uint32_t>();
    if (!seed.empty() && seed.size() != PQ_SEED_SIZE) throw JSONRPCError(RPC_INVALID_PARAMETER, "seed must be 32 bytes");
    auto res = PQSetupSeed(*pwallet, seed, lookahead);
    if (!res) throw JSONRPCError(RPC_WALLET_ERROR, util::ErrorString(res).original);
    // A pruned node cannot rescan old blocks, so the PQ outputs are credited from the current UTXO set
    LOCK(pwallet->cs_wallet);
    if (pwallet->chain().havePruned() && !pwallet->chain().isInitialBlockDownload()) {
        bilingual_str scan_error;
        if (!pwallet->ScanUTXOSet(scan_error)) throw JSONRPCError(RPC_WALLET_ERROR, scan_error.original);
    }
    return UniValue::VNULL;
},
    };
}

RPCMethod listpqseeds()
{
    return RPCMethod{"listpqseeds",
        "Lists the PQ seeds that follow from the wallet keys, the active receive chain first. Older wallets may hold coins under the seed of the key with coin type 0.\n"
        "Anyone holding a seed can spend all PQ outputs of it.\n",
        {},
        RPCResult{RPCResult::Type::ARR, "", "", {
            {RPCResult::Type::OBJ, "", "", {
                {RPCResult::Type::STR, "path", "Derivation path of the receive chain, for example 84h/1370h/0h/0"},
                {RPCResult::Type::BOOL, "active", "Whether this is the active receive chain"},
                {RPCResult::Type::STR_HEX, "seed", "The seed"},
            }},
        }},
        RPCExamples{HelpExampleCli("listpqseeds", "")},
        [](const RPCMethod& self, const JSONRPCRequest& request) -> UniValue
{
    const std::shared_ptr<CWallet> pwallet = GetWalletForJSONRPCRequest(request);
    if (!pwallet) return UniValue::VNULL;
    LOCK(pwallet->cs_wallet);
    EnsureWalletIsUnlocked(*pwallet);
    UniValue out(UniValue::VARR);
    for (const auto& c : PQSeedCandidates(*pwallet)) {
        UniValue o(UniValue::VOBJ);
        o.pushKV("path", c.path);
        o.pushKV("active", c.active);
        o.pushKV("seed", HexStr(c.seed));
        out.push_back(std::move(o));
    }
    return out;
},
    };
}

RPCMethod dumppqseed()
{
    return RPCMethod{"dumppqseed",
        "Returns the 32-byte PQ seed as hex. Anyone holding it can spend all PQ outputs of the wallet.\n",
        {},
        RPCResult{RPCResult::Type::STR_HEX, "seed", "The seed"},
        RPCExamples{HelpExampleCli("dumppqseed", "")},
        [](const RPCMethod& self, const JSONRPCRequest& request) -> UniValue
{
    const std::shared_ptr<CWallet> pwallet = GetWalletForJSONRPCRequest(request);
    if (!pwallet) return UniValue::VNULL;
    EnsureWalletIsUnlocked(*pwallet);
    auto seed = PQGetSeed(*pwallet);
    if (!seed) throw JSONRPCError(RPC_WALLET_UNLOCK_NEEDED, util::ErrorString(seed).original);
    return HexStr(*seed);
},
    };
}

RPCMethod listpqunspent()
{
    return RPCMethod{"listpqunspent",
        "Lists unspent PQ outputs that this wallet can spend.\n",
        {},
        RPCResult{RPCResult::Type::OBJ, "", "", {
            {RPCResult::Type::STR_AMOUNT, "balance", "Sum of the listed outputs"},
            {RPCResult::Type::BOOL, "standby", "True if the next block requires the standby suite"},
            {RPCResult::Type::ARR, "unspent", "", {
                {RPCResult::Type::OBJ, "", "", {
                    {RPCResult::Type::STR_HEX, "txid", ""},
                    {RPCResult::Type::NUM, "vout", ""},
                    {RPCResult::Type::STR, "address", ""},
                    {RPCResult::Type::STR_AMOUNT, "amount", ""},
                    {RPCResult::Type::NUM, "confirmations", ""},
                    {RPCResult::Type::NUM, "index", "Derivation index"},
                }},
            }},
        }},
        RPCExamples{HelpExampleCli("listpqunspent", "")},
        [](const RPCMethod& self, const JSONRPCRequest& request) -> UniValue
{
    const std::shared_ptr<CWallet> pwallet = GetWalletForJSONRPCRequest(request);
    if (!pwallet) return UniValue::VNULL;
    LOCK(pwallet->cs_wallet);
    UniValue arr(UniValue::VARR);
    CAmount total = 0;
    for (const auto& c : PQListUnspent(*pwallet)) {
        CTxDestination dest;
        ExtractDestination(c.txout.scriptPubKey, dest);
        UniValue o(UniValue::VOBJ);
        o.pushKV("txid", c.outpoint.hash.GetHex());
        o.pushKV("vout", int(c.outpoint.n));
        o.pushKV("address", EncodeDestination(dest));
        o.pushKV("amount", ValueFromAmount(c.txout.nValue));
        o.pushKV("confirmations", c.depth);
        o.pushKV("index", int(c.index));
        arr.push_back(std::move(o));
        total += c.txout.nValue;
    }
    UniValue res(UniValue::VOBJ);
    res.pushKV("balance", ValueFromAmount(total));
    res.pushKV("standby", Params().GetConsensus().PQStandbyAt(pwallet->GetLastBlockHeight() + 1));
    res.pushKV("unspent", std::move(arr));
    return res;
},
    };
}

RPCMethod sendpq()
{
    return RPCMethod{"sendpq",
        "Sends from the PQ outputs of this wallet. The authorized suite (ML-DSA-44 or SLH-DSA-SHA2-128s) follows the height of the next block. Change goes to a new PQ address.\n",
        {
            {"address", RPCArg::Type::STR, RPCArg::Optional::NO, "Destination address, PQ or any other."},
            {"amount", RPCArg::Type::AMOUNT, RPCArg::Optional::NO, "Amount to send"},
            {"fee_rate", RPCArg::Type::AMOUNT, RPCArg::DefaultHint{"wallet estimate"}, "Fee rate in " + CURRENCY_ATOM + "/vB"},
            {"subtractfeefromamount", RPCArg::Type::BOOL, RPCArg::Default{false}, "Deduct the fee from the amount"},
        },
        RPCResult{RPCResult::Type::OBJ, "", "", {
            {RPCResult::Type::STR_HEX, "txid", ""},
            {RPCResult::Type::STR_AMOUNT, "fee", ""},
            {RPCResult::Type::STR, "suite", "ML-DSA-44 or SLH-DSA-SHA2-128s"},
        }},
        RPCExamples{HelpExampleCli("sendpq", "\"be1z...\" 0.1")},
        [](const RPCMethod& self, const JSONRPCRequest& request) -> UniValue
{
    const std::shared_ptr<CWallet> pwallet = GetWalletForJSONRPCRequest(request);
    if (!pwallet) return UniValue::VNULL;
    EnsureWalletIsUnlocked(*pwallet);
    const CTxDestination dest = DecodeDestination(request.params[0].get_str());
    if (!IsValidDestination(dest)) throw JSONRPCError(RPC_INVALID_ADDRESS_OR_KEY, "Invalid address");
    const CAmount amount = AmountFromValue(request.params[1]);
    LOCK(pwallet->cs_wallet);
    CFeeRate feerate;
    if (!request.params[2].isNull()) {
        feerate = CFeeRate(AmountFromValue(request.params[2], 3));
    } else {
        feerate = GetMinimumFeeRate(*pwallet, CCoinControl{}, nullptr);
    }
    // never below the relay minimum, otherwise the node would not accept the transaction
    feerate = std::max(feerate, GetRequiredFeeRate(*pwallet));
    const bool subtract = !request.params[3].isNull() && request.params[3].get_bool();
    auto res = PQSend(*pwallet, {{dest, amount}}, feerate, subtract);
    if (!res) throw JSONRPCError(RPC_WALLET_ERROR, util::ErrorString(res).original);
    UniValue o(UniValue::VOBJ);
    o.pushKV("txid", res->tx->GetHash().GetHex());
    o.pushKV("fee", ValueFromAmount(res->fee));
    o.pushKV("suite", res->standby ? "SLH-DSA-SHA2-128s" : "ML-DSA-44");
    return o;
},
    };
}

} // namespace wallet
