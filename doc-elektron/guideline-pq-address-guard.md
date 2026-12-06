# Elektron Net: PQ Address Payment Guard Guideline

- **Version:** 0.1 (draft)
- **Date:** December 6, 2026
- **Audience:** Node operators, wallet and service developers, pool developers
- **Reference implementation:** [`elektron-net`](https://github.com/kutlusoy/elektron-net) - `src/wallet/spend.cpp` (`CreateTransactionInternal`), `src/addresstype.cpp` (`IsPQDestination`), `src/consensus/params.h` (`PQPaymentsAllowed`), `src/wallet/test/spend_tests.cpp` - treat as ground truth for anything the doc references
- **See also:** [`eip-0002.md`](https://github.com/kutlusoy/elektron-net-eip/blob/main/eip-0002.md), [`eip-0002-impact-report.md`](https://github.com/kutlusoy/elektron-net-eip/blob/main/docs/eip-0002-impact-report.md), [`BITCOIN_CORE_DIFF.md`](./BITCOIN_CORE_DIFF.md)

---

## 1. Purpose

EIP-2 (DOA-PQ) introduces a PQ address: witness version 2 with an exactly 40-byte program, encoded with the unchanged Bech32m routine (`be1z...` on mainnet, `tbe1z...` on Testnet and Testnet4, `rbe1z...` on regtest). Before activation such an output has no PQ authorization rule. The node already decodes version 2 addresses and accepts them as destinations, so without a guard a user could pay to an unprotected output.

This guideline describes the guard in the Core wallet (EIP-2, class W1, rule 2) and the signals services can use.

## 2. Behaviour

1. `CreateTransaction` rejects a transaction if a recipient or the change destination is a PQ address and `PQPaymentsAllowed(tip_height)` is false. Error text: "Post-quantum (witness version 2) addresses cannot be paid to before their activation is confirmed on this chain".
2. `PQPaymentsAllowed(h)` is true if `PQActivationHeight >= 0` and `h >= PQActivationHeight + PQActivationConfirmations`.
3. Because the check sits in `CreateTransaction`, it covers `sendtoaddress`, `sendmany`, `send`, `sendall`, `fundrawtransaction`, `walletcreatefundedpsbt`, the GUI and the fee bumper.
4. Version 2 programs of any other length are not PQ addresses and are not affected by the guard.
5. `PQActivationHeight` is -1 (never) on every chain. `PQActivationConfirmations` is 6.

## 3. Detecting a PQ address

`validateaddress`, `getaddressinfo` and `decodescript` return `"ispq": true` for a PQ address. The field is absent for all other addresses.

## 4. Testing on regtest

`-testpqactivationheight=<n>` sets the activation height on regtest only. Without it the guard stays active for the whole run.

```
elektrond -regtest -testpqactivationheight=130
```

With height 130 and 6 confirmations, payments to a PQ address are refused up to tip height 135 and allowed from tip height 136.

Unit tests: `spend_tests/pq_address_guard_before_activation` and `spend_tests/pq_address_guard_after_activation`.

## 5. Limits

- The guard covers the Core wallet only. The mobile wallet, pools and the Electrum fork need the same rule (impact report, WP-A).
- A raw transaction built and signed outside the wallet is not checked.
- The guard does not create PQ keys, recognize PQ outputs as the wallet's own, or spend them.

## 6. Constraints for later stages

- **P2P message type names MUST NOT be longer than 12 bytes** (`CMessageHeader::MESSAGE_TYPE_SIZE`). A longer name asserts in the V1 header and is silently corrupted in the V2 transport. The snapshot messages were shortened once for this reason, see `CHANGELOG-muhash-attestation.md`. The unit test `net_tests/net_message_type_names_fit_wire_field` checks every name in `ALL_NET_MESSAGE_TYPES`. This applies to any new P2P message a PQ stage adds. RPC method names have no such limit.

## 7. Checklist

- [x] Guard in `CreateTransactionInternal` for recipients and change
- [x] `IsPQDestination` and chain parameters
- [x] `ispq` in `validateaddress`, `getaddressinfo`, `decodescript`
- [x] Unit tests before and after activation
- [ ] Guard in the mobile wallet, pools and the Electrum fork
- [ ] Decision on the activation mechanism and the value of `PQActivationConfirmations`
