# Telegram handler for /audit: upload the Excel, run the Databricks job, explain the result.
import asyncio
import json
import os
from pathlib import Path

import requests
from telegram import Update
from telegram.ext import CommandHandler, ContextTypes, MessageHandler, filters

from utils.databricks_upload import subir_a_workspace
from wsfiles_check import verificar_existencia_por_export


def fmt_summary(summary: dict) -> str:
    """Convierte el JSON del notebook (incluida la tabla mensual) a texto legible para Telegram."""
    def format_items(items, max_count=5):
        lines = []
        for it in items[:max_count]:
            fila = it.get("row", "?")
            emp = it.get("company_code", "")
            tx = it.get("tx_id", "")
            fecha = it.get("date", "")
            cuenta = it.get("account", "")
            deb = it.get("debit", "")
            cred = it.get("credit", "")
            mon = it.get("currency", "")
            detalle = []
            if emp: detalle.append(f"Empresa: `{emp}`")
            if tx: detalle.append(f"TX: `{tx}`")
            if fecha: detalle.append(f"Fecha: `{fecha}`")
            if cuenta: detalle.append(f"Cuenta: `{cuenta}`")
            if deb or cred: detalle.append(f"D={deb or '0'} / C={cred or '0'}")
            if mon: detalle.append(f"Moneda: `{mon}`")
            lines.append(f"  • Fila {fila} — " + " — ".join(detalle))
        if len(items) > max_count:
            lines.append(f"  • … y {len(items) - max_count} más")
        return "\n".join(lines) if lines else "  • (sin ejemplos disponibles)"

    # --- Secciones base ---
    filas_total = summary.get("rows", 0)
    invalid = summary.get("invalid_date", {}) or {}
    dups = summary.get("duplicates_tx", {}) or {}
    unbal = summary.get("unbalanced_tx", {}) or {}
    reqnull = summary.get("required_nulls", {}) or {}

    parts = [f"📊 *Auditoría del archivo Excel contable*",
             f"────────────────────────────",
             f"📦 **Total de filas analizadas:** {filas_total}",
             f"────────────────────────────"]

    # ===== Fechas inválidas =====
    parts.append("📅 *Fechas inválidas*")
    parts.append(f"• Total: `{invalid.get('count', 0)}`")
    if invalid.get("count"):
        parts.append(format_items(invalid.get("items", [])))
    else:
        parts.append("• ✅ Ninguna fecha inválida detectada.")
    parts.append("────────────────────────────")

    # ===== Duplicados =====
    parts.append("♻️ *Transacciones duplicadas*")
    parts.append(f"• Total: `{dups.get('count', 0)}`")
    if dups.get("count"):
        parts.append(format_items(dups.get("items", [])))
    else:
        parts.append("• ✅ Ninguna duplicada detectada.")
    parts.append("────────────────────────────")

    # ===== Desbalances =====
    parts.append("⚖️ *Desbalances contables*")
    parts.append(f"• Total: `{unbal.get('count', 0)}`")
    if unbal.get("count"):
        for it in unbal.get("items", [])[:5]:
            parts.append(
                f"  • TX `{it.get('tx_id', '')}` — Empresa `{it.get('company_code', '')}` — "
                f"D={it.get('sum_debit', 0)} / C={it.get('sum_credit', 0)} — Δ={it.get('diff', 0)}"
            )
    else:
        parts.append("• ✅ Sin desbalances encontrados.")
    parts.append("────────────────────────────")

    # ===== Nulos =====
    parts.append("❗ *Campos obligatorios vacíos*")
    parts.append(f"• Total: `{reqnull.get('count', 0)}`")
    if reqnull.get("count"):
        parts.append(format_items(reqnull.get("items", [])))
    else:
        parts.append("• ✅ Ningún campo obligatorio vacío.")
    parts.append("────────────────────────────")

    # ===== Nueva tabla mensual =====
    tabla = summary.get("tabla_mensual")
    if tabla:
        parts.append("📆 *Tabla final de referencia (Ene–Jun 2025)*")
        parts.append("Mes | Duplicados | Desbalanceadas | Nulos req. | Monedas inválidas | Fechas inconsistentes | Tendencia")
        parts.append(":--|--:|--:|--:|--:|--:|:--")
        for fila in tabla:
            parts.append(
                f"{fila['Mes']} | {fila['Duplicados']} | {fila['Desbalanceadas']} | "
                f"{fila['Nulos req.']} | {fila['Monedas inválidas']} | {fila['Fechas inconsistentes']} | {fila['Tendencia general']}"
            )
        parts.append("────────────────────────────")

    # ===== Conclusión =====
    if not any([invalid.get("count"), dups.get("count"), unbal.get("count"), reqnull.get("count")]):
        parts.append("✅ *Sin incidencias relevantes detectadas.*")
    else:
        parts.append("⚠️ *Revisa los apartados anteriores para más detalle.*")

    return "\n".join(parts)


