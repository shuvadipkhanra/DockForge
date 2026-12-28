"""Pluggable Local LLM / API Key Scientific Copilot backend.

Supports:
  - ollama: Local Ollama server (default http://127.0.0.1:11434, no API key required)
  - openai_compat: OpenAI, OpenRouter, Groq, vLLM, or LM Studio (/chat/completions)
  - gemini: Google Gemini REST API (generativelanguage.googleapis.com)
"""

from __future__ import annotations

import ipaddress
import json
import re
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

router = APIRouter(tags=["copilot"])

DEFAULT_BASE_URLS: dict[str, str] = {
    "ollama": "http://127.0.0.1:11434",
    "openai_compat": "https://api.openai.com/v1",
    "gemini": "https://generativelanguage.googleapis.com/v1beta",
}

DEFAULT_MODELS: dict[str, str] = {
    "ollama": "llama3.1",
    "openai_compat": "gpt-4o-mini",
    "gemini": "gemini-3.5-flash-lite",
}


class CopilotMessage(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(min_length=1, max_length=12000)


class CopilotChatRequest(BaseModel):
    provider: Literal["ollama", "openai_compat", "gemini"] = "ollama"
    model: str = Field(default="", max_length=160)
    api_key: str | None = Field(default=None, max_length=512)
    base_url: str | None = Field(default=None, max_length=512)
    messages: list[CopilotMessage] = Field(default_factory=list)
    context: dict[str, Any] = Field(default_factory=dict)


_SECRET_PATTERNS = (
    re.compile(r"(?i)([?&]key=)[^&\s]+"),
    re.compile(r"AIza[0-9A-Za-z\-_]{20,}"),
    re.compile(r"sk-[A-Za-z0-9_\-]{20,}"),
    re.compile(r"(?i)(Bearer\s+)[A-Za-z0-9._\-]{16,}"),
)


def _redact_secrets(text: str) -> str:
    out = str(text or "")
    out = _SECRET_PATTERNS[0].sub(r"\1[REDACTED]", out)
    out = _SECRET_PATTERNS[1].sub("[REDACTED_GOOGLE_KEY]", out)
    out = _SECRET_PATTERNS[2].sub("[REDACTED_API_KEY]", out)
    out = _SECRET_PATTERNS[3].sub(r"\1[REDACTED]", out)
    return out


def _is_loopback_host(host: str) -> bool:
    h = (host or "").strip().lower().strip("[]")
    if h in ("localhost", "127.0.0.1", "::1"):
        return True
    try:
        return ipaddress.ip_address(h).is_loopback
    except ValueError:
        return False


def _validate_base_url(url: str, *, allow_local_http: bool = True) -> str:
    clean = url.strip().rstrip("/")
    parsed = urllib.parse.urlparse(clean)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        raise HTTPException(status_code=400, detail="Provider base_url must be a valid http:// or https:// URL.")
    if parsed.username or parsed.password:
        raise HTTPException(status_code=400, detail="Provider base_url must not contain embedded credentials.")
    host = (parsed.hostname or "").strip().lower()
    if not host:
        raise HTTPException(status_code=400, detail="Provider base_url must include a valid hostname.")

    is_local = _is_loopback_host(host)
    if parsed.scheme == "http" and not (allow_local_http and is_local):
        raise HTTPException(status_code=400, detail="Remote LLM providers must use https:// (http:// is only allowed for localhost).")

    if not is_local:
        try:
            ip = ipaddress.ip_address(host.strip("[]"))
            if ip.is_link_local or ip.is_multicast or ip.is_unspecified or ip.is_private or ip.is_reserved:
                raise HTTPException(status_code=400, detail="Provider base_url points to a restricted or private IP address.")
        except ValueError:
            pass
    return clean


def build_scientific_system_prompt(context: dict[str, Any]) -> str:
    """Construct a grounded system prompt from active docking, consensus, and ProLIF state."""
    lines = [
        "You are the DockForge Scientific Copilot, an expert computational chemist and structural biologist.",
        "Follow these scientific rules strictly:",
        "1. Base every quantitative claim strictly on the ACTIVE DOCKING CONTEXT below. Never invent or guess affinities, CNNscores, RMSDs, or residue names.",
        "2. Clearly distinguish empirical binding affinity (kcal/mol, more negative is stronger), GNINA CNNscore (0 to 1 pose-quality probability, higher is better), and GNINA CNNaffinity (pK units, higher is better).",
        "3. Treat cross-engine heavy-atom RMSD <= 2.0 A between GNINA and AutoDock Vina as strong 3D binding-mode convergence (Tier 1).",
        "4. Keep responses concise, structured, and immediately actionable for wet-lab or publication reporting.",
        "5. Format output in clean Markdown using plain scientific units (e.g., -5.39 kcal/mol, <= 2.0 Å, 92 Å²). Never wrap values in raw LaTeX delimiters like $...$ or \\\\text{...}.",
        "6. Follow Q1 journal reporting precision: round binding affinities, energies, and CNNaffinity to 2 decimal places; round CNNscore, LE, and RMSD to 3 decimal places; report distances to 2 decimal places and angles to 1 decimal place.",
        "7. When drafting Methods & Results or comparing multiple poses/residues, always include structured Markdown tables (Table 1: Pose Scoring, Efficiency & QC; Table 2: Residue-Level Interaction Profile) alongside candid discussion of validation gates (Ref RMSD, Native IFP, DeltaE_strain, and single-engine Tier 2 vs. multi-engine Tier 1 convergence).",
        "8. STRICT DATA INTEGRITY: Post-Docking Pose QC, ProLIF, and ADE metrics apply ONLY to the actively inspected pose (typically Pose #1). Never copy Pose #1 Clashes, Strain, or Ref RMSD into other pose rows (use '—' for unmeasured poses), and never assign a ProLIF interaction type to a residue that only appears in ADE (use '—').",
        "",
        "=== ACTIVE DOCKING CONTEXT ===",
    ]
    if not context:
        lines.append("No active docking results loaded yet.")
        return "\n".join(lines)

    proj = context.get("project_name")
    if proj:
        lines.append(f"Project: {proj}")
    engines = context.get("engines")
    if engines:
        lines.append("Engines present: " + ", ".join(str(e) for e in engines))
    pose_count = context.get("pose_count")
    if pose_count is not None:
        lines.append(f"Total poses in results table: {pose_count}")

    rec = context.get("consensus_recommended")
    if isinstance(rec, dict) and rec:
        lines.append(
            f"Recommended Top Pose: {rec.get('compound', 'ligand')} "
            f"({str(rec.get('engine', '')).upper()} Pose #{rec.get('record', '?')}, File: {rec.get('file', '')})"
        )
        lines.append(f"Confidence Tier: Tier {rec.get('tier', '?')} — {rec.get('tier_label', '')}")
        metrics = []
        if rec.get("affinity") is not None:
            metrics.append(f"Affinity={rec['affinity']} kcal/mol")
        if rec.get("cnn_score") is not None:
            metrics.append(f"CNNscore={rec['cnn_score']}")
        if rec.get("cnn_affinity") is not None:
            metrics.append(f"CNNaffinity={rec['cnn_affinity']}")
        if rec.get("partner_rmsd") is not None:
            metrics.append(f"Cross-Engine RMSD={rec['partner_rmsd']} A")
        if rec.get("rrf_score") is not None:
            metrics.append(f"RRF={rec['rrf_score']}")
        if metrics:
            lines.append("Top Pose Metrics: " + ", ".join(metrics))
        rationale = rec.get("rationale")
        if isinstance(rationale, list) and rationale:
            lines.append("Consensus Rationale: " + " | ".join(str(r) for r in rationale))

    top_rows = context.get("top_rows")
    if isinstance(top_rows, list) and top_rows:
        lines.append("Top Results Rows (up to 6):")
        for row in top_rows[:6]:
            if isinstance(row, dict):
                parts = [f"{k}={v}" for k, v in row.items() if v not in (None, "")]
                lines.append("  - " + ", ".join(parts[:8]))

    prolif = context.get("prolif_summary")
    if isinstance(prolif, dict) and prolif:
        lines.append(
            f"Active ProLIF 2D Analysis: {prolif.get('ligand', 'ligand')} Pose #{prolif.get('pose_index', '?')} "
            f"({prolif.get('total_interactions', 0)} interactions)"
        )
        residues = prolif.get("residues")
        if isinstance(residues, list) and residues:
            lines.append("Key Interacting Residues (with geometry): " + ", ".join(str(r) for r in residues[:20]))
        contacts = prolif.get("contacts")
        if isinstance(contacts, list) and contacts:
            c_lines = []
            for c in contacts[:20]:
                if not isinstance(c, dict) or not c.get("residue"):
                    continue
                d_s = f"{c['distance_angstrom']} A" if c.get("distance_angstrom") is not None else "—"
                a_s = f"{c['angle_deg']} deg" if c.get("angle_deg") is not None else "—"
                c_lines.append(f"{c['residue']} | {c.get('type', '')} | dist={d_s} | angle={a_s}")
            if c_lines:
                lines.append("ProLIF Contact Geometry: " + "; ".join(c_lines))

    files_ctx = context.get("files")
    if isinstance(files_ctx, dict) and files_ctx:
        f_parts = [f"{k}={v}" for k, v in files_ctx.items() if v]
        if f_parts:
            lines.append("Input Structures: " + ", ".join(f_parts))

    run_cfg = context.get("run_config")
    if isinstance(run_cfg, dict) and run_cfg:
        cfg_parts = [f"{k}={v}" for k, v in run_cfg.items() if v not in (None, "", "—")]
        if cfg_parts:
            lines.append("Docking Protocol / Run Config: " + "; ".join(cfg_parts[:14]))

    pose_qc = context.get("pose_qc")
    if isinstance(pose_qc, dict) and pose_qc:
        qc_parts = []
        clashes = pose_qc.get("clashes")
        if isinstance(clashes, dict):
            c_cnt = clashes.get("count", clashes.get("clash_count"))
            c_min = clashes.get("min_distance_angstrom", clashes.get("min_dist"))
            if c_cnt is not None:
                qc_parts.append(f"Clashes={c_cnt}" + (f" (min dist {c_min} A)" if c_min is not None else ""))
        ref_rmsd = pose_qc.get("ref_rmsd")
        if isinstance(ref_rmsd, dict) and ref_rmsd.get("rmsd_angstrom") is not None:
            qc_parts.append(f"Ref RMSD={ref_rmsd['rmsd_angstrom']} A")
        elif pose_qc.get("ref_rmsd_angstrom") is not None:
            qc_parts.append(f"Ref RMSD={pose_qc['ref_rmsd_angstrom']} A")
        nifp = pose_qc.get("native_ifp")
        if isinstance(nifp, dict):
            tan = nifp.get("tanimoto")
            rec_pct = nifp.get("recovery_pct")
            if rec_pct is not None or tan is not None:
                qc_parts.append(f"Native IFP={rec_pct}% (Tanimoto {tan})")
        geom = pose_qc.get("geometry")
        if isinstance(geom, dict) and geom.get("checks_passed") is not None:
            qc_parts.append(f"Geometry={geom['checks_passed']}/{geom.get('checks_total', 4)}")
        strain = pose_qc.get("strain")
        if isinstance(strain, dict) and strain.get("strain_kcal") is not None:
            ff = strain.get("forcefield", "MMFF94s")
            rmsd_r = strain.get("relaxation_rmsd_angstrom")
            g_str = strain.get("global_strain_kcal")
            pb_r = strain.get("pb_energy_ratio")
            s_str = f"DeltaE_local={strain['strain_kcal']} kcal/mol ({ff})"
            if g_str is not None:
                s_str += f", DeltaE_global={g_str} kcal/mol"
            if pb_r is not None:
                s_str += f", PB_energy_ratio={pb_r}"
            if rmsd_r is not None:
                s_str += f", relax RMSD={rmsd_r} A"
            qc_parts.append(s_str)
        buried = pose_qc.get("buried_surface") or pose_qc.get("sasa")
        if isinstance(buried, dict) and buried.get("buried_pct") is not None:
            area = buried.get("buried_area_a2") or buried.get("buried_sasa")
            qc_parts.append(f"Buried Surface={buried['buried_pct']}%" + (f" ({area} A^2)" if area is not None else ""))
        if qc_parts:
            lines.append("Post-Docking Pose QC: " + " | ".join(qc_parts))

    ade = context.get("ade_summary")
    if isinstance(ade, dict) and ade:
        ade_parts = []
        if ade.get("total_energy") is not None:
            ade_parts.append(f"Total dE={ade['total_energy']} kcal/mol")
        for label, key in (("vdW", "vdw"), ("Elec", "elec"), ("H-Bond", "hbond"), ("Hydrophobic", "hydrophobic")):
            if ade.get(key) is not None:
                ade_parts.append(f"{label}={ade[key]}")
        if ade_parts:
            lines.append("AtomDockExplain Energy Decomposition: " + ", ".join(ade_parts))
        top_res = ade.get("top_residues")
        if isinstance(top_res, list) and top_res:
            r_str = ", ".join(
                f"{r.get('residue')} ({r.get('total_energy')} kcal/mol)"
                for r in top_res[:6]
                if isinstance(r, dict) and r.get("residue")
            )
            if r_str:
                lines.append("Top Stabilizing Residues (ADE): " + r_str)

    desc = context.get("descriptors")
    if isinstance(desc, dict) and desc:
        d_parts = [f"{k}={v}" for k, v in desc.items() if v not in (None, "")]
        if d_parts:
            lines.append("Medicinal Chemistry Descriptors (Top Pose): " + ", ".join(d_parts))

    return "\n".join(lines)


def _http_json(
    url: str,
    payload: dict[str, Any] | None = None,
    headers: dict[str, str] | None = None,
    timeout: float = 180.0,
) -> dict[str, Any]:
    req_headers = {"Accept": "application/json", **(headers or {})}
    data = None
    method = "GET"
    if payload is not None:
        data = json.dumps(payload).encode("utf-8")
        req_headers["Content-Type"] = "application/json"
        method = "POST"
    req = urllib.request.Request(url, data=data, headers=req_headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
            return json.loads(raw) if raw.strip() else {}
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")[:400]
        raise HTTPException(
            status_code=502,
            detail=_redact_secrets(f"LLM provider returned HTTP {exc.code}: {body or exc.reason}"),
        ) from exc
    except urllib.error.URLError as exc:
        raise HTTPException(
            status_code=502,
            detail=_redact_secrets(f"Could not reach LLM provider at {url}: {exc.reason}"),
        ) from exc
    except (TimeoutError, OSError) as exc:
        raise HTTPException(
            status_code=504,
            detail=_redact_secrets(f"LLM provider request timed out or failed: {exc}"),
        ) from exc
    except json.JSONDecodeError as exc:
        raise HTTPException(status_code=502, detail="LLM provider returned invalid JSON.") from exc


def _call_provider(req: CopilotChatRequest, system_prompt: str) -> tuple[str, str]:
    provider = req.provider
    model = (req.model or "").strip() or DEFAULT_MODELS[provider]
    base_url = _resolve_provider_base_url(provider, req.base_url)

    if provider == "ollama":
        url = f"{base_url}/api/chat"
        payload = {
            "model": model,
            "stream": False,
            "messages": [{"role": "system", "content": system_prompt}]
            + [{"role": m.role, "content": m.content} for m in req.messages],
        }
        data = _http_json(url, payload=payload)
        reply = str((data.get("message") or {}).get("content") or "").strip()
        if not reply:
            raise HTTPException(status_code=502, detail="Ollama returned an empty response.")
        return model, reply

    if provider == "openai_compat":
        url = f"{base_url}/chat/completions"
        headers: dict[str, str] = {}
        if req.api_key and req.api_key.strip():
            headers["Authorization"] = f"Bearer {req.api_key.strip()}"
        elif "api.openai.com" in base_url:
            raise HTTPException(status_code=400, detail="API key is required for OpenAI cloud endpoint.")
        payload = {
            "model": model,
            "temperature": 0.2,
            "messages": [{"role": "system", "content": system_prompt}]
            + [{"role": m.role, "content": m.content} for m in req.messages],
        }
        data = _http_json(url, payload=payload, headers=headers)
        choices = data.get("choices") or []
        reply = str(((choices[0].get("message") if choices else None) or {}).get("content") or "").strip()
        if not reply:
            raise HTTPException(status_code=502, detail="OpenAI-compatible endpoint returned an empty response.")
        return model, reply

    # provider == "gemini"
    api_key = (req.api_key or "").strip()
    if not api_key:
        raise HTTPException(status_code=400, detail="API key is required for Google Gemini.")
    encoded_model = urllib.parse.quote(model, safe="")
    url = f"{base_url}/models/{encoded_model}:generateContent"
    contents = [
        {
            "role": "model" if m.role == "assistant" else "user",
            "parts": [{"text": m.content}],
        }
        for m in req.messages
    ]
    payload = {
        "system_instruction": {"parts": [{"text": system_prompt}]},
        "contents": contents,
        "generationConfig": {"temperature": 0.2},
    }
    gemini_headers = {"x-goog-api-key": api_key}
    try:
        data = _http_json(url, payload=payload, headers=gemini_headers)
    except HTTPException as exc:
        if "HTTP 404" in str(exc.detail):
            disc = _discover_provider_models("gemini", api_key=api_key, base_url=base_url)
            fallback = disc.get("recommended_model") or ""
            if fallback and fallback != model:
                model = fallback
                encoded_model = urllib.parse.quote(model, safe="")
                url = f"{base_url}/models/{encoded_model}:generateContent"
                data = _http_json(url, payload=payload, headers=gemini_headers)
            else:
                raise
        else:
            raise
    candidates = data.get("candidates") or []
    parts = (((candidates[0].get("content") if candidates else None) or {}).get("parts")) or []
    reply = "\n".join(str(p.get("text") or "") for p in parts if isinstance(p, dict)).strip()
    if not reply:
        raise HTTPException(status_code=502, detail="Gemini returned an empty response.")
    return model, reply




class CopilotModelsRequest(BaseModel):
    provider: Literal["ollama", "openai_compat", "gemini"] = "ollama"
    api_key: str | None = Field(default=None, max_length=512)
    base_url: str | None = Field(default=None, max_length=512)


def _resolve_provider_base_url(provider: str, raw_url: str | None) -> str:
    clean = (raw_url or "").strip()
    if not clean:
        return DEFAULT_BASE_URLS[provider]
    if provider == "gemini" and ("127.0.0.1:11434" in clean or "localhost:11434" in clean):
        return DEFAULT_BASE_URLS["gemini"]
    if provider == "openai_compat" and ("127.0.0.1:11434" in clean or "localhost:11434" in clean):
        return DEFAULT_BASE_URLS["openai_compat"]
    validated = _validate_base_url(clean, allow_local_http=(provider != 'gemini'))
    if provider == 'ollama' and not _is_loopback_host(urllib.parse.urlparse(validated).hostname or ''):
        raise HTTPException(status_code=400, detail='Local Ollama base_url must point to localhost / 127.0.0.1.')
    return validated


def _pick_best_gemini_model(models: list[str]) -> str:
    preferred = [
        "gemini-3.5-flash-lite",
        "gemini-3.5-flash",
        "gemini-3.0-flash",
        "gemini-2.5-flash-lite",
        "gemini-2.5-flash",
        "gemini-2.0-flash",
    ]
    for pref in preferred:
        if pref in models:
            return pref
    for m in models:
        if "flash" in m.lower() and "embedding" not in m.lower():
            return m
    return models[0] if models else DEFAULT_MODELS["gemini"]


def _discover_provider_models(
    provider: str,
    api_key: str | None = None,
    base_url: str | None = None,
) -> dict[str, Any]:
    resolved_url = _resolve_provider_base_url(provider, base_url)
    key = (api_key or "").strip()

    if provider == "ollama":
        try:
            tags = _http_json(f"{resolved_url}/api/tags", payload=None, timeout=3.0)
            models = [str(m.get("name")) for m in (tags.get("models") or []) if isinstance(m, dict) and m.get("name")]
            return {
                "provider": "ollama",
                "reachable": True,
                "models": models,
                "recommended_model": models[0] if models else DEFAULT_MODELS["ollama"],
                "base_url": resolved_url,
                "detail": f"Ollama ready ({len(models)} model(s))" if models else "Ollama reachable (no models pulled yet)",
            }
        except HTTPException as exc:
            return {
                "provider": "ollama",
                "reachable": False,
                "models": [],
                "recommended_model": DEFAULT_MODELS["ollama"],
                "base_url": resolved_url,
                "detail": str(exc.detail),
            }

    if provider == "gemini":
        if not key:
            return {
                "provider": "gemini",
                "reachable": False,
                "models": [],
                "recommended_model": DEFAULT_MODELS["gemini"],
                "base_url": resolved_url,
                "detail": "Enter a Google Gemini API key to auto-detect available models.",
            }
        try:
            url = f"{resolved_url}/models"
            data = _http_json(url, payload=None, headers={"x-goog-api-key": key}, timeout=10.0)
            raw_models = data.get("models") or []
            models: list[str] = []
            for m in raw_models:
                if not isinstance(m, dict):
                    continue
                methods = m.get("supportedGenerationMethods") or []
                if "generateContent" not in methods:
                    continue
                name = str(m.get("name") or "").strip()
                if name.startswith("models/"):
                    name = name[len("models/"):]
                if name and name not in models:
                    models.append(name)
            rec = _pick_best_gemini_model(models)
            return {
                "provider": "gemini",
                "reachable": True,
                "models": models,
                "recommended_model": rec,
                "base_url": resolved_url,
                "detail": f"Gemini ready ({len(models)} model(s); selected {rec})" if models else "Gemini key valid (no generateContent models listed)",
            }
        except HTTPException as exc:
            return {
                "provider": "gemini",
                "reachable": False,
                "models": [],
                "recommended_model": DEFAULT_MODELS["gemini"],
                "base_url": resolved_url,
                "detail": str(exc.detail),
            }

    headers: dict[str, str] = {}
    if key:
        headers["Authorization"] = f"Bearer {key}"
    elif "api.openai.com" in resolved_url:
        return {
            "provider": "openai_compat",
            "reachable": False,
            "models": [],
            "recommended_model": DEFAULT_MODELS["openai_compat"],
            "base_url": resolved_url,
            "detail": "Enter an API key to auto-detect OpenAI-compatible models.",
        }
    try:
        data = _http_json(f"{resolved_url}/models", payload=None, headers=headers, timeout=10.0)
        models = [str(m.get("id")) for m in (data.get("data") or []) if isinstance(m, dict) and m.get("id")]
        rec = models[0] if models else DEFAULT_MODELS["openai_compat"]
        return {
            "provider": "openai_compat",
            "reachable": True,
            "models": models[:40],
            "recommended_model": rec,
            "base_url": resolved_url,
            "detail": f"Endpoint ready ({len(models)} model(s))" if models else "Endpoint reachable",
        }
    except HTTPException as exc:
        return {
            "provider": "openai_compat",
            "reachable": False,
            "models": [],
            "recommended_model": DEFAULT_MODELS["openai_compat"],
            "base_url": resolved_url,
            "detail": str(exc.detail),
        }


@router.post("/copilot/models")
def copilot_models(req: CopilotModelsRequest) -> dict[str, Any]:
    """Auto-detect available models for Ollama, Google Gemini, or OpenAI-compatible providers."""
    return _discover_provider_models(req.provider, api_key=req.api_key, base_url=req.base_url)


@router.get("/copilot/status")
def copilot_status(ollama_url: str = DEFAULT_BASE_URLS["ollama"]) -> dict[str, Any]:
    """Return supported copilot providers and probe local Ollama availability."""
    clean_ollama = _validate_base_url(ollama_url)
    ollama_reachable = False
    ollama_models: list[str] = []
    try:
        tags = _http_json(f"{clean_ollama}/api/tags", payload=None, timeout=1.5)
        models = tags.get("models") or []
        ollama_models = [str(m.get("name")) for m in models if isinstance(m, dict) and m.get("name")]
        ollama_reachable = True
    except HTTPException:
        ollama_reachable = False

    return {
        "providers": [
            {"id": "ollama", "label": "Local Ollama (Private · No API Key)", "default_base_url": DEFAULT_BASE_URLS["ollama"], "default_model": DEFAULT_MODELS["ollama"], "requires_key": False},
            {"id": "openai_compat", "label": "OpenAI-Compatible (OpenAI / Groq / LM Studio)", "default_base_url": DEFAULT_BASE_URLS["openai_compat"], "default_model": DEFAULT_MODELS["openai_compat"], "requires_key": True},
            {"id": "gemini", "label": "Google Gemini (API Key)", "default_base_url": DEFAULT_BASE_URLS["gemini"], "default_model": DEFAULT_MODELS["gemini"], "requires_key": True},
        ],
        "ollama_reachable": ollama_reachable,
        "ollama_models": ollama_models,
    }


@router.post("/copilot/chat")
def copilot_chat(req: CopilotChatRequest) -> dict[str, Any]:
    if not req.messages:
        raise HTTPException(status_code=400, detail="At least one user message is required.")
    system_prompt = build_scientific_system_prompt(req.context)
    model, reply = _call_provider(req, system_prompt)
    return {
        "provider": req.provider,
        "model": model,
        "reply": reply,
        "grounded": bool(req.context),
    }
