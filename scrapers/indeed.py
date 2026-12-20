"""
Scraper Indeed Brasil (HTTP puro com detecção limpa de bloqueio anti-bot/Cloudflare).
"""

import logging
from typing import List
from urllib.parse import quote
from bs4 import BeautifulSoup

from scrapers.base import BaseScraper, ScraperResult

logger = logging.getLogger(__name__)


class IndeedScraper(BaseScraper):
    portal_name = "Indeed"
    metodo_coleta = "HTML HTTP"
    url_base = "https://br.indeed.com/jobs"

    def coletar(self, queries: List[str], max_paginas: int = 2, janela_dias: int = 30) -> ScraperResult:
        vagas = []
        vistos = set()

        for termo in queries[:5]:
            url = f"{self.url_base}?q={quote(termo + ' PJ remoto')}&l=Brasil&fromage={janela_dias}"
            resp = self.request_safe(url, retries=1)
            if not resp or resp.status_code in (403, 429) or "cloudflare" in (resp.text or "").lower() or "just a moment" in (resp.text or "").lower():
                return ScraperResult(
                    portal=self.portal_name,
                    status="Bloqueado",
                    vagas=vagas,
                    observacao=f"Bloqueio anti-bot/Cloudflare (HTTP {resp.status_code if resp else 'timeout'}) no Indeed BR",
                )
            if resp.status_code != 200:
                continue

            soup = BeautifulSoup(resp.text, "html.parser")
            for a in soup.select("a.jcs-JobTitle, a[data-jk]"):
                jk = a.get("data-jk") or ""
                href = a.get("href") or ""
                full_url = f"https://br.indeed.com/viewjob?jk={jk}" if jk else (
                    f"https://br.indeed.com{href}" if href.startswith("/") else href
                )
                if not full_url or full_url in vistos:
                    continue
                vistos.add(full_url)
                card = a.find_parent("div", class_="job_seen_beacon") or a.parent
                titulo = a.get_text(" ", strip=True)
                texto = card.get_text(" | ", strip=True) if card else titulo
                vagas.append(self.formatar_vaga(
                    id_vaga=full_url,
                    titulo=titulo,
                    empresa="Indeed BR",
                    localizacao="Remoto - Brasil",
                    descricao=texto,
                ))
            self.pausa_educada(0.4, 0.8)

        return ScraperResult(
            portal=self.portal_name,
            status="OK" if vagas else "Parcial",
            vagas=vagas,
            observacao=f"HTML HTTP ({len(vagas)} brutas)",
        )
