#
# runtime-os: Stage which installs necessary runtime dependencies (OS packages, etc.)
#
FROM python:3.13.18-slim-trixie@sha256:8ecf205d1da0963036b80808e1d91b2a92c6eb305ecf9e663b5b4934e33d0f1f AS runtime-os
ARG TARGETARCH

# Install runtime OS package dependencies
RUN --mount=type=cache,target=/var/cache/apt,sharing=locked \
    apt-get update && \
        # Install dependencies to add additional repos
        apt-get install -y --no-install-recommends \
            # Runtime packages (groff-base is necessary for AWS CLI help)
            ca-certificates curl make openssl tar zip unzip groff-base iputils-ping nss-passwords procps iproute2 xz-utils libatomic1 binutils && \
        # patch for CVE-2024-45490, CVE-2024-45491, CVE-2024-45492
        apt-get install -y --only-upgrade libexpat1 libc6 libc-bin libzstd1 login.defs passwd

FROM runtime-os AS node-tools
RUN --mount=type=cache,target=/var/cache/apt,sharing=locked \
    apt-get update && apt-get install -y --no-install-recommends gnupg
# Install nodejs package from the dist release server. Note: we're installing from dist binaries, and not via
#  `apt-get`, to avoid installing `python3.11` into the image (which otherwise comes as a dependency of nodejs).
# See https://github.com/nodejs/docker-node/blob/main/22/trixie/Dockerfile
RUN ARCH= && dpkgArch="$(dpkg --print-architecture)" \
  && case "${dpkgArch##*-}" in \
    amd64) ARCH='x64';; \
    arm64) ARCH='arm64';; \
    *) echo "unsupported architecture"; exit 1 ;; \
  esac \
  # gpg keys listed at https://github.com/nodejs/node#release-keys
  && set -ex \
  && for key in \
    5BE8A3F6C8A5C01D106C0AD820B1A390B168D356 \
    DD792F5973C6DE52C432CBDAC77ABFA00DDBF2B7 \
    CC68F5A3106FF448322E48ED27F5E38D5B0A215F \
    8FCCA13FEF1D0C2E91008E09770F7A9A5AE15600 \
    890C08DB8579162FEE0DF9DB8BEAB4DFCF555EF4 \
    C82FA3AE1CBEDC6BE46B9360C43CEC45C17AB93C \
    108F52B48DB57BB0CC439B2997B01419BD92F80A \
    A363A499291CBBC940DD62E41F10027AF002F8B0 \
  ; do \
      gpg --batch --keyserver hkps://keys.openpgp.org --recv-keys "$key" || \
      gpg --batch --keyserver keyserver.ubuntu.com --recv-keys "$key" ; \
  done \
  && curl -LO https://nodejs.org/dist/latest-v22.x/SHASUMS256.txt \
  && LATEST_VERSION_FILENAME=$(cat SHASUMS256.txt | grep -o "node-v.*-linux-$ARCH" | sort | uniq) \
  && rm SHASUMS256.txt \
  && curl -fsSLO --compressed "https://nodejs.org/dist/latest-v22.x/$LATEST_VERSION_FILENAME.tar.xz" \
  && curl -fsSLO --compressed "https://nodejs.org/dist/latest-v22.x/SHASUMS256.txt.asc" \
  && gpg --batch --decrypt --output SHASUMS256.txt SHASUMS256.txt.asc \
  && grep " $LATEST_VERSION_FILENAME.tar.xz\$" SHASUMS256.txt | sha256sum -c - \
  && tar -xJf "$LATEST_VERSION_FILENAME.tar.xz" -C /usr/local --strip-components=1 --no-same-owner \
  && rm "$LATEST_VERSION_FILENAME.tar.xz" SHASUMS256.txt.asc SHASUMS256.txt \
  && ln -s /usr/local/bin/node /usr/local/bin/nodejs \
  # Keep npm on its compatible tar 7 line and verify the patched tarball.
  && npm install -g npm@12.2.3 \
  && curl -fsSL --retry 3 https://registry.npmjs.org/tar/-/tar-7.5.24.tgz -o /tmp/tar.tgz \
  && echo "c6720e7bb10839d1bc01261741b12ec0e5f46d16f15f5e5691ce6bae561d85f6  /tmp/tar.tgz" | sha256sum -c - \
  && tar -xzf /tmp/tar.tgz --strip-components=1 -C /usr/local/lib/node_modules/npm/node_modules/tar \
  && rm /tmp/tar.tgz \
  # smoke tests
  && node --version \
  && npm --version \
  && test ! $(which python3.9)

