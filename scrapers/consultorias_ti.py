"""
Scraper dedicado a Consultorias de TI no Brasil (alto foco em PJ, Temporário,
Alocação, Suporte, Sustentação, Infraestrutura e RPA):
- Pasquali Solution (API JSON oficial `/TitanERP/API/api/Vagas`)
- Stefanini (`stefanini.gupy.io` via `__NEXT_DATA__`) + grandes consultorias TI Gupy
- Randstad Brasil (`randstad.com.br/vagas/s-tecnologia-da-informacao/`)
- Robert Half Brasil (`roberthalf.com/br/pt/vagas`)
- Foursys (`foursys.com.br/carreiras/`)
"""

import json
import logging
import re
from typing import List, Tuple
from bs4 import BeautifulSoup

from scrapers.base import BaseScraper, ScraperResult

logger = logging.getLogger(__name__)

# Consultorias de TI com página pública Gupy (__NEXT_DATA__ com lista completa de vagas)
CONSULTORIAS_GUPY: List[Tuple[str, str]] = [
    ("stefanini", "Stefanini"),
    ("spread", "Spread Tecnologia"),
    ("globalhitss", "Global Hitss"),
    ("fcamara", "FCamara"),
    ("montreal", "Montreal Tecnologia"),
    ("gruposysmap", "SysMap"),
    ("actdigital", "act digital"),
    ("brq", "BRQ Digital"),
    ("sonda", "SONDA IT"),
    ("castgroup", "Cast Group"),
]


