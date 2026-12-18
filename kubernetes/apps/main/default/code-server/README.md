---
summary: Browser and private SSH access to the shared code-server workspace.
---

# Code Server

Browser access uses the existing Envoy HTTPS route and Kanidm admin sign-in.
SSH is separate: on the home LAN or connected to the router's WireGuard VPN,
connect as `coder` on port `2222` at the LAN address of the
`default/code-server-ssh` Service. The SSH container shares `/home/coder`
with the editor; both see the same repositories.

The SSH Service has no Gateway route or NodePort. The Service and pod ingress
rules allow only private and shared IPv4 source ranges to port `2222`; do not
forward that port on the router. The SSH server accepts public keys only and
disables forwarding.
To replace a client key, update `authorized_keys` in the encrypted
`app/ssh-secret.sops.yaml` without changing the SSH host key.
