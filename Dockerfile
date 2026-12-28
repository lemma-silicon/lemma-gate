ARG BASE_IMAGE=ubuntu:24.04@sha256:541f4bc68ba6724c7bbf055e3f8e9fd1be134f690a5521a22e7904249ed82f09
FROM ${BASE_IMAGE}
ARG BASE_IMAGE

# OSS CAD Suite holds one tested set of Verilator, Yosys, yosys-slang, SymbiYosys,
# Z3, Bitwuzla, ABC, slang and rIC3. The release and both archives are pinned.
ARG SUITE_RELEASE=2026-12-09
ARG SUITE_SHA256_AMD64=47d45d058469b7b6b7ca0cdbaa2c9c8ce4f381b3b08271f6b2df91c77ec8b964
ARG SUITE_SHA256_ARM64=17d5da1c23d4339a3425faf30da9ba86d8ed5624659680e4080600ccb13b05d2

# lemma-gate copies this record into every attestation that it writes in the image.
# The Ubuntu packages below are not pinned, so the record names what is.
RUN set -eu; \
    case "$(dpkg --print-architecture)" in \
      amd64) arch=x64;   sha="$SUITE_SHA256_AMD64" ;; \
      arm64) arch=arm64; sha="$SUITE_SHA256_ARM64" ;; \
      *) echo "unsupported architecture" >&2; exit 1 ;; \
    esac; \
    mkdir -p /etc/lemma-gate; \
    printf '{"base_image": "%s", "platform": "linux-%s", "oss_cad_suite": "%s", "oss_cad_suite_sha256": "%s"}\n' \
      "$BASE_IMAGE" "$arch" "$SUITE_RELEASE" "$sha" > /etc/lemma-gate/image.json

# Ubuntu 24.04 ships Python 3.12. Verilator's launcher is a Perl script and its
# generated Makefile invokes python3 (for verilator_includer). The compiler builds the simulation
# that runs before the proofs.
RUN apt-get update \
 && apt-get install -y --no-install-recommends ca-certificates curl g++ git make perl python3 python3.12 python3.12-venv \
 && rm -rf /var/lib/apt/lists/*

# Place-and-route, VHDL and waveform tools are not used here, so they are not unpacked.
RUN set -eu; \
    case "$(dpkg --print-architecture)" in \
      amd64) arch=x64;   sha="$SUITE_SHA256_AMD64" ;; \
      arm64) arch=arm64; sha="$SUITE_SHA256_ARM64" ;; \
      *) echo "unsupported architecture" >&2; exit 1 ;; \
    esac; \
    file="oss-cad-suite-linux-${arch}-$(echo "$SUITE_RELEASE" | tr -d -).tgz"; \
    curl -fsSL --retry 5 --retry-all-errors --retry-delay 5 -o /tmp/suite.tgz \
      "https://github.com/YosysHQ/oss-cad-suite-build/releases/download/${SUITE_RELEASE}/${file}"; \
    echo "${sha}  /tmp/suite.tgz" | sha256sum -c -; \
    tar -xzf /tmp/suite.tgz -C /opt \
      --exclude='*nextpnr*' --exclude='*icebox*' --exclude='*trellis*' --exclude='*prjoxide*' \
      --exclude='*ghdl*' --exclude='*gtkwave*' --exclude='*/examples/*' --exclude='*/share/doc/*'; \
    rm /tmp/suite.tgz

COPY pyproject.toml README.md LICENSE /src/
COPY lemma_gate /src/lemma_gate
COPY lemma_agent /src/lemma_agent
RUN python3.12 -m venv /opt/lemma-gate \
 && /opt/lemma-gate/bin/pip install --no-cache-dir /src \
 && ln -s /opt/lemma-gate/bin/lemma-gate /usr/local/bin/lemma-gate
COPY entrypoint.sh /usr/local/bin/lemma-gate-action
# What verify_appliance.sh runs: the manifest, and the example whose result it knows.
COPY appliance /opt/lemma-gate/appliance
COPY examples/axi_lite_handshake /opt/lemma-gate/appliance/example

# The suite goes last on PATH, so that it cannot replace a system command.
ENV PATH="${PATH}:/opt/oss-cad-suite/bin"

# Fail the build, not a user's run, if a tool does not start.
RUN verilator --version && yosys -m slang -V && sby --version && z3 --version \
 && bitwuzla --version && slang --version && rIC3 --version && lemma-gate --version

ENTRYPOINT ["lemma-gate"]
