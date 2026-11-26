#!/bin/bash
# Reconcile the shared .NET tree from dpkg-owned manifests and the ownership journal.
set -eo pipefail
umask 022

base=usr/lib/dotnet
state_rel=var/lib/dotnet-integration
package_pattern='^(dotnet-(sdk|runtime|runtime-store|host|hostfxr|apphost-pack|targeting-pack|templates)|aspnetcore-(runtime|targeting-pack)|netstandard-targeting-pack)-[0-9]+\.[0-9]+(-feature)?$'

fail() {
    printf 'dotnet integration: %s\n' "$*" >&2
    exit 1
}

parents_are_safe() {
    local path=$1
    while [[ $path == */* ]]; do
        path=${path%/*}
        [[ ! -L $root/$path && ( ! -e $root/$path || -d $root/$path ) ]] || return 1
    done
}

manifest_path() {
    local name=$1 rel=$base/.packages/$1/.manifest.json
    parents_are_safe "$rel" || fail "Refusing non-directory parent of $root/$rel"
    [[ ! -L $root/$rel && -f $root/$rel ]] || fail "Missing or redirected manifest for $name"
    printf '%s\n' "$root/$rel"
}

file_sha() {
    local sum
    sum=$(sha256sum < "$1") || return
    printf '%s' "${sum%% *}"
}

root=/
if [[ $1 == --root && $# -ge 3 ]]; then
    root=$(realpath -m -- "$2")
    shift 2
fi
root=${root%/}
action=$1
package=${2:-}
case $action in
    register|unregister)
        [[ $# -eq 2 && $package =~ $package_pattern ]] || fail "Invalid package argument"
        ;;
    refresh|purge)
        [[ $# -eq 1 ]] || fail "Unexpected package argument"
        ;;
    *) fail "Expected register, unregister, refresh or purge" ;;
esac

# Lock the stable parent so a waiter cannot acquire a retired lock after purge.
parents_are_safe "$state_rel/state.json" || fail "Unsafe state directory"
mkdir -p -- "$root/${state_rel%/*}"
exec 9< "$root/${state_rel%/*}"
flock -x 9
parents_are_safe "$state_rel/state.json" || fail "Unsafe state directory"
state_dir=$root/$state_rel
state=$state_dir/state.json
[[ ! -L $state && ( ! -e $state || -f $state ) ]] || fail "Refusing non-regular state journal"
mkdir -p -- "$state_dir"
work=$(mktemp -d "$state_dir/.layout.XXXXXXXX")
pending=
cleanup() {
    if [[ -n $pending ]]; then
        rm -f -- "$pending"
    fi
    rm -rf -- "$work"
}
trap cleanup EXIT
trap 'exit 1' HUP INT TERM

# Keep the revision 1 journal schema. jq 1.5 is sufficient for the oldest suites.
cat > "$work/common.jq" <<'JQ'
def relative_path:
    type == "string" and length > 0 and index("\u0000") == null
    and (split("/") | all(. != "" and . != "." and . != ".."));

def semver:
    capture("^(?<core>[0-9]+\\.[0-9]+\\.[0-9]+)(?:-(?<pre>[0-9A-Za-z-]+(?:\\.[0-9A-Za-z-]+)*))?\\z")
    | [(.core | split(".") | map(tonumber)), (if .pre then 0 else 1 end),
       ((.pre // "") | split(".") | map(if test("^[0-9]+$") then [0, tonumber] else [1, .] end))];

def valid_manifest:
    (.package | test($package_pattern)) and (.line | test("^[0-9]+\\.[0-9]+\\z"))
    and (.version | [semver] | length == 1) and (.host_version | [semver] | length == 1)
    and (.architecture == "amd64" or .architecture == "arm64" or .architecture == "armhf")
    and (.files | type == "array" and all(relative_path and (startswith(".") or startswith("dotnet-vault-") | not)));

def valid_entry:
    if .kind == "link" then (.target | type == "string" and index("\u0000") == null)
    elif .kind == "copy" then
        (.source | relative_path and startswith($base + "/.packages/") and endswith("/dotnet"))
        and (.sha256 | test("^[0-9a-f]{64}\\z"))
    elif .kind == "text" then (.text | type == "string" and index("\u0000") == null)
        and (.mode == 493 or .mode == 420)
    else false end;
JQ

if [[ ! -e $state ]]; then
    state=$work/empty.json
    printf '{}\n' > "$state"
fi
jq -e --arg package_pattern "$package_pattern" --arg base "$base" -L "$work" '
    include "common";
    (.packages // {}) as $packages | (.owned // {}) as $owned | (.directories // []) as $dirs
    | if ($packages | type == "object" and all(to_entries[]; (.key | test($package_pattern)) and .key == .value.package))
         and ($owned | type == "object" and all(to_entries[]; (.key | relative_path) and (.value | type == "array" and all(valid_entry))))
         and ($dirs | type == "array" and all(relative_path))
      then {packages: $packages, owned: $owned, directories: $dirs}
      else error("Invalid ownership journal") end
' "$state" > "$work/previous.json"

manifests=()
: > "$work/names"
if [[ $action == register || $action == refresh ]]; then
    jq -r --arg name "$package" '.packages | keys[] | select(. != $name)' "$work/previous.json" > "$work/names"
    if [[ $action == register ]]; then
        printf '%s\n' "$package" >> "$work/names"
    fi
    while IFS= read -r name; do
        path=$(manifest_path "$name") || exit
        manifests+=("$path")
    done < "$work/names"
fi
jq -Rs 'split("\n") | map(select(length > 0))' "$work/names" > "$work/names.json"

jq -se --arg action "$action" --arg name "$package" --arg package_pattern "$package_pattern" \
    --slurpfile names "$work/names.json" -L "$work" '
    include "common";
    .[0].packages as $previous
    | if $action == "register" or $action == "refresh" then
        if [.[1:][] | .package] == $names[0]
        then [.[1:][] | {key: .package, value: .}] | from_entries
        else error("Manifest identity mismatch") end
      elif $action == "unregister" then $previous | del(.[$name])
      elif ($previous | length) == 0 then {}
      else error("Cannot purge integration while payloads remain registered") end
    | if all(.[]; valid_manifest) then . else error("Invalid or unsafe payload manifest") end
' "$work/previous.json" "${manifests[@]}" > "$work/packages.json"

jq -e --arg base "$base" -L "$work" '
    include "common";

    def entry($path; $data): {key: $path, value: $data};
    def payload: $base + "/.packages/" + .package;
    def relative_target($path; $target):
        ($path | split("/") | .[:-1]) as $parent | ($target | split("/")) as $parts
        | ([range(0; ($parent | length)) | select($parent[.] != $parts[.])] | .[0] // ($parent | length)) as $first
        | ([range($first; ($parent | length)) | ".."] + $parts[$first:] | join("/"));
    def link($path; $target): entry($path; {kind: "link", target: relative_target($path; $target)});
    def copy($path; $source): entry($path; {kind: "copy", source: $source});
    def text($path; $text; $mode): entry($path; {kind: "text", text: $text, mode: $mode});

    def host_entries($host; $providers; $top):
        ($base + "/.hosts/" + $host.line) as $dir
        | copy($dir + "/dotnet"; ($host | payload) + "/dotnet"),
          ($providers[] | select(.key | startswith("host/fxr/" + $host.line + "."))
           | link($dir + "/" + .key; .value)),
          ($top[] | select(. != "host") as $name | link($dir + "/" + $name; $base + "/" + $name)),
          text("usr/bin/dotnet-vault-" + $host.line;
               "#!/bin/sh\nexport DOTNET_ROOT=/" + $dir + "\nexport DOTNET_MULTILEVEL_LOOKUP=0\nexec \"$DOTNET_ROOT/dotnet\" \"$@\"\n"; 493);

    def sdk_entries($sdk; $packages; $providers; $top):
        ($sdk | payload) as $dir
        | ($sdk.files | map(split("/")[0]) | unique) as $own
        | ($sdk.package | sub("^dotnet-sdk-"; "dotnet-templates-")) as $templates
        # Apphost resolution needs direct per-file pack links in the private SDK root.
        | (if $own | index("packs") == null then
               $providers[] | select(.key | startswith("packs/")) | link($dir + "/" + .key; .value)
           else empty end),
          (["shared", "host", "templates", "dotnet", "store", "additionalDeps"]
           | .[] as $name | select($own | index($name) == null)
           | select(($name != "store" and $name != "additionalDeps") or ($top | index($name)))
           | if $name == "templates" then
                 select($packages | has($templates))
                 | link($dir + "/" + $name; $base + "/.packages/" + $templates + "/templates")
             else link($dir + "/" + $name; $base + "/" + $name) end);

    . as $packages
    | (if ([.[].architecture] | unique | length) > 1 then
          error("A shared .NET root cannot mix CPU architectures")
      else [.[]] | sort_by([(.host_version | semver), (.version | semver), .package]) end) as $ordered
    | ([$ordered[] | . as $m | .files[] | select(. != "dotnet" and . != "dnx")
        | entry(.; ($m | payload) + "/" + .)] | from_entries | to_entries) as $providers
    | ($providers | map(.key | select(contains("/")) | split("/")[0]) | unique) as $top
    | [$ordered[] | select(.files | index("dotnet"))] as $hosts
    | [
        ($providers[] | link($base + "/" + .key; .value)),
        ($hosts | map(entry(.line; .)) | from_entries[] | host_entries(.; $providers; $top)),
        ($ordered[] | select(.component and (.package | startswith("dotnet-sdk-")))
         | sdk_entries(.; $packages; $providers; $top)),
        (if $hosts | length > 0 then
             $hosts[-1] as $host
             | {amd64: "x64", arm64: "arm64", armhf: "arm"}[$host.architecture] as $arch
             | copy($base + "/dotnet"; ($host | payload) + "/dotnet"),
               link("usr/bin/dotnet"; $base + "/dotnet"),
               text("etc/dotnet/install_location"; "/" + $base + "\n"; 420),
               text("etc/dotnet/install_location_" + $arch; "/" + $base + "\n"; 420),
               (if any($ordered[]; .files | index("dnx")) then
                    text("usr/bin/dnx"; "#!/bin/sh\nexec /usr/bin/dotnet dnx \"$@\"\n"; 493)
                else empty end)
         else empty end)
      ] | from_entries
' "$work/packages.json" > "$work/desired.json"

# Hash the few copied hosts before recording intent. Stream path fields with NUL
# delimiters so whitespace in valid upstream filenames stays intact.
jq -j '[.[] | select(.kind == "copy") | .source] | unique[] | ., "\u0000"' \
    "$work/desired.json" > "$work/hosts"
while IFS= read -r -d '' source; do
    parents_are_safe "$source" || fail "Refusing non-directory parent of $root/$source"
    sha=$(file_sha "$root/$source") || fail "Cannot hash $root/$source"
    printf '%s\0%s\0' "$source" "$sha"
done < "$work/hosts" > "$work/hashes"
jq -eRs '
    split("\u0000") as $fields
    | [range(0; ($fields | length) - 1; 2) as $i | {key: $fields[$i], value: $fields[$i+1]}]
      | from_entries
' "$work/hashes" > "$work/hashes.json"
jq -e --slurpfile hashes "$work/hashes.json" '
    with_entries(if .value.kind == "copy" then .value.sha256 = $hashes[0][.value.source] else . end)
' "$work/desired.json" > "$work/hashed.json"

jq -j --slurpfile desired "$work/hashed.json" '
    def fields:
        if .kind == "link" then [.kind, .target, ""]
        elif .kind == "copy" then [.kind, .source, .sha256]
        elif .kind == "text" then [.kind, .text, (.mode | tostring)]
        else ["", "", ""] end;
    .owned as $owned | $desired[0] as $new
    | ((($owned | keys) + ($new | keys)) | unique[]) as $path
    | ($owned[$path] // []) as $old
    | ([$path] + ($new[$path] | fields) + [($old | length | tostring)] + [$old[] | fields[]])
    | .[] | ., "\u0000"
' "$work/previous.json" > "$work/paths"
jq -j '.directories[] | ., "\u0000"' "$work/previous.json" > "$work/old-dirs"

declare -A checked_parents directories
while IFS= read -r -d '' directory; do
    directories[$directory]=1
done < "$work/old-dirs"

# Read the on-disk file at most once for each comparison type.
matches() {
    case $1 in
        link)
            [[ -L $path ]] || return 1
            if [[ ! $actual_link_set ]]; then
                actual_link=$(readlink -n -- "$path" && printf '.')
                actual_link_set=1
            fi
            [[ ${actual_link%.} == "$2" ]]
            ;;
        copy)
            [[ ! -L $path && -f $path ]] || return 1
            if [[ ! $actual_sha ]]; then
                actual_sha=$(file_sha "$path") || fail "Cannot hash $path"
            fi
            [[ $actual_sha == "$3" ]]
            ;;
        text)
            [[ ! -L $path && -f $path ]] && cmp -s -- "$path" <(printf '%s' "$2")
            ;;
        *) return 1 ;;
    esac
}

read_field() {
    IFS= read -r -d '' "$1"
}

# Validate every affected path before writing the journal or changing any links.
while read_field rel; do
    read_field kind
    read_field value
    read_field detail
    read_field count
    path=$root/$rel
    parent=$rel
    while [[ $parent == */* ]]; do
        parent=${parent%/*}
        [[ ! ${checked_parents[$parent]} ]] || break
        [[ ! -L $root/$parent && ( ! -e $root/$parent || -d $root/$parent ) ]] ||
            fail "Refusing non-directory parent: $root/$parent"
        if [[ -d $root/$parent || $kind ]]; then
            checked_parents[$parent]=1
            if [[ ! -d $root/$parent ]]; then
                directories[$parent]=1
            fi
        fi
    done
    actual_link_set= actual_sha= owned=
    for ((i = 0; i < count; i++)); do
        read_field old_kind
        read_field old_value
        read_field old_detail
        if [[ ! $owned ]] && matches "$old_kind" "$old_value" "$old_detail"; then
            owned=1
        fi
    done
    if [[ -e $path || -L $path ]]; then
        [[ $owned ]] || fail "Unmanaged or modified path; migrate/review before retrying: $path"
    elif [[ ! $kind ]]; then
        continue
    fi
    if ! matches "$kind" "$value" "$detail"; then
        printf '%s\0%s\0%s\0%s\0' "$rel" "$kind" "$value" "$detail"
    fi
done < "$work/paths" > "$work/changes"

# Descendant paths cannot coexist with a managed file at their parent.
jq -e '
    . as $paths | keys | all(.[];
        split("/") | . as $parts | all(range(1; length);
            . as $i | $paths | has($parts[:$i] | join("/")) | not))
' "$work/hashed.json" > /dev/null || fail "Conflicting managed file and directory paths"

printf '%s\0' "${!directories[@]}" | jq -Rs 'split("\u0000") | map(select(length > 0)) | sort' > "$work/dirs.json"
jq -e --slurpfile desired "$work/hashed.json" --slurpfile packages "$work/packages.json" \
    --slurpfile dirs "$work/dirs.json" '
    {packages: $packages[0], directories: $dirs[0], owned: .owned}
    | reduce ($desired[0] | to_entries[]) as $entry (.;
        .owned[$entry.key] |= ((. // []) | if index($entry.value) == null then . + [$entry.value] else . end))
' "$work/previous.json" > "$work/intent.json"

commit_state() {
    chmod 600 -- "$1"
    sync -d -- "$1"
    mv -fT -- "$1" "$state_dir/state.json"
}
commit_state "$work/intent.json"

# Replace individual paths atomically. Remove retired entries in reverse order.
while read_field rel && read_field kind && read_field value && read_field detail; do
    path=$root/$rel
    if [[ ! $kind ]]; then
        printf '%s\0' "$path"
        continue
    fi
    parent=${path%/*}
    [[ -d $parent ]] || mkdir -p -- "$parent"
    if [[ $kind == link ]]; then
        candidate=$parent/.dotnet-layout-${work##*.}
        ln -sT -- "$value" "$candidate"
        pending=$candidate
    else
        pending=$(mktemp "$parent/.dotnet-layout.XXXXXXXX")
        if [[ $kind == copy ]]; then
            cp -- "$root/$value" "$pending"
            chmod 755 -- "$pending"
        else
            printf '%s' "$value" > "$pending"
            printf -v mode '%o' "$detail"
            chmod "$mode" -- "$pending"
        fi
    fi
    mv -fT -- "$pending" "$path"
    pending=
done < "$work/changes" > "$work/retired"

jq -jRs 'split("\u0000") | reverse[] | select(length > 0) | ., "\u0000"' "$work/retired" > "$work/remove"
while read_field path; do
    rm -f -- "$path"
done < "$work/remove"

jq -j 'reverse[] | ., "\u0000"' "$work/dirs.json" > "$work/dirs"
while read_field directory; do
    if parents_are_safe "$directory" && [[ -d $root/$directory && ! -L $root/$directory ]]; then
        if ! rmdir -- "$root/$directory" 2>/dev/null; then
            printf '%s\0' "$directory"
        fi
    fi
done < "$work/dirs" > "$work/remaining-dirs"
jq -Rs 'split("\u0000") | map(select(length > 0)) | sort' "$work/remaining-dirs" > "$work/final-dirs.json"
jq -e --slurpfile packages "$work/packages.json" --slurpfile dirs "$work/final-dirs.json" '
    {packages: $packages[0], owned: with_entries(.value = [.value]),
     directories: $dirs[0]}
' "$work/hashed.json" > "$work/final.json"
commit_state "$work/final.json"

if [[ $action == purge ]]; then
    rm -f -- "$state_dir/state.json" "$state_dir/lock"
    cleanup
    trap - EXIT
    rmdir -- "$state_dir" 2>/dev/null || :
fi
