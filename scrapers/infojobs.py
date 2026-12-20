"""
Scraper InfoJobs Brasil 100% HTTP (sem Playwright).
Usa a listagem pública de vagas em Home Office com paginação.
"""

import logging
import re
from typing import List
from urllib.parse import quote
from bs4 import BeautifulSoup

from scrapers.base import BaseScraper, ScraperResult

logger = logging.getLogger(__name__)


class InfoJobsScraper(BaseScraper):
    portal_name = "InfoJobs"
    metodo_coleta = "HTML HTTP Paginado (sem Playwright)"
    url_base = "https://www.infojobs.com.br/empregos-em-home-office.aspx"

    def coletar(self, queries: List[str], max_paginas: int = 3, janela_dias: int = 30) -> ScraperResult:
        vagas = []
        vistos = set()
        bloqueado = False

        termos_ij = [
            "Analista de Suporte PJ", "Suporte TI PJ", "Analista de Sustentação",
            "Analista de Infraestrutura PJ", "RPA", "UiPath", "Help Desk PJ",
            "Service Desk", "Analista de Sistemas PJ", "SysAdmin", "NOC"
        ]

        for termo in termos_ij:
            for page in range(1, min(max_paginas, 3) + 1):
                url = f"{self.url_base}?palabra={quote(termo)}&page={page}"
                resp = self.request_safe(url)
                if not resp:
                    break
                if resp.status_code == 403:
                    bloqueado = True
                    break
                if resp.status_code != 200:
                    break

                soup = BeautifulSoup(resp.text, "html.parser")
                links = [
                    a for a in soup.find_all("a", href=True)
                    if "/vaga-de-" in a["href"] and "anunciar" not in a["href"]
                ]
                if not links:
                    break

                novos = 0
                for a in links:
                    try:
                        href = a["href"].strip()
                        full_url = f"https://www.infojobs.com.br{href}" if href.startswith("/") else href
                        if full_url in vistos:
                            continue
                        vistos.add(full_url)
                        novos += 1

                        titulo = a.get_text(" ", strip=True)
                        if not titulo or len(titulo) < 4:
                            continue

                        card = a.find_parent("div", class_=re.compile("rowCard|card", re.I)) or a.parent.parent
                        texto_card = card.get_text(" | ", strip=True) if card else titulo

                        # Extrai empresa
                        emp_el = card.select_one("a[href*='/vagas'], .text-body a, .h4") if card else None
                        empresa = emp_el.get_text(" ", strip=True) if emp_el else "InfoJobs"
                        if empresa.lower() == titulo.lower() or len(empresa) < 2:
                            empresa = "InfoJobs"

                        badge_mod = ""
                        if re.search(r"\bpresencial\b", texto_card, re.IGNORECASE):
                            badge_mod = "Presencial"
                        elif re.search(r"\bh[ií]brid[oa]\b", texto_card, re.IGNORECASE):
                            badge_mod = "Híbrido"
                        elif re.search(r"home\s*office|remot[oa]", texto_card, re.IGNORECASE):
                            badge_mod = "Remoto"

                        badge_contrato = ""
                        if re.search(r"\bpj\b|pessoa\s+jur[ií]dica", texto_card, re.IGNORECASE):
                            badge_contrato = "PJ"
                        elif re.search(r"\btempor[aá]ri[oa]\b", texto_card, re.IGNORECASE):
                            badge_contrato = "Temporário"
                        elif re.search(r"\befetivo\b|\bclt\b", texto_card, re.IGNORECASE):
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
                self.pausa_educada(0.3, 0.7)

            if bloqueado:
                break

        if not vagas and bloqueado:
            return ScraperResult(portal=self.portal_name, status="Bloqueado", vagas=[], observacao="HTTP 403 InfoJobs")
        return ScraperResult(
            portal=self.portal_name,
            status="OK",
            vagas=vagas,
            observacao=f"HTML HTTP paginado ({len(vagas)} brutas)",
        )
