"""
Validador profundo ao vivo de URLs de vagas (`core/live_validator.py`).
Verifica diretamente na página de destino (incluindo JSON __NEXT_DATA__ da Gupy e JSON-LD):
1. Link quebrado / 404 / 410 / vaga encerrada ou pausada.
2. Regime real: detecta CLT / Efetivo (`vacancy_type_effective`, "Efetivo", "CLT", "Carteira Assinada")
   oculto em agregadores como Remotar/LinkedIn/Guia de TI.
3. Modalidade real: detecta Presencial / Híbrido (`workplaceType != remote`).
4. Data real de publicação: bloqueia vagas com mais de `max_dias` (padrão 45 dias).
5. Respeita erros temporários (403/429/5xx/timeout) sem gerar falsos positivos de encerrada.
"""

import json
import logging
import re
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Dict, List, Optional, Tuple
import requests
from bs4 import BeautifulSoup

logger = logging.getLogger(__name__)

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/126.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "pt-BR,pt;q=0.9,en-US;q=0.8",
}

MAX_DIAS_VAGA = 45

RE_SINAIS_ENCERRADA = re.compile(
    r"("
    r"candidaturas?\s+encerradas?|inscri[cç][oõ]es\s+encerradas?|vaga\s+encerrada|"
    r"vaga\s+pausada|vaga\s+inativa|vaga\s+expirada|vaga\s+finalizada|vaga\s+congelada|"
    r"vaga\s+n[aã]o\s+encontrada|ops!\s*vaga\s+n[aã]o\s+encontrada|"
    r"n[aã]o\s+est[aá]\s+mais\s+dispon[ií]vel|n[aã]o\s+aceita\s+mais\s+candidaturas|"
    r"processo\s+seletivo\s+encerrado|esta\s+vaga\s+j[aá]\s+foi\s+preenchida|"
    r"oportunidade\s+encerrada|projeto\s+finalizado|projeto\s+cancelado|"
    r"este\s+projeto\s+foi\s+encerrado|job\s+not\s+found|no\s+longer\s+accepting\s+applications|"
    r"this\s+job\s+is\s+no\s+longer\s+available|position\s+has\s+been\s+filled|"
    r"position\s+has\s+been\s+closed|job\s+has\s+expired|this\s+job\s+posting\s+is\s+no\s+longer\s+active|"
    r"p[aá]gina\s+n[aã]o\s+encontrada|erro\s*172-097|volte\s+a\s+p[aá]gina\s+inicial"
    r")",
    re.IGNORECASE,
)

RE_PJ_REAL = re.compile(
    r"\b(pj|pessoa\s+jur[ií]dica|cnpj|cooperad[oa]|cooperativa|freelancer|freela|aut[oô]nom[oa]|"
    r"prestador\s+de\s+servi[cç]os?|contractor|tempor[aá]ri[oa]|prazo\s+determinado|"
    r"vacancy_type_legal_entity|vacancy_type_freelancer|vacancy_type_temporary|vacancy_type_outsource)\b",
    re.IGNORECASE,
)

RE_CLT_EFETIVO_REAL = re.compile(
    r"("
    r"\bclt\b|\bc\.l\.t\.?\b|\befetivo\b|vacancy_type_effective|"
    r"carteira\s+assinada|registro\s+em\s+carteira|regime\s+efetivo|"
    r"contrata[cç][aã]o\s+clt|regime\s+clt|efetivo\s*[-–/]\s*clt|"
    r"tipo\s+de\s+vaga\s*:?\s*efetivo|tipo\s+de\s+contrato\s*:?\s*efetivo"
    r")",
    re.IGNORECASE,
)

RE_HIBRIDO_PRESENCIAL_REAL = re.compile(
    r"("
    r"\bh[ií]brid[oa]\b|\bhybrid\b|semi[\s-]*presencial|"
    r"(?<!n[aã]o\s)(?<!nao\s)\bpresencial\b|\bon[\s-]*site\b|\bonsite\b|"
    r"atua[cç][aã]o\s+presencial|modelo\s+presencial|trabalho\s+presencial|"
    r"modelo\s+h[ií]brido|trabalho\s+h[ií]brido|regime\s+h[ií]brido"
    r")",
    re.IGNORECASE,
)