def _cfg():
    host  = (os.getenv("DATABRICKS_HOST") or "").rstrip("/")
    token = os.getenv("DATABRICKS_TOKEN") or ""
    job   = int(os.getenv("DATABRICKS_JOB_ID_AUDIT", "0") or "0")
    return host, token, job


def _h(token: str):
    return {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}


def _url(host: str, p: str) -> str:
    return f"{host}{p}"


def _safe_get_output_sync(run_id: int, host: str, token: str) -> str:
    try:
        r = requests.get(f"{host}/api/2.1/jobs/runs/get-output",
                         headers=_h(token), params={"run_id": run_id}, timeout=60)
        r.raise_for_status()
        j = r.json()
        return (j.get("notebook_output") or {}).get("result", "") or ""
    except Exception:
        return ""


def _run_now_with_ws_path(job_id: str, ws_path: str, host: str, token: str) -> int:
    """
    Lanza el job y pasa `ws_path` como notebook_param.
    """
    r = requests.post(
        f"{host}/api/2.1/jobs/run-now",
        headers={"Authorization": f"Bearer {token}"},
        json={
            "job_id": job_id,
            "notebook_params": {
                "ws_path": ws_path  # <<< AQUÍ PASAS LA RUTA COMPLETA
            }
        },
        timeout=60,
    )
    if r.status_code != 200:
        raise Exception(f"Run-now API error: {r.status_code} {r.text}")
    run_id = r.json().get("run_id")
    if not run_id:
        raise Exception(f"Respuesta sin run_id: {r.text}")
    return run_id


def _get_state_sync(run_id: int, host: str, token: str) -> dict:
    r = requests.get(_url(host, "/api/2.2/jobs/runs/get"), headers=_h(token), params={"run_id": run_id}, timeout=60)
    r.raise_for_status()
    return r.json()["state"]


def _get_run_sync(run_id: int, host: str, token: str) -> dict:
    r = requests.get(f"{host}/api/2.1/jobs/runs/get", headers=_h(token), params={"run_id": run_id}, timeout=60)
    r.raise_for_status()
    return r.json()


def _list_task_run_ids_sync(parent_run_id: int, host: str, token: str) -> list[int]:
    """Devuelve los run_id de tareas si el run es 'parent' (multi-task); si no, lista vacía."""
    data = _get_run_sync(parent_run_id, host, token)
    tasks = data.get("tasks") or []
    return [t.get("run_id") for t in tasks if t.get("run_id")]


async def audit_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    host, token, job_id = _cfg()
    if not (host and token and job_id):
        return await update.message.reply_text(
            "⚠️ Configura DATABRICKS_HOST, DATABRICKS_TOKEN y DATABRICKS_JOB_ID_AUDIT en .env"
        )
    await update.message.reply_text(
        "🔎 Auditoría contable: envíame tu Excel (.xlsx) como *documento*.\n"
        "Validaré fechas, duplicados, desbalances y campos obligatorios. ⚖️"
    )


processed_files = []  # lista global de archivos procesados en la sesión


