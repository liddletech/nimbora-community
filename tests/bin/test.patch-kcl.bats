#!/usr/bin/env bats

setup() {
  cd "$BATS_TEST_TMPDIR"
  export PATH="$PWD:$PATH"
  script="$BATS_TEST_DIRNAME/../../scripts/patch_kcl.sh"
  jars=.venv/lib/python3.13/site-packages/amazon_kclpy/jars
  mkdir -p "$jars"
  touch "$jars/netty-buffer-4.2.16.Final.jar"
  echo "$(printf verified | sha256sum | cut -d' ' -f1)  netty-buffer-4.2.22.Final.jar" > manifest
  cat >curl <<'MOCK'
#!/usr/bin/env bash
echo "$*" >> calls
[[ $* == *repo.maven.apache.org* ]] && exit 22
printf '%s' "${PAYLOAD:-verified}" > "${!#}"
MOCK
  chmod +x curl
}

@test "Maven rate limiting falls back to a verified mirror artifact" {
  run bash "$script" < manifest
  [ "$status" -eq 0 ]
  grep -q 'storage-download.googleapis.com/maven2/io/netty/netty-buffer/4.2.22.Final/' "$jars/calls"
  [ ! -e "$jars/netty-buffer-4.2.16.Final.jar" ]
}

@test "a bad mirror checksum stops the build before replacing the old jar" {
  export PAYLOAD=invalid
  run bash "$script" < manifest
  [ "$status" -ne 0 ]
  [ -e "$jars/netty-buffer-4.2.16.Final.jar" ]
}

@test "Guava replacement uses the JRE artifact and preserves the version suffix" {
  touch "$jars/guava-32.1.1-jre.jar"
  echo "$(printf verified | sha256sum | cut -d' ' -f1)  guava-33.7.2-jre.jar" > manifest
  run bash "$script" < manifest
  [ "$status" -eq 0 ]
  grep -q 'com/google/guava/guava/33.7.2-jre/guava-33.7.2-jre.jar' "$jars/calls"
  [ ! -e "$jars/guava-32.1.1-jre.jar" ]
}

@test "rate limiting switches remaining artifacts to the mirror" {
  touch "$jars/netty-codec-4.2.16.Final.jar"
  sed 's/netty-buffer/netty-codec/' manifest >second
  cat second >>manifest
  run bash "$script" <manifest
  [ "$status" -eq 0 ]
  [ "$(grep -c repo.maven.apache.org "$jars/calls")" -eq 1 ]
  grep -q -- '--retry 3' "$jars/calls"
}

@test "Maven cache rechecks hashes and replaces corrupt entries" {
  export MAVEN_CACHE="$PWD/cache"
  for expected in 2 2 4; do
    touch "$jars/netty-buffer-4.2.16.Final.jar"
    run bash "$script" <manifest
    [ "$status" -eq 0 ]
    [ "$(wc -l <"$jars/calls")" -eq "$expected" ]
    if [[ -f warmed ]]; then printf invalid > "$MAVEN_CACHE/$(cut -d' ' -f1 manifest)"; fi
    touch warmed
  done
}

@test "Maven staging verifies installer jars and reuses shared artifacts" {
  mkdir -p "$PWD/staged"
  sed 's|  netty|  io/netty|' manifest >installer
  export MAVEN_CACHE="$PWD/cache"
  run bash "$script" "$PWD/installer" "$PWD/staged" <manifest
  [ "$status" -eq 0 ]
  [ "$(wc -l <"$jars/calls")" -eq 2 ]
  cmp "$jars/netty-buffer-4.2.22.Final.jar" staged/io/netty-buffer-4.2.22.Final.jar
}
