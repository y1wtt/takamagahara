const assert = require("node:assert/strict");
const {readFileSync} = require("node:fs");
const {join} = require("node:path");
const source = readFileSync(join(__dirname, "../suzunaan/ory/ceph-consent.yaml"), "utf8")
  .split("  consent.js: |")[1];
const proxy = {};
new Function("module", "require", source)(proxy, require);
const members = {admins: ["a"], viewers: ["v"]};
function issue(subject, client_id, scopes = ["openid"]) {
  const grant = {grant_scope: scopes, session: {id_token: {groups: ["suzunaan:admins"], roles: ["administrator"]}}};
  return proxy.exports.applyGroups({subject, client: {client_id}}, grant, members)?.session.id_token;
}
for (const client of ["argocd", "headlamp", "harbor", "ceph-dashboard", "openbao"]) {
  assert.deepEqual(issue("a", client).groups, ["suzunaan:admins"]);
  assert.equal(issue("unknown", client), undefined);
  assert.equal(issue("a", client, []), undefined);
  if (client === "openbao") assert.equal(issue("v", client), undefined);
  else assert.deepEqual(issue("v", client).groups, ["suzunaan:viewers"]);
  if (client !== "ceph-dashboard") assert.equal(issue("a", client).roles, undefined);
}
assert.deepEqual(issue("a", "ceph-dashboard").roles, ["administrator"]);
assert.deepEqual(issue("v", "ceph-dashboard").roles, ["read-only"]);
assert.throws(() => issue("", "headlamp"));
console.log("Ory RBAC checks passed");
