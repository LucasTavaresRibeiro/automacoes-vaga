"""
Scraper Guia de TI (`https://guiadeti.com.br/vagas-emprego/`).
Portal brasileiro focado em TI que exibe regime (PJ/CLT), modalidade, local e data.
"""

import logging
import re
from typing import List
from bs4 import BeautifulSoup

from scrapers.base import BaseScraper, ScraperResult

logger = logging.getLogger(__name__)


class GuiaDeTIScraper(BaseScraper):
    portal_name = "Guia de TI"
    metodo_coleta = "HTML Paginado"
    url_base = "https://guiadeti.com.br/vagas-emprego/"

    def coletar(self, queries: List[str], max_paginas: int = 5, janela_dias: int = 30) -> ScraperResult:
        vagas = []
        vistos = set()

        for page in range(1, max(max_paginas, 6) + 1):
            url = f"{self.url_base}?pagina={page}" if page > 1 else self.url_base
            resp = self.request_safe(url)
            if not resp or resp.status_code != 200:
                break

            soup = BeautifulSoup(resp.text, "html.parser")
            links = [
                a for a in soup.find_all("a", href=True)
                if "/vagas-emprego/" in a["href"] and len(a["href"].strip("/").split("/")) >= 2
            ]
            if not links:
                break

            novos = 0
            for a in links:
                try:
                    href = a["href"].strip()
                    full_url = href if href.startswith("http") else f"https://guiadeti.com.br{href}"
                    if full_url in vistos:
                        continue
                    vistos.add(full_url)
                    novos += 1

                    card = a.find_parent("article") or a.find_parent("div")
                    if card and len(card.get_text(" ", strip=True)) < 80 and card.parent:
                        card = card.parent
                    texto = card.get_text(" | ", strip=True) if card else a.get_text(" ", strip=True)

                    h = card.find(["h2", "h3", "h4"]) if card else None
                    titulo = h.get_text(" ", strip=True) if h else a.get_text(" ", strip=True)
                    if not titulo or len(titulo) < 4:
                        continue

                    m_data = re.search(r"Publicado em:\s*\|?\s*(\d{2}/\d{2}/\d{2,4})", texto, re.IGNORECASE)
                    data_pub = m_data.group(1) if m_data else ""
                    if data_pub and not self.dentro_da_janela(data_pub, janela_dias):
                        continue

                    m_loc = re.search(r"Local:\s*\|?\s*([^|]{2,60})", texto, re.IGNORECASE)
                    loc = m_loc.group(1).strip() if m_loc else "Brasil"

                    badge_mod = ""
                    if re.search(r"\bremot[oa]\b|home\s*office", texto, re.IGNORECASE):
                        badge_mod = "Remoto"
                    elif re.search(r"\bh[ií]brid[oa]\b", texto, re.IGNORECASE):
                        badge_mod = "Híbrido"
                    elif re.search(r"\bpresencial\b", texto, re.IGNORECASE):
                        badge_mod = "Presencial"

                    badge_contrato = ""
                    if re.search(r"\bpj\b|pessoa\s+jur[ií]dica", texto, re.IGNORECASE):
                        badge_contrato = "PJ"
                    elif re.search(r"\bclt\b|\befetivo\b", texto, re.IGNORECASE):
                        badge_contrato = "CLT"

                    vagas.append(self.formatar_vaga(
                        id_vaga=full_url,
                        titulo=titulo,
                        empresa="Guia de TI",
                        localizacao=loc,
                        descricao=texto,
                        badge_contrato=badge_contrato,
                        badge_modalidade=badge_mod,
                        data_publicacao=data_pub,
                    ))
                except Exception:
                    continue

            if novos == 0:
                break
            self.pausa_educada(0.25, 0.5)

        return ScraperResult(
            portal=self.portal_name,
            status="OK",
            vagas=vagas,
            observacao=f"HTML paginado /vagas-emprego/ ({len(vagas)} brutas)",
        )
