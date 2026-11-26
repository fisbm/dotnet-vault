# AWS storage

The project uses two private S3 buckets in **us-east-1**, provisioned on 2026-11-04. Repository files refer to them only as **(deb bucket)** and **(source bucket)**. Keep actual bucket names, AWS account identifiers and deployment credentials in ignored local configuration, receipts or CI secrets.

| Bucket | Intended contents | Delivery |
| --- | --- | --- |
| (deb bucket) | Compatibility website and public test logs, `.deb` packages, APT indexes, signed Release files and the public archive keyring | CloudFront distribution using Origin Access Control (OAC) |
| (source bucket) | Original Microsoft tarballs, preserved OS container images, upstream metadata, provenance and operator-authorized private OpenPGP backup | Authenticated operator/build access only |

Both buckets have all four S3 Block Public Access settings enabled, bucket-owner-enforced ownership (ACLs disabled), default SSE-S3/AES256 encryption, and versioning enabled. A bucket policy denies insecure transport for non-service principals. AWS service principals are exempt from that transport condition to accommodate service-to-service requests; the exemption does not grant them access. These settings follow [AWS S3 security guidance](https://docs.aws.amazon.com/AmazonS3/latest/userguide/security-best-practices.html).

The only lifecycle rule aborts incomplete multipart uploads after seven days. Completed objects and previous object versions have no automatic expiration or archival transition. Versioning supports recovery from accidental replacement or deletion; retained versions consume storage and are not an independent backup. Tags identify the project and each bucket's purpose.

Configuration readbacks are saved locally in `artifacts/aws/bucket-setup.json`. AWS credentials must stay out of both buckets and Git. The private OpenPGP backup stays in the private source bucket root. S3 website hosting is disabled. CloudFront serves the website and public key at `https://dotnet-vault.fis.bm/`. The first signed APT release went live under `/apt` on 2026-11-26. See the [release validation](VALIDATION.md#first-public-apt-release-2026-11-26).

## Build access

The build process uses its own Python virtual environment. Private source
operations require AWS CLI v2 with an authenticated profile. Independent
builds can fetch directly from Microsoft. [Build instructions](BUILDING.md)

Future deployment jobs should use a dedicated IAM role with temporary credentials and permissions limited to their work. Source access and official signing are intended for the operator's team. A job that can read `dotnet-vault-signing-private.asc` can sign releases; a publisher additionally needs repository-write permissions. Those roles and CI authentication have not been configured. Bucket policies currently grant no additional access; existing IAM permissions govern authenticated access.

The production private key and revocation certificate are stored at the source bucket root, alongside the public keyring. The private backup is protected by S3 encryption and IAM, without an additional OpenPGP passphrase. Local temporary secret copies were removed after the backup restoration/signature check. [Production key and recovery procedure](PUBLISHING.md#build-signed-suites-with-a-shared-package-pool)

Source archives use content-addressed keys. Verified Microsoft archives use
`verified/sha512/<upstream-sha512>.tar.gz`, and the two pinned SDK 1.0.4
inputs use `accepted/sha512/<local-sha512>.tar.gz`. The original
`quarantine/sha512/` copy remains historical checksum evidence. The dated
`evidence/` prefix holds catalog metadata, mirror receipts and a manifest
mapping selected product versions, architectures and upstream URLs to object
keys. Uploads use conditional writes and S3-validated full-object SHA-256.
Recheck the upstream SHA-512 when restoring a verified archive for a build.

On 2026-11-04, preservation completed for **71 upstream-checksum-verified tarballs**, **one quarantined SDK 1.0.4 tarball**, and **20 provenance files**, totaling **7,161,907,991 bytes (6.670 GiB)**. The archive manifest and completed upload receipt were also saved under the dated evidence prefix. Each uploaded object has a verified S3 checksum and recorded version ID. Local evidence is in `artifacts/aws/source-archive/{manifest,upload-receipt,completion-verification}.json`. Both buckets were rechecked as private and versioned after completion. On 2026-11-05, the local archives were migrated into `source/` and the duplicate old cache was retired after verification; historical receipts remain intact.

## Prepare local build sources

Run from the repository root in its own activated Python venv. Set the actual source bucket name using local configuration or CI secrets, never a committed file:

```sh
export DOTNET_VAULT_SOURCE_BUCKET='(source bucket)'
python3 -m vault prepare-source --profile YOUR_AWS_PROFILE --region us-east-1
```

This runs authenticated AWS CLI v2 `s3 sync` into `source/` with S3 checksum verification enabled. It does not delete local files. The directory is owner-only and all contents except `.gitkeep` are ignored by Git. It includes private signing backups: never publish this tree or collect it as CI artifacts/caches. Interrupted sync can be rerun. A corrupt local archive makes verification fail; remove only that identified corrupt local copy and rerun preparation to restore it.

Preparation checks every verified archive against its content-addressed
filename and counts matches to the selected catalog. Historical archives
can be preserved separately from the current selection. Builds recheck
the authoritative SHA-512 under `source/verified/sha512/`. The two pinned
SDK 1.0.4 inputs under `source/accepted/sha512/` are the documented
exception. Quarantined files are ineligible for builds. `artifacts/`
holds generated packages and receipts. [Source selection and integrity](ARCHITECTURE.md#sources-and-selection)

### November selection preservation — 2026-11-14

Run `20261111T120124Z-675e39630640` preserved the frozen November 11
selection: **124 verified archives**, totaling **12,246,742,057 bytes**, across
amd64 (46), arm64 (38) and armhf (40). The **142 remote objects** include the
archives, 16 catalog/metadata objects, manifest and final upload receipt.
Checksum, length, SSE-S3 and version-ID verification completed, including the
final receipt. Status is `preserved-with-gaps`: 22 architecture variants are
unavailable and SDK 1.0.4 still lacks an authoritative checksum.

The local completion audit is
`artifacts/acquisition-20261111/verification.json`; frozen evidence remains in
`source/evidence/20261111T120124Z-675e39630640/`. Superseded verified payloads and
package builds remain retained pending replacement package validation and
separately reviewed cleanup. No APT packages were published by this acquisition.

### Collect and preserve updates

After preparing the local source directory, run the complete acquisition workflow with the same bucket environment variable and AWS profile:

```sh
python3 -m vault acquire --profile YOUR_AWS_PROFILE --region us-east-1
```

By default this refreshes Microsoft's metadata into a new dated `source/evidence/<run-id>/upstream/` snapshot and selects the newest official versions as of today. It collects SDK/runtime archives for amd64, arm64 and armhf. `--products`, `--architectures` and `--as-of` can narrow that scope. Review the frozen `source/evidence/RUN_ID/catalog.json` and pass it to `build-set --catalog` and `build-integration --catalog`, or update the checked-in catalog and inventory explicitly.

Verified tarballs use the existing `verified/sha512/<upstream-sha512>.tar.gz` keys. Dated evidence contains the selected catalog, exact raw metadata, manifest with per-selection results, and final upload receipt. Every tarball is rechecked against the frozen catalog before preservation. The upload list is explicit: private signing keys, quarantine, arbitrary source files, and local job/progress state are never included.

Existing objects are reused only when their size, full-object SHA-256, SSE-S3 encryption and non-null version ID pass verification. New uploads use `If-None-Match: *`, an explicit SHA-256 checksum and SSE-S3; a concurrent creator's object must pass the same checks. There is no overwrite or delete fallback. A missing remote checksum or conflicting object stops the run for investigation. This implements [S3 conditional creation](https://docs.aws.amazon.com/AmazonS3/latest/API/API_PutObject.html) and [checksum-enabled HEAD verification](https://docs.aws.amazon.com/AmazonS3/latest/API/API_HeadObject.html). Archives above the single-PUT 5 GiB limit are rejected; multipart preservation is not implemented.

The source-bucket identity needs `s3:GetObject`, `s3:PutObject`, and `s3:ListBucket` (to distinguish absent objects from denied access); the bucket must use versioning. No delete permission is needed. The receipt records verified object versions and hashes; its own verified object is recorded in the local `upload-state.json`. Local downloads remain available even if AWS access or an upload fails.

```sh
# Retry from the original workspace using the run ID printed before collection.
python3 -m vault acquire --resume RUN_ID --profile YOUR_AWS_PROFILE --region us-east-1
```

Resume retains the original bucket, catalog, products and architectures; it does not refresh discovery. It checks existing objects again and resumes missing uploads, including a final receipt whose previous upload failed. Completed receipts are immutable. A run interrupted before its collection manifest was completed retries collection from its frozen catalog. Once a manifest exists, recorded download failures/gaps remain frozen; start a new run to retry those or acquire a newer release.

Exit status 0 means every selected acquisition was preserved. Exit 2 means verified acquisitions and provenance were preserved with explicitly recorded missing/unresolved selections (including SDK 1.0.4); it does not imply full architecture coverage. Exit 1 means the workflow failed, and an upload failure writes local progress/error state. Do not treat a local download or a local receipt alone as completed preservation.

The lower-level commands remain useful for explicit collection without uploading:

```sh
python3 -m vault catalog --refresh
python3 -m vault mirror --architecture amd64 --receipt artifacts/mirror-current-amd64.json
python3 -m vault mirror --architecture arm64 --receipt artifacts/mirror-current-arm64.json
python3 -m vault mirror --architecture armhf --receipt artifacts/mirror-current-armhf.json
```

`mirror` reuses hash-verified local files and downloads missing selections from Microsoft's catalog URLs. It reports unresolved checksums or unavailable architectures with exit status 2 while retaining successful downloads and receipts. For one artifact, use `python3 -m vault fetch sdk 10.0 --rid linux-x64`. Explicit `catalog --refresh` writes raw metadata to `source/upstream/` and updates the selected catalog; packaging never refreshes it. To preserve this existing selection without fresh discovery, run `python3 -m vault acquire --catalog catalog/releases.json --upstream source/upstream`. The supplied raw metadata must match the catalog's recorded source hashes. Previously fetched files are reused after verification.

## Public repository delivery

Connect only **(deb bucket)** to CloudFront using its S3 bucket origin and OAC, retaining Block Public Access. When the distribution exists, add a narrowly scoped `s3:GetObject` allow for the CloudFront service principal conditioned on that distribution's ARN. The source bucket must have no CloudFront access grant. See [AWS OAC instructions](https://docs.aws.amazon.com/AmazonCloudFront/latest/DeveloperGuide/private-content-restricting-access-to-s3.html).

Publish complete, verified [signed APT suites](PUBLISHING.md#publish-at-the-stable-url) under `apt/` in **(deb bucket)**. Upload from the generated repository output. Keep the private source bucket separate. Publish the versioned pool and hashed indexes before updating signed metadata.

## Set up dotnet-vault.fis.bm

The request path will be: APT client → `https://dotnet-vault.fis.bm` → CloudFront → private **(deb bucket)**. The distribution, certificate and DNS were already configured by the operator; the compatibility landing page was published on 2026-11-10. The instructions below are setup/reference material, not a request to reprovision those resources.

### Current console wizard with Route 53

The operator's `fis.bm` DNS zone is already hosted in Route 53. Use CloudFront's integrated setup for **`dotnet-vault.fis.bm`**. The wizard can create/validate the ACM certificate and set up DNS routing; separate manual ACM and DNS work is not required when that integration succeeds. Configure this subdomain only, leaving the existing apex and other service records in place. See [AWS's domain setup flow](https://docs.aws.amazon.com/AmazonCloudFront/latest/DeveloperGuide/add-domain-existing-distribution.html).

1. Create a distribution and select **Single website or app**. Select the intended pricing plan when prompted.
2. In **Domain setup**, enter `dotnet-vault.fis.bm` and use the existing Route 53 zone. Accept the offered automatic certificate/DNS setup for this hostname.
3. On **Specify origin**, select **Amazon S3**, then **Browse S3** and choose **(deb bucket)**. Leave the origin path empty.
4. Select **Use recommended origin settings**. The S3 wizard creates OAC and attempts to update the bucket policy automatically. The individual OAC settings may therefore not appear as separate questions. **Customize origin settings** exposes additional controls if needed. Keep S3 Block Public Access enabled and use the bucket origin, not its website endpoint. See [AWS's S3 wizard instructions](https://docs.aws.amazon.com/AmazonCloudFront/latest/DeveloperGuide/GettingStarted.SimpleDistribution.html).
5. Complete the security and TLS pages. Allow the wizard to create the certificate if none exists. Repository requests must work without browser CAPTCHA or challenges. Review the selected hostname and origin, then create the distribution.
6. If DNS routing is still pending after creation, open the distribution's **Settings → Route domains to CloudFront** and let it configure the Route 53 records. Certificate validation and traffic routing are distinct steps; the wizard can handle both.

Recommended S3 settings include HTTPS redirection, `GET`/`HEAD`, unrestricted viewer access, `CachingOptimized`, and no origin request policy. Automatic compression is enabled by default and can be left enabled. These detailed fields are often preconfigured rather than shown as individual wizard steps. After deployment, inspect **Origins** for OAC and **Behaviors** for the default cache behavior. Confirm the bucket policy retains `DenyInsecureTransport` and grants read access only to this distribution. See [AWS's preconfigured settings](https://docs.aws.amazon.com/AmazonCloudFront/latest/DeveloperGuide/template-preconfigured-origin-settings.html).

For the first HTTPS check, request `/dotnet-vault-archive-keyring.asc` or `/dotnet-vault-archive-keyring.gpg`. The bare `/` URL serves `index.html`, the project homepage with a link to the compatibility matrix. Before website publication it could return 403 without indicating an OAC failure.

### Manual setup and fallback reference

Use these steps when the integrated setup is unavailable, or to inspect the resulting configuration. Do not create duplicate certificate/DNS records or repeat the policy grant if the wizard has already completed them.

1. **Request the HTTPS certificate.** Open AWS Certificate Manager in **US East (N. Virginia), us-east-1**. Request a public, non-exportable RSA 2048 certificate for `dotnet-vault.fis.bm`, using DNS validation. ACM certificates for CloudFront must be in this region. Add the exact validation CNAME ACM provides at the DNS provider for `fis.bm`; keep it for automatic renewal. Wait for the certificate to become Issued. DNS can remain with the current provider. See [CloudFront certificate requirements](https://docs.aws.amazon.com/AmazonCloudFront/latest/DeveloperGuide/cnames-and-https-requirements.html) and [ACM DNS validation](https://docs.aws.amazon.com/acm/latest/userguide/dns-validation.html).
2. **Create the CloudFront distribution.** Choose the desired pricing plan; do not assume pay-as-you-go enables a flat-rate subscription. Use the **(deb bucket)** as the origin, with its regular regional bucket endpoint (`(deb bucket).s3.us-east-1.amazonaws.com`), empty origin path, and Origin Access Control. Create an OAC with **Sign requests / Always** and SigV4. Do not use the S3 website endpoint or make the bucket public. Add `dotnet-vault.fis.bm` as the alternate domain name and select the issued certificate. A TLS 1.2 minimum is appropriate for the documented clients.
3. **Set the public read behavior.** Allow `GET` and `HEAD`; redirect HTTP to HTTPS. Set restricted viewer access to **No**: APT clients should not need CloudFront signed URLs or cookies. Use the managed `CachingOptimized` cache policy initially and no origin request policy. Cookies and query strings are not needed. Automatic compression can be disabled for predictable delivery of already-compressed packages/indexes. Leave the default root object empty unless an `index.html` is uploaded. Do not rewrite errors into an HTML page or enable browser CAPTCHA/challenge requirements for repository downloads. These settings are described in [CloudFront cache behaviors](https://docs.aws.amazon.com/AmazonCloudFront/latest/DeveloperGuide/DownloadDistValuesCacheBehavior.html) and [managed cache policies](https://docs.aws.amazon.com/AmazonCloudFront/latest/DeveloperGuide/using-managed-cache-policies.html).
4. **Grant this distribution read access.** Copy the generated OAC bucket-policy statement, or use the example below after substituting the real distribution ID. Merge it into **(deb bucket)**'s existing policy, preserving `DenyInsecureTransport`. Keep every Block Public Access setting enabled. Do not add this statement to `(source bucket)`.
5. **Point DNS to CloudFront.** Once the distribution is deployed, create a CNAME for `dotnet-vault.fis.bm` targeting its assigned `d…cloudfront.net` domain, with no URL scheme or path. In a `fis.bm` zone the record name is commonly just `dotnet-vault`. Route 53 can use alias A/AAAA records instead. The traffic record and ACM validation record are separate; retain both. Do not point the hostname directly to S3.
6. **Publish and test a signed distro suite.** Follow the [publication order](PUBLISHING.md#publish-at-the-stable-url) under `apt/`, then verify the public `InRelease`, index and package URLs and run an isolated HTTPS APT update with `signed-by`.

Merge this statement into the existing repository bucket policy's `Statement` array (replace `(deb bucket)`, `YOUR_AWS_ACCOUNT_ID` and `YOUR_DISTRIBUTION_ID` privately before applying):

```json
{
  "Sid": "AllowCloudFrontRepositoryRead",
  "Effect": "Allow",
  "Principal": {"Service": "cloudfront.amazonaws.com"},
  "Action": "s3:GetObject",
  "Resource": "arn:aws:s3:::(deb bucket)/*",
  "Condition": {
    "StringEquals": {
      "AWS:SourceArn": "arn:aws:cloudfront::YOUR_AWS_ACCOUNT_ID:distribution/YOUR_DISTRIBUTION_ID"
    }
  }
}
```

Use long cache lifetimes for versioned package files and `by-hash` indexes. Give mutable package indexes and signed Release metadata short cache lifetimes. Caches cannot extend a signed release’s validity.

The public HTTPS certificate is separate from the APT OpenPGP key, whose required identity is `Dotnet Vault <dotnet-vault@fis.bm>` and minimum validity is ten years. See [signing requirements](PUBLISHING.md).

The binary public key `dotnet-vault-archive-keyring.gpg` and ASCII-armored public key `dotnet-vault-archive-keyring.asc` have already been uploaded to the repository bucket root. After CloudFront setup they will be available at `https://dotnet-vault.fis.bm/dotnet-vault-archive-keyring.gpg` and `https://dotnet-vault.fis.bm/dotnet-vault-archive-keyring.asc`. Both contain the same public-only key; the upload receipt is `artifacts/aws/signing/public-key-upload-receipt.json`. The client instructions cover both traditional `.list` and modern deb822 `.sources` files.


## Project homepage and compatibility website

On 2026-11-10, `https://dotnet-vault.fis.bm/` began serving the static compatibility
page. The root now serves the project welcome and APT setup guide. The matrix
uses the permanent path `/compatibility.html`. CloudFront uses
`index.html` as its default root object and passes through APT error responses.

Rolling updates replace the site's files in place in **(deb bucket)**. The
publisher verifies assets and evidence before updating the two public pages.
Each matrix result links to its explanation. Executed cases include stage
results, package and image provenance, and a redacted plain-text log. Untested
combinations are gray and explicitly labelled.

On 2026-11-25, the rolling site passed 2,268 HTTPS checks. The 19 previous
hash-named website deployments were removed from **(deb bucket)** after
the live pages and evidence verified. Cleanup receipts are in
`artifacts/validation/compatibility-rolling-20261125/`.

Use the [website export/publication commands](COMPATIBILITY-TESTING.md#build-the-public-compatibility-page)
to update the page from explicit test runs. Do not upload raw result directories
or source storage. The initial reviewed export is in ignored
`artifacts/website/compatibility-20261110/`; publication, root version and HTTP
verification receipts are under ignored `artifacts/aws/site/`. Website delivery
does not constitute signed APT snapshot publication or production promotion.

On 2026-11-15 the page was updated with 14 passing replacement-package cases
for amd64 Debian 13 and Ubuntu 26.04. The combined grid now contains **17 passes,
one earlier cross-target dependency failure and 169 untested cells** across
11 OS images and 17 explicit package sets. Earlier results remain visible;
the new results do not stand in for tests on other targets or architectures.
The immutable export is
`compatibility/92a6f3fbc315deff3102caa1fd7124119171eccfdd9cad5892a0318ec5d6712e/`.
All 209 exported files were remotely checksum-verified before the root switch.
After CloudFront invalidation completed, 212 HTTPS checks passed for the root,
all case pages and logs, data/styles/scripts and both public signing-key
encodings; both keys matched the pinned production fingerprint. Receipts are
`artifacts/aws/site/publication-20261115.json` and
`artifacts/aws/site/http-verification-20261115.json`. This was an evidence update
using the existing static renderer; no new browser visual QA was performed.


## Pre-launch payload retention

The 2026-11-11 policy distinguishes development payloads from published APT
history. Until the first public APT release, superseded tarballs and package
builds may be retired after their selected replacements have been checksum
verified, preserved and validated as packages. Preserve the release lines and
SDK tracks themselves; this is not permission to replace legacy .NET with a
newer major version. After APT go-live, preserve published versions in the pool and indexes.
The compatibility website's publication did not start that APT retention period.

No blanket expiration lifecycle is enabled. Acquisition remains create-only and
never deletes. A separate cleanup must enumerate each obsolete local file and
remote object/version, its verified replacement, and the validation evidence.
Record whether a versioned S3 object is merely hidden or permanently removed;
a delete marker alone does not reclaim previous object versions. Retain metadata,
receipts and test logs, but annotate current availability separately from dated
historical receipts. Exclude signing material, unresolved/quarantined evidence
and preserved test OS images from this cleanup.

## Expanded compatibility evidence — verified 2026-11-16

That deployment used the prefix
`compatibility/816bd0fc1fb0f9ba0a520f65114c87d33cba278b1e6ea51121acfc84206e3e19/`.
It contains 308 cells: 28 passes, 251 failures and 29 untested combinations.
The modern 275-cell subset is fully executed; its 250 failures are cross-target
package dependency failures. Every executed cell links to its scoped evidence
and redacted log.

All 591 exported files were remotely checksum-verified before updating the root,
and 594 public HTTPS checks passed after invalidation, including both signing-key
fingerprints. Publication and HTTP receipts are
`artifacts/aws/site/publication-20261115-expanded.json` and
`artifacts/aws/site/http-verification-20261115-expanded.json`. Previous immutable
website versions remain available. This update does not publish APT packages or
start the public APT retention period.

On 2026-11-16 the root compatibility page was updated to show OS × SDK track,
with cross-distro experiments and historical tests in separate expandable
sections. The active immutable prefix is
`compatibility/4ea6592e223116aa0e63721d0aee3706d2dd26a974789dd37481e8d34ad2903d/`.
All 594 public HTTPS checks passed. Original evidence and previous immutable
exports remain preserved; this does not publish or promote APT packages.

The grouped-header export was published and all 594 HTTPS checks passed.
Active immutable prefix: `compatibility/149d4e2b400513cc75d20fe785fb476aeae8d6730e874db508a796d8ec599fa3/`.
Receipts: `artifacts/aws/site/publication-20261116-grouped.json` and
`artifacts/aws/site/http-verification-20261116-grouped.json`.

### Historical coverage publication — 2026-11-17

The reviewed export `artifacts/website/compatibility-20261117-historical/`
was published to the existing domain root under immutable prefix
`compatibility/435ce1116e9425438b9c860893063722d2074ff2e086b0e062b6bc81dcf2fb66/`.
The origin receipt is
`artifacts/aws/site/publication-20261117-historical.json`.
It adds thirteen matching-OS historical amd64 passes and corrects the exact
system-ID mappings used by the main grid. The main grid has 39 passes and 192
untested cells across 14 .NET lines; experimental and historical evidence remains
separate. This publishes compatibility evidence only, not APT package snapshots.

All 772 live HTTPS checks passed after edge invalidation completed, including
hash comparisons for the root and exported evidence and matching the pinned
signing fingerprint in both public key encodings. Receipt:
`artifacts/aws/site/http-verification-20261117-historical.json`.
