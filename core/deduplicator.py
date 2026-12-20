"""
Módulo de normalização de URLs e deduplicação inteligente cross-portal.
Garante que a mesma vaga vinda de diferentes portais ou com UTMs diferentes
seja reconhecida como duplicata e nunca volte à fila se já estiver no histórico.
"""

import base64
import json
import re
import unicodedata
from urllib.parse import urlparse, urlunparse, parse_qsl, urlencode

# Parâmetros de rastreamento que devem ser removidos na normalização
TRACKING_PARAMS = {
    "utm_source", "utm_medium", "utm_campaign", "utm_term", "utm_content", "utm_id",
    "fbclid", "gclid", "msclkid", "trk", "trkinfo", "refid", "trackingid",
    "position", "pagenum", "currentjobid", "ebp", "ref", "origem", "source",
    "jobboardsource", "fs", "pkey", "s", "from", "redirect",
}

# Empresas genéricas que não ajudam na chave título+empresa
EMPRESAS_GENERICAS = {
    "", "confidencial", "empresa confidencial", "empresa com nome confidencial",
    "nao identificada", "nao informada", "empresa nao informada", "desconhecida",
    "linkedin", "gupy", "solides", "vagaspj", "infojobs", "catho", "vagas com",
    "vagas com br", "apinfo", "nerdin", "geekhunter", "programathor", "remotar",
    "trampos", "99freelas", "workana", "cliente",
}


def remover_acentos(texto: str) -> str:
    if not texto:
        return ""
    nfkd = unicodedata.normalize("NFKD", str(texto))
    return "".join(ch for ch in nfkd if not unicodedata.combining(ch))


def normalizar_url(url: str) -> str:
    """
    Normaliza uma URL removendo parâmetros de rastreamento (UTMs, trk, etc.),
    fragmentos (#...) e barra final, padronizando host (ex.: www.linkedin.com -> br.linkedin.com).
    """
    if not url:
        return ""
    raw = str(url).strip()
    try:
        parsed = urlparse(raw)
        scheme = (parsed.scheme or "https").lower()
        netloc = parsed.netloc.lower()
        if netloc == "www.linkedin.com":
            netloc = "br.linkedin.com"
        elif netloc.startswith("www.") and any(
            d in netloc for d in ["gupy.io", "solides.com.br"]
        ):
            netloc = netloc[4:]

        path = re.sub(r"/+$", "", parsed.path or "")
        # Normaliza URLs Gupy /job/<base64(jobId)> -> /jobs/<jobId> para evitar duplicata entre Gupy e Remotar
        if "gupy.io" in netloc and path.startswith("/job/"):
            b64 = path.split("/job/", 1)[1].split("/")[0]
            try:
                pad = "=" * (-len(b64) % 4)
                decoded = json.loads(base64.b64decode(b64 + pad).decode("utf-8", errors="ignore"))
                if isinstance(decoded, dict) and decoded.get("jobId"):
                    path = f"/jobs/{decoded['jobId']}"
                    return urlunparse((scheme, netloc, path, "", "", ""))
            except Exception:
                pass
        # Remove parâmetros de tracking mantendo parâmetros úteis (ex: codvaga, id)
        query_pairs = [
            (k, v)
            for k, v in parse_qsl(parsed.query, keep_blank_values=False)
            if k.lower() not in TRACKING_PARAMS and not k.lower().startswith("utm_")
        ]
        query_pairs.sort(key=lambda x: x[0].lower())
        query = urlencode(query_pairs)

        return urlunparse((scheme, netloc, path, "", query, ""))
    except Exception:
        return raw.rstrip("/").lower()


def normalizar_texto(texto: str) -> str:
    """Normaliza texto para comparação fuzzy exata (sem acentos, pontuação ou tags comuns)."""
    if not texto:
        return ""
    t = remover_acentos(texto).lower()
    # Remove marcações entre parênteses/colchetes de modalidade/contrato/código
    t = re.sub(r"[\(\[\{]\s*(pj|remoto|remota|home\s*office|hibrido|presencial|vagaspj|efetivo|clt|brasil|sp|rj|mg)\s*[\)\]\}]", " ", t)
    # Remove sufixos como "- pj", "| remoto", "ref#1234", códigos numéricos isolados de 4+ dígitos
    t = re.sub(r"\bref#?\s*\d+\b", " ", t)
    t = re.sub(r"\b\d{4,}\b", " ", t)
    t = re.sub(r"\b(pj|remoto|remota|home\s*office|modalidade|vaga|pessoa)\b", " ", t)
    t = re.sub(r"[^a-z0-9\s]", " ", t)
    t = re.sub(r"\s+", " ", t).strip()
    return t


def normalizar_empresa(empresa: str) -> str:
    t = remover_acentos(empresa or "").lower()
    t = re.sub(r"\b(ltda|s/?a|s\.a\.|me|epp|eireli|inc|corp|brasil|tecnologia|servicos|solucoes|grupo|consultoria)\b", " ", t)
    t = re.sub(r"[^a-z0-9\s]", " ", t)
    t = re.sub(r"\s+", " ", t).strip()
    return t


def gerar_chave_dedup(titulo: str, empresa: str) -> str:
    """
    Gera chave secundária `titulo_normalizado|empresa_normalizada` para
    evitar duplicatas entre portais distintos (ex.: LinkedIn + Gupy + Remotar).
    """
    t_norm = normalizar_texto(titulo)
    e_norm = normalizar_empresa(empresa)
    if not t_norm:
        return ""
    if e_norm in EMPRESAS_GENERICAS or len(e_norm) < 2:
        # Empresa genérica/confidencial: não agrupa apenas pelo título genérico
        # para não colidir duas vagas distintas chamadas "Analista de Suporte"
        return ""
    return f"{t_norm}|{e_norm}"
