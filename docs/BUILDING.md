# Build your own vault

You can fetch Microsoft's tarballs, build Debian packages and sign a local APT
repository using this checkout and a signing key you control. The project's
private source bucket is used for preservation and maintainer builds. The local
workflow below fetches its inputs directly from Microsoft.

## Set up the build environment

Use Python 3.12+ and `dpkg-deb`. For a signed repository, install `gpg`
and `gpgv`. Create and activate a
virtual environment in each build workspace or CI job. On Debian and Ubuntu,
install the matching `python3-venv` package if needed. The build tools use the
Python standard library and run directly from the checkout.

```sh
python3 -m venv .venv
. .venv/bin/activate
python3 -m vault list
```

On hosts without `ensurepip`, `python3 -m venv --without-pip .venv` also
works. Keep the environment out of Git, recreate it when changing Python
versions and install any build dependencies inside it. The installed
`dotnet-integration` package manages the installed layout with Bash and the target distro's
`jq` (1.5 or later).

## Fetch and build packages

This example uses the checked-in catalog to build .NET 10 for Debian 13 on
amd64. Fetch the baseline SDK, feature SDK and standalone runtime first.

```sh
python3 -m vault fetch sdk 10.0 --rid linux-x64 --track baseline
python3 -m vault fetch sdk 10.0 --rid linux-x64 --track feature
python3 -m vault fetch runtime 10.0 --rid linux-x64

mkdir -p artifacts
out=$(mktemp -d "$PWD/artifacts/debian13.XXXXXX")
maintainer='Your Name <you@example.org>'
python3 -m vault build-integration --target debian13 \
  --maintainer "$maintainer" --output "$out/debs"
python3 -m vault build-set 10.0 --rid linux-x64 --target debian13 \
  --maintainer "$maintainer" --output "$out/debs"
```

`build-set` splits both SDK tracks and the selected standalone runtime into
one consistent component set. It omits the feature SDK when the catalog
contains only a baseline. `build runtime` emits a standalone runtime set.
Use `build-set` for SDK packages so both tracks agree on shared packs. See
the [SDK tracks guide](SDK-TRACKS.md) for the package names and dependency
contracts.

The build rechecks the selected catalog's SHA-512 against files in
`source/verified/sha512/<upstream-sha512>.tar.gz`. The two pinned SDK 1.0.4
archives use the separate [operator-accepted source path](ARCHITECTURE.md#sources-and-selection).
A missing or corrupt archive stops the build. Network acquisition is explicit
and there are no alternate cache or archive overrides.

`fetch` downloads one selection and `mirror` collects the default SDK and
runtime selections for one architecture. Both write locally. To refresh the
selection explicitly, run `python3 -m vault catalog --refresh`. Review the
updated catalog and use the same catalog file for fetching and building.
Maintainers with authenticated access can instead [prepare and preserve inputs
with S3](HOSTING.md#prepare-local-build-sources). Only `source/.gitkeep`
belongs in Git.

Package outputs default to `artifacts/debs-shared/`. Versions use
`<upstream>-<build-revision>+dotnet-vault+<target>`. Builds refuse to
overwrite an existing package. Increase the build revision when replacing a
published build at the same upstream version. For multiple suites, use
[`build-set --shared-pool` and `repo-multi`](PUBLISHING.md#build-signed-suites-with-a-shared-package-pool)
to reuse identical payloads across distro indexes.

## Sign and serve your own repository

With your own signing key available in your GPG keyring, export
`VAULT_SIGNING_FINGERPRINT` with its full fingerprint. In the same shell as
the build above, create the signed suite and start a local HTTP server.

```sh
python3 -m vault repo --suite debian13 --key "$VAULT_SIGNING_FINGERPRINT" \
  --output "$out/apt" "$out"/debs/*.deb
python3 -m http.server --bind 127.0.0.1 --directory "$out/apt" 8000
```

The local repository URL is `http://127.0.0.1:8000/`. Both public key
formats are exported alongside the signed indexes. For a hosted vault,
serve the generated repository over HTTPS. In the client setup examples,
use your repository URL, suite, public key and fingerprint. If you
host the website too, update its installer, setup instructions, public key
and links to use your deployment. [Client setup](PUBLISHING.md#configure-a-client) ·
[Website source](../site/README.md) · [Hosting](HOSTING.md)

## Test

Run the standard-library test suite from the activated environment. The
integration tests need `dpkg-deb`, `gpg`, `gpgv`, `apt-get`, `jq` and a local
GPG agent socket. Tests use disposable keys and isolated APT state.

```sh
python3 -m unittest discover -s tests -v
```

The [GitHub Actions workflow](../.github/workflows/ci.yml) runs the unit suite
and both synthetic package lifecycle checks on branch and tag pushes and on
pull requests.
The [Docker compatibility matrix](COMPATIBILITY-TESTING.md) tests real
packages on selected OS and architecture combinations separately.