# Keep the bundled packages within npm 12's declared dependency ranges.
RUN <<EOF
set -eu
patch_npm_package() {
    name=$1
    version=$2
    digest=$3
    dest="/usr/local/lib/node_modules/npm/node_modules/$name"
    curl -fsSL --retry 3 "https://registry.npmjs.org/$name/-/$name-$version.tgz" -o /tmp/npm-package.tgz
    echo "$digest  /tmp/npm-package.tgz" | sha512sum -c -
    rm -rf "$dest"
    mkdir "$dest"
    tar -xzf /tmp/npm-package.tgz --strip-components=1 -C "$dest"
    rm /tmp/npm-package.tgz
}
patch_npm_package glob 13.0.7 c1fb0581743c03748423d5c67fb365dd8f65edf7d2ac687b494093eef53fd82cd83dea7d923c409f54b8d05f4e3cac4030609597b1ed365261ac2254794abcde
patch_npm_package minimatch 10.2.6 be92d012cf952c2af59d4d015d2d3b99a628170943007d209e042ebadb71230bad0c510c1ead9b957fbcbe98310dd2b72753f08c22627a9efb3a2b536782e5d4
EOF

# Only Node.js and its license belong in the runtime. Mount npm during package installation.
FROM runtime-os AS runtime-wheels
WORKDIR /build
COPY scripts/build_runtime_wheels.py .
RUN --mount=type=cache,target=/root/.cache \
    python -m pip install wheel && \
    echo "awscli==1.44.49 --hash=sha256:5c15ed939e6a990d90ba82af78ad6acd9e0c111a7df78b6fb873a5006e2ee688" | pip download --only-binary=:all: --no-deps --require-hashes -r /dev/stdin && \
    echo "awscli==1.46.3 --hash=sha256:94c561c1b1b2cf0978ec8d87d956c26c807555438593eec29ea90602b9518cfb" | pip download --only-binary=:all: --no-deps --require-hashes -r /dev/stdin && \
    echo "docutils==0.23.2 --hash=sha256:6a1fd7a2f948c0f79c004e7667a1e33a7bd201c3eacdcdede797bf5d5ac23d57" | pip download --only-binary=:all: --no-deps --require-hashes -r /dev/stdin && \
    echo "pip==26.3.1 --hash=sha256:5a08f47025d7d2502ca1434017098ba9ad26ab253cbfde8065aa4accc0d22afb" | pip download --only-binary=:all: --no-deps --require-hashes -r /dev/stdin && \
    echo "setuptools==78.1.1 --hash=sha256:c3a9c4211ff4c309edb8b8c4f1cbfa7ae324c4ba9f91ff254e3d305b9fd54561" | pip download --only-binary=:all: --no-deps --require-hashes -r /dev/stdin && \
    python build_runtime_wheels.py

FROM runtime-os AS base
COPY --from=node-tools /usr/local/bin/node /usr/local/bin/node
COPY --from=node-tools /usr/local/LICENSE /usr/local/share/doc/node/LICENSE
RUN ln -s /usr/local/bin/node /usr/local/bin/nodejs && node --version

SHELL [ "/bin/bash", "-c" ]
ENV LANG=C.UTF-8

# set workdir
RUN mkdir -p /opt/code/localstack
RUN mkdir /opt/code/localstack/localstack-core
WORKDIR /opt/code/localstack/

