# Bambodia desktop license and update integration (candidate)

Based on the deployed [API contract](https://github.com/bambodia168-sys/bambodialaravel/blob/3ce042c68495e2bc4547fcdbdcb89818df6fb40a/docs/product-updates-api.md).

Existing studio features remain available during migration. Protected updates require an activated Bambodia license. The private Social Movie Pro draft has been created and verified in Creator Studio. Its fixed public product ID is 806442342 (electron/bambodia-config.json). There is no arbitrary product selector or placeholder credential. A null ID disables network calls. License keys and installation secrets are encrypted using Electron safeStorage; no secrets are exposed in license status or URLs. Startup and periodic polling are best-effort, with server retry limits. The download uses exact target and newer numeric version checks, no redirects, exclusive temporary output and verified size/SHA-256 before publication.

## Required before commercial deployment

- Complete the private Social Movie Pro listing, upload the reviewed release, and obtain approval before live entitlement testing.
- Use an approved release and a dedicated authorized test license to exercise live activation, validation, deactivation, entitlement and archive download.
- Provision Windows Authenticode and macOS Developer ID/notarization, establish expected publisher identity, and test a signed installer-specific update helper and rollback. The candidate now validates an exact single-installer ZIP profile, streams the member into a private temporary directory, checks size and CRC, and deletes staging without executing anything. When static publisher pins are provisioned, the Windows Authenticode signer certificate hash or the macOS signed/notarized DMG Team ID is checked. A macOS DMG check does not verify the app inside it. Pins are deliberately null until the owner obtains certificates. Automatic installation stays disabled even with valid pins, until the signed native helper, inner bundle verification, transactional upgrade/rollback and recovery tests pass. SHA-256 is not a publisher signature.
- Verify native packages, release workflows, and all third-party model licenses/commercial distribution rights (including the current NLLB noncommercial notice), and ensure release review in Bambodia before customers are notified.

Do not distribute candidate installers as signed production releases or treat an outage as license validation.

## ZIP packaging contract

Run `python scripts/package-marketplace.py <installer> <output.zip>` on a tested native installer. Exactly one root member with the electron-builder filename is permitted; no extra directory entries, comments, symlinks, encryption, data descriptors or ZIP64. A ZIP must be at most 1 GiB. Older arbitrary ZIPs may require repackaging. Candidate archives must not be sold, approved or used to test live commercial entitlements until signing and licensing gates pass.
