"""
Scraper de ATS Públicos (Greenhouse, Lever e Workable APIs oficiais).
Consulta diretamente os quadros públicos de grandes empresas tech/consultorias
que contratam no Brasil em modo remoto (sem depender de buscadores sujeitos a CAPTCHA).
"""

import logging
import re
from typing import List, Tuple
from bs4 import BeautifulSoup

from scrapers.base import BaseScraper, ScraperResult

logger = logging.getLogger(__name__)

# Quadros públicos validados (Greenhouse) com forte presença no Brasil / LATAM remoto
GREENHOUSE_BOARDS: List[Tuple[str, str]] = [
    ("quintoandar", "QuintoAndar"),
    ("vtex", "VTEX"),
    ("stone", "Stone"),
    ("turing", "Turing"),
    ("gitlab", "GitLab"),
    ("datadog", "Datadog"),
    ("cloudwalk", "CloudWalk"),
    ("brex", "Brex"),
    ("wellhub", "Wellhub"),
    ("creditas", "Creditas"),
    ("bitso", "Bitso"),
    ("loadsmart", "Loadsmart"),
    ("olist", "Olist"),
    ("pipefy", "Pipefy"),
]

# Quadros públicos (Lever)
LEVER_BOARDS: List[Tuple[str, str]] = [
    ("neon", "Neon"),
    ("kavak", "Kavak"),
    ("ebanx", "EBANX"),
    ("willbank", "Will Bank"),
]

RE_LOC_BRASIL = re.compile(
    r"\b(brasil|brazil|latam|latin\s*america|s[aã]o\s+paulo|rio\s+de\s+janeiro|belo\s+horizonte|curitiba|florian[oó]polis|remoto|remote\s*-\s*br)\b",
    re.IGNORECASE,
)


class ATSPublicosScraper(BaseScraper):
    portal_name = "ATS Públicos"
    metodo_coleta = "APIs Oficiais Greenhouse & Lever"

    def coletar(self, queries: List[str], max_paginas: int = 5, janela_dias: int = 30) -> ScraperResult:
        vagas = []
        vistos = set()
        boards_ok = 0

        # 1. Greenhouse Boards API
        for slug, nome_empresa in GREENHOUSE_BOARDS:
            url = f"https://boards-api.greenhouse.io/v1/boards/{slug}/jobs?content=true"
            resp = self.request_safe(url, retries=1, timeout=12)
            if not resp or resp.status_code != 200:
                continue
            try:
                jobs = resp.json().get("jobs") or []
            except Exception:
                continue
            if jobs:
                boards_ok += 1

            for job in jobs:
                try:
                    job_url = (job.get("absolute_url") or "").strip()
                    if not job_url or job_url in vistos:
                        continue

                    loc_name = (job.get("location") or {}).get("name") or ""
                    if not RE_LOC_BRASIL.search(loc_name):
                        continue

                    updated_at = job.get("updated_at") or ""
                    if updated_at and not self.dentro_da_janela(updated_at, janela_dias):
                        continue

                    vistos.add(job_url)
                    titulo = (job.get("title") or "").strip()
                    content_html = job.get("content") or ""
                    desc = BeautifulSoup(content_html, "html.parser").get_text(" ", strip=True)[:3000]

                    vagas.append(self.formatar_vaga(
                        id_vaga=job_url,
                        titulo=titulo,
                        empresa=f"{nome_empresa} (Greenhouse)",
                        localizacao=loc_name,
                        descricao=f"{titulo} | {loc_name} | {desc}",
                        data_publicacao=updated_at[:10],
                    ))
                except Exception:
                    continue

        # 2. Lever Postings API
        for slug, nome_empresa in LEVER_BOARDS:
            url = f"https://api.lever.co/v0/postings/{slug}?mode=json"
            resp = self.request_safe(url, retries=1, timeout=12)
            if not resp or resp.status_code != 200:
                continue
            try:
                jobs = resp.json()
                if not isinstance(jobs, list):
                    continue
            except Exception:
                continue
            if jobs:
                boards_ok += 1

            for job in jobs:
                try:
                    job_url = (job.get("hostedUrl") or "").strip()
                    if not job_url or job_url in vistos:
                        continue

                    cats = job.get("categories") or {}
                    loc_name = cats.get("location") or ""
                    workplace = job.get("workplaceType") or ""
                    if not RE_LOC_BRASIL.search(f"{loc_name} {job.get('country', '')}"):
                        continue

                    vistos.add(job_url)
                    titulo = (job.get("text") or "").strip()
                    desc = (job.get("descriptionPlain") or "")[:3000]
                    commitment = cats.get("commitment") or ""

                    vagas.append(self.formatar_vaga(
                        id_vaga=job_url,
                        titulo=titulo,
                        empresa=f"{nome_empresa} (Lever)",
                        localizacao=f"{loc_name} ({workplace})".strip(),
                        descricao=f"{titulo} | {commitment} | {loc_name} | {desc}",
                        badge_contrato=commitment,
                        badge_modalidade="Remoto" if "remote" in f"{workplace} {loc_name}".lower() else workplace,
                    ))
                except Exception:
                    continue

        return ScraperResult(
            portal=self.portal_name,
            status="OK" if boards_ok > 0 else "Parcial",
            vagas=vagas,
            observacao=f"Greenhouse/Lever ({boards_ok} quadros ativos, {len(vagas)} brutas BR)",
        )
