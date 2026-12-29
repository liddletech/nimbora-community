# AWS Certificate Manager persistence

Starting in 4.21.0-alpha.5, enable `PERSISTENCE=1`, mount the same volume at
`/var/lib/localstack` and set `PERSISTENCE_KEY_FILE` to a file containing
32 raw bytes inside the container. Include `acm` if you restrict services
with `SERVICES`. See [persistence configuration](persistence-configuration.md)
for the Compose overlay and save strategies.

With a fresh volume and no key, ACM works in memory. Certificates disappear
when the container stops. Adding a key later cannot recover those certificates.
If an encrypted ACM snapshot already exists, a missing or incorrect key
prevents it from loading. Restore the original key before restarting.
Keep that key separate from the state volume and its backups.

## Recovery scope

The encrypted `state/acm/state.json` snapshot and mirror retain requested
and imported certificate ARNs, PEM certificates, chains, private keys,
creation times, options, tags and request tokens by account and region.
Tokens retain their original expiration times. Validation and expiration
follow the emulator's clock after recovery. Restoring a certificate does
not issue a replacement or append another root certificate to its chain.

The snapshot excludes account-level expiry notification settings. Restoring
a certificate does not recreate attached load balancers or establish trust
outside the emulator. Deleting a certificate updates current state. Earlier
backups may still contain its encrypted key material.

## Verify recovery

[Build Alpha.11](../README.md#test-4210-alpha11-locally) and run
`bash scripts/test_persistence.sh`. The test requests an exportable certificate,
imports a copy and verifies the original certificate and corresponding key
after encrypted recovery. It also checks tag updates, account and region
isolation, restart and deletion. The state tests check that private keys
are absent from plaintext backup contents and that wrong or missing keys
leave both encrypted copies unchanged.
