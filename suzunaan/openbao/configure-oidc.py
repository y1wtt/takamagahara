import base64
import json
import secrets
import ssl
import sys
import urllib.error
import urllib.parse
import urllib.request

from migrate import get, kubectl


CLIENT_ID = "openbao"
ROLE = "suzunaan-admin"
ISSUER = "https://oidc.suzunaan.internal/"
UI_URL = "https://openbao.suzunaan.internal"
CALLBACK = UI_URL + "/ui/vault/auth/oidc/oidc/callback"
CLIENT_PATH = f"admin/clients/{CLIENT_ID}"
SECRET_PATH = "suzunaan/data/openbao/ory-oidc"


def endpoint(url, path, *, method="GET", body=None, headers=None, context=None, absent_ok=False):
    request = urllib.request.Request(
        f"{url}/{path}", method=method, data=None if body is None else json.dumps(body).encode(),
        headers={"Content-Type": "application/json", **(headers or {})},
    )
    try:
        with urllib.request.urlopen(request, context=context, timeout=30) as response:
            content = response.read()
            return json.loads(content) if content else None
    except urllib.error.HTTPError as error:
        if absent_ok and error.code == 404:
            return None
        raise SystemExit(f"{method} {path} returned HTTP {error.code}") from None


def main():
    root_token = sys.stdin.readline().strip()
    if not root_token:
        sys.exit("Expected the OpenBao bootstrap token on standard input")
    bao_ca = base64.b64decode(get("openbao", "secret", "openbao-listener-tls")["data"]["ca.crt"]).decode()
    issuer = json.loads(kubectl("get", "clusterissuer", "suzunaan-ingress", "-o", "json"))
    ory_ca = base64.b64decode(issuer["spec"]["acme"]["caBundle"]).decode()
    bao_tls = ssl.create_default_context(cadata=bao_ca)
    internal_tls = ssl.create_default_context(cadata=ory_ca)

    def bao(path, **kwargs):
        return endpoint("https://127.0.0.1:18200/v1", path, context=bao_tls,
                        headers={"X-Vault-Token": root_token}, **kwargs)

    def hydra(path, **kwargs):
        return endpoint("http://127.0.0.1:18445", path, **kwargs)

    containers = get("ory", "deployment", "login")["spec"]["template"]["spec"]["containers"]
    subject = next(env["value"] for c in containers if c["name"] == "ceph-consent"
                   for env in c["env"] if env["name"] == "CEPH_ADMIN_SUBJECT")
    policy_csv = get("argocd", "configmap", "argocd-rbac-cm")["data"]["policy.csv"]
    admins = [tuple(field.strip() for field in line.split(",")) for line in policy_csv.splitlines()]
    if ("g", subject, "role:admin") not in admins:
        sys.exit("Ceph and Argo CD administrator subjects differ")

    existing_client = hydra(CLIENT_PATH, absent_ok=True)
    stored = bao(SECRET_PATH, absent_ok=True)
    if existing_client is not None and stored is None:
        sys.exit("An existing Hydra client requires its original credentials")
    if stored is None:
        client_secret = secrets.token_urlsafe(48)
        bao(SECRET_PATH, method="POST", body={"options": {"cas": 0}, "data": {"client-secret": client_secret}})
    else:
        client_secret = stored["data"]["data"]["client-secret"]

    client = {
        "client_id": CLIENT_ID,
        "client_name": "Suzunaan OpenBao",
        "redirect_uris": [CALLBACK],
        "grant_types": ["authorization_code"],
        "response_types": ["code"],
        "scope": "openid",
        "subject_type": "public",
        "token_endpoint_auth_method": "client_secret_basic",
    }
    if existing_client is None:
        hydra("admin/clients", method="POST", body={**client, "client_secret": client_secret})
    elif any(existing_client.get(key) != value for key, value in client.items()):
        sys.exit("The existing Hydra client differs from the OpenBao configuration")

    mounts = bao("sys/auth")["data"]
    if "oidc/" not in mounts:
        bao("sys/auth/oidc", method="POST", body={"type": "oidc", "description": "Suzunaan Ory"})
    elif mounts["oidc/"]["type"] != "oidc":
        sys.exit("The oidc auth path is already occupied by a different auth method")

    rules = '''path "suzunaan/metadata" { capabilities = ["list"] }
path "suzunaan/metadata/*" { capabilities = ["read", "list"] }
path "suzunaan/data/*" { capabilities = ["create", "read", "update", "patch"] }
path "suzunaan/data/openbao/ory-oidc" { capabilities = ["deny"] }
'''
    bao(f"sys/policies/acl/{ROLE}", method="PUT", body={"policy": rules})
    bao(f"auth/oidc/role/{ROLE}", method="POST", body={
        "role_type": "oidc",
        "user_claim": "sub",
        "bound_claims": {"sub": subject},
        "bound_audiences": [CLIENT_ID],
        "allowed_redirect_uris": [CALLBACK],
        "token_policies": [ROLE],
        "token_ttl": "1h",
        "token_max_ttl": "8h",
    })
    bao("auth/oidc/config", method="POST", body={
        "oidc_discovery_url": ISSUER,
        "oidc_discovery_ca_pem": ory_ca,
        "oidc_client_id": CLIENT_ID,
        "oidc_client_secret": client_secret,
        "default_role": ROLE,
    })

    auth = endpoint(UI_URL + "/v1", "auth/oidc/oidc/auth_url", method="POST",
                    body={"redirect_uri": CALLBACK}, context=internal_tls)
    redirect = urllib.parse.urlsplit(auth["data"]["auth_url"])
    parameters = urllib.parse.parse_qs(redirect.query)
    assert redirect.scheme == "https" and redirect.hostname == "oidc.suzunaan.internal"
    assert parameters["client_id"] == [CLIENT_ID] and parameters["redirect_uri"] == [CALLBACK]

    bao("sys/auth/oidc/tune", method="POST", body={"listing_visibility": "unauth"})
    print("Ory OIDC is enabled for the existing Suzunaan administrator")


if __name__ == "__main__":
    main()
