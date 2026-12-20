"""
Scraper beBee Brasil (`https://br.bebee.com/jobs`).
Agregador de alto volume — entra no pipeline com filtro rígido PJ/Não-CLT e anti-ruído.
"""

import logging
import re
from typing import List
from urllib.parse import quote
from bs4 import BeautifulSoup

from scrapers.base import BaseScraper, ScraperResult

logger = logging.getLogger(__name__)


class BeBeeScraper(BaseScraper):
    portal_name = "beBee"
    metodo_coleta = "HTML HTTP"
    url_base = "https://br.bebee.com/jobs"

    def coletar(self, queries: List[str], max_paginas: int = 2, janela_dias: int = 30) -> ScraperResult:
        vagas = []
        vistos = set()

        termos_bb = [
            "Analista de Suporte PJ",
            "Suporte TI PJ",
            "Analista de Sustentação PJ",
            "Analista de Infraestrutura PJ",
            "Desenvolvedor RPA PJ",
            "UiPath PJ",
            "Help Desk PJ",
            "Service Desk PJ",
        ]

        for termo in termos_bb:
            url = f"{self.url_base}?term={quote(termo)}"
            resp = self.request_safe(url)
            if not resp or resp.status_code != 200:
                continue

            soup = BeautifulSoup(resp.text, "html.parser")
            items = soup.select("li.nf-job-list-item, article")
            for it in items:
                try:
                    a = it.find("a", href=True)
                    if not a:
                        continue
                    href = a["href"].strip()
                    full_url = f"https://br.bebee.com{href}" if href.startswith("/") else href
                    if full_url in vistos:
                        continue
                    vistos.add(full_url)

                    texto = it.get_text(" | ", strip=True)
                    h = it.find(["h2", "h3"])
                    titulo = h.get_text(" ", strip=True) if h else a.get_text(" ", strip=True)
                    if not titulo or len(titulo) < 4:
                        continue

                    partes = [p.strip() for p in texto.split("|") if p.strip()]
                    empresa = partes[2] if len(partes) > 2 else "beBee"

                    vagas.append(self.formatar_vaga(
                        id_vaga=full_url,
                        titulo=titulo,
                        empresa=empresa[:60],
                        localizacao=partes[1] if len(partes) > 1 else "Brasil",
                        descricao=texto,
                    ))
                except Exception:
                    continue
            self.pausa_educada(0.25, 0.5)

        return ScraperResult(
            portal=self.portal_name,
            status="OK",
            vagas=vagas,
            observacao=f"HTML HTTP ({len(vagas)} brutas)",
        )
