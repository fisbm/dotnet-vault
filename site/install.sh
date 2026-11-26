#!/bin/sh
# Configure the signed Dotnet Vault APT source on Debian or Ubuntu.
set -eu
export LC_ALL=C
umask 022

usage() {
    cat <<'USAGE'
Usage: sudo sh install.sh [--format modern|legacy] [--suite DISTRO] [--no-deprioritize]
       sudo sh install.sh --remove
Defaults: detect the Debian or Ubuntu suite and use modern format with APT 1.4+
          or legacy format with APT 1.2 to 1.3.
          Prefer Vault .NET packages over Debian and Ubuntu builds.
          The Vault pin priority of 1001 permits downgrades.
  --no-deprioritize  Skip writing APT preferences. Existing rules stay in place.
  --remove           Remove the Vault APT source and preferences.
USAGE
}

fail() {
    printf '%s\n' "$*" >&2
    exit 1
}

source_base=/etc/apt/sources.list.d/dotnet-vault
preferences_path=/etc/apt/preferences.d/dotnet-vault.pref

if [ "${1:-}" = --remove ]; then
    [ "$#" -eq 1 ] || fail "Use --remove on its own."
    [ "$(id -u)" -eq 0 ] || fail "Run with sudo or as root."
    rm -f -- "$source_base.sources" "$source_base.list" "$preferences_path"
    printf 'Removed the Vault APT source and preferences if present.\n'
    exit 0
fi

detect_suite() (
    unset ID VERSION_ID
    if [ -r /etc/os-release ]; then
        . /etc/os-release
    elif [ -r /usr/lib/os-release ]; then
        . /usr/lib/os-release
    fi
    case "${ID:-}" in
        debian)
            release=${VERSION_ID:-}
            case "$release" in
                ""|*[!0-9]*) return 1 ;;
            esac
            printf 'debian%s\n' "$release"
            ;;
        ubuntu)
            case "${VERSION_ID:-}" in
                [0-9][0-9].[0-9][0-9]) printf 'ubuntu%s\n' "$VERSION_ID" ;;
                *) return 1 ;;
            esac
            ;;
        *) return 1 ;;
    esac
)

mode=auto
suite=
deprioritize=true
# Keep the previous positional invocation working for existing downloads and notes.
case "${1:-}" in
    modern|legacy)
        [ "$#" -eq 2 ] || { usage >&2; exit 2; }
        set -- --format "$1" --suite "$2"
        ;;
esac
while [ "$#" -gt 0 ]; do
    case "$1" in
        --help|-h) usage; exit 0 ;;
        --format)
            case "${2:-}" in
                modern|legacy) mode=$2 ;;
                *) fail "--format requires modern or legacy." ;;
            esac
            shift
            ;;
        --suite)
            [ -n "${2:-}" ] || fail "--suite requires a distro suite, for example debian13."
            suite=$2
            shift
            ;;
        --deprioritize) deprioritize=true ;; # Keep previously documented commands working.
        --no-deprioritize) deprioritize=false ;;
        *) usage >&2; fail "Unknown argument: $1" ;;
    esac
    shift
done
if [ -z "$suite" ]; then
    suite=$(detect_suite) || fail "Cannot detect the distro suite. Specify --suite, for example --suite debian13."
fi
case "$suite" in
    ""|[!a-z0-9]*|*[!a-z0-9.-]*) fail "Invalid distro suite. Use a suite such as debian13 or ubuntu24.04." ;;
esac
[ "$(id -u)" -eq 0 ] || fail "Run with sudo or as root."
for tool in apt-get apt-cache dpkg dpkg-query; do
    command -v "$tool" >/dev/null || fail "$tool is required from the base APT installation."
done
apt_version=$(dpkg-query -W -f='${Version}' apt)
if [ "$mode" = auto ]; then
    mode=legacy
    if dpkg --compare-versions "$apt_version" ge 1.4; then
        mode=modern
    fi
fi
case "$mode" in
    modern) extension=asc; format=sources; alternate=list; minimum_apt=1.4 ;;
    legacy) extension=gpg; format=list; alternate=sources; minimum_apt=1.2 ;;
esac
dpkg --compare-versions "$apt_version" ge "$minimum_apt" ||
    fail "$mode requires APT $minimum_apt or newer."

origin=https://dotnet-vault.fis.bm
fingerprint=BC6B9EC6E41B46D8E3999E7BE55536702A9523FC
arch=$(dpkg --print-architecture)
uri=$origin/apt
key_file=dotnet-vault-archive-keyring.$extension
key_path=/etc/apt/keyrings/$key_file
source_path=$source_base.$format
alternate_path=$source_base.$alternate
if [ -e "$alternate_path" ] || [ -L "$alternate_path" ]; then
    fail "Review $alternate_path and disable the existing Vault source before switching formats."
fi

