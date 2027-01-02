#!/usr/bin/env bash
# Exercise the installed KCL and TLS support without mounting user state.
set -euo pipefail
image=${LOCALSTACK_IMAGE:-nimbora-community:4.22.0-alpha.2}
for bindir in /usr/local/bin /opt/code/localstack/.venv/bin; do
    docker run --rm --pull never --network none -i --entrypoint "$bindir/python" "$image" - < scripts/check_python_runtime.py
    docker run --rm --pull never --network none --entrypoint "$bindir/aws" "$image" --version
done
docker run --rm --pull never --network none -i --entrypoint /bin/bash "$image" -ec '
    source .venv/bin/activate
    python -m pip check
    python -c "from importlib.metadata import version; assert version(\"Pygments\") == \"2.21.0\""
    /usr/local/bin/python -m pip check
    aws --version
    awslocal --version
    for tool in npm npx git gpg; do
        if command -v "$tool" >/dev/null; then
            echo "Unexpected build tool in the runtime image: $tool" >&2
            exit 1
        fi
    done
    test ! -e /usr/local/lib/node_modules/npm
    test ! -e /root/.npm/_cacache
    node --version
    node --check "/usr/lib/localstack/kinesis-local/$KINESIS_MOCK_VERSION/node_modules/kinesis-local/main.js"
    cd /usr/lib/localstack/jsonata/0.9.7
    test -f jackson-databind-2.18.11.jar
    python -c "from localstack.services.stepfunctions.asl.jsonata.jsonata import eval_jsonata_expression; assert eval_jsonata_expression(\"[1,2+3]\") == [1,5]"
    cd - >/dev/null
    python -c "from localstack.utils.kinesis import kinesis_connector"
    jars=$(python -c "from localstack.utils.kinesis.kclipy_helper import get_kcl_dir; print(get_kcl_dir())")/jars
    cd "$jars"
    sha256sum --check -
    if test -e guava-32.1.1-jre.jar || compgen -G "netty-*-4.2.16.Final.jar" || compgen -G "jackson-*-2.18.8.jar"; then exit 1; fi
    cat > /tmp/KinesisCheck.java <<JAVA
import io.netty.handler.ssl.SslContextBuilder;
import software.amazon.awssdk.http.nio.netty.NettyNioAsyncHttpClient;

class KinesisCheck {
    public static void main(String[] args) throws Exception {
        if (!com.google.common.collect.ImmutableList.of(42).contains(42)) throw new AssertionError();
        var mapper = new com.fasterxml.jackson.databind.ObjectMapper();
        if (mapper.readTree("[42]").get(0).asInt() != 42) throw new AssertionError();
        Class.forName("software.amazon.kinesis.multilang.MultiLangDaemon");
        SslContextBuilder.forClient().build();
        try (var client = NettyNioAsyncHttpClient.builder().build()) {
            System.out.println("PASS Kinesis client and Netty TLS");
        }
    }
}
JAVA
    /usr/lib/localstack/java/21/bin/java -cp "$jars/*" /tmp/KinesisCheck.java
' < <(cat scripts/kcl-netty.sha256 scripts/kcl-jackson.sha256 scripts/kcl-guava.sha256 scripts/lambda-init.sha256)
