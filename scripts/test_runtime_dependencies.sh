#!/usr/bin/env bash
# Exercise the installed KCL and TLS support without mounting user state.
set -euo pipefail
image=${LOCALSTACK_IMAGE:-nimbora-community:4.16.0-alpha.4}
docker run --rm --pull never --network none -i --entrypoint /bin/bash "$image" -ec '
    source .venv/bin/activate
    python -m pip check
    python -c "from localstack.utils.kinesis import kinesis_connector"
    jars=$(python -c "from localstack.utils.kinesis.kclipy_helper import get_kcl_dir; print(get_kcl_dir())")/jars
    cd "$jars"
    sha256sum --check -
    cat > /tmp/KinesisCheck.java <<JAVA
import io.netty.handler.ssl.SslContextBuilder;
import software.amazon.awssdk.http.nio.netty.NettyNioAsyncHttpClient;

class KinesisCheck {
    public static void main(String[] args) throws Exception {
        Class.forName("software.amazon.kinesis.multilang.MultiLangDaemon");
        SslContextBuilder.forClient().build();
        try (var client = NettyNioAsyncHttpClient.builder().build()) {
            System.out.println("PASS Kinesis client and Netty TLS");
        }
    }
}
JAVA
    /usr/lib/localstack/java/21/bin/java -cp "$jars/*" /tmp/KinesisCheck.java
' < scripts/kcl-netty.sha256
