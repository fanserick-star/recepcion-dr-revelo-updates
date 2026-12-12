from __future__ import annotations

import json
from pathlib import Path


def validate_runtime(root: Path) -> str:
    root = Path(root)
    version_path = root / "historia-version.json"
    manifest_path = root / "update_manifest.json"
    assert version_path.is_file(), version_path
    assert manifest_path.is_file(), manifest_path

    version = str(json.loads(version_path.read_text(encoding="utf-8-sig"))["version"]).strip()
    assert version, "historia-version.json no contiene una versión válida"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8-sig"))

    assert manifest.get("product") == "historia-clinica-dr-revelo"
    for key in ("version", "app_version", "runtime_version"):
        assert str(manifest.get(key, "")).strip() == version, (key, manifest.get(key), version)
    assert manifest.get("version_source") == "historia-version.json"
    assert manifest.get("mandatory") is True

    copy = [str(x).replace("\\", "/") for x in (manifest.get("copy") or [])]
    deps = [str(x).replace("\\", "/") for x in (manifest.get("required_dependencies") or [])]
    assert copy and len(copy) == len(set(copy)), "copy vacío o duplicado"
    assert set(deps) <= set(copy), "required_dependencies fuera de copy"
    assert {"historia-version.json", "update_manifest.json"} <= set(copy)

    protected_prefixes = ("data/", "backups/", "update_backups/")
    protected_suffixes = (".db", ".sqlite", ".sqlite3", ".mdb", ".accdb", ".xls", ".xlsx")
    protected_exact = {
        ".env",
        "historiaclinicalauncher.exe",
        "historialauncherupdater.exe",
        "desinstalar_historia_clinica_dr_revelo.exe",
        "abrir_historia_clinica.py",
        "iniciar.bat",
    }

    for rel in copy:
        low = rel.lower()
        assert rel and not rel.startswith("/") and ".." not in rel.split("/"), rel
        assert not low.startswith(protected_prefixes), rel
        assert low not in protected_exact, rel
        assert not low.endswith(protected_suffixes), rel
        path = root / rel
        assert path.is_file(), f"Archivo faltante: {rel}"
        if rel.endswith(".py"):
            compile(path.read_text(encoding="utf-8-sig"), rel, "exec")

    actual = {
        p.relative_to(root).as_posix()
        for p in root.rglob("*")
        if p.is_file() and "__pycache__" not in p.parts
    }
    assert actual == set(copy), ("runtime fuera del manifiesto", sorted(actual - set(copy)), sorted(set(copy) - actual))

    app = (root / "app.py").read_text(encoding="utf-8-sig")
    cloud = (root / "cloud_sync.py").read_text(encoding="utf-8-sig")
    docs = (root / "documentos_clinicos.py").read_text(encoding="utf-8-sig")
    assert 'VERSION_PATH = ROOT / "historia-version.json"' in app
    assert "HISTORIA_DATABASE_URL" in cloud
    assert 'HISTORIA_NEON_ENDPOINT_ID = "ep-sweet-mud-arlsk7qa"' in cloud
    assert 'HISTORIA_CLOUD_IDENTITY = "historia-clinica-dr-revelo"' in cloud
    assert 'CLOUD_SCHEMA = "public"' in cloud
    assert "ON CONFLICT DO NOTHING" in cloud
    assert "conn.commit()" in app
    assert "cleanup_cancelled_queue_drafts" in app
    assert "merge_safe_duplicate_patients" in app
    assert "_ensure_official_doctor_logo" in docs

    css = root / "static/style.css"
    if css.is_file():
        text = css.read_text(encoding="utf-8-sig")
        assert text.count("/*") == text.count("*/")
        assert text.count("{") == text.count("}")

    # Guard against application canvas colors leaking into these blank forms.
    if (manifest.get("notes") or {}).get("hospitalization_materials_real_pdf"):
        # PDF layouts are now generated as real A4 documents; keep the legacy
        # HTML regression for older releases and check the new integration here.
        import ast
        import html
        source = (root / "material_pacientes.py").read_text(encoding="utf-8-sig")
        generator = (root / "material_hospital_pdf.py").read_text(encoding="utf-8-sig")
        module = ast.parse(source)
        chosen = [node for node in module.body if (
            isinstance(node, ast.FunctionDef) and node.name == "_hospital_form_html"
        ) or (
            isinstance(node, ast.Assign) and any(isinstance(target, ast.Name) and target.id == "_HOSPITAL_FORMS" for target in node.targets)
        )]
        namespace = {"_e": lambda value: html.escape(str(value)),
                     "_shell": lambda title, content, **kw: content + kw.get("script", "")}
        exec(compile(ast.Module(body=chosen, type_ignores=[]), "hospital_forms_pdf", "exec"), namespace)
        for kind in ("hospitalizacion", "kardex"):
            rendered = namespace["_hospital_form_html"](kind, True)
            assert f"/material/formato-pdf/{kind}" in rendered
            assert f"/api/material/formato-pdf/{kind}/abrir" in rendered
            assert "<iframe" in rendered and "Guardar PDF" in rendered
            assert "if(true)" in rendered
            assert "window.print()" not in rendered
            assert "Formato interno complementario" not in rendered
        assert 'media_type="application/pdf"' in source
        assert "pagesize=A4" in generator and "pageCompression=1" in generator
        if (manifest.get("notes") or {}).get("hospitalization_materials_no_logos"):
            assert "_OFFICIAL_DOCTOR_LOGO_B64" not in generator
            assert "drawImage(" not in generator and "setFillAlpha(" not in generator
            assert "Times-Bold" in generator and "Times-Roman" in generator
            assert "HOJA DE HOSPITALIZACIÓN" in generator.upper()
        else:
            assert "_OFFICIAL_DOCTOR_LOGO_B64" in generator
            assert "setFillAlpha(.065)" in generator
            assert "Firma y sello del médico" in generator
        assert "Firma de enfermería / responsable" in generator
        assert "Firma del médico tratante" in generator
        assert "material_hospital_pdf.py" in copy and "material_hospital_pdf.py" in deps
        assert "material_pdf_canvas.py" in copy and "material_pdf_canvas.py" in deps
        assert "from material_pdf_canvas import Canvas" in generator
        assert not any(p.get("import") == "reportlab" for p in manifest.get("required_python_packages", []))
        assert "reportlab==" not in (root / "requirements.txt").read_text(encoding="utf-8")
        print("HOSPITAL_MATERIALS_PDF_INTEGRATION_OK")
    elif (manifest.get("notes") or {}).get("hospitalization_materials_white_print_margins"):
        import ast
        import html
        source = (root / "material_pacientes.py").read_text(encoding="utf-8-sig")
        module = ast.parse(source)
        chosen = [node for node in module.body if (
            isinstance(node, ast.FunctionDef) and node.name == "_hospital_form_html"
        ) or (
            isinstance(node, ast.Assign) and any(isinstance(target, ast.Name) and target.id == "_HOSPITAL_FORMS" for target in node.targets)
        )]
        namespace = {"_e": lambda value: html.escape(str(value))}
        exec(compile(ast.Module(body=chosen, type_ignores=[]), "hospital_forms", "exec"), namespace)
        for kind in ("hospitalizacion", "kardex"):
            rendered = namespace["_hospital_form_html"](kind, True)
            assert "size:A4 portrait;margin:0;background:#fff" in rendered
            assert "padding:10mm 10mm 8mm!important" in rendered
            assert "background:#fff!important;background-image:none!important" in rendered
            assert "box-shadow:none!important" in rendered
            assert "/static/doctor_logo.png" in rendered
            assert "filter:grayscale(1)" in rendered
            assert "#eef2f6" not in rendered
            assert "window.print()" in rendered
            assert "if(true)" in rendered
            if (manifest.get("notes") or {}).get("hospitalization_materials_native_print"):
                assert "historia-print-url" in rendered
                assert "url:location.pathname" in rendered
                assert "image-rendering:auto" in rendered
                assert "blur(.32mm)" in rendered
                assert "await logo.decode()" in rendered
            if (manifest.get("notes") or {}).get("hospitalization_materials_footer_removed"):
                assert "Formato interno complementario" not in rendered
                assert "Una hoja por paciente y por día" not in rendered
                assert "<footer" not in rendered
                assert "margin:20mm 7mm 0" in rendered
                assert "break-inside:avoid;page-break-inside:avoid" in rendered
                assert rendered.count("<div class='signatures'>") == 1
                assert "Firma de enfermería / responsable" in rendered
                assert ("Firma y sello del médico" if kind == "hospitalizacion" else "Firma del médico tratante") in rendered
        print("HOSPITAL_MATERIALS_WHITE_PRINT_OK")

    notes = manifest.get("notes") or {}
    assert notes.get("runtime_consolidated") is True
    assert notes.get("self_contained_update") is True
    assert notes.get("external_historical_parts_required") is False
    assert notes.get("patient_data_destructive_changes") is False
    assert notes.get("signed_history_protected") is True
    assert notes.get("rollback") is True

    return version


if __name__ == "__main__":
    import sys

    target = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("historia-clinica/app")
    resolved = validate_runtime(target)
    print("HISTORIA_RUNTIME_OK", resolved, target)
