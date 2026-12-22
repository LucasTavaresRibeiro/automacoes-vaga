"""
Scraper LinkedIn Brasil via Guest API (geoId=106057199 = Brasil, f_WT=2 = Remoto).
- Pré-filtra títulos relevantes antes de buscar descrição individual (evita 429 e acelera 5x).
- Respeita orçamento de tempo por execução para manter o Streamlit Cloud responsivo.
"""

import logging
import re
import time
from typing import List
from urllib.parse import quote
from bs4 import BeautifulSoup

from core.contract_classifier import RE_TERMOS_AREA, RE_TITULO_RUIDO
from scrapers.base import BaseScraper, ScraperResult

logger = logging.getLogger(__name__)


class LinkedInScraper(BaseScraper):
    portal_name = "LinkedIn"
    metodo_coleta = "Guest API HTTP (Brasil geoId=106057199)"

    def _obter_descricao_real(self, link: str) -> str:
        match_id = re.search(r"-(\d+)$", link) or re.search(r"/view/(\d+)", link)
        if not match_id:
            return ""
        job_id = match_id.group(1)
        url_det = f"https://www.linkedin.com/jobs-guest/jobs/api/jobPosting/{job_id}"
        resp = self.request_safe(url_det, retries=0, timeout=8)
        if not resp or resp.status_code != 200:
            return ""
        soup = BeautifulSoup(resp.text, "html.parser")
        box = soup.select_one(".show-more-less-html__markup, .description__text")
        return box.get_text(" ", strip=True) if box else soup.get_text(" ", strip=True)[:2200]

    def coletar(self, queries: List[str], max_paginas: int = 2, janela_dias: int = 30) -> ScraperResult:
        vagas = []
        vistos = set()
        rate_limits = 0
        detalhes_lidos = 0
        inicio = time.time()
        max_segundos = 45
        max_detalhes = 30
        segundos_janela = janela_dias * 86400

        termos_li = [
            "RPA PJ",
            "UiPath PJ",
            "Power Automate PJ",
            "Automação Python PJ",
            "Analista de Sustentação PJ",
            "Sustentação N2 PJ",
            "SRE PJ",
            "Analista de Suporte PJ",
            "Service Desk PJ",
            "Help Desk PJ",
            "NOC PJ",
        ]

        for termo in termos_li:
            if time.time() - inicio > max_segundos or detalhes_lidos >= max_detalhes:
                break

            termo_enc = quote(termo)
            for page_idx in range(min(max_paginas, 2)):
                if time.time() - inicio > max_segundos or detalhes_lidos >= max_detalhes:
                    break

                start = page_idx * 25
                url = (
                    f"https://www.linkedin.com/jobs-guest/jobs/api/seeMoreJobPostings/search"
                    f"?keywords={termo_enc}&location=Brasil&geoId=106057199"
                    f"&f_WT=2&f_TPR=r{segundos_janela}&start={start}"
                )
                resp = self.request_safe(url, retries=1, timeout=12)
                if not resp:
                    break
                if resp.status_code == 429:
                    rate_limits += 1
                    self.pausa_educada(1.5, 2.5)
                    break
                if resp.status_code != 200:
                    break

                soup = BeautifulSoup(resp.text, "html.parser")
                cartoes = soup.select("li")
                if not cartoes:
                    break

                for cartao in cartoes:
                    if time.time() - inicio > max_segundos or detalhes_lidos >= max_detalhes:
                        break
                    try:
                        titulo_el = cartao.select_one(".base-search-card__title")
                        empresa_el = cartao.select_one(".base-search-card__subtitle")
                        local_el = cartao.select_one(".job-search-card__location")
                        link_el = cartao.select_one("a.base-card__full-link")
                        time_el = cartao.select_one("time")

                        if not titulo_el or not link_el:
                            continue

                        link = (link_el.get("href") or "").split("?")[0]
                        if not link:
                            continue
                        link = link.replace("https://www.linkedin.com", "https://br.linkedin.com")
                        if link in vistos:
                            continue
                        vistos.add(link)

                        titulo = titulo_el.get_text(strip=True)
                        empresa = empresa_el.get_text(strip=True) if empresa_el else "LinkedIn"
                        local_txt = local_el.get_text(strip=True) if local_el else "Brasil"
                        pub_date = time_el.get("datetime", "") if time_el else ""

                        # Pré-filtro rápido no título para não desperdiçar request em ruído
                        if RE_TITULO_RUIDO.search(titulo) or not RE_TERMOS_AREA.search(titulo):
                            continue

                        desc_real = self._obter_descricao_real(link)
                        detalhes_lidos += 1
                        self.pausa_educada(0.2, 0.45)

                        vagas.append(self.formatar_vaga(
                            id_vaga=link,
                            titulo=titulo,
                            empresa=empresa,
                            localizacao=local_txt,
                            descricao=f"{titulo} | {empresa} | {local_txt} | {desc_real}",
                            data_publicacao=pub_date[:10],
                        ))
                    except Exception:
                        continue

                if len(cartoes) < 10:
                    break
                self.pausa_educada(0.6, 1.1)

        if not vagas and rate_limits > 0:
            return ScraperResult(
                portal=self.portal_name,
                status="Bloqueado",
                vagas=[],
                observacao=f"Rate-limit temporário LinkedIn Guest (HTTP 429 x{rate_limits})",
            )
        status = "Parcial" if (vagas and rate_limits > 0) else "OK"
        return ScraperResult(
            portal=self.portal_name,
            status=status,
            vagas=vagas,
            observacao=f"Guest API BR com leitura de descrição ({len(vagas)} brutas, {detalhes_lidos} detalhes)",
        )
