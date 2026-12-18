#!/usr/bin/env bash
# Replace only the expected bundled libraries, verifying every downloaded jar.
set -euo pipefail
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
    curl -fsSL --retry 4 --retry-delay 5 --max-time 90 "https://repo.maven.apache.org/maven2/$path" -o "$jar" ||
        curl -fsSL --retry 3 --max-time 90 "https://maven-central.storage-download.googleapis.com/maven2/$path" -o "$jar"
    echo "$digest  $jar" | sha256sum --check -
    rm "$module-$old.jar"
done
