---
summary: Browser and private SSH access to the shared code-server workspace.
---

# Code Server

- Browser: the HTTPS route, behind Kanidm `admins` sign-in.
- SSH: `coder@code-server-ssh.${SECRET_DOMAIN}`, port `2222`, from the home LAN or the router's WireGuard VPN only. Public keys only, no forwarding. Do not forward the port on the router.
- The SSH sidecar shares `/home/coder` with the editor but not its environment secret.
- Client key: `authorized_keys` in `app/helmrelease.yaml`. The image makes the host key on first start in `~/.local/state/code-server-ssh/`; delete it to rotate (clients then trust the new key once).
