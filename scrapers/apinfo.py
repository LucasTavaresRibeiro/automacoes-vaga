"""
Scraper APInfo (`https://www.apinfo.com/apinfo/inc/list4.cfm`).
Um dos portais mais tradicionais e fortes do Brasil em Infraestrutura, Suporte,
Sustentação, Service Desk, RPA e contratos PJ / Cooperado.
"""

import logging
import re
from typing import List
from bs4 import BeautifulSoup

from scrapers.base import BaseScraper, ScraperResult

logger = logging.getLogger(__name__)


class APInfoScraper(BaseScraper):
    portal_name = "APInfo"
    metodo_coleta = "HTML POST/GET"
    url_base = "https://www.apinfo.com/apinfo/inc/list4.cfm"

    def _parse_pagina(self, html: str, vistos: set, janela_dias: int) -> tuple[list, str]:
        soup = BeautifulSoup(html, "html.parser")
        boxes = soup.select("div.box-vagas")
        vagas = []

        for box in boxes:
            try:
                link_el = box.select_one("a[href*='enviecv.cfm'], a[href*='codvaga=']")
                if not link_el:
                    continue
                href = link_el.get("href", "").strip()
                m_cod = re.search(r"codvaga=(\d+)", href)
                cod = m_cod.group(1) if m_cod else href
                if cod in vistos:
                    continue
                vistos.add(cod)

                # Usa list4.cfm?codvaga=XXXX (abre a vaga direto sem o Erro 172-097 de sessão expirada do enviecv.cfm!)
                url_limpa = (
                    f"https://www.apinfo.com/apinfo/inc/list4.cfm?codvaga={cod}"
                    if m_cod
                    else href
                )

                info_data = box.select_one("div.info-data")
                info_txt = info_data.get_text(" ", strip=True) if info_data else ""
                m_data = re.search(r"(\d{2}/\d{2}/\d{2,4})", info_txt)
                data_pub = m_data.group(1) if m_data else ""
                if data_pub and not self.dentro_da_janela(data_pub, janela_dias):
                    continue

                cargo_el = box.select_one("div.cargo")
                titulo = cargo_el.get_text(" ", strip=True) if cargo_el else "Vaga TI APInfo"
                titulo = re.sub(r"\s+", " ", titulo).strip()

                texto_el = box.select_one("div.texto")
                descricao = texto_el.get_text(" ", strip=True) if texto_el else box.get_text(" ", strip=True)

                # Tenta extrair empresa se mencionada após "Empresa:"
                m_emp = re.search(r"Empresa\s*:\s*([^\n\r|.;]{2,50})", descricao, re.IGNORECASE)
                empresa = m_emp.group(1).strip() if m_emp else "APInfo (Consultoria TI)"

                vagas.append(self.formatar_vaga(
                    id_vaga=url_limpa,
                    titulo=titulo,
                    empresa=empresa,
                    localizacao=info_txt or "Brasil",
                    descricao=f"{info_txt} | {titulo} | {descricao}",
                    data_publicacao=data_pub,
                ))
            except Exception:
                continue

        # Procura link da próxima página (ex.: list4.cfm?wparam=...)
        next_url = ""
        for a in soup.find_all("a", href=True):
            txt = a.get_text(" ", strip=True).lower()
            if ("próxima" in txt or "proxima" in txt or ">>" in txt or "seguinte" in txt) and "list4.cfm" in a["href"]:
                href_n = a["href"]
                next_url = href_n if href_n.startswith("http") else f"https://www.apinfo.com/apinfo/inc/{href_n.lstrip('/')}"
                break

        return vagas, next_url

    def coletar(self, queries: List[str], max_paginas: int = 5, janela_dias: int = 30) -> ScraperResult:
        vagas = []
        vistos = set()

        # 1. Coleta a listagem mais recente geral (últimas vagas de TI postadas)
        resp_home = self.request_safe(self.url_base)
        if resp_home and resp_home.status_code == 200:
            v_home, next_url = self._parse_pagina(resp_home.text, vistos, janela_dias)
            vagas.extend(v_home)
            pages = 1
            while next_url and pages < min(max_paginas, 4):
                self.pausa_educada(0.4, 0.8)
                r_next = self.request_safe(next_url)
                if not r_next or r_next.status_code != 200:
                    break
                v_n, next_url = self._parse_pagina(r_next.text, vistos, janela_dias)
                if not v_n:
                    break
                vagas.extend(v_n)
                pages += 1

        # 2. Buscas direcionadas por termos-chave estratégicos
        termos_apinfo = [
            "RPA", "UiPath", "Power Automate", "Automação Python",
            "Sustentação", "SRE", "Suporte", "Service Desk", "Help Desk",
            "NOC", "Windows Server",
        ]
        for termo in termos_apinfo:
            resp = self.request_safe(
                self.url_base,
                method="POST",
                data={"keyw": termo, "estado": "", "cidade": ""},
            )
            if not resp or resp.status_code != 200:
                continue
            v_t, next_url = self._parse_pagina(resp.text, vistos, janela_dias)
            vagas.extend(v_t)
            pages = 1
            while next_url and pages < min(max_paginas, 3):
                self.pausa_educada(0.3, 0.7)
                r_next = self.request_safe(next_url)
                if not r_next or r_next.status_code != 200:
                    break
                v_n, next_url = self._parse_pagina(r_next.text, vistos, janela_dias)
                if not v_n:
                    break
                vagas.extend(v_n)
                pages += 1
            self.pausa_educada(0.3, 0.7)

        return ScraperResult(
            portal=self.portal_name,
            status="OK" if vagas else "Parcial",
            vagas=vagas,
            observacao=f"HTML direto com paginação ({len(vagas)} brutas)",
        )
