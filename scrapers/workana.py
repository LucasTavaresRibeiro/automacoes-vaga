"""
Scraper Workana via API JSON XHR oficial (`https://www.workana.com/jobs`).
Retorna projetos freelancer em Português de TI, Automação, RPA, Infra e Suporte.
"""

import logging
from typing import List
from urllib.parse import quote
from bs4 import BeautifulSoup

from config.keywords import QUERIES_FREELANCER
from scrapers.base import BaseScraper, ScraperResult

logger = logging.getLogger(__name__)


class WorkanaScraper(BaseScraper):
    portal_name = "Workana"
    metodo_coleta = "API JSON XHR Oficial"
    url_base = "https://www.workana.com/jobs"

    def coletar(self, queries: List[str], max_paginas: int = 3, janela_dias: int = 30) -> ScraperResult:
        vagas = []
        vistos = set()
        xhr_headers = {
            "X-Requested-With": "XMLHttpRequest",
            "Accept": "application/json",
            "Referer": "https://www.workana.com/jobs?language=pt&category=it-programming",
        }

        buscas = [""] + QUERIES_FREELANCER
        for termo in buscas:
            for page in range(1, (3 if termo == "" else 2)):
                q_part = f"&query={quote(termo)}" if termo else ""
                url = f"{self.url_base}?language=pt&category=it-programming&country=BR{q_part}&page={page}"
                resp = self.request_safe(url, headers=xhr_headers)
                if not resp or resp.status_code != 200:
                    break
                try:
                    data = resp.json()
                except Exception:
                    break
                items = (data.get("results") or {}).get("results") or []
                if not items:
                    break

                for item in items:
                    try:
                        slug = item.get("slug") or ""
                        if not slug or slug in vistos:
                            continue
                        vistos.add(slug)

                        title_html = item.get("title") or ""
                        titulo = BeautifulSoup(title_html, "html.parser").get_text(" ", strip=True)
                        if not titulo:
                            continue

                        desc_html = item.get("description") or ""
                        desc = BeautifulSoup(desc_html, "html.parser").get_text(" ", strip=True)
                        budget = item.get("budget") or ""
                        posted = item.get("postedDate") or ""
                        pub_raw = item.get("publishedDate") or posted
                        from core.live_validator import parse_data_segura
                        dt_pub = parse_data_segura(pub_raw) or parse_data_segura(posted)
                        data_pub_iso = dt_pub.strftime("%Y-%m-%d") if dt_pub else ""
                        if data_pub_iso and not self.dentro_da_janela(data_pub_iso, janela_dias):
                            continue

                        skills = [s.get("anchorText", "") for s in (item.get("skills") or []) if isinstance(s, dict)]
                        author = item.get("authorName") or "Cliente Workana"
                        link = f"https://www.workana.com/job/{slug}"

                        vagas.append(self.formatar_vaga(
                            id_vaga=link,
                            titulo=titulo,
                            empresa=f"Workana ({author})" if author != "Cliente Workana" else "Projeto Workana",
                            localizacao="Remoto - Brasil",
                            descricao=f"{titulo} | Freelancer | Orçamento: {budget} | {posted} | Skills: {', '.join(skills)} | {desc}",
                            badge_contrato="Freelancer",
                            badge_modalidade="Remoto",
                            data_publicacao=data_pub_iso,
                        ))
                    except Exception:
                        continue
                self.pausa_educada(0.25, 0.55)

        return ScraperResult(
            portal=self.portal_name,
            status="OK",
            vagas=vagas,
            observacao=f"API JSON XHR projetos BR ({len(vagas)} brutas)",
        )
