---
summary: Browser and private SSH access to the shared code-server workspace.
---

# Code Server

- Browser: the HTTPS route, behind Kanidm `admins` sign-in.
- SSH: `coder@code-server-ssh.${SECRET_DOMAIN}`, port `2222`, from the home LAN or the router's WireGuard VPN only. Public keys only, no forwarding. Do not forward the port on the router.
- The SSH sidecar shares `/home/coder` with the editor but not its environment secret.
- Client key: `authorized_keys` in the `code-server-ssh` ExternalSecret (`app/externalsecret.yaml`). The host key comes from an External Secrets `SSHKey` generator, made once; delete the `code-server-ssh` Secret to rotate it (clients then trust the new key once).
