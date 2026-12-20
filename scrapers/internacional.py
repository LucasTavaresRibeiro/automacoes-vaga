"""
Módulo OPCIONAL de vagas Remotas Internacionais / Freela Global (em inglês).
DESLIGADO POR PADRÃO (`incluir_vagas_ingles=False` em config/keywords.py e app.py)
para não poluir a fila brasileira PT-BR.

Fontes públicas limpas (APIs JSON e RSS oficiais):
- Remote OK (`https://remoteok.com/api`)
- Remotive (`https://remotive.com/api/remote-jobs`)
- Himalayas (`https://himalayas.app/jobs/api`)
- We Work Remotely (`https://weworkremotely.com/remote-jobs.rss`)
"""

import logging
import re
import xml.etree.ElementTree as ET
from typing import List
from bs4 import BeautifulSoup

from scrapers.base import BaseScraper, ScraperResult

logger = logging.getLogger(__name__)

RE_GLOBAL_ACEITO = re.compile(
    r"\b(anywhere|worldwide|global|latam|latin\s*america|brazil|brasil|americas|remote)\b",
    re.IGNORECASE,
)


class InternacionalScraper(BaseScraper):
    portal_name = "Internacional (EN)"
    metodo_coleta = "APIs JSON & RSS (RemoteOK, Remotive, Himalayas, WWR)"

    def coletar(self, queries: List[str], max_paginas: int = 3, janela_dias: int = 30) -> ScraperResult:
        vagas = []
        vistos = set()
        fontes_ok = []

        # 1. Remote OK JSON API
        r = self.request_safe("https://remoteok.com/api", retries=1, timeout=15)
        if r and r.status_code == 200:
            try:
                items = r.json()
                if isinstance(items, list):
                    fontes_ok.append("RemoteOK")
                    for item in items[1:120]:
                        if not isinstance(item, dict):
                            continue
                        url = (item.get("url") or item.get("apply_url") or "").strip()
                        if not url or url in vistos:
                            continue
                        pub = item.get("date") or ""
                        if pub and not self.dentro_da_janela(pub, janela_dias):
                            continue
                        loc = item.get("location") or "Worldwide"
                        if loc and not RE_GLOBAL_ACEITO.search(loc):
                            continue
                        vistos.add(url)
                        titulo = (item.get("position") or "").strip()
                        empresa = (item.get("company") or "RemoteOK").strip()
                        tags = ", ".join(item.get("tags") or [])
                        desc = BeautifulSoup(item.get("description") or "", "html.parser").get_text(" ", strip=True)[:2000]
                        vagas.append(self.formatar_vaga(
                            id_vaga=url,
                            titulo=titulo,
                            empresa=f"{empresa} (RemoteOK)",
                            localizacao=f"Remoto Global ({loc})",
                            descricao=f"{titulo} | Contractor/PJ Global | Tags: {tags} | {desc}",
                            badge_contrato="Contractor",
                            badge_modalidade="Remoto",
                            data_publicacao=pub[:10],
                        ))
            except Exception as e:
                logger.warning("[Internacional/RemoteOK] Erro: %s", e)

        # 2. Remotive JSON API
        r = self.request_safe("https://remotive.com/api/remote-jobs?limit=80", retries=1, timeout=15)
        if r and r.status_code == 200:
            try:
                jobs = r.json().get("jobs") or []
                fontes_ok.append("Remotive")
                for job in jobs:
                    url = (job.get("url") or "").strip()
                    if not url or url in vistos:
                        continue
                    pub = job.get("publication_date") or ""
                    if pub and not self.dentro_da_janela(pub, janela_dias):
                        continue
                    loc = job.get("candidate_required_location") or "Worldwide"
                    if not RE_GLOBAL_ACEITO.search(loc):
                        continue
                    vistos.add(url)
                    titulo = (job.get("title") or "").strip()
                    empresa = (job.get("company_name") or "Remotive").strip()
                    desc = BeautifulSoup(job.get("description") or "", "html.parser").get_text(" ", strip=True)[:2000]
                    vagas.append(self.formatar_vaga(
                        id_vaga=url,
                        titulo=titulo,
                        empresa=f"{empresa} (Remotive)",
                        localizacao=f"Remoto Global ({loc})",
                        descricao=f"{titulo} | Contractor/PJ Global | {job.get('category', '')} | {desc}",
                        badge_contrato="Contractor",
                        badge_modalidade="Remoto",
                        data_publicacao=pub[:10],
                    ))
            except Exception as e:
                logger.warning("[Internacional/Remotive] Erro: %s", e)

        # 3. Himalayas JSON API
        r = self.request_safe("https://himalayas.app/jobs/api?limit=50", retries=1, timeout=15)
        if r and r.status_code == 200:
            try:
                jobs = r.json().get("jobs") or []
                fontes_ok.append("Himalayas")
                for job in jobs:
                    url = (job.get("applicationLink") or job.get("guid") or "").strip()
                    if not url or url in vistos:
                        continue
                    locs = job.get("locationRestrictions") or []
                    loc_str = ", ".join(locs) if locs else "Worldwide"
                    if locs and not RE_GLOBAL_ACEITO.search(loc_str):
                        continue
                    vistos.add(url)
                    titulo = (job.get("title") or "").strip()
                    empresa = (job.get("companyName") or "Himalayas").strip()
                    desc = BeautifulSoup(job.get("description") or "", "html.parser").get_text(" ", strip=True)[:2000]
                    vagas.append(self.formatar_vaga(
                        id_vaga=url,
                        titulo=titulo,
                        empresa=f"{empresa} (Himalayas)",
                        localizacao=f"Remoto Global ({loc_str})",
                        descricao=f"{titulo} | Contractor/PJ Global | {desc}",
                        badge_contrato="Contractor",
                        badge_modalidade="Remoto",
                    ))
            except Exception as e:
                logger.warning("[Internacional/Himalayas] Erro: %s", e)

        # 4. We Work Remotely RSS
        r = self.request_safe("https://weworkremotely.com/remote-jobs.rss", retries=1, timeout=15)
        if r and r.status_code == 200:
            try:
                root = ET.fromstring(r.content)
                fontes_ok.append("WWR")
                for item in root.findall(".//item")[:80]:
                    link = (item.findtext("link") or "").strip()
                    if not link or link in vistos:
                        continue
                    vistos.add(link)
                    titulo = (item.findtext("title") or "").strip()
                    desc_raw = item.findtext("description") or ""
                    desc = BeautifulSoup(desc_raw, "html.parser").get_text(" ", strip=True)[:2000]
                    vagas.append(self.formatar_vaga(
                        id_vaga=link,
                        titulo=titulo,
                        empresa="We Work Remotely",
                        localizacao="Remoto Global",
                        descricao=f"{titulo} | Contractor/PJ Global | {desc}",
                        badge_contrato="Contractor",
                        badge_modalidade="Remoto",
                    ))
            except Exception as e:
                logger.warning("[Internacional/WWR] Erro: %s", e)

        return ScraperResult(
            portal=self.portal_name,
            status="OK" if fontes_ok else "Erro",
            vagas=vagas,
            observacao=f"Fontes globais: {', '.join(fontes_ok)} ({len(vagas)} brutas)",
        )