class ConsultoriasTIScraper(BaseScraper):
    portal_name = "Consultorias TI"
    metodo_coleta = "APIs JSON & HTML (Pasquali, Stefanini, Randstad, Robert Half, Foursys+)"

    def _coletar_pasquali(self, vistos: set) -> List[dict]:
        vagas = []
        url = "https://www.pasqualisolution.com.br/TitanERP/API/api/Vagas"
        resp = self.request_safe(url, retries=1, timeout=15)
        if not resp or resp.status_code != 200:
            return vagas
        try:
            itens = resp.json()
            if not isinstance(itens, list):
                return vagas
        except Exception:
            return vagas

        for job in itens:
            try:
                titulo = (job.get("DCCARGO") or "").strip()
                if not titulo:
                    continue
                url_vaga = (job.get("URLVAGA") or "").strip()
                if url_vaga.startswith("/"):
                    url_vaga = f"https://www.pasqualisolution.com.br{url_vaga}"
                elif not url_vaga.startswith("http"):
                    url_vaga = f"https://www.pasqualisolution.com.br/vagas?v={job.get('ID', '')}"
                url_vaga = url_vaga.replace("/v2/vagas/", "/vagas/")
                if url_vaga in vistos:
                    continue
                vistos.add(url_vaga)

                contrato = (job.get("CONTRATACAO") or "").strip()
                local_at = (job.get("LOCALATUACAO") or "").strip()
                desc_html = job.get("DESCRICAO") or ""
                desc = BeautifulSoup(desc_html, "html.parser").get_text(" ", strip=True)[:2500]

                vagas.append(self.formatar_vaga(
                    id_vaga=url_vaga,
                    titulo=titulo,
                    empresa="Pasquali Solution",
                    localizacao=local_at or "Brasil",
                    descricao=f"{titulo} | Contratação: {contrato} | Local: {local_at} | {desc}",
                    badge_contrato=contrato,
                    badge_modalidade=local_at,
                ))
            except Exception:
                continue
        return vagas

    def _coletar_gupy_consultorias(self, vistos: set, janela_dias: int) -> List[dict]:
        vagas = []
        for sub, nome in CONSULTORIAS_GUPY:
            url = f"https://{sub}.gupy.io/"
            resp = self.request_safe(url, retries=1, timeout=15)
            if not resp or resp.status_code != 200:
                continue
            try:
                soup = BeautifulSoup(resp.text, "html.parser")
                nd = soup.find("script", id="__NEXT_DATA__")
                if not nd or not nd.string:
                    continue
                pp = json.loads(nd.string).get("props", {}).get("pageProps", {})
                jobs = pp.get("jobs") or pp.get("initialJobs") or []
                if not isinstance(jobs, list):
                    continue

                for job in jobs:
                    jid = job.get("id")
                    titulo = (job.get("title") or job.get("name") or "").strip()
                    if not jid or not titulo:
                        continue
                    link = f"https://{sub}.gupy.io/jobs/{jid}"
                    if link in vistos:
                        continue
                    vistos.add(link)

                    pub = job.get("publishedDate") or ""
                    if pub and not self.dentro_da_janela(pub, janela_dias):
                        continue

                    tipo = (job.get("type") or "").strip()
                    wp = job.get("workplace") or {}
                    wp_type = (wp.get("type") if isinstance(wp, dict) else "") or job.get("workplaceType") or ""
                    dept = job.get("department") or ""
                    addr = wp.get("address") if isinstance(wp, dict) else {}
                    cidade = (addr.get("city") if isinstance(addr, dict) else "") or ""
                    uf = (addr.get("stateShortName") if isinstance(addr, dict) else "") or ""
                    loc = f"{cidade} - {uf}".strip(" -") or "Brasil"

                    badge_mod = "Remoto" if "remote" in str(wp_type).lower() else (
                        "Híbrido" if "hybrid" in str(wp_type).lower() else (
                            "Presencial" if "on-site" in str(wp_type).lower() or "onsite" in str(wp_type).lower() else str(wp_type)
                        )
                    )

                    vagas.append(self.formatar_vaga(
                        id_vaga=link,
                        titulo=titulo,
                        empresa=nome,
                        localizacao=f"{badge_mod} ({loc})" if badge_mod else loc,
                        descricao=f"{titulo} | Consultoria: {nome} | Depto: {dept} | Tipo: {tipo} | Modalidade: {badge_mod} | {loc}",
                        badge_contrato=tipo,
                        badge_modalidade=badge_mod,
                        data_publicacao=str(pub)[:10],
                    ))
            except Exception as e:
                logger.warning("[Consultorias/%s] Erro: %s", nome, e)
            self.pausa_educada(0.15, 0.35)
        return vagas

    def _coletar_randstad(self, vistos: set) -> List[dict]:
        vagas = []
        for page in range(1, 3):
            url = (
                "https://www.randstad.com.br/vagas/s-tecnologia-da-informacao/"
                if page == 1
                else f"https://www.randstad.com.br/vagas/s-tecnologia-da-informacao/pagina-{page}/"
            )
            resp = self.request_safe(url, retries=1, timeout=15)
            if not resp or resp.status_code != 200:
                break
            soup = BeautifulSoup(resp.text, "html.parser")
            links = [
                a for a in soup.find_all("a", href=True)
                if "/vagas/" in a["href"] and re.search(r"_\d+/?$", a["href"])
            ]
            for a in links:
                href = a["href"].strip()
                full_url = f"https://www.randstad.com.br{href}" if href.startswith("/") else href
                if full_url in vistos:
                    continue
                titulo = a.get_text(" ", strip=True)
                if not titulo or titulo.lower() in ("ver mais", "candidatar-se", "saiba mais"):
                    continue
                vistos.add(full_url)
                card = a.find_parent("li") or a.find_parent("article") or a.parent.parent
                texto = card.get_text(" | ", strip=True) if card else titulo
                vagas.append(self.formatar_vaga(
                    id_vaga=full_url,
                    titulo=titulo.title(),
                    empresa="Randstad Brasil",
                    localizacao="Brasil",
                    descricao=texto,
                ))
        return vagas

    def _coletar_roberthalf(self, vistos: set) -> List[dict]:
        vagas = []
        url = "https://www.roberthalf.com/br/pt/vagas?area=tecnologia"
        resp = self.request_safe(url, retries=1, timeout=15)
        if not resp or resp.status_code != 200:
            return vagas
        soup = BeautifulSoup(resp.text, "html.parser")
        for a in soup.find_all("a", href=True):
            href = a["href"].strip()
            if "/br/pt/vaga/" not in href:
                continue
            full_url = href if href.startswith("http") else f"https://www.roberthalf.com{href}"
            if full_url in vistos:
                continue
            titulo = a.get_text(" ", strip=True)
            if not titulo or len(titulo) < 4:
                continue
            vistos.add(full_url)
            card = a.find_parent("article") or a.find_parent("div")
            texto = card.get_text(" | ", strip=True) if card else titulo
            vagas.append(self.formatar_vaga(
                id_vaga=full_url,
                titulo=titulo,
                empresa="Robert Half Brasil",
                localizacao="Brasil",
                descricao=texto,
            ))
        return vagas

    def _coletar_foursys(self, vistos: set) -> List[dict]:
        vagas = []
        url = "https://www.foursys.com.br/carreiras/"
        resp = self.request_safe(url, retries=1, timeout=15)
        if not resp or resp.status_code != 200:
            return vagas
        soup = BeautifulSoup(resp.text, "html.parser")
        for a in soup.find_all("a", href=True):
            href = a["href"].strip()
            if "linkedin.com/jobs/view/" not in href:
                continue
            full_url = href.split("?")[0].replace("https://www.linkedin.com", "https://br.linkedin.com")
            if full_url in vistos:
                continue
            vistos.add(full_url)
            card = a.find_parent("div") or a.parent
            if card and len(card.get_text(" ", strip=True)) < 25 and card.parent:
                card = card.parent
            texto = card.get_text(" | ", strip=True) if card else ""
            h = card.find(["h2", "h3", "h4", "strong"]) if card else None
            titulo = h.get_text(" ", strip=True) if h else ""
            if not titulo or "ver vaga" in titulo.lower():
                continue
            vagas.append(self.formatar_vaga(
                id_vaga=full_url,
                titulo=titulo,
                empresa="Foursys",
                localizacao="Remoto - Brasil",
                descricao=f"{titulo} | Foursys | {texto}",
            ))
        return vagas

    def coletar(self, queries: List[str], max_paginas: int = 3, janela_dias: int = 30) -> ScraperResult:
        vagas = []
        vistos = set()
        fontes = []

        p_vagas = self._coletar_pasquali(vistos)
        if p_vagas:
            fontes.append(f"Pasquali({len(p_vagas)})")
            vagas.extend(p_vagas)

        g_vagas = self._coletar_gupy_consultorias(vistos, janela_dias)
        if g_vagas:
            fontes.append(f"Stefanini/Gupy({len(g_vagas)})")
            vagas.extend(g_vagas)

        rd_vagas = self._coletar_randstad(vistos)
        if rd_vagas:
            fontes.append(f"Randstad({len(rd_vagas)})")
            vagas.extend(rd_vagas)

        rh_vagas = self._coletar_roberthalf(vistos)
        if rh_vagas:
            fontes.append(f"RobertHalf({len(rh_vagas)})")
            vagas.extend(rh_vagas)

        fs_vagas = self._coletar_foursys(vistos)
        if fs_vagas:
            fontes.append(f"Foursys({len(fs_vagas)})")
            vagas.extend(fs_vagas)

        return ScraperResult(
            portal=self.portal_name,
            status="OK" if vagas else "Parcial",
            vagas=vagas,
            observacao=", ".join(fontes) if fontes else "Sem vagas nas consultorias",
        )
