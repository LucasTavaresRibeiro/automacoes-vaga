"""
Scraper Catho Brasil 100% HTTP (listagens públicas de vagas remotas/PJ).
"""

import logging
import re
from typing import List
from bs4 import BeautifulSoup

from core.deduplicator import remover_acentos
from scrapers.base import BaseScraper, ScraperResult

logger = logging.getLogger(__name__)


class CathoScraper(BaseScraper):
    portal_name = "Catho"
    metodo_coleta = "HTML HTTP Paginado"
    url_base = "https://www.catho.com.br/vagas"

    def _slug(self, termo: str) -> str:
        t = remover_acentos(termo).lower()
        t = re.sub(r"[^a-z0-9]+", "-", t).strip("-")
        return t

    def coletar(self, queries: List[str], max_paginas: int = 3, janela_dias: int = 30) -> ScraperResult:
        vagas = []
        vistos = set()
        bloqueado = False

        termos_catho = [
            "analista-de-suporte-pj", "suporte-tecnico-pj", "analista-de-sustentacao-pj",
            "analista-de-infraestrutura-pj", "desenvolvedor-rpa-pj", "uipath-pj",
            "help-desk-pj", "service-desk-pj", "analista-de-ti-pj",
            "analista-de-suporte-temporario", "analista-de-sistemas-pj"
        ]

        for slug in termos_catho:
            for page in range(1, min(max_paginas, 2) + 1):
                url = f"{self.url_base}/{slug}/?trabalho_remoto=1&page={page}"
                resp = self.request_safe(url)
                if not resp:
                    break
                if resp.status_code == 403:
                    bloqueado = True
                    break
                if resp.status_code != 200:
                    break

                soup = BeautifulSoup(resp.text, "html.parser")
                articles = soup.select("article")
                if not articles:
                    break

                novos = 0
                for art in articles:
                    try:
                        link_el = art.find("a", href=re.compile(r"/vagas/.+/\d+"))
                        if not link_el:
                            continue
                        href = link_el["href"].strip()
                        full_url = f"https://www.catho.com.br{href}" if href.startswith("/") else href
                        if full_url in vistos:
                            continue
                        vistos.add(full_url)
                        novos += 1

                        h2 = art.find(["h2", "h3"])
                        titulo = h2.get_text(" ", strip=True) if h2 else link_el.get_text(" ", strip=True)
                        if not titulo:
                            continue

                        texto = art.get_text(" | ", strip=True)
                        linhas = [l.strip() for l in texto.split("|") if l.strip()]
                        empresa = "Catho"
                        for idx, l in enumerate(linhas):
                            if l.lower() == titulo.lower() and idx + 1 < len(linhas):
                                cand = linhas[idx + 1]
                                if not any(x in cand.lower() for x in ["vaga", "r$", "enviando", "quero"]):
                                    empresa = cand[:60]
                                break

                        badge_mod = "Remoto"
                        if re.search(r"\bpresencial\b", texto, re.IGNORECASE):
                            badge_mod = "Presencial"
                        elif re.search(r"\bh[ií]brid[oa]\b", texto, re.IGNORECASE):
                            badge_mod = "Híbrido"

                        badge_contrato = ""
                        if re.search(r"\bpj\b|pessoa\s+jur[ií]dica", texto, re.IGNORECASE):
                            badge_contrato = "PJ"
                        elif re.search(r"\btempor[aá]ri[oa]\b", texto, re.IGNORECASE):
                            badge_contrato = "Temporário"
                        elif re.search(r"\bfreelancer\b|\baut[oô]nom[oa]\b", texto, re.IGNORECASE):
                            badge_contrato = "Freelancer"
                        elif re.search(r"\bclt\b|\befetivo\b", texto, re.IGNORECASE):
                            badge_contrato = "CLT"

                        vagas.append(self.formatar_vaga(
                            id_vaga=full_url,
                            titulo=titulo,
                            empresa=empresa,
                            localizacao=badge_mod,
                            descricao=texto,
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
            return ScraperResult(portal=self.portal_name, status="Bloqueado", vagas=[], observacao="HTTP 403 Catho")
        return ScraperResult(
            portal=self.portal_name,
            status="OK",
            vagas=vagas,
            observacao=f"HTML HTTP remoto paginado ({len(vagas)} brutas)",
        )
