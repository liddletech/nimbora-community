#!/usr/bin/env bash
# Replace only the expected bundled libraries, verifying every downloaded jar.
set -euo pipefail
# Try the other endpoint immediately on rate limiting. curl backs off on transient errors.
central=https://repo.maven.apache.org/maven2
mirror=https://maven-central.storage-download.googleapis.com/maven2
fetch_maven() {
    local digest=$1 path=$2 dest=$3 cache="${MAVEN_CACHE:-}/$1"
    [[ $digest =~ ^[0-9a-f]{64}$ && $path != *..* && $path != /* ]]
    if [[ -n ${MAVEN_CACHE:-} && -f $cache ]] && echo "$digest  $cache" | sha256sum --check --status; then
        cp "$cache" "$dest"
    else
        echo "Downloading Maven artifact $path"
        if ! curl -fsSL --connect-timeout 10 --max-time 90 "$central/$path" -o "$dest"; then
            echo "Retrying $path via $mirror" >&2
            curl -fsSL --retry 3 --retry-max-time 180 --connect-timeout 10 --max-time 90 "$mirror/$path" -o "$dest"
            local previous=$central
            central=$mirror
            mirror=$previous
        fi
        echo "$digest  $dest" | sha256sum --check -
        if [[ -n ${MAVEN_CACHE:-} ]]; then
            mkdir -p "$MAVEN_CACHE"
            cp "$dest" "$cache"
        fi
    fi
}

cd .venv/lib/python*/site-packages/amazon_kclpy/jars
while read -r digest jar; do
    case "$jar" in
        guava-*-jre.jar) group=com/google/guava; old=32.1.1-jre ;;
        netty-*) group=io/netty; old=4.2.16.Final ;;
        jackson-dataformat-*) group=com/fasterxml/jackson/dataformat; old=2.18.8 ;;
        jackson-*) group=com/fasterxml/jackson/core; old=2.18.8 ;;
        *) exit 1 ;;
    esac
    module=${jar%-[0-9]*}
    version=${jar#"$module"-}
    path="$group/$module/${version%.jar}/$jar"
    test -f "$module-$old.jar"
    fetch_maven "$digest" "$path" "$jar"
    rm "$module-$old.jar"
done

# Stage pinned JSONata and DynamoDB dependencies for the offline Maven install.
if [[ $# -eq 2 ]]; then
    while read -r digest path; do
        mkdir -p "$2/${path%/*}"
        fetch_maven "$digest" "$path" "$2/$path"
    done < "$1"
fi
