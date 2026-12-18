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