MESES_PT = {
    "janeiro": 1, "jan": 1,
    "fevereiro": 2, "fev": 2,
    "marco": 3, "março": 3, "mar": 3,
    "abril": 4, "abr": 4,
    "maio": 5, "mai": 5,
    "junho": 6, "jun": 6,
    "julho": 7, "jul": 7,
    "agosto": 8, "ago": 8,
    "setembro": 9, "set": 9,
    "outubro": 10, "out": 10,
    "novembro": 11, "nov": 11,
    "dezembro": 12, "dez": 12,
}


def parse_data_segura(data_str: Optional[str]) -> Optional[datetime]:
    """
    Parseia qualquer data ISO, BR (DD/MM/YYYY), por extenso em PT-BR
    ('23 de Março de 2026') ou relativa ('ontem', 'há 3 dias', 'há 4 meses', 'há 1 ano').
    """
    if not data_str:
        return None
    raw = str(data_str).strip()
    if not raw:
        return None

    # 1. YYYY-MM-DD (ISO)
    m_iso = re.search(r"(\d{4})-(\d{2})-(\d{2})", raw)
    if m_iso:
        try:
            y, mo, d = int(m_iso.group(1)), int(m_iso.group(2)), int(m_iso.group(3))
            return datetime(y, mo, d, tzinfo=timezone.utc)
        except ValueError:
            pass

    # 2. DD/MM/YYYY ou DD/MM/YY
    m_br = re.search(r"(\d{2})/(\d{2})/(\d{2,4})", raw)
    if m_br:
        try:
            d, mo, y = int(m_br.group(1)), int(m_br.group(2)), int(m_br.group(3))
            if y < 100:
                y += 2000
            return datetime(y, mo, d, tzinfo=timezone.utc)
        except ValueError:
            pass

    # 3. Data por extenso em PT-BR: "23 de Março de 2026" ou "Publicado em 23 de Março de 2026"
    low = raw.lower()
    m_ext = re.search(r"(\d{1,2})\s+de\s+([a-zç]+)\s+de\s+(\d{4})", low)
    if m_ext:
        mes = MESES_PT.get(m_ext.group(2))
        if mes:
            try:
                return datetime(int(m_ext.group(3)), mes, int(m_ext.group(1)), tzinfo=timezone.utc)
            except ValueError:
                pass

    # 4. Datas relativas em PT-BR ("hoje", "ontem", "há X minutos/horas/dias/semanas/meses/anos")
    agora = datetime.now(timezone.utc)
    if "hoje" in low or "agora" in low or re.search(r"h[aá]\s+\d+\s+(minuto|minutos|hora|horas)", low):
        return agora
    if "ontem" in low:
        return agora - timedelta(days=1)
    m_rel = re.search(r"h[aá]\s+(?:mais\s+de\s+)?(\d+|um|uma)\s+(dia|dias|semana|semanas|m[eê]s|meses|ano|anos)", low)
    if m_rel:
        qtd_raw = m_rel.group(1)
        qtd = 1 if qtd_raw in ("um", "uma") else int(qtd_raw)
        uni = m_rel.group(2)
        if "dia" in uni:
            return agora - timedelta(days=qtd)
        if "semana" in uni:
            return agora - timedelta(days=qtd * 7)
        if "m" in uni:
            return agora - timedelta(days=qtd * 30)
        if "ano" in uni:
            return agora - timedelta(days=qtd * 365)

    return None


def data_dentro_da_janela(data_str: Optional[str], max_dias: int = MAX_DIAS_VAGA) -> bool:
    """Retorna False se a data for válida e mais antiga que `max_dias` atrás."""
    dt = parse_data_segura(data_str)
    if not dt:
        return True
    limite = datetime.now(timezone.utc) - timedelta(days=max_dias)
    return dt >= limite