install_prerequisites() {
    need_gpg=false
    command -v gpg >/dev/null || need_gpg=true
    command -v curl >/dev/null || set -- "$@" curl
    command -v jq >/dev/null || set -- "$@" jq
    [ -s /etc/ssl/certs/ca-certificates.crt ] || set -- "$@" ca-certificates
    if dpkg --compare-versions "$apt_version" lt 1.5 && [ ! -x /usr/lib/apt/methods/https ]; then
        set -- "$@" apt-transport-https
    fi
    if [ "$#" -eq 0 ] && [ "$need_gpg" = false ]; then
        return
    fi

    apt-get -o APT::Update::Error-Mode=any \
        -o Acquire::AllowInsecureRepositories=false \
        -o Acquire::AllowDowngradeToInsecureRepositories=false update ||
        fail "Could not refresh APT indexes. Check that your distro's APT sources are reachable."
    if [ "$need_gpg" = true ]; then
        if apt-cache --no-all-versions show gpg 2>/dev/null | grep -qx 'Package: gpg'; then
            set -- "$@" gpg
        else
            set -- "$@" gnupg
        fi
    fi
    printf 'Installing missing setup prerequisites: %s\n' "$*"
    apt-get -y --no-install-recommends --no-remove -o APT::Get::AllowUnauthenticated=false \
        install "$@" || fail "Could not install the setup prerequisites from your APT sources."
}

install_prerequisites

work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
trap 'exit 1' HUP INT TERM
# APT drops privileges when fetching. Keep only public inputs accessible there.
chmod 0755 "$work"
mkdir -m 0700 "$work/gnupg"
curl --fail --silent --show-error --location --proto '=https' --proto-redir '=https' \
    --output "$work/$key_file" "$origin/$key_file"
if gpg --dump-options | grep -qx -- '--show-keys'; then
    gpg --no-options --batch --homedir "$work/gnupg" --with-colons --fingerprint \
        --show-keys "$work/$key_file" >"$work/keys"
else
    gpg --no-options --batch --homedir "$work/gnupg" --import "$work/$key_file"
    gpg --no-options --batch --homedir "$work/gnupg" --with-colons --fingerprint --list-keys >"$work/keys"
fi
actual=$(awk -F: '$1 == "pub" { primary = 1 } primary && $1 == "fpr" { print $10; primary = 0 }' "$work/keys")
[ "$actual" = "$fingerprint" ] || fail "The downloaded keyring must contain exactly the expected Vault primary key."

write_source() {
    if [ "$mode" = modern ]; then
        cat <<SOURCE
Types: deb
URIs: $uri
Suites: $suite
Components: main
Architectures: $arch
Signed-By: $1
SOURCE
    else
        printf 'deb [arch=%s signed-by=%s] %s %s main\n' "$arch" "$1" "$uri" "$suite"
    fi
}

check_destination() {
    if [ -L "$2" ] || { [ -e "$2" ] && { [ ! -f "$2" ] || ! cmp -s "$1" "$2"; }; }; then
        fail "Review the existing $2 before running setup."
    fi
}

update_source() {
    update_list=$1
    shift
    apt-get -o Dir::Etc::sourcelist="$update_list" -o Dir::Etc::sourceparts=- \
        -o APT::Get::List-Cleanup=false -o APT::Update::Error-Mode=any \
        -o Acquire::AllowInsecureRepositories=false \
        -o Acquire::AllowDowngradeToInsecureRepositories=false \
        -o Acquire::Check-Valid-Until=true "$@" update
}

write_source "$key_path" >"$work/dotnet-vault.$format"
check_destination "$work/dotnet-vault.$format" "$source_path"
check_destination "$work/$key_file" "$key_path"
if [ "$deprioritize" = true ]; then
    cat >"$work/dotnet-vault.pref" <<'PREFERENCES'
Package: dotnet[0-9]* dotnet-* aspnetcore-* netstandard-targeting-pack-*
Pin: release o=Dotnet Vault
Pin-Priority: 1001

Package: dotnet[0-9]* dotnet-* aspnetcore-* netstandard-targeting-pack-*
Pin: release o=Ubuntu
Pin-Priority: 1

Package: dotnet[0-9]* dotnet-* aspnetcore-* netstandard-targeting-pack-*
Pin: release o=Debian
Pin-Priority: 1
PREFERENCES
    check_destination "$work/dotnet-vault.pref" "$preferences_path"
fi

# Use fresh lists first so an unreachable or invalid repository cannot be accepted
# from cached state. Older APT can report a download warning with exit status 0.
write_source "$work/$key_file" >"$work/check.$format"
mkdir "$work/lists"
update_source "$work/check.$format" -o Dir::State::lists="$work/lists"
find "$work/lists" -maxdepth 1 -type f -name "*_binary-${arch}_Packages*" | grep -q . ||
    fail "No signed $arch package index was downloaded for $suite."

mkdir -p /etc/apt/keyrings
if [ ! -e "$key_path" ]; then
    install -m 0644 "$work/$key_file" "$key_path"
fi
if [ ! -e "$source_path" ]; then
    install -m 0644 "$work/dotnet-vault.$format" "$source_path"
fi
update_source "$source_path"
printf 'Configured %s for %s (%s).\n' "$source_path" "$suite" "$arch"
if [ "$deprioritize" = true ]; then
    if [ ! -e "$preferences_path" ]; then
        mkdir -p /etc/apt/preferences.d
        install -m 0644 "$work/dotnet-vault.pref" "$preferences_path"
    fi
    printf 'Configured %s. Vault pin priority 1001 permits downgrades.\n' "$preferences_path"
fi
