# Vendored post-quantum signature code

Pinned sources used by the EIP-2 (DOA-PQ) verifier. No download happens during the build.

| Directory | Upstream | Commit | Licence | Used for |
|---|---|---|---|---|
| `mldsa-native/` | https://github.com/pq-code-package/mldsa-native | `dc29c507bb0d9bae4e6c64b8095dc0518f5c58d2` | Apache-2.0 OR ISC OR MIT | ML-DSA-44 (FIPS 204) |
| `slhdsa-c/` | https://github.com/pq-code-package/slhdsa-c | `4d41884ab277ad7511fdc54123744a565b79b9a1` | Apache-2.0 OR ISC OR MIT | SLH-DSA-SHA2-128s (FIPS 205) |

Both are portable C builds without assembly or native backends, so they compile unchanged with the Android NDK.
`mldsa-native` is built with `MLD_CONFIG_PARAMETER_SET=44` and `MLD_CONFIG_NO_RANDOMIZED_API`; the `native` directories and `.S` files are not vendored.
Only the SHA2 parts of `slhdsa-c` are vendored. `pq_shim.c` and `pq_sigs.*` are the only project code in this directory.