@dataclass
class LiveCheckResult:
    url: str
    estado: str  # "ATIVA" | "QUEBRADA_OU_ENCERRADA" | "CLT_EFETIVO" | "HIBRIDO_PRESENCIAL" | "ANTIGA" | "NAO_VERIFICADO"
    motivo: str
    tipo_contrato_real: Optional[str] = None
    data_publicacao_real: Optional[str] = None


def _inspecionar_gupy_html(url: str, html: str, max_dias: int) -> Optional[LiveCheckResult]:
    """Extrai metadados oficiais exatos do __NEXT_DATA__ da página da vaga na Gupy."""
    soup = BeautifulSoup(html, "html.parser")
    nd = soup.find("script", id="__NEXT_DATA__")
    if not nd or not nd.string:
        return None
    try:
        data = json.loads(nd.string)
        pp = data.get("props", {}).get("pageProps", {})
        job = pp.get("job") or pp.get("initialJob") or {}
        if not isinstance(job, dict) or not job:
            # Se a página Gupy carregou sem objeto `job`, geralmente está expirada/404
            if "404" in html or "não encontrada" in html.lower() or "encerrada" in html.lower():
                return LiveCheckResult(url, "QUEBRADA_OU_ENCERRADA", "Gupy sem objeto job (vaga encerrada/removida)")
            return None

        # 1. Status de publicação / encerramento / data de expiração
        status_gupy = str(job.get("status") or "").lower()
        if status_gupy and status_gupy not in ("published", "active", "open"):
            return LiveCheckResult(url, "QUEBRADA_OU_ENCERRADA", f"Gupy status='{status_gupy}'")
        if job.get("isPublished") is False:
            return LiveCheckResult(url, "QUEBRADA_OU_ENCERRADA", "Gupy isPublished=False")
        exp = str(job.get("expiresAt") or job.get("registerEndDate") or "")
        dt_exp = parse_data_segura(exp)
        if dt_exp and dt_exp < datetime.now(timezone.utc) - timedelta(days=1):
            return LiveCheckResult(url, "QUEBRADA_OU_ENCERRADA", f"Gupy expirada em {exp[:10]}")

        # 2. Data de publicação (máx 45 dias) — página individual usa `publishedAt`, listagem usa `publishedDate`
        pub = str(job.get("publishedAt") or job.get("publishedDate") or job.get("createdAt") or "")
        if pub and not data_dentro_da_janela(pub, max_dias):
            return LiveCheckResult(url, "ANTIGA", f"Gupy publicada em {pub[:10]} (> {max_dias} dias)", data_publicacao_real=pub[:10])

        # 3. Modalidade (workplaceType)
        wp = job.get("workplace") or {}
        wp_type = str(
            job.get("workplaceType")
            or (wp.get("type") if isinstance(wp, dict) else "")
            or ""
        ).lower()
        if wp_type and "remote" not in wp_type:
            return LiveCheckResult(url, "HIBRIDO_PRESENCIAL", f"Gupy workplaceType='{wp_type}'")

        # 4. Regime (Efetivo/CLT vs PJ/Temp/Freela) — página individual usa `jobType`, listagem usa `type`
        jtype = str(job.get("jobType") or job.get("type") or "").lower()
        desc_txt = BeautifulSoup(
            f"{job.get('description') or ''} {job.get('responsibilities') or ''} "
            f"{job.get('prerequisites') or ''} {job.get('additionalInformation') or ''}",
            "html.parser",
        ).get_text(" ", strip=True)

        if RE_HIBRIDO_PRESENCIAL_REAL.search(desc_txt[:3000]):
            return LiveCheckResult(url, "HIBRIDO_PRESENCIAL", "Gupy menciona híbrido/presencial na descrição")

        tem_pj = bool(RE_PJ_REAL.search(f"{jtype} {desc_txt}"))
        if jtype in ("vacancy_type_effective", "effective", "clt") and not tem_pj:
            return LiveCheckResult(url, "CLT_EFETIVO", f"Gupy oficial '{jtype}' (Efetivo/CLT)")
        if RE_CLT_EFETIVO_REAL.search(desc_txt) and not tem_pj:
            return LiveCheckResult(url, "CLT_EFETIVO", "Gupy descrição CLT/Efetivo sem PJ")

        tipo_real = None
        if "legal_entity" in jtype or re.search(r"\bpj\b|pessoa\s+jur[ií]dica", desc_txt, re.I):
            tipo_real = "CLT ou PJ" if jtype == "vacancy_type_effective" else "PJ"
        elif "temporary" in jtype or "outsource" in jtype:
            tipo_real = "Temporário"
        elif "freelancer" in jtype:
            tipo_real = "Freelancer / Autônomo"

        return LiveCheckResult(
            url, "ATIVA", "Gupy validada ao vivo (Remoto + Não-CLT)",
            tipo_contrato_real=tipo_real,
            data_publicacao_real=pub[:10] if pub else None,
        )
    except Exception:
        return None


