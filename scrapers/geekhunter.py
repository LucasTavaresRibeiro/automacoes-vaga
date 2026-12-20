"""
Scraper GeekHunter (`https://www.geekhunter.com/pt/vagas`).
Varre páginas públicas de vagas tech com badge de modalidade e modelo de contratação (PJ/CLT).
"""

import logging
import re
from typing import List
from bs4 import BeautifulSoup

from scrapers.base import BaseScraper, ScraperResult

logger = logging.getLogger(__name__)


class GeekHunterScraper(BaseScraper):
    portal_name = "GeekHunter"
    metodo_coleta = "HTML + JSON-LD Paginado"
    url_base = "https://www.geekhunter.com/pt/vagas"

    def coletar(self, queries: List[str], max_paginas: int = 8, janela_dias: int = 30) -> ScraperResult:
        vagas = []
        vistos = set()

        # Varre até max_paginas (25 vagas por página = até 200 vagas recentes!)
        for page in range(1, max(max_paginas, 8) + 1):
            url = f"{self.url_base}?page={page}"
            resp = self.request_safe(url)
            if not resp or resp.status_code != 200:
                break

            soup = BeautifulSoup(resp.text, "html.parser")
            links = soup.find_all("a", href=re.compile(r"/pt/[^/]+/jobs/"))
            if not links:
                break

            novos = 0
            for a in links:
                try:
                    href = a.get("href", "").strip()
                    full_url = href if href.startswith("http") else f"https://www.geekhunter.com{href}"
                    if full_url in vistos:
                        continue
                    vistos.add(full_url)
                    novos += 1

                    # Sobe até o card completo
                    card = a.find_parent("article") or a.find_parent("div")
                    if card and len(card.get_text(" ", strip=True)) < 120 and card.parent:
                        card = card.parent

                    texto_card = card.get_text(" | ", strip=True) if card else a.get_text(" ", strip=True)
                    h3 = card.find(["h3", "h2"]) if card else None
                    titulo = h3.get_text(" ", strip=True) if h3 else a.get_text(" ", strip=True)
                    if not titulo:
                        continue

                    # Extrai empresa do slug da URL (/pt/{empresa}/jobs/...)
                    m_emp = re.search(r"/pt/([^/]+)/jobs/", full_url)
                    emp_slug = m_emp.group(1) if m_emp else "GeekHunter"
                    empresa = "Confidencial (GeekHunter)" if "confidential" in emp_slug else emp_slug.replace("-", " ").title()

                    badge_mod = ""
                    if re.search(r"\bremoto\b", texto_card, re.IGNORECASE):
                        badge_mod = "Remoto"
                    elif re.search(r"\bh[ií]brido\b", texto_card, re.IGNORECASE):
                        badge_mod = "Híbrido"
                    elif re.search(r"\bpresencial\b", texto_card, re.IGNORECASE):
                        badge_mod = "Presencial"

                    badge_contrato = ""
                    if re.search(r"modelo de contrata[cç][aã]o\s*:?\s*pj|\bpj\b", texto_card, re.IGNORECASE):
                        badge_contrato = "PJ"
                    elif re.search(r"modelo de contrata[cç][aã]o\s*:?\s*clt", texto_card, re.IGNORECASE):
                        badge_contrato = "CLT"

                    vagas.append(self.formatar_vaga(
                        id_vaga=full_url,
                        titulo=titulo,
                        empresa=empresa,
                        localizacao=badge_mod or "Brasil",
                        descricao=texto_card,
                        badge_contrato=badge_contrato,
                        badge_modalidade=badge_mod,
                    ))
                except Exception:
                    continue

            if novos == 0:
                break
            self.pausa_educada(0.25, 0.55)

        return ScraperResult(
            portal=self.portal_name,
            status="OK",
            vagas=vagas,
            observacao=f"HTML paginado ({len(vagas)} brutas)",
        )
