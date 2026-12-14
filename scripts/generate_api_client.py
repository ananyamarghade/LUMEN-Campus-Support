import json
import sys
from pathlib import Path
from typing import Any

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from backend.app.main import create_app


def _ts_type(prop: dict[str, Any]) -> str:
    if "$ref" in prop:
        return prop["$ref"].split("/")[-1]
    if "anyOf" in prop:
        parts = [_ts_type(p) for p in prop["anyOf"] if p.get("type") != "null"]
        has_null = any(p.get("type") == "null" for p in prop["anyOf"])
        base = " | ".join(parts) if parts else "unknown"
        return f"{base} | null" if has_null else base
    ptype = prop.get("type")
    if ptype == "string":
        return "string"
    if ptype in ("integer", "number"):
        return "number"
    if ptype == "boolean":
        return "boolean"
    if ptype == "array":
        inner = _ts_type(prop.get("items", {}))
        return f"({inner})[]"
    if ptype == "object":
        return "Record<string, unknown>"
    return "unknown"


def generate_client(out_path: Path) -> int:
    app = create_app()
    spec = app.openapi()
    lines: list[str] = []

    schemas = spec.get("components", {}).get("schemas", {})
    for name in sorted(schemas.keys()):
        if name in ("HTTPValidationError", "ValidationError"):
            continue
        schema = schemas[name]
        props = schema.get("properties", {})
        required = set(schema.get("required", []))
        lines.append(f"export interface Api{name} {{")
        for pname in sorted(props.keys()):
            opt = "" if pname in required else "?"
            tname = _ts_type(props[pname])
            lines.append(f"  {pname}{opt}: {tname};")
        lines.append("}")
        lines.append("")

    lines.append("export interface GeneratedEndpointSpec {")
    lines.append("  method: string;")
    lines.append("  path: string;")
    lines.append("  operationId: string;")
    lines.append("}")
    lines.append("")
    lines.append("export const GENERATED_ENDPOINTS: Record<string, GeneratedEndpointSpec> = {")

    paths = spec.get("paths", {})
    for path in sorted(paths.keys()):
        for method in sorted(paths[path].keys()):
            op = paths[path][method]
            op_id = op.get("operationId", f"{method}_{path}")
            lines.append(
                f"  {json.dumps(op_id)}: {{ method: {json.dumps(method.upper())}, path: {json.dumps(path)}, operationId: {json.dumps(op_id)} }},"
            )

    lines.append("};")
    lines.append("")
    lines.append("export async function callGeneratedEndpoint<T>(")
    lines.append("  key: keyof typeof GENERATED_ENDPOINTS,")
    lines.append("  pathParams: Record<string, string> = {},")
    lines.append("  token?: string,")
    lines.append("  body?: unknown")
    lines.append("): Promise<T> {")
    lines.append("  const spec = GENERATED_ENDPOINTS[key];")
    lines.append("  let url = spec.path;")
    lines.append("  for (const [pk, pv] of Object.entries(pathParams)) {")
    lines.append('    url = url.replace(`{${pk}}`, encodeURIComponent(pv));')
    lines.append("  }")
    lines.append("  const headers: Record<string, string> = {};")
    lines.append("  if (token) headers.Authorization = `Bearer ${token}`;")
    lines.append('  if (body !== undefined) headers["Content-Type"] = "application/json";')
    lines.append("  const resp = await fetch(url, {")
    lines.append("    method: spec.method,")
    lines.append("    headers,")
    lines.append("    body: body !== undefined ? JSON.stringify(body) : undefined,")
    lines.append("  });")
    lines.append("  if (!resp.ok) throw new Error(await resp.text());")
    lines.append("  return (await resp.json()) as T;")
    lines.append("}")
    lines.append("")

    out_path.write_text("\n".join(lines), encoding="utf-8")
    return len(paths)


def main() -> int:
    out_path = ROOT_DIR / "frontend" / "src" / "api.generated.ts"
    count = generate_client(out_path)
    print(f"Generated typed API client for {count} paths at {out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