def _extrair_jsonld_job(soup: BeautifulSoup) -> Tuple[Optional[str], Optional[str], Optional[str]]:
    """Extrai (datePosted, employmentType, jobLocationType) do JSON-LD JobPosting se existir."""
    for sc in soup.find_all("script", type="application/ld+json"):
        try:
            raw = json.loads(sc.string or "")
            objs = raw if isinstance(raw, list) else [raw]
            for obj in objs:
                if isinstance(obj, dict) and obj.get("@type") == "JobPosting":
                    dp = obj.get("datePosted")
                    et = obj.get("employmentType")
                    if isinstance(et, list):
                        et = ", ".join(str(x) for x in et)
                    jlt = obj.get("jobLocationType")
                    return (str(dp) if dp else None, str(et) if et else None, str(jlt) if jlt else None)
        except Exception:
            continue
    return None, None, None


def _inspecionar_inhire_api(url: str, max_dias: int, timeout: int = 12) -> Optional[LiveCheckResult]:
    """
    Consulta a API pública oficial da InHire (`api.inhire.app/job-posts/public/pages/{uuid}`)
    lendo `status`, `contractType`, `workplaceType`, `location`, `publishedAt`, `description`
    e `settings` (incluindo perguntas do formulário como 'Pretensão salarial como CLT' ou 'modelo híbrido').
    """
    m = re.search(r"https?://([^.]+)\.inhire\.app/(?:[^/]+/)?vagas/([a-f0-9-]+)", url, re.IGNORECASE)
    if not m:
        return None
    tenant, uid = m.group(1), m.group(2)
    api_url = f"https://api.inhire.app/job-posts/public/pages/{uid}"
    try:
        r = requests.get(api_url, headers={**HEADERS, "X-Tenant": tenant}, timeout=timeout)
        if r.status_code in (404, 410):
            return LiveCheckResult(url, "QUEBRADA_OU_ENCERRADA", f"InHire API HTTP {r.status_code}")
        if r.status_code != 200:
            return LiveCheckResult(url, "NAO_VERIFICADO", f"InHire API HTTP {r.status_code}")
        d = r.json()
        if not isinstance(d, dict):
            return None

        # 1. Status
        st = str(d.get("status") or "").lower()
        if st and st not in ("published", "active", "open"):
            return LiveCheckResult(url, "QUEBRADA_OU_ENCERRADA", f"InHire status='{st}'")

        # 2. Data de publicação (máx 45 dias)
        pub = str(d.get("lastPublishedAt") or d.get("publishedAt") or d.get("createdAt") or "")
        if pub and not data_dentro_da_janela(pub, max_dias):
            return LiveCheckResult(url, "ANTIGA", f"InHire publicada em {pub[:10]} (> {max_dias} dias)", data_publicacao_real=pub[:10])

        # 3. País/Localização (apenas Brasil)
        loc = str(d.get("location") or "").strip()
        loc_up = loc.upper()
        if loc_up in ("CO", "MX", "AR", "CL", "PE", "US", "USA", "CA", "UK", "PT", "ES", "DE", "IN", "UY"):
            return LiveCheckResult(url, "EXTERIOR", f"InHire location='{loc}' (fora do Brasil)")

        # 4. Modalidade oficial + descrição + perguntas do formulário (settings)
        wp = str(d.get("workplaceType") or "").lower()
        if wp and "remote" not in wp and "remoto" not in wp:
            return LiveCheckResult(url, "HIBRIDO_PRESENCIAL", f"InHire workplaceType='{wp}'")

        desc_txt = BeautifulSoup(str(d.get("description") or ""), "html.parser").get_text(" ", strip=True)
        settings_str = json.dumps(d.get("settings") or {}, ensure_ascii=False)
        titulo_api = str(d.get("displayName") or "")
        tudo_inhire = f"{titulo_api} {desc_txt} {settings_str}"

        if RE_HIBRIDO_PRESENCIAL_REAL.search(tudo_inhire):
            return LiveCheckResult(url, "HIBRIDO_PRESENCIAL", "InHire menciona híbrido/presencial na vaga ou formulário")

        # 5. Regime oficial (contractType + perguntas CLT no formulário)
        ct_raw = d.get("contractType") or []
        if isinstance(ct_raw, list):
            ct_list = [str(x).strip().lower() for x in ct_raw if x]
        else:
            ct_list = [str(ct_raw).strip().lower()] if ct_raw else []
        ct_joined = " ".join(ct_list)

        tem_pj_ct = bool(RE_PJ_REAL.search(ct_joined))
        tem_clt_ct = bool(RE_CLT_EFETIVO_REAL.search(ct_joined))
        tem_pj_txt = bool(RE_PJ_REAL.search(tudo_inhire))
        tem_clt_txt = bool(RE_CLT_EFETIVO_REAL.search(tudo_inhire))

        if (tem_clt_ct or tem_clt_txt) and not (tem_pj_ct or tem_pj_txt):
            return LiveCheckResult(url, "CLT_EFETIVO", f"InHire CLT (contractType={ct_raw})")

        # Se a vaga InHire não tem PJ/Cooperado/Freela/Temp nem no contractType nem na descrição
        # e o contractType está explicitamente preenchido só com efetivo/fulltime/clt -> bloqueia
        if ct_list and not tem_pj_ct and not tem_pj_txt:
            return LiveCheckResult(url, "CLT_EFETIVO", f"InHire sem PJ (contractType={ct_raw})")

        tipo_real = None
        if tem_pj_ct and tem_clt_ct:
            tipo_real = "CLT ou PJ"
        elif "cooperado" in ct_joined:
            tipo_real = "Cooperado"
        elif "pj" in ct_joined or "pessoa" in ct_joined or tem_pj_txt:
            tipo_real = "CLT ou PJ" if (tem_clt_ct or tem_clt_txt) else "PJ"
        elif "tempor" in ct_joined:
            tipo_real = "Temporário"
        elif "freela" in ct_joined:
            tipo_real = "Freelancer / Autônomo"

        return LiveCheckResult(
            url, "ATIVA", f"InHire validada (contractType={ct_raw}, wp={wp})",
            tipo_contrato_real=tipo_real,
            data_publicacao_real=pub[:10] if pub else None,
        )
    except Exception as e:
        return LiveCheckResult(url, "NAO_VERIFICADO", f"InHire API erro ({type(e).__name__})")


