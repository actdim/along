# Production-grade isolated autonomous container image for Along Protocol
# Base: Ubuntu 24.04 LTS (Noble Numbat)
FROM ubuntu:24.04

ENV DEBIAN_FRONTEND=noninteractive \
    LANG=C.UTF-8 \
    LC_ALL=C.UTF-8 \
    PYTHONUNBUFFERED=1 \
    NODE_VERSION=22.x \
    HOME=/home/along \
    ALONG_CONTAINER=1 \
    ALONG_ENGINE_DIR=/opt/along \
    ALONG_HOOK_SCRIPT=/opt/along/bin/along_hook.py

ARG OPENCODE_VERSION=2.5.1
ARG CLAUDE_AGENT_ACP_VERSION=0.117.1
ARG CODEX_ACP_VERSION=2.14.0
ARG CODEX_VERSION=0.176.1

# Install base dependencies, Python 3.12, networking/firewall utilities, and git
RUN apt-get update && apt-get install -y --no-install-recommends \
    bash \
    ca-certificates \
    curl \
    git \
    gnupg \
    iptables \
    ipset \
    iproute2 \
    dnsutils \
    jq \
    build-essential \
    python3 \
    python-is-python3 \
    python3-pip \
    python3-venv \
    python3-dev \
    && rm -rf /var/lib/apt/lists/*

# Install Node.js 22 LTS via official NodeSource repository and enforce >= 22.15
RUN mkdir -p /etc/apt/keyrings \
    && curl -fsSL https://deb.nodesource.com/gpgkey/nodesource-repo.gpg.key | gpg --dearmor -o /etc/apt/keyrings/nodesource.gpg \
    && echo "deb [signed-by=/etc/apt/keyrings/nodesource.gpg] https://deb.nodesource.com/node_${NODE_VERSION} nodistro main" | tee /etc/apt/sources.list.d/nodesource.list \
    && apt-get update && apt-get install -y --no-install-recommends nodejs \
    && rm -rf /var/lib/apt/lists/*
RUN node -e "const [a,b]=process.versions.node.split('.').map(Number); if (a<22||(a===22&&b<15)) {console.error('Node >= 22.15 required, got '+process.versions.node); process.exit(1)}"

# Install CLI agent runtimes and pinned ACP adapters
RUN npm install -g \
    @anthropic-ai/claude-code \
    "@opencode/cli@${OPENCODE_VERSION}" \
    "@openai/codex@${CODEX_VERSION}" \
    "@agentclientprotocol/claude-agent-acp@${CLAUDE_AGENT_ACP_VERSION}" \
    "@agentclientprotocol/codex-acp@${CODEX_ACP_VERSION}" \
    && npm cache clean --force

# Install required Python runtime dependency explicitly (no silent fallback)
RUN pip3 install --no-cache-dir --break-system-packages "ruamel.yaml>=0.18"

# Create non-root along user with UID/GID 1000
RUN if id ubuntu >/dev/null 2>&1; then userdel --remove ubuntu; fi \
    && groupadd -g 1000 along \
    && useradd -u 1000 -g along -m -s /bin/bash along

# Setup mount directories and engine root with proper permissions
RUN mkdir -p /workspace /home/along/.claude /home/along/.opencode /home/along/.cache /home/along/.along /opt/along \
    && chown -R along:along /workspace /home/along /opt/along

# Install Along engine from build-context source into /opt/along (read-only for along)
COPY . /opt/along-src
RUN setpriv --reuid=1000 --regid=1000 --init-groups \
    env HOME=/home/along ALONG_HOME=/home/along/.along ALONG_ENGINE_DIR=/opt/along \
    bash /opt/along-src/install.sh --target=all \
    && chown -R root:root /opt/along \
    && chmod -R a+rX /opt/along \
    && ln -s /opt/along/bin/along /usr/local/bin/along \
    && rm -rf /opt/along-src
RUN along --version \
    && test -f /opt/along/bin/along_hook.py \
    && test ! -e /home/along/.along/bin \
    && grep -q /opt/along/bin/along_hook.py /home/along/.claude/settings.json \
    && grep -q /opt/along/bin/along_hook.py /home/along/.codex/hooks.json

# Configure Git credential helper for Along
COPY docker/git-credential-along /usr/local/bin/git-credential-along
RUN chmod +x /usr/local/bin/git-credential-along \
    && git config --system credential.https://github.com.helper /usr/local/bin/git-credential-along

# Copy firewall initialization and entrypoint scripts
COPY docker/init-firewall.sh /usr/local/bin/init-firewall.sh
COPY docker/entrypoint.sh /usr/local/bin/entrypoint.sh
RUN chmod +x /usr/local/bin/init-firewall.sh /usr/local/bin/entrypoint.sh

# Declare volume mount points
VOLUME ["/workspace", "/home/along/.along", "/home/along/.cache"]

WORKDIR /workspace

ENTRYPOINT ["/usr/local/bin/entrypoint.sh"]
CMD ["bash"]
