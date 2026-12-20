"""
Scraper 99Freelas (`https://www.99freelas.com.br/projects`).
Coleta projetos freelancer brasileiros de TI, Automação, RPA, Python, Suporte e Infraestrutura.
"""

import logging
from typing import List
from urllib.parse import quote
from bs4 import BeautifulSoup

from config.keywords import QUERIES_FREELANCER
from scrapers.base import BaseScraper, ScraperResult

logger = logging.getLogger(__name__)


class Freelas99Scraper(BaseScraper):
    portal_name = "99Freelas"
    metodo_coleta = "HTML HTTP Paginado"
    url_base = "https://www.99freelas.com.br/projects"

    def coletar(self, queries: List[str], max_paginas: int = 4, janela_dias: int = 30) -> ScraperResult:
        vagas = []
        vistos = set()

        # 1. Varre a categoria principal Web, Mobile & Software (onde ficam automação, RPA, TI, infra)
        for page in range(1, min(max_paginas, 4) + 1):
            url = f"{self.url_base}?categoria=web-mobile-e-software&page={page}"
            resp = self.request_safe(url)
            if not resp or resp.status_code != 200:
                break
            novos = self._parse_items(resp.text, vistos, vagas)
            if novos == 0:
                break
            self.pausa_educada(0.25, 0.55)

        # 2. Buscas diretas por palavras-chave na categoria TI
        for termo in QUERIES_FREELANCER:
            url = f"{self.url_base}?q={quote(termo)}&categoria=web-mobile-e-software"
            resp = self.request_safe(url)
            if not resp or resp.status_code != 200:
                continue
            self._parse_items(resp.text, vistos, vagas)
            self.pausa_educada(0.2, 0.45)

        return ScraperResult(
            portal=self.portal_name,
            status="OK",
            vagas=vagas,
            observacao=f"HTML projetos TI/Automação ({len(vagas)} brutas)",
        )

    def _parse_items(self, html: str, vistos: set, vagas: list) -> int:
        soup = BeautifulSoup(html, "html.parser")
        items = soup.select("li.result-item")
        novos = 0
        for item in items:
            try:
                link_el = item.select_one("h1 a, h2 a, a[href*='/project/']")
                if not link_el:
                    continue
                href = link_el.get("href", "").split("?")[0].strip()
                if not href:
                    continue
                full_url = f"https://www.99freelas.com.br{href}" if href.startswith("/") else href
                if full_url in vistos:
                    continue
                vistos.add(full_url)
                novos += 1

                titulo = link_el.get_text(" ", strip=True)
                desc_el = item.select_one(".description, .item-text")
                desc = desc_el.get_text(" ", strip=True) if desc_el else item.get_text(" | ", strip=True)
                skills = [s.get_text(strip=True) for s in item.select(".habilidades a, .skill")]

                vagas.append(self.formatar_vaga(
                    id_vaga=full_url,
                    titulo=titulo,
                    empresa="Projeto 99Freelas",
                    localizacao="Remoto - Brasil",
                    descricao=f"{titulo} | Freelancer | Skills: {', '.join(skills)} | {desc}",
                    badge_contrato="Freelancer",
                    badge_modalidade="Remoto",
                ))
            except Exception:
                continue
        return novos
