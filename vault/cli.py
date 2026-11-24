import argparse
import datetime as dt
import json
import os
import subprocess
import sys
from pathlib import Path

from .catalog import PRODUCTS, build_catalog, fetch, refresh, report, select, write_json
from .mirror import mirror
from .packaging import COMPONENT_REVISION, INTEGRATION_REVISION, SHARED_POOL_REVISION, build_integration, build_metapackage
from .repository import DEFAULT_VALID_DAYS, build_repository, build_suite_repository
from .components import build_components
from .sources import local_archive, prepare_source, source_archives
from .acquisition import SourceBucket, acquire


def main():
    parser = argparse.ArgumentParser(description="Archive .NET toolchains and build signed APT repositories")
    commands = parser.add_subparsers(dest="command", required=True)
    catalog = commands.add_parser("catalog", help="Select latest official versions, including previews and RCs")
    catalog.add_argument("--refresh", action="store_true")
    catalog.add_argument("--upstream", default="source/upstream")
    catalog.add_argument("--output", default="catalog/releases.json")
    catalog.add_argument("--report", default="catalog/INVENTORY.md")
    catalog.add_argument("--as-of", default=dt.date.today().isoformat())
    listing = commands.add_parser("list")
    listing.add_argument("--catalog", default="catalog/releases.json")
    preparation = commands.add_parser("prepare-source", help="Sync the private source bucket into source/ and verify archives")
    preparation.add_argument("--bucket", default=os.environ.get("DOTNET_VAULT_SOURCE_BUCKET"),
                             help="Private bucket name; alternatively set DOTNET_VAULT_SOURCE_BUCKET")
    preparation.add_argument("--profile", default="fis-vault")
    preparation.add_argument("--region", default="us-east-1")
    preparation.add_argument("--catalog", default="catalog/releases.json")
    acquisition = commands.add_parser("acquire", help="Discover, download and preserve verified sources in the private bucket")
    acquisition.add_argument("--bucket", default=os.environ.get("DOTNET_VAULT_SOURCE_BUCKET"))
    acquisition.add_argument("--profile", default="fis-vault")
    acquisition.add_argument("--region", default="us-east-1")
    acquisition.add_argument("--products", nargs="+", choices=PRODUCTS, default=["sdk", "runtime"])
    acquisition.add_argument("--architectures", nargs="+", choices=("amd64", "arm64", "armhf"),
                             default=["amd64", "arm64", "armhf"])
    acquisition.add_argument("--as-of", default=dt.date.today().isoformat())
    acquisition.add_argument("--catalog", help="Use an existing catalog instead of discovering newer releases")
    acquisition.add_argument("--upstream", default="source/upstream", help="Matching raw metadata for --catalog")
    acquisition.add_argument("--resume", help="Retry a dated acquisition run under source/evidence/ with its frozen selection")
    archive = commands.add_parser("mirror", help="Download preferred SDK/runtime artifacts and write verification receipts")
    archive.add_argument("--catalog", default="catalog/releases.json")
    archive.add_argument("--products", nargs="+", choices=PRODUCTS, default=["sdk", "runtime"])
    archive.add_argument("--architecture", choices=("amd64", "arm64", "armhf"), default="amd64")
    archive.add_argument("--receipt", help="Defaults to artifacts/mirror-receipt-current-<architecture>.json")
    for command in ("fetch", "build"):
        sub = commands.add_parser(command)
        sub.add_argument("product", choices=PRODUCTS)
        sub.add_argument("line")
        sub.add_argument("--rid", required=True)
        sub.add_argument("--track", choices=("baseline", "feature"), default="baseline")
        sub.add_argument("--name", help="Exact metadata filename when a RID has several variants")
        sub.add_argument("--catalog", default="catalog/releases.json")
        if command == "build":
            sub.add_argument("--target", required=True)
            sub.add_argument("--targets", default="config/targets.json")
            sub.add_argument("--maintainer", required=True)
            sub.add_argument("--revision")
            sub.add_argument("--output", default="artifacts/debs-shared")
            sub.add_argument("--shared-pool", action="store_true", help="Build reusable payloads for a shared APT pool")
    bundle = commands.add_parser("build-set", help="Build baseline/feature SDKs and their shared components together")
    bundle.add_argument("lines", nargs="+", help="Build lines together to deduplicate cross-line packs")
    bundle.add_argument("--rid", required=True)
    bundle.add_argument("--name")
    bundle.add_argument("--catalog", default="catalog/releases.json")
    bundle.add_argument("--target", required=True)
    bundle.add_argument("--targets", default="config/targets.json")
    bundle.add_argument("--output", default="artifacts/debs-shared")
    bundle.add_argument("--maintainer", required=True)
    bundle.add_argument("--revision")
    bundle.add_argument("--shared-pool", action="store_true", help="Build reusable payloads for a shared APT pool")
    bundle.add_argument("--aspnet-runtime", action="append", default=[], metavar="LINE",
                        help="Include the selected standalone ASP.NET Core runtime for this line")
    integration = commands.add_parser("build-integration", help="Build the shared-layout manager for a distro target")
    integration.add_argument("--target", required=True)
    integration.add_argument("--targets", default="config/targets.json")
    integration.add_argument("--catalog", default="catalog/releases.json")
    integration.add_argument("--output", default="artifacts/debs-shared")
    integration.add_argument("--maintainer", required=True)
    integration.add_argument("--revision", default=INTEGRATION_REVISION)
    meta = commands.add_parser("build-meta", help="Build a dotnet10-style SDK/runtime metapackage")
    meta.add_argument("--sdk", required=True, type=Path)
    meta.add_argument("--runtime", type=Path, help="Legacy paired metapackage only; normally omit")
    meta.add_argument("--target", help="Distro target for a shared-pool SDK")
    meta.add_argument("--output", default="artifacts/debs-shared")
    meta.add_argument("--maintainer", required=True)
    meta.add_argument("--revision")
    repo = commands.add_parser("repo")
    repo.add_argument("packages", nargs="+", type=Path)
    repo.add_argument("--output", required=True)
    repo.add_argument("--suite", required=True)
    repo.add_argument("--key", required=True, help="Full GPG fingerprint; uses the current GNUPGHOME")
    repo.add_argument("--valid-days", type=int, default=DEFAULT_VALID_DAYS,
                      help="Days until the signed APT metadata expires (default: %(default)s)")
    multi = commands.add_parser("repo-multi", help="Build signed distro suites over one APT pool")
    multi.add_argument("--manifest", required=True, type=Path, help="JSON mapping suite names to lists of .deb paths")
    multi.add_argument("--output", required=True)
    multi.add_argument("--key", required=True, help="Full GPG fingerprint; uses the current GNUPGHOME")
    multi.add_argument("--valid-days", type=int, default=DEFAULT_VALID_DAYS,
                       help="Days until the signed APT metadata expires (default: %(default)s)")
    args = parser.parse_args()
    try:
        if args.command == "catalog":
            if args.refresh:
                refresh(args.upstream)
            data = build_catalog(args.upstream, args.as_of)
            write_json(args.output, data)
            Path(args.report).parent.mkdir(parents=True, exist_ok=True)
            Path(args.report).write_text(report(data))
            print(f"Wrote {len(data['products'])} product lines to {args.output}")
        elif args.command == "acquire":
            result = acquire(SourceBucket(args.bucket, args.profile, args.region), args.products,
                             args.architectures, args.as_of, args.catalog, args.upstream, args.resume)
            print(json.dumps(result))
            if result["gaps"]:
                sys.exit(2)
        elif args.command == "prepare-source":
            if not args.bucket:
                raise ValueError("Set DOTNET_VAULT_SOURCE_BUCKET or pass --bucket")
            data = json.loads(Path(args.catalog).read_text())
            print(json.dumps(prepare_source(args.bucket, args.profile, args.region, data)))
        elif args.command == "build-set":
            data = json.loads(Path(args.catalog).read_text())
            if data.get("schema_version", 0) < 5:
                raise ValueError("Regenerate the catalog for SDK tracks before building")
            if set(args.aspnet_runtime) - set(args.lines):
                raise ValueError("Each --aspnet-runtime line must also be a build-set line")
            inputs = []
            for line in args.lines:
                for track in ("baseline", "feature"):
                    if track == "feature" and not any(r['product'] == 'sdk' and r['line'] == line
                                                      and r.get('track') == track for r in data['products']):
                        continue
                    row, artifact = select(data, 'sdk', line, args.rid, args.name, track)
                    inputs.append((row, artifact, local_archive(artifact)))
                # The newest standalone runtime may be newer than the one bundled
                # with a historical SDK. Include it in the same component plan.
                if any(r['product'] == 'runtime' and r['line'] == line for r in data['products']):
                    row, artifact = select(data, 'runtime', line, args.rid)
                    inputs.append((row, artifact, local_archive(artifact)))
                if line in args.aspnet_runtime:
                    name = f"aspnetcore-runtime-{args.rid}.tar.gz"
                    row, artifact = select(data, 'aspnetcore-runtime', line, args.rid, name)
                    inputs.append((row, artifact, local_archive(artifact)))
            target = json.loads(Path(args.targets).read_text())[args.target]
            revision = args.revision
            if revision is None:
                revision = SHARED_POOL_REVISION if args.shared_pool else COMPONENT_REVISION
            paths = build_components(inputs, args.target, target, args.output, args.maintainer, revision,
                                     shared_pool=args.shared_pool)
            for path in paths:
                print(path)
            for path in paths:
                if path.name.startswith('dotnet-sdk-'):
                    print(build_metapackage(path, None, args.output, args.maintainer, revision,
                                            target=args.target))
        elif args.command == "build-integration":
            data = json.loads(Path(args.catalog).read_text())
            target = json.loads(Path(args.targets).read_text())[args.target]
            lines = sorted({r["line"] for r in data["products"]})
            print(build_integration(args.target, target, lines, args.output, args.maintainer, args.revision))
        elif args.command == "build-meta":
            print(build_metapackage(args.sdk, args.runtime, args.output, args.maintainer, args.revision,
                                    target=args.target))
        elif args.command == "repo":
            print(build_repository(args.packages, args.output, args.suite, args.key, args.valid_days))
        elif args.command == "repo-multi":
            manifest = json.loads(args.manifest.read_text())
            if not isinstance(manifest, dict) or not manifest or any(
                not isinstance(paths, list) or not paths
                or any(not isinstance(path, str) or not path.endswith(".deb") for path in paths)
                for paths in manifest.values()
            ):
                raise ValueError("Manifest must map each suite to a nonempty list of .deb paths")
            suites = {suite: [args.manifest.parent / path for path in paths]
                      for suite, paths in manifest.items()}
            print(build_suite_repository(suites, args.output, args.key, args.valid_days))
        else:
            data = json.loads(Path(args.catalog).read_text())
            if args.command == "list":
                print(report(data), end="")
                return
            if args.command == "mirror":
                receipt = args.receipt or f"artifacts/mirror-receipt-current-{args.architecture}.json"
                if not mirror(data, args.products, args.architecture, source_archives(), receipt):
                    sys.exit(2)
                return
            row, artifact = select(data, args.product, args.line, args.rid, args.name, args.track)
            archive = (fetch(artifact, source_archives()) if args.command == "fetch"
                       else local_archive(artifact))
            if args.command == "fetch":
                print(archive)
            else:
                target = json.loads(Path(args.targets).read_text())[args.target]
                if args.product == 'sdk':
                    raise ValueError("Use build-set for SDKs so both tracks share one canonical component set")
                for path in build_components([(row, artifact, archive)], args.target, target,
                                             args.output, args.maintainer, args.revision,
                                             shared_pool=args.shared_pool):
                    print(path)
    except (OSError, ValueError, KeyError, subprocess.CalledProcessError) as error:
        print(f"dotnet-vault: {error}", file=sys.stderr)
        sys.exit(1)
