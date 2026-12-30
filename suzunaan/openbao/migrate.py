import base64
import json
import re
import secrets
import ssl
import subprocess
import sys
import urllib.error
import urllib.request


SECRETS = {
    "argocd": ("argocd-ory-oidc", "argocd-redis"),
    "harbor": ("harbor-secrets", "harbor-token-tls"),
    "headlamp": ("headlamp-ory-oidc", "headlamp-ory-proxy"),
    "minecraft": ("harbor-takamagahara-pull",),
    "ory": ("ory-secrets",),
    "samba": ("samba-auth",),
}


def kubectl(*args):
    return subprocess.check_output(["kubectl", *args])


def get(namespace, kind, name):
    return json.loads(kubectl("-n", namespace, "get", kind, name, "-o", "json"))


def resource(api, kind, namespace, name, payload):
    return {
        "apiVersion": api,
        "kind": kind,
        "metadata": {"namespace": namespace, "name": name},
        **payload,
    }


def main():
    if len(sys.argv) != 2 or sys.argv[1] not in {"import", "apply", "manifests", "verify", "discord", "minecraftbackup", "certmanagerdns01", "rbac"}:
        sys.exit("Usage: migrate.py import|apply|manifests|verify|discord|minecraftbackup|certmanagerdns01|rbac")
    action = sys.argv[1]
    token = sys.stdin.readline().strip()
    if not token:
        sys.exit("Expected the OpenBao bootstrap token on standard input")

    ca = base64.b64decode(get("openbao", "secret", "openbao-listener-tls")["data"]["ca.crt"]).decode()
    context = ssl.create_default_context(cadata=ca)

    def bao(path, body=None, absent_ok=False):
        request = urllib.request.Request(
            f"https://127.0.0.1:18200/v1/{path}",
            data=None if body is None else json.dumps(body).encode(),
            headers={"X-Vault-Token": token, "Content-Type": "application/json"},
        )
        try:
            with urllib.request.urlopen(request, context=context, timeout=30) as response:
                content = response.read()
                return json.loads(content) if content else None
        except urllib.error.HTTPError as error:
            if absent_ok and error.code == 404:
                return None
            sys.exit(f"OpenBao {path} returned HTTP {error.code}")

    if action == "minecraftbackup":
        path = "suzunaan/data/minecraft/restic"
        current = bao(path, absent_ok=True)
        if current is None:
            bao(path, {"options": {"cas": 0}, "data": {"password": secrets.token_hex(32)}})
            print("Created Minecraft restic password in OpenBao")
        elif not current["data"]["data"].get("password"):
            sys.exit("Missing restic password in existing record")
        else:
            print("Keeping existing Minecraft restic password")
        return

    if action == "certmanagerdns01":
        role = "eso-cert-manager-dns01"
        path = "suzunaan/data/cloudflare-ddns/credentials"
        source = bao(path)["data"]["data"]
        if source.get("domain") != "ddns.y1wtt.net" or source.get("token") in (None, "", "REPLACE_ME"):
            sys.exit("Expected configured Cloudflare DDNS credentials")
        policy = f'''path "{path}" {{ capabilities = ["read"] }}
path "auth/token/lookup-self" {{ capabilities = ["read"] }}
path "auth/token/revoke-self" {{ capabilities = ["update"] }}'''
        bao(f"sys/policies/acl/{role}", {"policy": policy})
        bao(f"auth/kubernetes/role/{role}", {
            "bound_service_account_names": ["openbao-reader"],
            "bound_service_account_namespaces": ["cert-manager"],
            "audience": "openbao",
            "token_policies": [role],
            "token_no_default_policy": True,
            "token_ttl": "10m",
            "token_max_ttl": "20m",
        })
        print("Configured the cert-manager DNS-01 reader without modifying KV data")
        return

    if action == "rbac":
        admins = json.loads(get("ory", "configmap", "ory-membership")["data"]["groups.json"])["admins"]
        if not admins:
            sys.exit("No Ory administrators")
        path = "suzunaan/data/harbor/harbor-secrets"
        current = bao(path)["data"]
        data = current["data"]
        config = json.loads(data["oidc-config"])
        if config["oidc_client_id"] != "harbor" or config["oidc_endpoint"].rstrip("/") != "https://oidc.suzunaan.internal":
            sys.exit("Unexpected Harbor issuer or client")
        target = {"oidc_groups_claim": "groups", "oidc_admin_group": "suzunaan:admins"}
        if not target.items() <= config.items():
            if config["oidc_groups_claim"] != "sub" or config["oidc_admin_group"] not in admins:
                sys.exit("Unexpected Harbor administrator mapping")
            config.update(target)
            data["oidc-config"] = json.dumps(config)
            bao(path, {"options": {"cas": current["metadata"]["version"]}, "data": data})
        saved = json.loads(bao(path)["data"]["data"]["oidc-config"])
        if not target.items() <= saved.items():
            sys.exit("Harbor mapping verification failed")
        print("Harbor group mapping verified in OpenBao")
        return

    if action == "discord":
        credentials = json.loads(sys.stdin.readline())
        guild_id = credentials["guild-id"]
        bot_token = credentials["token"]
        if not re.fullmatch(r"[0-9]{17,20}", guild_id) or not bot_token or re.search(r"\s", bot_token):
            sys.exit("Invalid Discord credentials")
        check = urllib.request.Request(f"https://discord.com/api/v10/guilds/{guild_id}",
                                       headers={"Authorization": f"Bot {bot_token}"})
        try:
            with urllib.request.urlopen(check, timeout=15) as response:
                if json.load(response)["id"] != guild_id:
                    sys.exit("Discord returned a different guild")
        except urllib.error.HTTPError as error:
            sys.exit(f"Discord could not verify the bot's access to the guild (HTTP {error.code})")
        path = "suzunaan/data/minecraft/discord"
        current = bao(path, absent_ok=True)
        revision = current["data"]["metadata"]["version"] if current else 0
        bao(path, {"options": {"cas": revision}, "data": credentials})
        print("Discord credentials stored in OpenBao after checking guild access")
        return

    if action == "import":
        if "suzunaan/" not in bao("sys/mounts")["data"]:
            bao("sys/mounts/suzunaan", {"type": "kv", "options": {"version": "2"}})
        if "kubernetes/" not in bao("sys/auth")["data"]:
            bao("sys/auth/kubernetes", {"type": "kubernetes"})
        bao("auth/kubernetes/config", {"kubernetes_host": "https://kubernetes.default.svc:443"})

    resources = []
    for namespace, names in SECRETS.items():
        role = f"eso-{namespace}"
        if action == "import":
            rules = f'''path "suzunaan/data/{namespace}/*" {{ capabilities = ["read"] }}
path "auth/token/lookup-self" {{ capabilities = ["read"] }}
path "auth/token/revoke-self" {{ capabilities = ["update"] }}'''
            bao(f"sys/policies/acl/{role}", {"policy": rules})
            bao(f"auth/kubernetes/role/{role}", {
                "bound_service_account_names": ["openbao-reader"],
                "bound_service_account_namespaces": [namespace],
                "audience": "openbao",
                "token_policies": [role],
                "token_no_default_policy": True,
                "token_ttl": "10m",
                "token_max_ttl": "20m",
            })

        resources.extend([
            resource("v1", "ServiceAccount", namespace, "openbao-reader", {"automountServiceAccountToken": False}),
            resource("v1", "ConfigMap", namespace, "openbao-ca", {"data": {"ca.crt": ca}}),
            resource("external-secrets.io/v1", "SecretStore", namespace, "openbao", {
                "spec": {"provider": {"vault": {
                    "server": "https://openbao.openbao.svc:8200",
                    "path": "suzunaan",
                    "version": "v2",
                    "caProvider": {"type": "ConfigMap", "name": "openbao-ca", "key": "ca.crt"},
                    "auth": {"kubernetes": {"mountPath": "kubernetes", "role": role,
                                            "serviceAccountRef": {"name": "openbao-reader", "audiences": ["openbao"]}}},
                }}},
            }),
        ])

        for name in names:
            secret = get(namespace, "secret", name)
            data = {key: base64.b64decode(value).decode() for key, value in secret["data"].items()}
            path = f"suzunaan/data/{namespace}/{name}"
            stored = bao(path, absent_ok=True)
            if not stored and action == "import":
                bao(path, {"options": {"cas": 0}, "data": data})
                stored = bao(path)
            if not stored or stored["data"]["data"] != data:
                sys.exit(f"Secret differs from OpenBao: {namespace}/{name}")

            resources.append(resource("external-secrets.io/v1", "ExternalSecret", namespace, name, {
                "spec": {
                    "refreshInterval": "15m",
                    "secretStoreRef": {"kind": "SecretStore", "name": "openbao"},
                    "target": {"name": name, "creationPolicy": "Orphan", "deletionPolicy": "Retain",
                               "template": {"mergePolicy": "Merge", "type": secret["type"]}},
                    "dataFrom": [{"extract": {"key": f"{namespace}/{name}"},
                                  "rewrite": [{"regexp": {"source": "(.*)", "target": "$1"}}]}],
                },
            }))

            if action != "manifests":
                print(f"Verified {namespace}/{name}", flush=True)

    bundle = {"apiVersion": "v1", "kind": "List", "items": resources}
    if action == "manifests":
        import yaml

        print(yaml.safe_dump_all(resources, sort_keys=False), end="")
    if action == "apply":
        subprocess.run(["kubectl", "apply", "--dry-run=server", "-f", "-"], input=json.dumps(bundle).encode(), check=True)
        subprocess.run(["kubectl", "apply", "--server-side", "--field-manager=argocd-controller", "-f", "-"],
                       input=json.dumps(bundle).encode(), check=True)


if __name__ == "__main__":
    main()