# create localstack user and filesystem hierarchy, perform some permission fixes
RUN chmod 777 . && \
    useradd -ms /bin/bash localstack && \
    mkdir -p /var/lib/localstack && \
    chmod -R 777 /var/lib/localstack && \
    mkdir -p /usr/lib/localstack && \
    mkdir /tmp/localstack && \
    chmod -R 777 /tmp/localstack && \
    touch /tmp/localstack/.marker && \
    chmod 755 /root

# install the entrypoint script
ADD bin/docker-entrypoint.sh /usr/local/bin/
# add the shipped hosts file to prevent performance degradation in windows container mode on windows
# (where hosts file is not mounted) See https://github.com/localstack/localstack/issues/5178
ADD bin/hosts /etc/hosts

# expose default environment
# Set edge bind host so localstack can be reached by other containers
# set library path and default LocalStack hostname
ENV USER=localstack
ENV PYTHONUNBUFFERED=1

# Install the latest version of awslocal globally
RUN --mount=type=cache,target=/root/.cache --mount=from=runtime-wheels,source=/wheels,target=/wheels \
    pip3 install --upgrade /wheels/pip-* /wheels/awscli-1.46.* /wheels/docutils-* awscli-local requests


#
# builder: Stage which installs the dependencies of LocalStack Community
#
FROM base AS builder
ARG TARGETARCH

# Install build dependencies to base
RUN --mount=type=cache,target=/var/cache/apt,sharing=locked \
    apt-get update && \
        # Install dependencies to add additional repos
        # g++ is a workaround to fix the JPype1 compile error on ARM Linux "gcc: fatal error: cannot execute ‘cc1plus’"
        apt-get install -y --no-install-recommends gcc g++

# upgrade python build tools
RUN --mount=type=cache,target=/root/.cache \
    (python -m venv .venv && . .venv/bin/activate && pip3 install --upgrade wheel setuptools)

# add files necessary to install runtime dependencies
ADD Makefile pyproject.toml requirements-runtime.txt ./
# add the localstack start scripts (necessary for the installation of the runtime dependencies, i.e. `pip install -e .`)
ADD bin/localstack-supervisor bin/

# Install dependencies for running the LocalStack runtime
RUN --mount=type=cache,target=/root/.cache --mount=from=runtime-wheels,source=/wheels,target=/wheels \
    . .venv/bin/activate && pip3 install /wheels/pip-* && \
    sed 's/^docutils==0.19$/docutils==0.23.2/' requirements-runtime.txt > requirements-image.txt && \
    pip3 install /wheels/awscli-1.44.* /wheels/docutils-* -r requirements-image.txt

# Patch the Netty, Guava and Jackson modules bundled in kclpy-ext.
COPY scripts/patch_kcl.sh scripts/kcl-netty.sha256 scripts/kcl-jackson.sha256 scripts/kcl-guava.sha256 scripts/lpm-maven.sha256 /tmp/
RUN --mount=type=cache,target=/root/.cache/maven,sharing=locked \
    cat /tmp/kcl-netty.sha256 /tmp/kcl-jackson.sha256 /tmp/kcl-guava.sha256 > /tmp/kcl.sha256 && \
    MAVEN_CACHE=/root/.cache/maven bash /tmp/patch_kcl.sh /tmp/lpm-maven.sha256 /tmp/maven < /tmp/kcl.sha256

#
# final stage: Builds upon base stage and copies resources from builder stages
#
FROM base
COPY --from=builder /opt/code/localstack/.venv /opt/code/localstack/.venv
# The build version is set in the docker-helper.sh script to be the output of setuptools_scm
ARG LOCALSTACK_BUILD_VERSION=4.22.0a2

# add project files necessary to install all dependencies
ADD Makefile pyproject.toml plux.ini ./
# add the localstack start scripts (necessary for the installation of the runtime dependencies, i.e. `pip install -e .`)
ADD bin/localstack-supervisor bin/

# add the code as late as possible
ADD localstack-core/ /opt/code/localstack/localstack-core

