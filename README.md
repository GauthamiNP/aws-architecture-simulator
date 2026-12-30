# AWS Architecture Simulator

Design AWS architectures visually, compare estimated costs and security risks, and export Terraform without creating any cloud resources.

**[Open the simulator](https://gauthaminp.github.io/aws-architecture-simulator/)**. It runs entirely in your browser: no account, no server, nothing to install.

![A three-tier web app on the canvas, with its monthly cost by category](docs/design.png)

## What it does

- **Build** an architecture by placing VPCs, subnets, NAT gateways, load balancers, EC2, RDS and S3 on a canvas, then connecting what needs to talk.
- **Validate the network.** It checks CIDR blocks, routes, zones and whether security groups really allow each connection you draw. Many problems have a one-click fix.
- **Estimate the monthly cost** from dated AWS on-demand rates for N. Virginia, Ireland and Mumbai. Every line shows its quantity and rate.
- **Review security.** Findings carry the matching AWS Security Hub control. An exposure view shows how far someone could get from the internet by following your security group rules.
- **Compare** any two designs on cost, security and resilience.
- **Export Terraform** that wires the design to reusable modules.

| Security review | Comparison |
| --- | --- |
| ![A single public server with its security findings](docs/security.png) | ![Two designs compared by cost and security](docs/compare.png) |

## How it works

```mermaid
flowchart LR
  UI[React + React Flow] -->|design as JSON| E
  subgraph E[Python engine]
    N[network] ~~~ C[cost] ~~~ S[security] ~~~ T[terraform]
  end
  E -.->|public site| W[Pyodide in a web worker]
  E -.->|local| F[FastAPI] --> V[terraform validate]
```

There is one engine, written in Python with only the standard library. The public site is static, so it runs that engine in the browser through [Pyodide](https://pyodide.org). Locally, FastAPI serves the same engine and adds the one thing a browser cannot do: run the real `terraform validate`.

| Path | Contents |
| --- | --- |
| `engine/archsim/` | Design model, checks, cost, comparison and Terraform generator |
| `engine/archsim/terraform_modules/` | Reusable modules: network, security group, EC2, ALB, RDS, S3 |
| `engine/archsim/data/` | Prices, resource catalog and starter designs |
| `server/` | FastAPI app |
| `web/` | React interface |
| `tests/` | Engine, API and Terraform tests |

## Run it locally

You need Python 3.11+ and Node 22+. Terraform 1.9+ is optional and enables the validate button.

```bash
pip install -e '.[dev]'
cd web && npm install && npm run build && cd ..
uvicorn server.main:app
```

Open http://localhost:8000. The API reference is at `/api/docs`.

To work on the interface, run `npm run dev` in `web/`. That uses the in-browser engine, as the public site does.

## Tests

```bash
pytest                      # add -m 'not terraform' to skip the slow ones
cd web && npm test
```

The Terraform tests run `fmt`, `init` and `validate` on generated files, then apply them against a mocked AWS provider. They need no AWS account and create nothing.

## Prices

Rates come from the public [AWS Price List](https://docs.aws.amazon.com/awsaccountbilling/latest/aboutv2/price-changes.html) files and were retrieved on 30 December 2026. To refresh them:

```bash
python scripts/refresh_pricing.py
```

This downloads several hundred MB. One test spells out a full bill by hand, so it fails when a rate it uses changes and shows you what moved.

## Limits

- Estimates leave out taxes, free tier credits, reserved pricing and cross-zone traffic. The Cost tab lists everything that is excluded.
- Security checks cover common misconfigurations. They are not an audit, and the score is this project's own scale.
- Security group rules are TCP and IPv4 only. Network ACLs, VPC peering and IAM users are not modelled.
- The Terraform is a starting point. It never runs from here, and HTTPS needs your own ACM certificate.

## Ideas for later

AWS deployment previews, multi-region architectures and disaster recovery planning.
