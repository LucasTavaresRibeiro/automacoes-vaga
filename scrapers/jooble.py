"""
Scraper Jooble Brasil (HTTP puro com detecção limpa de Cloudflare 403).
"""

import logging
from typing import List
from urllib.parse import quote
from bs4 import BeautifulSoup

from scrapers.base import BaseScraper, ScraperResult

logger = logging.getLogger(__name__)


class JoobleScraper(BaseScraper):
    portal_name = "Jooble"
    metodo_coleta = "HTML HTTP"
    url_base = "https://br.jooble.org/SearchResult"

    def coletar(self, queries: List[str], max_paginas: int = 2, janela_dias: int = 30) -> ScraperResult:
        vagas = []
        vistos = set()

        for termo in queries[:4]:
            url = f"{self.url_base}?ukw={quote(termo + ' PJ remoto')}"
            resp = self.request_safe(url, retries=1)
            if not resp or resp.status_code in (403, 429) or "just a moment" in (resp.text or "").lower():
                return ScraperResult(
                    portal=self.portal_name,
                    status="Bloqueado",
                    vagas=vagas,
                    observacao=f"Bloqueio Cloudflare (HTTP {resp.status_code if resp else 'timeout'}) no Jooble BR",
                )
            if resp.status_code != 200:
                continue

            soup = BeautifulSoup(resp.text, "html.parser")
            for art in soup.select("article"):
                a = art.find("a", href=True)
                if not a:
                    continue
                full_url = a["href"]
                if full_url in vistos:
                    continue
                vistos.add(full_url)
                vagas.append(self.formatar_vaga(
                    id_vaga=full_url,
                    titulo=a.get_text(" ", strip=True),
                    empresa="Jooble BR",
                    localizacao="Remoto - Brasil",
                    descricao=art.get_text(" | ", strip=True),
                ))
            self.pausa_educada(0.3, 0.6)

        return ScraperResult(
            portal=self.portal_name,
            status="OK" if vagas else "Parcial",
            vagas=vagas,
            observacao=f"HTML HTTP ({len(vagas)} brutas)",
        )