# Install LocalStack Community and generate the version file while doing so
RUN --mount=type=cache,target=/root/.cache \
    . .venv/bin/activate && \
    SETUPTOOLS_SCM_PRETEND_VERSION_FOR_LOCALSTACK_CORE=${LOCALSTACK_BUILD_VERSION} \
    pip install -e .[runtime]

# Install standalone CLI package
RUN --mount=type=cache,target=/root/.cache \
    . .venv/bin/activate && \
    pip install --upgrade --pre localstack

# Generate service catalog cache in static libs dir
RUN . .venv/bin/activate && python3 -m localstack.aws.spec

ARG KINESIS_MOCK_VERSION=0.5.2
ENV KINESIS_MOCK_VERSION=${KINESIS_MOCK_VERSION}
COPY scripts/lambda-init.sha256 /tmp/
RUN --mount=type=cache,target=/root/.cache \
    --mount=type=cache,target=/var/lib/localstack/cache \
    --mount=type=cache,target=/root/.npm \
    --mount=type=bind,from=node-tools,source=/usr/local,target=/opt/node-tools \
    --mount=type=bind,from=builder,source=/tmp/maven,target=/tmp/maven \
    source .venv/bin/activate && \
    PATH="$PATH:/opt/node-tools/bin" LOCALSTACK_BUILD_MAVEN_DIR=/tmp/maven python -m localstack.cli.lpm install \
      lambda-runtime \
      kinesis-mock \
      jpype-jsonata \
      dynamodb-local && \
    sha256sum -c /tmp/lambda-init.sha256 && \
    chown -R localstack:localstack /usr/lib/localstack && \
    chmod -R 777 /usr/lib/localstack

# link the python package installer virtual environments into the localstack venv
RUN echo /var/lib/localstack/lib/python-packages/lib/python3.13/site-packages > localstack-var-python-packages-venv.pth && \
    mv localstack-var-python-packages-venv.pth .venv/lib/python*/site-packages/
RUN echo /usr/lib/localstack/python-packages/lib/python3.13/site-packages > localstack-static-python-packages-venv.pth && \
    mv localstack-static-python-packages-venv.pth .venv/lib/python*/site-packages/

# expose edge service, external service ports, and debugpy
EXPOSE 4566 4510-4559 5678

# Probe the internal gateway even when external DNS is unavailable.
HEALTHCHECK --interval=10s --start-period=15s --retries=5 --timeout=10s \
    CMD gateway=$(/opt/code/localstack/.venv/bin/python -c 'from localstack.config import internal_service_url; print(internal_service_url(protocol="http"))') && \
        curl --noproxy '*' -fsS "$gateway/_localstack/health" >/dev/null

# default volume directory
VOLUME /var/lib/localstack

# mark the image version
RUN touch /usr/lib/localstack/.community-version

COPY LICENSE.txt NOTICE LICENSES/Apache-2.0 /usr/share/doc/nimbora-community/

LABEL authors="LocalStack Contributors"
LABEL maintainer="LiddleTech"
LABEL org.opencontainers.image.title="Nimbora-Community"
LABEL org.opencontainers.image.source="https://github.com/liddletech/nimbora-community"
LABEL org.opencontainers.image.version="${LOCALSTACK_BUILD_VERSION}"
LABEL description="Nimbora-Community local AWS emulator with optional persistence"

# Add the build date and git hash at last (changes everytime)
ARG LOCALSTACK_BUILD_DATE
ARG LOCALSTACK_BUILD_GIT_HASH
ENV LOCALSTACK_BUILD_DATE=${LOCALSTACK_BUILD_DATE}
ENV LOCALSTACK_BUILD_GIT_HASH=${LOCALSTACK_BUILD_GIT_HASH}
ENV DISABLE_EVENTS=1
ENV LOCALSTACK_BUILD_VERSION=${LOCALSTACK_BUILD_VERSION}

# define command at startup
ENTRYPOINT ["docker-entrypoint.sh"]
