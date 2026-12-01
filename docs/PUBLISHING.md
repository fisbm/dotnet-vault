# Signed APT repository

APT authenticates a signed Release file, which hashes the package indexes, which hash the `.deb` files. It does not require individual embedded signatures in each `.deb`. This project produces both `InRelease` and `Release.gpg` for current and older clients. See Debian's [apt-secure documentation](https://manpages.debian.org/bookworm/apt/apt-secure.8.en.html) and [repository format](https://wiki.debian.org/DebianRepository/Format).

## Build signed suites with a shared package pool

Create and activate this workspace's Python 3.12+ environment before running
the build or publication commands. [Build instructions](BUILDING.md#set-up-the-build-environment)

Use an operator-owned OpenPGP signing key. The tool never creates a production identity automatically. An RSA signing key compatible with old clients is preferable for this legacy archive; keep private keys out of Git and public outputs. The operator-authorized backup is synced into protected, ignored `source/`. Test-suite keys are disposable and must not become production trust roots.

The production identity is **`Dotnet Vault <dotnet-vault@fis.bm>`**, provisioned on 2026-11-04 with an RSA-4096 certification key and RSA-4096 signing subkey. Both expire on **2036-11-05**, satisfying the requested minimum of ten years. Its primary fingerprint is:

```text
BC6B 9EC6 E41B 46D8 E399 9E7B E555 3670 2A95 23FC
```

At the operator's request, the private backup is stored at `s3://(source bucket)/dotnet-vault-signing-private.asc`; the revocation certificate is `s3://(source bucket)/dotnet-vault-signing-revocation.asc`. The private backup has no separate passphrase and relies on S3 encryption and IAM permissions. Anyone able to read it can sign releases. It must never be copied to the public repository bucket. The source bucket also contains `dotnet-vault-archive-keyring.gpg`, which contains only the public key.

The uploaded backup was downloaded into a separate temporary GPG home, imported, used to sign a test message, and verified with the public key. Temporary local secret files were removed after verification. The local receipt `artifacts/aws/signing/provisioning-receipt.json` records object versions, digests, fingerprints, expiration times and that restoration check. This key is independent of the ACM TLS certificate for the public hostname.

An authorized production signing job runs `prepare-source` and imports
`source/dotnet-vault-signing-private.asc` into a temporary, dedicated mode-0700
`GNUPGHOME`. Verify that its full fingerprint matches the value above before
signing. Keep the private export out of logs and `source/` out of CI artifacts
and caches. Stop the temporary GPG agent and remove its keyring on completion.
The repository builder exports only the public keyring into its output.
[Private source preparation](HOSTING.md#prepare-local-build-sources)

Build the explicitly selected lines and architectures for each suite in its own
output directory. Use `--shared-pool` on `build-set` and on standalone runtime
builds. Include the target's `build-integration` package. For example, with the
local sources prepared, build .NET 10 for two amd64 suites:

```sh
review=artifacts/apt-review
maintainer='Dotnet Vault <dotnet-vault@fis.bm>'
for suite in debian13 ubuntu24.04; do
  python3 -m vault build-set 10.0 --rid linux-x64 --target "$suite" \
    --shared-pool --maintainer "$maintainer" --output "$review/$suite"
  python3 -m vault build-integration --target "$suite" \
    --maintainer "$maintainer" --output "$review/$suite"
done
```

In the shared pool, identical payload packages have the same version and path.
The version suffix `+dotnet-vault+shared.<fingerprint>` identifies the packaged
files, provenance and control fields. Different variants get distinct paths.
Native dependency packages, metapackages and the integration package keep their
distro target. Retain admitted upstream provenance and lifecycle metadata.
Increase the Debian build revision only when preparing an imminent APT release
that replaces a payload at the same upstream version in a suite. This gives APT
a monotonic upgrade order. Use the current revision for isolated test runs and
keep their build outputs in separate directories.

Review a JSON manifest mapping each suite to the complete list of its `.deb`
paths. Use paths relative to the manifest (such as a file under `debian13/`)
or absolute paths. For the two fresh example directories above:

```sh
python3 - "$review" <<'PY'
import json
from pathlib import Path
import sys

review = Path(sys.argv[1])
suites = {suite: sorted(str(p.relative_to(review)) for p in (review / suite).glob("*.deb"))
          for suite in ("debian13", "ubuntu24.04")}
(review / "manifest.json").write_text(json.dumps(suites, indent=2) + "\n")
PY
python3 -m vault repo-multi --manifest "$review/manifest.json" \
  --key BC6B9EC6E41B46D8E3999E7BE55536702A9523FC \
  --output "$review/repo"
```

The builder checks each suite's dependency closure from its own manifest
entries. It writes one `pool/main/` and independent signed indexes under
`dists/<suite>/`. It rejects conflicting bytes at a shared package identity
and only exposes the output after verifying the signatures. For a single suite,
`vault repo --suite <target> ...` also accepts explicit package paths.

APT clients use the distro target in the source entry. It selects the index path and
Release `Codename`. Release `Suite` is `dotnet-vault`, which gives listings
such as `dotnet10/dotnet-vault`. The archive uses `NotAutomatic: yes` and
`ButAutomaticUpgrades: yes` to give Vault packages a default priority of 100.
Users can opt into higher priority through APT preferences.

Publish metapackages alongside their exact SDK dependencies, and runtime
dependencies where the historical package declares them. The builder checks
the versioned Vault dependencies in the split component graph. Build tracks
together with `build-set` and include the required integration revision.
Compare the bundled ASP.NET Core versions against the catalog. When the SDK
bundles an older patch, include the selected standard standalone ASP.NET
Core archive with `build-set ... --aspnet-runtime LINE` and retest the affected
suite. For example, SDK 2.2.402 bundles ASP.NET Core 2.2.7, while the selected
standalone ASP.NET Core runtime is 2.2.8.

## First public release inventory

The November 24 release candidate uses the pinned
[`catalog/releases.json`](../catalog/releases.json) and matching inventory.
The catalog's SHA-256 is
`75d7af7a4647456b681078985f98f57f6b5d173d39097a8fb1c564743b27e354`.
The metadata, target profiles, source audit, and S3 receipt are in the private
`evidence/20261124-release-candidate/` prefix. Recheck upstream on launch day
and rebuild and revalidate any changed selections before signing the release.

The November 25 launch inventory audit found the same 49 selections and
recorded the proposed package paths in
`artifacts/validation/launch-inventory-20261125/manifest.json`. The matching
`audit.json` maps each suite and architecture to exact package hashes, probe
logs, and exclusions. The November 26 metadata refresh confirmed that all 49
selections still matched. The audited inventory went live on November 26.
See the [launch audit](VALIDATION.md#launch-inventory-audit-2026-11-25) and
[release validation](VALIDATION.md#first-public-apt-release-2026-11-26).

### Release preparation checklist

1. Freeze the launch-date catalog and inventory. Build the exact selected versions
   and SDK tracks for the launch suites and architectures. Record missing upstream
   artifacts and the operator-accepted SDK 1.0.4 inputs in the release inventory.
2. Validate the signed amd64 release candidates in the frozen distro images. Confirm
   APT selects the suite's dependencies, and check install, application restore,
   build and run, runtime-only install and removal. Update the compatibility
   matrix using the tested package digests.
3. Rehearse the ordered S3 publication and HTTPS checks below with a disposable
   key. Include a second release that keeps the earlier version installable and a
   metadata renewal. Verify the signed index through APT, checksum downloaded
   packages and exercise both client setup formats.
4. Once the remaining work is complete, validate the selected ARM64 and ARM32
   packages independently before including them in the public release.
5. Publish the reviewed inventory using the production key. Verify the released
   suites over HTTPS before updating the homepage with the live setup instructions
   and suite list.

The release inventory must cover every passing combination in the qualification
matrix. Test the final package bytes through signed APT indexes and confirm that
the public indexes contain the exact qualified versions before closing the release.
Update the compatibility results with the evidence from the signed release packages.

## Open post-release issue — Ubuntu interim releases

Test Vault packages from the `ubuntu24.04` suite on Ubuntu 24.10, 25.04,
and 25.10 in matching containers. Record which versions and architectures
can satisfy APT dependencies, install, and restore, build, and run a sample
application. Use the results to decide where a tested suite override is
enough and where a separate suite needs its own dependency profile.
The initial APT release uses the existing validated Ubuntu suites.

## Publish at the stable URL

Each distro suite uses `https://dotnet-vault.fis.bm/apt`. On an update, build
with the previously published `.deb` files alongside the new files for that
suite. Keep each version in both the pool and the signed indexes so users can
find it with `apt-cache madison` and request it by exact version. Verify the
complete package inventory against the previous release before uploading.
Retain provenance and signed metadata in release records.

Upload the versioned pool and SHA-256/SHA-512 `by-hash` indexes before updating
the canonical indexes, detached Release pair and finally `InRelease`. Keep
older by-hash objects available so clients can finish an update started against
earlier metadata. Give mutable metadata short cache lifetimes. Clients using
canonical index paths can retry after propagation if an update overlaps
publication.

`python -m vault.apt_publish` verifies both signatures, the pinned public key,
both keyring encodings, and the signed hashes of indexes and packages. It
derives the upload list from the signed suite indexes. For an update, pass
`--previous` with the preceding reviewed repository directory. The publisher
checks that every previously published package entry still points to the same
bytes in each suite and architecture. It also checks that superseded
hash-addressed indexes remain in S3.

Run one publishing job per repository prefix at a time, including during a
retry.
Run from unchanged, reviewed local directories. Set `DOTNET_VAULT_DEB_BUCKET`,
`DOTNET_VAULT_DISTRIBUTION_ID`, and `AWS_PROFILE` in the operator environment
or CI secrets. Record the local plan before an authorized upload.

```sh
fingerprint=BC6B9EC6E41B46D8E3999E7BE55536702A9523FC
python -m vault.apt_publish "$review/repo" --prefix apt --fingerprint "$fingerprint" \
  --receipt "$review/upload-plan.json"
python -m vault.apt_publish "$review/repo" --prefix apt --fingerprint "$fingerprint" \
  --apply --receipt "$review/upload-receipt.json"
```

Add `--previous PATH` to both commands on subsequent releases. The uploader
uses conditional S3 writes and verifies checksum, length and version ID after
each upload. If interrupted, rerun with the same reviewed directories and a
new receipt path. Immutable files can be reused by checksum. The publisher
stops on remote contents outside the reviewed transition. Each suite's
`InRelease` is updated last. Suites can become visible at different times.

After the recorded CloudFront invalidation completes, run the publisher with
`--verify-https` and a new receipt path. This reads back the public keyrings
and signed and hash-addressed indexes. Then run the isolated APT install checks
for the published suite and architecture selections. When checking package
URLs directly, encode literal `+` characters as `%2B`. APT does this when
fetching packages. [Amazon S3 object key naming](https://docs.aws.amazon.com/AmazonS3/latest/userguide/object-keys.html)

### Renew signed metadata

The default validity for signed APT metadata is 1,825 days (about five
years). `--valid-days` accepts 1 to 3,650 days. Check the earliest
`Valid-Until` across published suites and start renewal at least seven days
before it expires. Choose a validity that ends before the signing key
expires. Renewing metadata with the existing key requires no client
configuration changes. Longer validity also extends the time APT can accept
an older signed index. [APT freshness checks](https://manpages.debian.org/trixie/apt/apt.conf.5.en.html#Check-Valid-Until)

The complete December 1 revision 1 release is valid through November 30,
2031. Start renewal by November 23, 2031 if a release has not already
advanced the expiry. Use `artifacts/validation/complete-r1-20261201/repo`
as `--previous` for the next publication.

Use the same reviewed package manifest and authorized signing key with
`repo-multi`. Verify that the expiry advances and the package inventory is
unchanged. Publish using the current release as `--previous`, then verify
that HTTPS and APT see the fresh signed metadata. Keep the signed output
and the publication and verification receipts.

### Revision 1 public baseline

The November 26 reset replaced the preliminary launch indexes with revision 1
packages for the same upstream selection, suites and architectures. The
preliminary signed release and its immutable objects were retained for
rollback and clients with cached indexes. Regular publication preserves all
versions indexed from the revision 1 baseline onward.

The Bash integration refresh replaced the revision 1
`dotnet-integration` objects across all 12 suites while the repository
was still used for fresh-image testing. S3 versioning retained the
previous object versions. The refresh left the .NET payloads intact.

On December 1 the complete revision 1 release added all 279 passing SDK
combinations missing from the standard suites. Ubuntu 16.04 amd64 gained
.NET Core 2.0 in the standard suite alongside the existing optional portable
suite. The published inventory covers all 429 passing matrix cells across
34 architecture indexes. The signed pool contains 1,337 files, including all
581 previously published files at the same paths and hashes.
[Release validation](VALIDATION.md#complete-revision-1-apt-release--2026-12-01)

### Rehearse with a disposable key

Set the deployment variables above in the activated project environment.
Choose a fresh run name. The script generates two harmless fixture packages
and publishes only under `apt-rehearsal/RUN` on the existing HTTPS host.

```sh
PYTHONPATH=. python scripts/rehearse-apt-publish.py --run rehearsal-01 \
  --output artifacts/validation/apt-rehearsal-01
```

The script interrupts the second publication before `InRelease`, verifies
that fresh APT clients can still download the first release, resumes the
upload, and checks both versions with exact APT version requests. It then
renews the signatures and verifies the later expiry with unchanged packages
and indexes. Each stage writes its evidence into the output directory.

The [AWS storage setup](HOSTING.md) keeps repository files and upstream
archives in separate buckets. Serve signed repository files through CloudFront
and keep source tarball access authenticated.

## Configure a client

These examples use the published Debian 13 amd64 suite. Both public keyring encodings are available at the website root.

The same public key is provided in two encodings:

- `https://dotnet-vault.fis.bm/dotnet-vault-archive-keyring.gpg`: binary OpenPGP public keyring, including compatibility with older APT clients.
- `https://dotnet-vault.fis.bm/dotnet-vault-archive-keyring.asc`: ASCII-armored public key, directly usable with APT 1.4+.

Verify the full primary fingerprint against `BC6B9EC6E41B46D8E3999E7BE55536702A9523FC` through the maintainer's separately published identity before trusting either file. Use mode 0644 so APT can read the installed public key. Both encodings can be used with `Signed-By` on suitable APT versions; the file extension must match the encoding. See [APT key formats](https://manpages.debian.org/bookworm/apt/apt-key.8.en.html#SUPPORTED_KEYRING_FILES).

For a traditional `/etc/apt/sources.list.d/dotnet-vault.list`, install the binary file as `/etc/apt/keyrings/dotnet-vault-archive-keyring.gpg` and use:

```text
deb [arch=amd64 signed-by=/etc/apt/keyrings/dotnet-vault-archive-keyring.gpg] https://dotnet-vault.fis.bm/apt debian13 main
```

For a modern `/etc/apt/sources.list.d/dotnet-vault.sources`, install the armored file as `/etc/apt/keyrings/dotnet-vault-archive-keyring.asc` (create the directory with mode 0755 if needed) and use:

```text
Types: deb
URIs: https://dotnet-vault.fis.bm/apt
Suites: debian13
Components: main
Architectures: amd64
Signed-By: /etc/apt/keyrings/dotnet-vault-archive-keyring.asc
```

Configure one source format and match the suite and architecture to the machine. Modern clients may also use the binary `.gpg` key. The `.list` versus deb822 `.sources` format is independent of the key encoding; both retain repository-scoped trust. See [APT source formats](https://manpages.debian.org/bookworm/apt/sources.list.5.en.html).

Then, in the matching Debian 13 environment:

```sh
sudo apt-get update
sudo apt-get install dotnet-sdk-10.0
```

Very old APT clients may need `apt-transport-https` and current CA certificates from their distribution archive first. Keep archive authentication enabled and renew expired repository signatures. Key rotation and a keyring update package remain future publication work.

## Migration and repository preference

The signed Release has `Origin: Dotnet Vault`. The opt-in preferences in [MIGRATION.md](MIGRATION.md) use that field to prioritize these packages over distro rebuilds, including deliberate downgrades when necessary. Review APT's proposed changes when switching from a distro package. Automated renewal remains future deployment work.
