# Bambodia desktop license and update integration (candidate)

Based on the deployed [API contract](https://github.com/bambodia168-sys/bambodialaravel/blob/3ce042c68495e2bc4547fcdbdcb89818df6fb40a/docs/product-updates-api.md).

Existing studio features remain available during migration. Protected updates require an activated Bambodia license. The private Social Movie Pro draft has been created and verified in Creator Studio. Its fixed public product ID is 806442342 (electron/bambodia-config.json). There is no arbitrary product selector or placeholder credential. A null ID disables network calls. License keys and installation secrets are encrypted using Electron safeStorage; no secrets are exposed in license status or URLs. Startup and periodic polling are best-effort, with server retry limits. The download uses exact target and newer numeric version checks, no redirects, exclusive temporary output and verified size/SHA-256 before publication.

## Required before commercial deployment

- Complete the private Social Movie Pro listing, upload the reviewed release, and obtain approval before live entitlement testing.
- Use an approved release and a dedicated authorized test license to exercise live activation, validation, deactivation, entitlement and archive download.
- Provision Windows Authenticode and macOS Developer ID/notarization, establish expected publisher identity, and test a signed installer-specific update helper and rollback. Until then the app downloads a verified ZIP but does not unpack, execute, or auto-install it. SHA-256 is not a publisher signature.
- Verify native packages, release workflows, and all third-party model licenses/commercial distribution rights (including the current NLLB noncommercial notice), and ensure release review in Bambodia before customers are notified.

Do not distribute candidate installers as signed production releases or treat an outage as license validation.
