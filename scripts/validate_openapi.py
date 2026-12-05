#!/usr/bin/env python3
"""Базовая локальная проверка YAML/OpenAPI файлов проекта."""
from pathlib import Path
import sys, yaml
root=Path(__file__).resolve().parents[1]
files=sorted((root/"api").glob("*.yaml"))
errors=[]
for path in files:
    try:
        doc=yaml.safe_load(path.read_text(encoding="utf-8"))
        assert doc.get("openapi", "").startswith("3.1."), "ожидается OpenAPI 3.1.x"
        assert doc.get("paths"), "отсутствует paths"
        assert doc.get("components", {}).get("schemas", {}).get("Problem"), "нет общей схемы Problem"
        for route, methods in doc["paths"].items():
            for method, operation in methods.items():
                if method.lower() not in {"get","post","put","patch","delete","options","head","trace"}: continue
                assert operation.get("responses"), f"{route} {method}: нет responses"
                for code, response in operation["responses"].items():
                    content=response.get("content", {})
                    for media, body in content.items():
                        schema=body.get("schema", {})
                        ref=schema.get("$ref")
                        if ref and ref.startswith("#/components/schemas/"):
                            name=ref.rsplit("/",1)[-1]
                            assert name in doc["components"]["schemas"], f"{route} {method}: неизвестная схема {name}"
        print(f"OK  {path.relative_to(root)}")
    except Exception as exc:
        errors.append(f"{path.name}: {exc}")
if errors:
    print("\n".join(errors),file=sys.stderr); sys.exit(1)
print(f"Проверено файлов: {len(files)}")