def verificar_url_ao_vivo(url: str, max_dias: int = MAX_DIAS_VAGA, timeout: int = 12) -> LiveCheckResult:
    """
    Executa validação profunda ao vivo de uma única URL de vaga.
    - InHire -> consulta API oficial api.inhire.app (lê contractType, workplaceType, location, perguntas!)
    - Gupy -> lê JSON oficial __NEXT_DATA__ (jobType, workplaceType, publishedAt, expiresAt)
    - 404/410/DNS quebrado/Erro 172-097/página encerrada -> QUEBRADA_OU_ENCERRADA
    - 401/403/429/5xx/Cloudflare/Timeout -> NAO_VERIFICADO (nunca falso positivo)
    """
    if not url or not str(url).startswith("http"):
        return LiveCheckResult(str(url), "QUEBRADA_OU_ENCERRADA", "URL inválida")

    u_low = url.lower()

    # InHire SPA (cobre /vagas/uuid e /subpagina/vagas/uuid)
    if ".inhire.app/" in u_low and "/vagas/" in u_low:
        res_ih = _inspecionar_inhire_api(url, max_dias=max_dias, timeout=timeout)
        if res_ih:
            return res_ih
    try:
        resp = requests.get(url, headers=HEADERS, timeout=timeout, allow_redirects=True)
        code = resp.status_code

        if code in (404, 410):
            return LiveCheckResult(url, "QUEBRADA_OU_ENCERRADA", f"Link quebrado (HTTP {code})")
        if code in (401, 403, 429) or code >= 500:
            return LiveCheckResult(url, "NAO_VERIFICADO", f"HTTP {code} temporário/anti-bot")
        if code != 200:
            return LiveCheckResult(url, "NAO_VERIFICADO", f"HTTP {code}")

        html = resp.text or ""
        html_low = html.lower()
        if "just a moment..." in html_low[:3000] or "cf-browser-verification" in html_low[:4000]:
            return LiveCheckResult(url, "NAO_VERIFICADO", "Cloudflare challenge")

        # Verifica se redirecionou de volta para home/listagem genérica (link expirado)
        final_path = requests.utils.urlparse(resp.url).path.rstrip("/")
        orig_path = requests.utils.urlparse(url).path.rstrip("/")
        if len(orig_path) > 15 and final_path in ("", "/vagas", "/jobs", "/buscar-vagas", "/vagas-emprego"):
            return LiveCheckResult(url, "QUEBRADA_OU_ENCERRADA", f"Redirecionou para listagem/home ({resp.url})")

        # Tratamento especializado para Gupy (lê JSON oficial __NEXT_DATA__)
        if "gupy.io" in u_low or "gupy.io" in resp.url.lower():
            res_gupy = _inspecionar_gupy_html(url, html, max_dias)
            if res_gupy:
                return res_gupy

        soup = BeautifulSoup(html, "html.parser")
        # Remove scripts/styles antes de ler o texto visível
        dp_ld, et_ld, jlt_ld = _extrair_jsonld_job(soup)
        for tag in soup(["script", "style", "noscript"]):
            tag.decompose()
        texto_visivel = soup.get_text(" ", strip=True)
        texto_curto = texto_visivel[:8000]

        # 1. Vaga encerrada / removida no texto visível
        m_enc = RE_SINAIS_ENCERRADA.search(texto_curto)
        if m_enc:
            return LiveCheckResult(url, "QUEBRADA_OU_ENCERRADA", f"Texto: '{m_enc.group(0)}'")

        # 2. Data via JSON-LD ou texto "Publicado em DD de Mês de AAAA" / "há X meses" (> max_dias)
        if dp_ld and not data_dentro_da_janela(dp_ld, max_dias):
            return LiveCheckResult(url, "ANTIGA", f"JSON-LD datePosted={dp_ld[:10]} (> {max_dias} dias)", data_publicacao_real=dp_ld[:10])

        m_pub_txt = re.search(
            r"publicad[oa]\s+em\s+(\d{1,2}\s+de\s+[a-zçáéíóúâêôãõ]+\s+de\s+\d{4}|\d{2}/\d{2}/\d{2,4})|"
            r"publicado\s*:?\s*(h[aá]\s+(?:mais\s+de\s+)?(?:\d+|um|uma)\s+(?:dia|dias|semana|semanas|m[eê]s|meses|ano|anos))",
            texto_curto[:4000],
            re.IGNORECASE,
        )
        data_txt_detectada = None
        if m_pub_txt:
            raw_d = m_pub_txt.group(1) or m_pub_txt.group(2)
            dt_d = parse_data_segura(raw_d)
            if dt_d:
                data_txt_detectada = dt_d.strftime("%Y-%m-%d")
                if not data_dentro_da_janela(data_txt_detectada, max_dias):
                    return LiveCheckResult(url, "ANTIGA", f"Publicado em {raw_d} (> {max_dias} dias)", data_publicacao_real=data_txt_detectada)

        # 2b. Idioma estrangeiro / espanhol / inglês predominante na página real
        from core.contract_classifier import RE_IDIOMA_PROIBIDO, vaga_em_ingles
        if RE_IDIOMA_PROIBIDO.search(texto_curto[:3500]):
            return LiveCheckResult(url, "IDIOMA", "Página real exige espanhol/idioma estrangeiro obrigatório")
        if vaga_em_ingles("", texto_curto[:2500]):
            return LiveCheckResult(url, "IDIOMA", "Página real escrita predominantemente em inglês")

        # 3. Modalidade Híbrida/Presencial no conteúdo real (ignora portais 100% freelancer)
        is_freela = any(f in u_low for f in ["99freelas.com.br", "workana.com"])
        if not is_freela:
            m_mod = RE_HIBRIDO_PRESENCIAL_REAL.search(texto_curto[:4000])
            if m_mod:
                return LiveCheckResult(url, "HIBRIDO_PRESENCIAL", f"Página real menciona '{m_mod.group(0)}'")

        # 4. CLT / Efetivo real na página (sem menção a PJ/Cooperado/Freela/Temporário)
        if not is_freela and "vagaspj.com.br" not in u_low:
            tem_pj = bool(RE_PJ_REAL.search(texto_curto))
            tem_clt = bool(RE_CLT_EFETIVO_REAL.search(texto_curto))
            if tem_clt and not tem_pj:
                return LiveCheckResult(url, "CLT_EFETIVO", "Página real indica CLT/Efetivo sem PJ")
            if et_ld and "full_time" not in et_ld.lower() and "clt" in et_ld.lower() and not tem_pj:
                return LiveCheckResult(url, "CLT_EFETIVO", f"JSON-LD employmentType='{et_ld}'")

        return LiveCheckResult(
            url, "ATIVA", "Link validado ao vivo",
            data_publicacao_real=(dp_ld[:10] if dp_ld else data_txt_detectada),
        )
    except requests.exceptions.ConnectionError as e:
        err_s = str(e).lower()
        if "nameresolutionerror" in err_s or "getaddrinfo failed" in err_s:
            return LiveCheckResult(url, "QUEBRADA_OU_ENCERRADA", "Domínio/DNS inexistente")
        return LiveCheckResult(url, "NAO_VERIFICADO", "Erro de conexão temporário")
    except Exception as e:
        return LiveCheckResult(url, "NAO_VERIFICADO", f"Timeout/rede ({type(e).__name__})")


def auditar_urls_em_lote(
    urls: List[str],
    max_dias: int = MAX_DIAS_VAGA,
    max_workers: int = 12,
) -> Dict[str, LiveCheckResult]:
    """Audita uma lista de URLs em paralelo com segurança."""
    resultados: Dict[str, LiveCheckResult] = {}
    if not urls:
        return resultados
    with ThreadPoolExecutor(max_workers=max_workers) as pool:
        fut_map = {pool.submit(verificar_url_ao_vivo, u, max_dias): u for u in urls}
        for fut in as_completed(fut_map):
            u = fut_map[fut]
            try:
                resultados[u] = fut.result()
            except Exception as e:
                resultados[u] = LiveCheckResult(u, "NAO_VERIFICADO", str(e))
    return resultados