async def audit_doc(update: Update, context: ContextTypes.DEFAULT_TYPE):
    from utils.db import DB_PATH
    import os
    print(f"[AUDIT] Will insert into DB: {DB_PATH.resolve()} | CWD={os.getcwd()}")

    """Flujo principal de auditoría: descarga, subida, ejecución y registro en SQLite."""
    try:
        # 0️⃣ Configuración y validación inicial
        host, token, job_id = _cfg()
        if not (host and token and job_id):
            return await update.message.reply_text("⚠️ Config de Databricks incompleta. Revisa .env")

        doc = update.message.document
        if not doc or not doc.file_name.lower().endswith(".xlsx"):
            return await update.message.reply_text("⚠️ Necesito un Excel .xlsx (envíalo como *documento*).")

        # 1️⃣ Descarga local
        await update.message.reply_text("📅 Recibido. Descargando archivo…")
        tmp_dir = Path("tmp")
        tmp_dir.mkdir(exist_ok=True)
        filename = doc.file_name
        local_path = tmp_dir / filename
        tg_file = await context.bot.get_file(doc.file_id)
        await tg_file.download_to_drive(str(local_path))

        # Verificar que es un Excel válido (ZIP header)
        with open(local_path, "rb") as f:
            if f.read(2) == b"PK":
                print("[OK] Archivo Excel válido (.xlsx)")
            else:
                print("[❌] Archivo sospechoso: no parece un ZIP.")

        # 2️⃣ Subida al Workspace Files
        await update.message.reply_text("📤 Subiendo a Workspace Files…")
        try:
            ws_path = await asyncio.to_thread(subir_a_workspace, str(local_path))
        except Exception as e:
            return await update.message.reply_text(f"❌ Error al subir archivo a Databricks:\n{e}")
        print("[DEBUG] Subida completada:", ws_path)

        # Validar que el archivo está visible en Workspace
        await update.message.reply_text("🔍 Verificando disponibilidad en Workspace Files…")
        for intento in range(20):
            if await asyncio.to_thread(verificar_existencia_por_export, ws_path):
                print(f"[✅] Archivo visible en intento {intento + 1}.")
                break
            await asyncio.sleep(1)
        else:
            return await update.message.reply_text("⚠️ Archivo no disponible aún. Intenta más tarde.")

        # 3️⃣ Lanzar auditoría Databricks
        await update.message.reply_text(
            f"✅ Subido: `{ws_path}`\n🚀 Lanzando auditoría sobre `{os.path.dirname(ws_path)}`…"
        )
        run_id = _run_now_with_ws_path(job_id, ws_path, host, token)
        run_url = f"{host}/jobs/runs/{run_id}"
        await update.message.reply_text(f"⏳ run_id={run_id}\n{run_url}")

        # 4️⃣ Registrar ejecución inicial (estado running)
        from utils.db import insert_audit
        try:
            insert_audit(
                filename,
                json.dumps({"status": "running", "run_id": run_id, "path": ws_path}, ensure_ascii=False),
                run_url=run_url,
            )
            print(f"[DB] Auditoría inicial registrada: {filename}")
        except Exception as e:
            print(f"[WARN] No se pudo registrar run_id inicial: {e}")

        processed_files.append(filename)
        print(f"[SESSION] Archivos procesados: {processed_files}")

        # 5️⃣ Esperar finalización (polling)
        max_secs, interval = 600, 5
        waited, final_state = 0, None
        while waited < max_secs:
            state = await asyncio.to_thread(_get_state_sync, run_id, host, token)
            if state.get("life_cycle_state") in {"TERMINATED", "INTERNAL_ERROR", "SKIPPED"}:
                final_state = state
                break
            await asyncio.sleep(interval)
            waited += interval

        if not final_state:
            return await update.message.reply_text("⏱ Timeout: la ejecución sigue en curso. Intenta luego.")

        # 6️⃣ Leer salida JSON del job
        output, task_run_ids = "", []
        for _ in range(24):  # ~120s de margen
            output = await asyncio.to_thread(_safe_get_output_sync, run_id, host, token)
            if output:
                break
            if not task_run_ids:
                try:
                    task_run_ids = await asyncio.to_thread(_list_task_run_ids_sync, run_id, host, token)
                except Exception:
                    task_run_ids = []
            for tr in task_run_ids:
                output = await asyncio.to_thread(_safe_get_output_sync, tr, host, token)
                if output:
                    break
            if output:
                break
            await asyncio.sleep(5)

        if not output:
            status = f"{final_state.get('life_cycle_state')}/{final_state.get('result_state')}"
            return await update.message.reply_text(
                f"⚠️ No se pudo leer la salida del Job.\nEstado: {status}"
            )

        # 7️⃣ Parsear JSON de salida
        try:
            summary = json.loads(output) if isinstance(output, str) else output
        except Exception as e:
            return await update.message.reply_text(
                f"⚠️ Salida no válida (no JSON): {e}\n\n{output[:1500]}"
            )

        # 8️⃣ Generar resumen con LLM
        from utils.llm import summarize_audit_spanish
        try:
            llm_summary = summarize_audit_spanish(summary)
        except Exception as e:
            print(f"[WARN] Error en resumen LLM: {e}")
            llm_summary = None

        # 9️⃣ Registrar resultado final en SQLite
        try:
            insert_audit(
                filename,
                json.dumps(summary, ensure_ascii=False),
                run_url=run_url,
                llm_summary=llm_summary,
            )
            print(f"[DB] Auditoría final registrada correctamente: {filename}")
        except Exception as e:
            print(f"[ERROR] No se pudo registrar auditoría final: {e}")

        # 🔟 Mostrar resultado al usuario
        if llm_summary:
            await update.message.reply_text(llm_summary)
        else:
            await update.message.reply_markdown(fmt_summary(summary))

    except Exception as e:
        await update.message.reply_text(f"❌ Error inesperado en audit_doc: {e}")


async def session_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Muestra los archivos procesados en la sesión actual."""
    if not processed_files:
        return await update.message.reply_text("📂 Ningún archivo procesado aún en esta sesión.")
    listado = "\n".join(f"- {f}" for f in processed_files)
    await update.message.reply_text(f"📁 Archivos procesados en esta sesión:\n{listado}")


def register_handlers(app):
    app.add_handler(CommandHandler("audit", audit_cmd))
    app.add_handler(CommandHandler("session", session_cmd))

    app.add_handler(
        MessageHandler(
            filters.Document.MimeType("application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"),
            audit_doc,
        )
    )
    app.add_handler(MessageHandler(filters.Document.FileExtension("xlsx"), audit_doc))
