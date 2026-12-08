import json
import urllib.error
import urllib.request

BASE = "http://127.0.0.1:18081"

def call(method, path, token=None, body=None, origin=None, extra=None):
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = "Bearer " + token
    if origin:
        headers["Origin"] = origin
    if extra:
        headers.update(extra)
    data = None if body is None else (body if isinstance(body, bytes) else json.dumps(body).encode())
    req = urllib.request.Request(BASE + path, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            raw = r.read().decode("utf-8", "replace")
            return r.status, json.loads(raw) if raw else None, dict(r.headers)
    except urllib.error.HTTPError as e:
        raw = e.read().decode("utf-8", "replace")
        try: parsed = json.loads(raw) if raw else None
        except json.JSONDecodeError: parsed = raw[:300]
        return e.code, parsed, dict(e.headers)

results = []
def check(name, actual, expected, detail=None):
    ok = actual == expected if not isinstance(expected, (set, tuple, list)) else actual in expected
    results.append((name, ok, actual, expected, detail))
    print(("PASS" if ok else "FAIL"), name, "actual=", actual, "expected=", expected, ("detail=" + str(detail) if detail else ""))

st, teacher, _ = call("POST", "/api/auth/login", body={"loginName":"teacher01","password":"123456"})
check("teacher login", st, 200)
tt = teacher["token"]
st, student, _ = call("POST", "/api/auth/login", body={"loginName":"s2026010101","password":"123456"})
check("student login", st, 200)
stu = student["token"]

st, body, _ = call("GET", "/api/me")
check("no token", st, 401)
st, body, _ = call("GET", "/api/me", token="not-a-real-token")
check("invalid token", st, 401)
st, body, _ = call("GET", "/api/teacher/courses", token=stu)
check("student cannot read teacher courses", st, 403, body)
st, body, _ = call("GET", "/api/student/me", token=tt)
check("teacher cannot read student self", st, 403, body)

st, body, headers = call("OPTIONS", "/api/teacher/courses", origin="http://evil.example.com", extra={"Access-Control-Request-Method":"GET","Access-Control-Request-Headers":"authorization"})
check("evil CORS preflight has no allow-origin", headers.get("Access-Control-Allow-Origin"), None, (st, body))
st, body, headers = call("OPTIONS", "/api/teacher/courses", origin="http://localhost:5173", extra={"Access-Control-Request-Method":"GET","Access-Control-Request-Headers":"authorization"})
check("localhost CORS preflight allowed", headers.get("Access-Control-Allow-Origin"), "http://localhost:5173", (st, body))

st, body, _ = call("POST", "/api/auth/login", body=b"{not-json")
check("invalid JSON", st, 400, body)
st, body, _ = call("POST", "/api/teacher/courses", token=tt, body=None)
check("empty course body does not 500", st, {400,415}, body)
st, body, _ = call("PUT", "/api/teacher/courses/crs_01/scoresheets/grp_01a", token=tt, body=None)
check("empty score body does not 500", st, {400,415}, body)
st, body, _ = call("POST", "/api/teacher/courses/crs_04/members:bulk", token=tt, body=None)
check("empty bulk body does not 500", st, {400,415}, body)

st, body, _ = call("GET", "/api/teacher/courses/crs_01/scoresheets/grp_01a?page=999&pageSize=1000000", token=tt)
check("pagination upper bound responds", st, 200, body)
if st == 200:
    check("pagination pageSize capped", body.get("pageSize"), 100)

st, body, _ = call("GET", "/api/teacher/courses?q=%27%20OR%201%3D1%20--", token=tt)
check("query injection probe stays in normal response", st, 200, body)

st, body, _ = call("POST", "/api/auth/logout", token=tt)
check("logout", st, 200, body)
st, body, _ = call("GET", "/api/me", token=tt)
check("revoked token rejected", st, 401, body)

fails = sum(1 for _, ok, *_ in results if not ok)
print("SUMMARY", len(results), "checks", "fails", fails)
raise SystemExit(1 if fails else 0)
