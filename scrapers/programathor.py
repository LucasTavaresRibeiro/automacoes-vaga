"""
Scraper ProgramaThor (`https://programathor.com.br/jobs`).
Forte em vagas Tech com badge explícito de PJ e Remoto.
"""

import logging
import re
from typing import List
from urllib.parse import quote
from bs4 import BeautifulSoup

from scrapers.base import BaseScraper, ScraperResult

logger = logging.getLogger(__name__)


class ProgramaThorScraper(BaseScraper):
    portal_name = "ProgramaThor"
    metodo_coleta = "HTML Paginado"
    url_base = "https://programathor.com.br"

    def _parse_cards(self, html: str, vistos: set) -> list:
        soup = BeautifulSoup(html, "html.parser")
        cells = soup.select("div.cell-list")
        vagas = []

        for cell in cells:
            try:
                link_el = cell.find("a", href=True)
                titulo_el = cell.find("h3")
                if not link_el or not titulo_el:
                    continue

                href = link_el["href"].strip()
                if "/jobs/" not in href:
                    continue
                url_completa = f"{self.url_base}{href}" if href.startswith("/") else href
                if url_completa in vistos:
                    continue
                vistos.add(url_completa)

                titulo_raw = titulo_el.get_text(" ", strip=True)
                titulo = re.sub(r"\b(NOVO|VENCIDA|REMOTO|HÍBRIDO|PRESENCIAL)\b", "", titulo_raw, flags=re.IGNORECASE)
                titulo = re.sub(r"\s+", " ", titulo).strip()

                texto_card = cell.get_text(" | ", strip=True)
                if "vencida" in texto_card.lower():
                    continue

                # Extrai empresa e tags
                empresa_el = cell.select_one("i.fa-building")
                empresa = "ProgramaThor"
                if empresa_el and empresa_el.parent:
                    empresa = empresa_el.parent.get_text(" ", strip=True)

                tags = [t.get_text(strip=True) for t in cell.select("span.cell-tag, span.tag-list")]
                badge_contrato = "PJ" if re.search(r"\bpj\b", texto_card, re.IGNORECASE) else (
                    "CLT" if re.search(r"\bclt\b", texto_card, re.IGNORECASE) else ""
                )
                badge_mod = "Remoto" if re.search(r"\bremoto\b", texto_card, re.IGNORECASE) else (
                    "Híbrido" if re.search(r"\bh[ií]brido\b", texto_card, re.IGNORECASE) else ""
                )

                vagas.append(self.formatar_vaga(
                    id_vaga=url_completa,
                    titulo=titulo,
                    empresa=empresa,
                    localizacao=badge_mod or "Brasil",
                    descricao=f"{texto_card} | Skills: {', '.join(tags)}",
                    badge_contrato=badge_contrato,
                    badge_modalidade=badge_mod,
                ))
            except Exception:
                continue
        return vagas

    def coletar(self, queries: List[str], max_paginas: int = 5, janela_dias: int = 30) -> ScraperResult:
        vagas = []
        vistos = set()

        # 1. Varre páginas principais de Remoto + PJ
        for page in range(1, max_paginas + 1):
            url = f"{self.url_base}/jobs-city/remoto?contract_type=PJ&page={page}"
            resp = self.request_safe(url)
            if not resp or resp.status_code != 200:
                break
            novas = self._parse_cards(resp.text, vistos)
            if not novas:
                break
            vagas.extend(novas)
            self.pausa_educada(0.25, 0.55)

        # 2. Buscas por termos estratégicos
        for termo in [
            "RPA", "UiPath", "Power Automate", "Automação Python",
            "Sustentação", "SRE", "Suporte", "Service Desk", "Help Desk", "NOC",
        ]:
            url = f"{self.url_base}/jobs?search={quote(termo)}&contract_type=PJ"
            resp = self.request_safe(url)
            if not resp or resp.status_code != 200:
                continue
            vagas.extend(self._parse_cards(resp.text, vistos))
            self.pausa_educada(0.2, 0.5)

        return ScraperResult(
            portal=self.portal_name,
            status="OK",
            vagas=vagas,
            observacao=f"HTML remoto/PJ paginado ({len(vagas)} brutas)",
        )
