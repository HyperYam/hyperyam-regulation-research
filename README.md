# HyperYam Regulation

**0.1.1-experimental · Research Release · API contract 1**

**[Official Website](https://hyperyam.com) | [Research Portfolio & Benchmark Highlights](./RESEARCH_PORTFOLIO.md)**


HyperYam is an independent, solo-led technology development project using AI-assisted software engineering and experimental evaluation.

This package provides a portable local Linux Regulation API, example clients, selected reference files and developer documentation. The API accepts observations and returns proposed regulation decisions. Observation is the default operating mode; active regulation still requires the local operator's explicit approval of the independent measurement source. The build is experimental. Effectiveness for real LLM fleets and suitability for production or safety-critical use have not been established.

The hosted Developer Console, private deployments, operational credentials and other HyperYam technologies are not part of this package.

## Local setup

Use an isolated Linux environment with Python 3.13. Bind to loopback; do not expose this service directly to the internet.

~~~bash
umask 077
python3.13 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
mkdir -p .local/data
test -e .local/approvals.json || printf '{"approvals":[]}\n' > .local/approvals.json
test -e .local/tokens.json || .venv/bin/python server_private/manage_tokens.py .local/tokens.json local-research
.venv/bin/python server_private/run_server.py --config config.local.example.json
~~~

Keep the locally generated token out of public issues, logs and screenshots. Readiness is available at `http://127.0.0.1:8480/v1/health`. The [quickstart](public/docs/DEVELOPER_QUICKSTART.md), [API specification](public/docs/API_SPECIFICATION.md) and [approval process](public/docs/REGULATION_APPROVAL_PROCESS.md) describe the local API.

## License and security

The MIT license in [LICENSE](LICENSE) is for the specifically released HyperYam Regulation 0.1.1-experimental files. It does not license other HyperYam technologies, unreleased versions or private deployments. Separately installed third-party components keep their own terms; see [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).

To report a vulnerability or accidental disclosure, follow [SECURITY.md](SECURITY.md).

## Reference copy notice

The bundled Python reference was copied without changing its algorithm. In the release copy, the default output path was changed to `./out` (relative to the working directory) to remove a historical user-specific path. Use `--out` to choose another destination. The runtime checksum was updated to match this copy.
